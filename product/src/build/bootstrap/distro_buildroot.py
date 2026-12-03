"""FS-003 initial native package: shared Build runner and Manage handoff.

Only the selected Sed 4.10 package is produced. This is not an assertion that
the distro-buildroot collection or the Functional Set is accepted.
"""
from __future__ import annotations

from pathlib import Path
import sys

from build.bootstrap.cross_toolchain import PACKAGES, _host_jobs
from build.bootstrap.distro_buildroot_import import restore_cross_chroot
from build.host_requirements import qualify_host
from build.native_sandbox import _mountpoint, verify_staged_sed
from build.native_collection_controller import produce_one_native_package
from build.native_package_execution import NativePackageStep
from build.selection import SelectionError, load_manifests, select_steps

STAGE = Path(__file__).resolve().parent / "distro-buildroot"


def run_stage(root: Path, archive: Path, *, diagnostic: bool = False) -> Path | None:
    """Compatibility entry point for the accepted FS-003 selection."""
    if sys.platform != "linux":
        raise SelectionError("native buildroot requires a Linux host")
    root = Path(root).absolute()
    if root.is_symlink() or not root.is_dir() or root.resolve(strict=True) != root:
        raise SelectionError("native buildroot workspace must be a real directory")
    if any(root.iterdir()):
        raise SelectionError("native buildroot workspace must be empty")
    qualify_host()
    manifests = load_manifests(PACKAGES)
    steps = select_steps(STAGE / "lists/distro-buildroot.yaml", manifests, STAGE)
    if len(steps) != 1 or (steps[0].name, steps[0].version) != ("sed", "4.10"):
        raise SelectionError("FS-003 compatibility requires exactly the pinned Sed package")
    step = steps[0]
    if manifests[step.name].dependencies:
        raise SelectionError("unresolved install relationships are not permitted")
    imported = root / "root"
    imported.mkdir()
    (root / "staging").mkdir()
    restore_cross_chroot(archive, imported)
    for name in ('dev', 'proc', 'tmp', 'run', 'work', 'install', 'recipe'):
        _mountpoint(imported, name)
    repository = root / "repository"
    source = Path(__file__).resolve().parents[4]
    manage = source / 'product/scripts/manage'
    stage = root / 'staging' / step.id if diagnostic else root / 'exchange' / step.name / 'payload'
    if not diagnostic:
        repository.mkdir()
    produce_one_native_package(
        NativePackageStep(step, step.name, step.version, step.recipe, (), 'upstream'),
        workspace=root, repository_root=repository, selected_provider=imported,
        source_repository=source, manage=manage, jobs=_host_jobs(),
        before_publish=lambda: verify_staged_sed(imported, stage),
        diagnostic_stage=stage if diagnostic else None)
    if diagnostic:
        raise RuntimeError("FS-003 diagnostic reached native Sed staging; no package created or published")
    print("[distro-buildroot] One native Sed package published and repository verified; collection remains incomplete", flush=True)
    return repository / "artifacts" / "sed-4.10-x86_64-r1.tar.xz"


def run_diagnostic(root: Path, archive: Path) -> None:
    run_stage(root, archive, diagnostic=True)
