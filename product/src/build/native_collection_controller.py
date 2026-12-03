"""FS-004 native collection controller: independent package production only.

Bootstrap handoff and source provenance are authenticated before any recipe.
This module DOES NOT build or advertise a completed Stage 1C collection.
Stage 1B is the common bootstrap construction provider; the later
published closure uses the same shared executor with a Manage-installed root.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
import os
import subprocess
from typing import Callable

from build.bootstrap.distro_buildroot_import import restore_cross_chroot
from build.native_imported_capabilities import plan_native_packages_from_handoff
from build.native_package_execution import NativePackageStep, prepare_native_package, execute_native_package
from build.selection import SelectionError


@dataclass(frozen=True)
class CollectionPlan:
    archive_sha256: str
    steps: tuple[NativePackageStep, ...]
    bootstrap_root: Path


def _real_empty(path: Path) -> Path:
    path = Path(path).absolute()
    if path.is_symlink() or not path.is_dir() or path.resolve(strict=True) != path or any(path.iterdir()):
        raise SelectionError('FS-004 requires a fresh, real, empty workspace')
    return path


def prepare_collection(workspace: Path, archive: Path, repository: Path, revision: str) -> CollectionPlan:
    """Restore verified Stage 1B and resolve all selected package relationships.

    Source/recipe authority is checked against the immutable Git revision.
    The caller must not treat this bootstrap root as an installed collection.
    """
    workspace = _real_empty(workspace)
    provider = workspace / 'bootstrap-root'
    provider.mkdir()
    restore_cross_chroot(archive, provider)
    evidence, steps = plan_native_packages_from_handoff(repository, revision,
                                                        archive=archive, restored_root=provider)
    if not steps or len({s.name for s in steps}) != len(steps):
        raise SelectionError('empty or duplicate native payload selection')
    return CollectionPlan(evidence.archive_sha256, steps, provider)


def _selection(step: NativePackageStep, *, revision: int = 1) -> dict:
    """Build-to-Manage schema; only manifest-approved installed relationships."""
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        raise SelectionError('invalid native package revision')
    if not step.name or not step.version:
        raise SelectionError('incomplete native package identity')
    names = [name for name, _ in step.relationships]
    if names != sorted(set(names)) or step.name in names:
        raise SelectionError('invalid native installed relationships')
    if step.payload_policy not in ('required', 'empty'):
        raise SelectionError('invalid selected payload policy')
    selection = {'schema_version': 1,
            'identity': {'name': step.name, 'version': step.version,
                         'architecture': 'x86_64', 'revision': revision},
            'relationships': [{'name': name, 'version': ver} for name, ver in step.relationships]}
    if step.payload_policy == 'empty':
        selection['payload_policy'] = 'empty'
    return selection


def _write_selection(exchange: Path, step: NativePackageStep, *, revision: int = 1) -> None:
    data = json.dumps(_selection(step, revision=revision), sort_keys=True, separators=(',', ':'),
                      ensure_ascii=True) + '\n'
    (exchange / 'selection.json').write_bytes(data.encode('ascii'))


def _manage_create_publish(step: NativePackageStep, exchange: Path,
                           repository: Path, manage: Path) -> None:
    """Call public Manage operations; Build never creates archives or index entries."""
    for args in (
        ('create', '--package', step.name, '--build', str(exchange)),
        ('publish', '--package', step.name, '--repo', str(repository), '--build', str(exchange)),
        ('verify-repo', '--repo', str(repository)),
    ):
        subprocess.run([os.sys.executable, str(manage), *args], check=True,
                       env={'PATH': os.defpath, 'PYTHONDONTWRITEBYTECODE': '1'})


def produce_one_native_package(step: NativePackageStep, *, workspace: Path,
                               repository_root: Path, selected_provider: Path,
                               source_repository: Path, manage: Path,
                               jobs: int, revision: int = 1,
                               before_publish: Callable[[], None] | None = None,
                               diagnostic_stage: Path | None = None) -> Path:
    """Construct and publish exactly one package in the caller's verified root.

    The constructor has no repository skip logic, package-name branching,
    collection ordering, or dependency on other published packages.
    """
    workspace = Path(workspace).absolute()
    if workspace.is_symlink() or not workspace.is_dir() or workspace.resolve() != workspace:
        raise SelectionError('invalid native construction workspace')
    if not Path(selected_provider).is_dir() or Path(selected_provider).is_symlink():
        raise SelectionError('missing native construction provider')
    if not Path(manage).is_file() or Path(manage).is_symlink():
        raise SelectionError('Manage CLI is unavailable')
    build = workspace / 'build'
    cache = build / 'sources'
    exchange = workspace / 'exchange' / step.name
    stage = exchange / 'payload' if diagnostic_stage is None else Path(diagnostic_stage)
    for folder in (build, cache, build / 'steps', stage):
        folder.mkdir(parents=True, exist_ok=True)
    if any(stage.iterdir()) or (exchange / 'selection.json').exists():
        raise SelectionError('refusing to reuse native package exchange')
    source, construction = prepare_native_package(step, build, cache, source_repository)
    execute_native_package(step, build, selected_provider, stage,
                           jobs=jobs, source=source, construction=construction)
    # Re-authenticate the provider before publication; never publish with changed inputs.
    if before_publish is not None:
        before_publish()
    if diagnostic_stage is not None:
        return stage
    _write_selection(exchange, step, revision=revision)
    _manage_create_publish(step, exchange, repository_root, manage)
    return exchange
