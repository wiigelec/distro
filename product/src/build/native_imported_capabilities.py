"""Authentication of cross-chroot bootstrap construction capabilities.

The already-validated cross-chroot handoff is the authority, not caller-declared
package versions. This is a bootstrap provider gate, never installed closure.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import stat

from build.bootstrap.cross_chroot_handoff import validate_cross_chroot_handoff
from build.selection import SelectionError, load_manifests
from build.configuration import load_source_catalog, load_operations
from build.construction import upstream_step
from build.resolution import PrerequisiteProvider
from build.native_request import load_native_request, resolve_native_request

BUILD = Path(__file__).resolve().parent
CROSS_CHROOT_SELECTION = BUILD / "bootstrap/cross-chroot/lists/construction.yaml"

# Selected tool names, not an invented package version catalog. These tools
# are present in the cross-chroot handoff and are necessary to break bootstrap
# construction cycles without inserting edges into the installed graph.
_REQUIRED_TOOLS = {
    'gcc': ('gcc', 'g++'),
    'make': ('make',),
    'bash': ('bash',),
    'binutils': ('as', 'ld'),
}

# Maintained executable checks, independent of selected release pins.
_ADDITIONAL_TOOLS = {
    'findutils': ('find', 'xargs'), 'rsync': ('rsync',), 'gzip': ('gzip',),
    'm4': ('m4',), 'bison': ('bison',), 'python': ('python3',),
}


@dataclass(frozen=True)
class VerifiedCrossChrootProvider:
    archive_sha256: str
    capabilities: tuple[tuple[str, str], ...]
    root: Path


def _selected_sources(path: Path):
    """Use the same exact operation selections as the producing stage."""
    from build.bootstrap.cross_chroot_handoff import _sources
    manifests = load_manifests(BUILD / 'packages')
    catalog = load_source_catalog(BUILD / 'lists/sources.yaml', manifests)
    operations = load_operations(path, catalog, BUILD, publishable=False)
    return _sources(tuple(upstream_step(op) for op in operations))


def _executable_in_root(root: Path, program: str) -> None:
    """Never trust executable paths which resolve to the host outside root."""
    location = root / 'usr/bin' / program
    try:
        resolved = location.resolve(strict=True)
        mode = resolved.stat().st_mode
    except OSError as exc:
        raise SelectionError(f'cross-chroot executable absent: {program}') from exc
    if not resolved.is_relative_to(root) or not stat.S_ISREG(mode) or not mode & 0o111:
        raise SelectionError(f'cross-chroot executable unsafe or not executable: {program}')


def authenticate_cross_chroot_provider(archive: Path, restored_root: Path, *,
                                  selection_file: Path = CROSS_CHROOT_SELECTION) -> VerifiedCrossChrootProvider:
    """Revalidate archive and provenance, then gate on restored tool binaries.

    The caller must first restore the handoff through restore_cross_chroot;
    authenticated capabilities never authorize writing to the imported root.
    """
    archive = Path(archive).absolute()
    root = Path(restored_root).absolute()
    if (root.is_symlink() or not root.is_dir() or root.resolve(strict=True) != root
            or archive.is_relative_to(root)):
        raise SelectionError('invalid cross-chroot imported root or archive location')
    from build.bootstrap.cross_chroot_handoff import METADATA_NAME, ARCHIVE_NAME
    if archive.name != ARCHIVE_NAME or archive.is_symlink() or not archive.is_file():
        raise SelectionError('cross-chroot archive identity mismatch')
    marker = archive.parent / METADATA_NAME
    if marker.is_symlink() or not marker.is_file():
        raise SelectionError('cross-chroot completion metadata missing')
    import json
    try:
        metadata = json.loads(marker.read_text(encoding='utf-8'))
    except (OSError,ValueError) as exc:
        raise SelectionError('cross-chroot metadata invalid') from exc
    validate_cross_chroot_handoff(archive,metadata)
    expected = _selected_sources(selection_file)
    if metadata['sources'] != expected:
        raise SelectionError('cross-chroot handoff differs from selected source pins/order')
    declared = {item['package']: item['version'] for item in expected}
    if len(declared) != len(expected):
        raise SelectionError('ambiguous cross-chroot source identity')
    for name, programs in {**_REQUIRED_TOOLS, **_ADDITIONAL_TOOLS}.items():
        if name not in declared:
            raise SelectionError('missing selected cross-chroot tool capability: ' + name)
        for program in programs:
            _executable_in_root(root, program)
    # Python's versioned executable is derived from the selected release.
    parts = declared['python'].split('.')
    if len(parts) != 3 or not all(p.isdecimal() for p in parts):
        raise SelectionError('invalid selected Python release')
    _executable_in_root(root, 'python' + '.'.join(parts[:2]))
    # The existing handoff verifier already checks archive bytes, size and ELF
    # evidence. This digest is a traceable identity, not an installed relation.
    return VerifiedCrossChrootProvider(metadata['artifact']['sha256'],
                                  tuple(sorted((n, declared[n]) for n in _REQUIRED_TOOLS)),root)


def plan_native_packages_from_handoff(repository: Path, revision: str, *,
                                      archive: Path, restored_root: Path):
    """Tie the existing planner to an authenticated bootstrap provider."""
    from build.local_provenance import verify_local_source
    from build.selection import Source
    repository = Path(repository).absolute()
    # The selection used to authenticate this handoff must itself be committed.
    if repository / 'product/src/build' != BUILD:
        raise SelectionError('handoff selection must belong to selected Build repository')
    verify_local_source(Source('', 'git-tree', 'local', (
        CROSS_CHROOT_SELECTION.relative_to(repository).as_posix(),
        (BUILD / 'lists/sources.yaml').relative_to(repository).as_posix(),
    )), repository, revision)
    evidence = authenticate_cross_chroot_provider(archive,restored_root)
    providers = tuple(PrerequisiteProvider(n, v, 'imported', evidence.archive_sha256)
                      for n, v in evidence.capabilities)
    request = load_native_request(repository, revision)
    resolved = resolve_native_request(request, providers=providers)
    # Temporary adapter to the existing collection executor. The metapackage
    # remains coordinated by native_production until its migration.
    from build.native_package_execution import NativePackageStep
    from build.native_recipe_bindings import verify_native_recipe_revision, CATALOG
    from build.native_catalog import load_native_catalog
    bindings = {b.name: b for b in verify_native_recipe_revision(repository, revision)}
    legacy = {o.name: o for o in load_native_catalog(CATALOG)}
    payloads = tuple(o for o in resolved.operations if o.selection.source.package != 'distro-buildroot')
    if set(bindings) != set(legacy) or set(legacy) != {o.selection.source.package for o in payloads}:
        raise SelectionError('legacy native executor selection disagreement')
    for o in payloads:
        op = o.selection
        old, binding = legacy[op.source.package], bindings[op.source.package]
        if ((op.source.version, op.source.checksum, op.recipe) !=
                (binding.version, binding.checksum, binding.recipe) or
                {s.name: (s.version, s.checksum) for s in op.supplements} != old.supplements or
                op.output.payload_policy != old.payload_policy or
                (op.output.architecture, op.output.revision) != ('x86_64', 1)):
            raise SelectionError('legacy native executor cannot represent resolved selection')
    steps = tuple(NativePackageStep(
        upstream_step(o.selection) if o.manifest.source.kind == 'upstream' else None,
        o.selection.source.package, o.selection.source.version, o.selection.recipe,
        tuple((i.name, i.version) for i in o.installed_relationships),
        o.manifest.source.kind, o.selection.output.payload_policy)
        for o in payloads)
    return evidence, steps
