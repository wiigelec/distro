"""Production Build: only Manage artifacts, no cross-chroot construction root.

This operation does not advertise or promote a completed distro-buildroot.
The metapackage's relationships come from its checked-in manifest, not from
an inferred dependency graph or the contents of the repository index.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

from presentation import Presenter, presentation_options, legacy_line
from build.target import TARGET
from build.host_resources import host_jobs as _host_jobs
from build.native_managed_provider import authenticate_installed_buildroot
from build.native_sandbox import _mountpoint
from build.selection import SelectionError
from build.native_request import load_native_request, repository_selections, resolve_installed_request
from build.construction import ConstructionRequest, construct
from build.native_output import NativeOutput
from manage.repository import verify_repository, verified_publication_records, match_selected_records, repository_index_digest

META_NAME = 'distro-buildroot'


def _run_manage(manage: Path, *args: str, presenter: Presenter | None = None) -> None:
    command = [sys.executable, str(manage), *args]
    env = {'PATH': '/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1',
           'DISTRO_NESTED_PRESENTATION': '1'}
    p = Presenter.silent() if presenter is None else presenter
    # Keep the subprocess boundary and its checked exit. The child emits
    # append-only records into a private pipe; the parent owns refresh.
    # Always drain, even if the outer human output sink has failed.
    p.subsection("Manage", "Install provider")
    with p.activity("Manage install provider"):
        with subprocess.Popen(command, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True,
                              encoding="utf-8", errors="backslashreplace") as child:
            try:
                for record in child.stdout:
                    p.line("    " + record.rstrip("\r\n"))
                code = child.wait()
            except BaseException:
                child.kill()
                child.wait()
                raise
            if code:
                raise subprocess.CalledProcessError(code, command)


def _real_directory(path: Path, *, empty: bool = False) -> Path:
    path = Path(path).absolute()
    if path.is_symlink() or not path.is_dir() or path.resolve(strict=True) != path:
        raise SelectionError('expected a real directory without symlinked parents')
    if empty and any(path.iterdir()):
        raise SelectionError('destination must be empty')
    return path


def build_package(package: str, workspace: Path, repository: Path,
                  publication: Path, *, source_catalog: Path | None = None, operations: Path | None = None,
                  presenter: Presenter | None = None) -> None:
    """Produce one selected native package through a fresh managed root.

    --repo is read-only input; --publish is the output/reuse authority.
    Neither this path nor its result promotes a separate collection selector.
    """
    options = presentation_options(presenter)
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
    if source_catalog is None and operations is None:
        request = load_native_request(source, revision, **options)
    else:
        request = load_native_request(source, revision, source_catalog=source_catalog, operations=operations, **options)
    selections = repository_selections(request)
    if package not in selections or package == META_NAME:
        raise SelectionError(f'unselected native package: {package}')
    match_selected_records(verify_repository(repository)['packages'], selections, require_all=True)
    input_digest = repository_index_digest(repository)
    wanted = {package: selections[package]}
    expected_identity = selections[package][0]
    matched = match_selected_records(published, wanted)
    if matched:
        artifact = publication / "artifacts" / matched[package]["artifact"]["filename"]
        message = (f'Reused {package} {expected_identity["version"]} '
                   f'r{expected_identity["revision"]}: {artifact}; no new recipe log')
        legacy_line(presenter, message)
        if presenter is not None:
            presenter.remember(message)
        return

    # No workspace mutation is permitted for an existing verified output.
    # Otherwise require the caller's explicitly fresh workspace.
    from build.host_requirements import qualify_host
    qualify_host(**options)
    from build.host_sandbox import probe_bubblewrap
    probe_bubblewrap(**options)
    if not publication.exists():
        publication.mkdir()

    installed = workspace / 'managed-root'
    manage = source / 'product/scripts/manage'
    manage_args = ('install', '--package', META_NAME, '--repo', str(repository),
                   '--root', str(installed))
    if presenter is None:
        _run_manage(manage, *manage_args)
    else:
        _run_manage(manage, *manage_args, presenter=presenter)
    for name in ('dev', 'proc', 'tmp', 'run', 'work', 'install', 'recipe'):
        _mountpoint(installed, name)
    initial = authenticate_installed_buildroot(installed, repository)
    if repository_index_digest(repository) != input_digest:
        raise SelectionError('input repository changed during provider installation')
    resolved = resolve_installed_request(request, initial, evidence=input_digest, package=package, **options)
    operation, = resolved.operations
    choice = operation.selection
    build = workspace / 'build'
    cache = build / 'sources'
    exchange = workspace / 'exchange'
    cache.mkdir(parents=True)
    exchange.mkdir()

    def before_publication() -> None:
        after = authenticate_installed_buildroot(installed, repository)
        if (after != initial or repository_index_digest(repository) != input_digest):
            raise SelectionError('Manage-installed provider changed during production')

    context = NativeOutput(source, revision, exchange, before_publication, publication)
    construct(ConstructionRequest(resolved, build, installed, cache,
                                  TARGET, _host_jobs(),
                                  'native', 'installed', 'staged', 'package', context, presenter=presenter, log_directory=workspace / 'logs'))
    before_publication()
    match_selected_records(verify_repository(publication)['packages'], wanted,
                           require_all=True)
    legacy_line(presenter, f'[build] Published independently produced {package} {choice.source.version} r{choice.output.revision}')
    legacy_line(presenter, '[build] Native package publication verified; repository Acceptance remains separate')
