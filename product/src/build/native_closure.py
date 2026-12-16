"""Production Build: only Manage artifacts, no cross-chroot construction root.

This operation does not advertise or promote a completed distro-buildroot.
The metapackage's relationships come from its checked-in manifest, not from
an inferred dependency graph or the contents of the repository index.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

from build.host_resources import host_jobs as _host_jobs
from build.native_collection_controller import produce_one_native_package
from build.native_managed_provider import authenticate_installed_buildroot
from build.native_package_execution import NativePackageStep
from build.native_sandbox import _mountpoint
from build.selection import SelectionError
from build.native_request import load_native_request, repository_selections, resolve_installed_request
from build.construction import upstream_step
from manage.repository import verify_repository, verified_publication_records, match_selected_records, repository_index_digest

META_NAME = 'distro-buildroot'


def _run_manage(manage: Path, *args: str) -> None:
    subprocess.run([sys.executable, str(manage), *args], check=True,
                   env={'PATH': '/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1'})


def _real_directory(path: Path, *, empty: bool = False) -> Path:
    path = Path(path).absolute()
    if path.is_symlink() or not path.is_dir() or path.resolve(strict=True) != path:
        raise SelectionError('expected a real directory without symlinked parents')
    if empty and any(path.iterdir()):
        raise SelectionError('destination must be empty')
    return path


def build_package(package: str, workspace: Path, repository: Path,
                  publication: Path) -> None:
    """Produce one selected native package through a fresh managed root.

    --repo is read-only input; --publish is the output/reuse authority.
    Neither this path nor its result promotes a separate collection selector.
    """
    if sys.platform != 'linux':
        raise SelectionError('native production Build requires Linux')
    if not isinstance(package, str) or not package or '/' in package or package.startswith('.'):
        raise SelectionError('invalid selected package name')
    source = _real_directory(Path(__file__).resolve().parents[3])
    repository = _real_directory(repository)
    workspace = _real_directory(Path(workspace).absolute(), empty=True)
    publication = Path(publication).absolute()

    # A simple pairwise disjointness rule prevents publication into source,
    # workspace or --repo, and prevents ever mutating the input repository.
    roots = (source, workspace, repository, publication)
    for i, one in enumerate(roots):
        for two in roots[i + 1:]:
            if one == two or one.is_relative_to(two) or two.is_relative_to(one):
                raise SelectionError('source, workspace, input and output repositories must be separate')
    published = verified_publication_records(publication)

    revision = subprocess.check_output(
        ['git', '-C', str(source), 'rev-parse', '--verify', 'HEAD^{commit}'],
        text=True, timeout=30).strip()
    request = load_native_request(source, revision)
    selections = repository_selections(request)
    if package not in selections or package == META_NAME:
        raise SelectionError(f'unselected native package: {package}')
    match_selected_records(verify_repository(repository)['packages'], selections, require_all=True)
    input_digest = repository_index_digest(repository)
    wanted = {package: selections[package]}
    expected_identity = selections[package][0]
    if match_selected_records(published, wanted):
        print(f'[build] Skipping verified {package} {expected_identity["version"]} '
              f'r{expected_identity["revision"]} in --publish', flush=True)
        return

    # No workspace mutation is permitted for an existing verified output.
    # Otherwise require the caller's explicitly fresh workspace.
    from build.host_requirements import qualify_host
    qualify_host()
    from build.host_sandbox import probe_bubblewrap
    probe_bubblewrap()
    if not publication.exists():
        publication.mkdir()

    installed = workspace / 'managed-root'
    manage = source / 'product/scripts/manage'
    _run_manage(manage, 'install', '--package', META_NAME,
                '--repo', str(repository), '--root', str(installed))
    for name in ('dev', 'proc', 'tmp', 'run', 'work', 'install', 'recipe'):
        _mountpoint(installed, name)
    initial = authenticate_installed_buildroot(installed, repository)
    if repository_index_digest(repository) != input_digest:
        raise SelectionError('input repository changed during provider installation')
    resolved = resolve_installed_request(request, initial, evidence=input_digest, package=package)
    operation, = resolved.operations
    choice = operation.selection
    # Transitional adapter: Batch 3B replaces the remaining legacy executor.
    kind = operation.manifest.source.kind
    source_step = upstream_step(choice) if kind == 'upstream' else None
    step = NativePackageStep(source_step, package, choice.source.version, choice.recipe,
                             tuple((i.name, i.version) for i in operation.installed_relationships),
                             kind, choice.output.payload_policy)
    package_workspace = workspace / 'packages' / package
    package_workspace.mkdir(parents=True)

    def before_publication() -> None:
        after = authenticate_installed_buildroot(installed, repository)
        if (after != initial or repository_index_digest(repository) != input_digest):
            raise SelectionError('Manage-installed provider changed during production')

    produce_one_native_package(
        step, workspace=package_workspace, repository_root=publication,
        selected_provider=installed, source_repository=source,
        manage=manage, jobs=_host_jobs(), revision=choice.output.revision,
        before_publish=before_publication)
    match_selected_records(verify_repository(publication)['packages'], wanted,
                           require_all=True)
    print(f'[build] Published independently produced {package} {choice.source.version} r{choice.output.revision}',
          flush=True)
    print('[build] Native package publication verified; repository Acceptance remains separate',
          flush=True)
