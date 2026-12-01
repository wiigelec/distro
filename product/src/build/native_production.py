"""FS-004 selected package loop using one verified Stage 1B provider.

Every selected native recipe uses the same construction and Build-to-Manage
exchange. Individual publication never constitutes completed collection
selection, managed-root verification or Stage 1C acceptance.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import time
from contextlib import contextmanager

from build.bootstrap.cross_toolchain import _host_jobs
from build.host_requirements import qualify_host
from build.native_collection_controller import prepare_collection, produce_one_native_package
from build.bootstrap.cross_chroot_ownership import snapshot_imported_root, require_preserved_imports
from build.native_sandbox import _mountpoint
from build.selection import SelectionError
from manage.repository import verify_repository, INDEX, LOCK
from manage.package import PackageError, _regular_directory


@contextmanager
def _phase(label: str):
    """Expose expensive I/O and construction phases without changing authority."""
    start = time.monotonic()
    print(f'[distro-buildroot] START {label}', flush=True)
    try:
        yield
    finally:
        print(f'[distro-buildroot] END {label}: {time.monotonic() - start:.1f}s',
              flush=True)


def _separate(workspace: Path, source: Path, publication: Path, archive: Path) -> None:
    for p in (source, publication, archive):
        if workspace == p or workspace.is_relative_to(p) or p.is_relative_to(workspace):
            raise SelectionError('workspace overlaps an input or publication destination')
    if source == publication or source.is_relative_to(publication) or publication.is_relative_to(source):
        raise SelectionError('publication must be separate from immutable source repository')
    if publication == archive or publication.is_relative_to(archive) or archive.is_relative_to(publication):
        raise SelectionError('publication overlaps Stage 1B handoff')


def _manage(manage: Path, *arguments: str) -> None:
    with _phase('Manage ' + arguments[0]):
        subprocess.run([sys.executable, str(manage), *arguments],
                       check=True, env={'PATH': '/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1'})


def run_package_production(workspace: Path, archive: Path, publication: Path) -> None:
    """Run authenticated production prefix and fail closed at unsupported handoff.

    Publication holds independently verified ordinary packages, *not* a
    completed-collection selector or an accepted Stage 1C buildroot.
    """
    if sys.platform != 'linux':
        raise SelectionError('FS-004 native package production requires Linux')
    qualify_host()
    workspace = Path(workspace).absolute()
    archive = Path(archive).absolute()
    publication = Path(publication).absolute()
    # Package selection and script provenance are tied to the actual
    # checked-out commit; users do not provide arbitrary source revisions.
    source = Path(__file__).resolve().parents[3]
    if source.is_symlink() or not source.is_dir() or source.resolve(strict=True) != source:
        raise SelectionError('invalid selected source repository')
    if archive.is_symlink() or not archive.is_file():
        raise SelectionError('Stage 1B handoff must be a real archive')
    if publication.is_symlink():
        raise SelectionError('publish destination must not be a symlink')
    if publication.exists():
        try:
            _regular_directory(publication)
        except PackageError as exc:
            raise SelectionError(f'unsafe existing publish repository: {exc}') from exc
    if not publication.parent.is_dir() or publication.parent.is_symlink():
        raise SelectionError('publish parent must be an existing real directory')
    _separate(workspace, source, publication, archive)
    manage = source / 'product/scripts/manage'
    if manage.is_symlink() or not manage.is_file():
        raise SelectionError('Manage CLI unavailable')
    revision = subprocess.check_output(
        ['git', '-C', str(source), 'rev-parse', '--verify', 'HEAD^{commit}'],
        text=True, timeout=30).strip()
    with _phase('Stage 1B verify and restore / native selection'):
        plan = prepare_collection(workspace, archive, source, revision)
    steps = {step.name: step for step in plan.steps}
    if len(steps) != len(plan.steps):
        raise SelectionError('duplicate native package selection')
    jobs = _host_jobs()
    if not publication.exists():
        publication.mkdir()
    # Manage's index, not the presence of an artifact filename, is publication
    # authority. Verify the entire repository before selecting any reuse.
    if (publication / LOCK).exists() or (publication / LOCK).is_symlink():
        raise SelectionError('existing Manage publish lock; manual recovery required')
    if (publication / INDEX).exists() or (publication / INDEX).is_symlink():
        try:
            with _phase('Manage repository initial full verification'):
                records = verify_repository(publication)['packages']
        except (PackageError, OSError) as exc:
            raise SelectionError(f'existing Manage repository verification failed: {exc}') from exc
    elif any(publication.iterdir()):
        # An orphan archive, unindexed payload or interrupted first publish
        # is never eligible for automatic recovery or filename-based skipping.
        raise SelectionError('nonempty publish destination has no Manage index')
    else:
        records = []
    published = {}
    for record in records:
        ident = record['identity']
        name = ident['name']
        if name not in steps or name in published:
            raise SelectionError(f'unselected or duplicate published native package: {name}')
        expected = {'name': name, 'version': steps[name].version,
                    'architecture': 'x86_64', 'revision': 1}
        relationships = [{'name': n, 'version': v} for n, v in steps[name].relationships]
        if ident != expected or record['relationships'] != relationships:
            raise SelectionError(f'published {name} differs from selected identity/relationships; '
                                 'new packaging revision required')
        published[name] = record
    print(f'[distro-buildroot] Reusing {len(published)} verified published package(s)',
          flush=True)

    def skip(name: str) -> bool:
        if name not in published:
            return False
        # These exact records were fully verified above. Every subsequent
        # Manage install and publisher independently re-verifies repository
        # artifacts; rechecking ALL packages per skip just duplicates that I/O.
        # An indexed package is never trusted solely by its filename.
        print(f'[distro-buildroot] Skipping {name} {steps[name].version} '
              '(already Manage-verified in --publish)', flush=True)
        return True

    def build(step) -> None:
        location = workspace / 'packages' / step.name
        location.mkdir(parents=True)
        print(f'[distro-buildroot] Producing {step.name} {step.version}', flush=True)
        with _phase(f'produce {step.name} {step.version}'):
            produce_one_native_package(
                step, workspace=location, repository_root=publication,
                selected_provider=plan.bootstrap_root,
                source_repository=source, manage=manage, jobs=jobs,
                before_publish=guard_bootstrap)

    # One provider, one constructor, one iteration over the selected schedule.
    # Stage 1B is the full construction environment for the bootstrap collection,
    # never an input copied into any package's separately staged payload.
    # Bubblewrap's private bind destinations are created before taking the
    # preservation snapshot; subsequent recipes must not modify this root.
    for mount in ('dev', 'proc', 'tmp', 'run', 'work', 'install', 'recipe'):
        _mountpoint(plan.bootstrap_root, mount)
    with _phase('snapshot verified Stage 1B construction root'):
        bootstrap_baseline = snapshot_imported_root(plan.bootstrap_root)

    def guard_bootstrap() -> None:
        # The shared executor already checks root preservation after every
        # recipe. Re-check at the publication boundary to guard the handoff.
        with _phase('verify Stage 1B provider before publication'):
            require_preserved_imports(plan.bootstrap_root, bootstrap_baseline)

    for step in plan.steps:
        if skip(step.name):
            continue
        build(step)
        print(f'[distro-buildroot] Published verified native {step.name} '
              f'{step.version}', flush=True)

    with _phase('Manage repository final full verification'):
        final_records = verify_repository(publication)['packages']
    if len(final_records) != len(plan.steps):
        raise SelectionError('FS-004 collection incomplete: not all selected packages are published')

    # Individual artifacts are not an accepted collection. Metapackage
    # resolution, fresh Manage installation, independent native build and
    # coherent selector promotion remain separate completion gates.
    print('[distro-buildroot] All selected individual packages published; '
          'full managed-root closure and collection promotion NOT implemented.',
          flush=True)
    raise SelectionError('FS-004 package collection not accepted: managed-root closure proof and promotion pending')
