"""Cross-chroot: verified cross-toolchain import, cross-chroot build and handoff."""
from __future__ import annotations

from presentation import Presenter, presentation_options

from pathlib import Path
import sys

from build.target import TARGET
from build.bootstrap.cross_chroot_import import restore_cross_toolchain
from build.bootstrap.cross_chroot_prerequisites import imported_prerequisites
from build.bootstrap.cross_chroot_construction import run_selected_recipes
from build.host_requirements import qualify_host
from build.host_sandbox import probe_bubblewrap
from build.selection import SelectionError
from build.resolution import resolve_selection, PrerequisiteProvider

STAGE = Path(__file__).resolve().parent / "cross-chroot"


def stage_selection(host_tools: frozenset[str], providers=(), *, frozen, presenter=None):
    """Resolve explicit Stage 1B operations against authenticated capabilities."""
    manifests = frozen.configuration.manifests
    operations = frozen.operations['1B']
    for op in operations:
        if not op.recipe.is_relative_to(STAGE / 'recipes'):
            raise SelectionError('cross-chroot recipe must be in its selected context')
        if op.id == 'native-gcc' or op.recipe.name == 'native-gcc.sh':
            if op.source.package != 'gcc' or {s.name for s in op.supplements} != {'gmp','mpfr','mpc'}:
                raise SelectionError('Native GCC requires pinned GMP/MPFR/MPC')
    return resolve_selection(operations, manifests, ordering='prescribed',
                             providers=providers, host_tools=host_tools, **presentation_options(presenter))


def authenticated_providers(metadata: dict, installed: Path, *, frozen):
    """Bind only the checked imported capabilities to the validated handoff.

    Caller must first authenticate and restore the archive; this is not an
    alternative archive authentication path.
    """
    imported = imported_prerequisites(metadata, installed)
    catalog = frozen.catalog
    providers = []
    for name, version in sorted(imported.items()):
        pins = [p for p in catalog.sources.values() if (p.package, p.version) == (name, version)]
        digests = {s['sha256'] for s in metadata['sources'] if s['package'] == name}
        if len(pins) != 1 or digests != {pins[0].checksum}:
            raise SelectionError('imported capability differs from exact source selection: ' + name)
        providers.append(PrerequisiteProvider(name, version, 'imported', metadata['artifact']['sha256']))
    return tuple(providers)


def prepare_stage(root: Path, archive: Path, *, presenter=None) -> Path:
    """Validate inputs and construct a verified cross-chroot.

    Normal execution publishes only after functional and relocation gates pass.
    """
    options = presentation_options(presenter)
    p = Presenter.silent() if presenter is None else presenter
    p.section(1, "WORKSPACE AND HOST QUALIFICATION", total=5)
    if sys.platform != "linux":
        raise RuntimeError("Cross-chroot preparation requires a Linux host")
    with p.activity("Validate workspace and qualify host"):
        root = Path(root).absolute()
        if root.is_symlink() or not root.is_dir() or root.resolve() != root:
            raise SelectionError("cross-chroot workspace must be an existing real directory")
        if any(root.iterdir()):
            raise SelectionError("cross-chroot workspace must be empty")
        qualified = qualify_host(**options)
        probe_bubblewrap(qualified, **options)
    installed = root / "root"
    build = root / "build"
    installed.mkdir()
    build.mkdir()
    p.section(2, "HANDOFF VERIFICATION AND RESTORATION", total=5)
    with p.activity("Verify and restore cross-toolchain handoff"):
        metadata = restore_cross_toolchain(archive, installed, **options)
        from build.bootstrap.handoff_selection import validate_stage_selection
        frozen = validate_stage_selection(metadata, "1A", **options)
    p.section(3, "IMPORTED CAPABILITIES AND SELECTION", total=5)
    with p.activity("Authenticate imported capabilities and resolve selection"):
        providers = authenticated_providers(metadata, installed, frozen=frozen)
        selection = stage_selection(qualified.capabilities, providers, frozen=frozen, **options)
        if metadata["toolchain"]["target"] != TARGET:
            raise SelectionError("invalid cross-chroot target")
        p.observed(f"Selected {len(selection.operations)} operations for {TARGET}")
    return run_selected_recipes(root, selection, parent_metadata=metadata, qualified=qualified, **options)
