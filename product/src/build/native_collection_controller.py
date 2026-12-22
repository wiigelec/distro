"""Native collection controller: independent package production only.

Bootstrap handoff and source provenance are authenticated before any recipe.
The shared constructor accepts a verified cross-chroot or Manage-installed
provider. Collection completion is the responsibility of the bootstrap controller.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from build.bootstrap.distro_buildroot_import import restore_cross_chroot
from build.native_imported_capabilities import plan_native_packages_from_handoff
from build.selection import SelectionError
from build.resolution import ResolvedSelection
from build.bootstrap.frozen_selection import FrozenBootstrapSelection


@dataclass(frozen=True)
class CollectionPlan:
    archive_sha256: str
    selection: ResolvedSelection
    bootstrap_root: Path
    frozen: FrozenBootstrapSelection | None = None


def _real_empty(path: Path) -> Path:
    path = Path(path).absolute()
    if path.is_symlink() or not path.is_dir() or path.resolve(strict=True) != path or any(path.iterdir()):
        raise SelectionError('native package construction requires a fresh, real, empty workspace')
    return path


def prepare_collection(workspace: Path, archive: Path, repository: Path, revision: str, *, require_frozen: bool = False) -> CollectionPlan:
    """Restore verified cross-chroot and resolve all selected package relationships.

    Source/recipe authority is checked against the immutable Git revision.
    The caller must not treat this bootstrap root as an installed collection.
    """
    workspace = _real_empty(workspace)
    provider = workspace / 'bootstrap-root'
    provider.mkdir()
    if require_frozen:
        restore_cross_chroot(archive, provider, require_frozen=True)
        evidence, selection = plan_native_packages_from_handoff(
            repository, revision, archive=archive, restored_root=provider, require_frozen=True)
    else:
        restore_cross_chroot(archive, provider)
        evidence, selection = plan_native_packages_from_handoff(
            repository, revision, archive=archive, restored_root=provider)
    if not selection.operations or len({o.selection.id for o in selection.operations}) != len(selection.operations):
        raise SelectionError('empty or duplicate native payload selection')
    return CollectionPlan(evidence.archive_sha256, selection, provider, evidence.frozen if require_frozen else None)
