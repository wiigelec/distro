"""FS-004 candidate proof: only Manage artifacts, no Stage 1B construction root.

This operation does not advertise or promote a completed distro-buildroot.
The metapackage's relationships come from its checked-in manifest, not from
an inferred dependency graph or the contents of the repository index.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

from build.bootstrap.cross_toolchain import _host_jobs
from build.local_provenance import verify_local_source
from build.native_catalog import load_native_catalog
from build.native_collection_controller import produce_one_native_package
from build.native_managed_provider import authenticate_managed_candidate
from build.native_manifest import load_native_manifests
from build.native_package_execution import NativePackageStep
from build.native_recipe_bindings import CATALOG, verify_native_recipe_revision
from build.native_sandbox import _mountpoint, verify_staged_sed
from build.selection import Source, Step, SelectionError, load_manifests, _yaml
from manage.package import _json_bytes, _regular_directory, PackageError
from manage.repository import verify_repository

META_NAME = 'distro-buildroot'
META_VERSION = '1'
META_SELECTION = Path('product/src/build/bootstrap/distro-buildroot/lists/distro-buildroot-metapackage.yaml')
META_MANIFEST = Path('product/src/build/packages/distro-buildroot.yaml')
META_RECIPE = Path('product/src/build/bootstrap/distro-buildroot/recipes/distro-buildroot.sh')


def _run_manage(manage: Path, *args: str) -> None:
    subprocess.run([sys.executable, str(manage), *args], check=True,
                   env={'PATH': '/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1'})


def _validated_selection(source: Path, revision: str) -> tuple[dict, dict, dict]:
    """Bind metapackage source and exact package versions to selected Git."""
    manifests = load_manifests(source / 'product/src/build/packages')
    meta = manifests.get(META_NAME)
    if meta is None or meta.source.kind != 'local':
        raise SelectionError('missing local-source buildroot metapackage manifest')
    if meta.build_tools or meta.build_link_dependencies or meta.dependencies:
        raise SelectionError('metapackage cannot require construction tools or legacy dependencies')
    selection = _yaml(source / META_SELECTION)
    items = selection.get('packages')
    if items != [{'name': META_NAME, 'version': META_VERSION, 'kind': 'local'}]:
        raise SelectionError('invalid explicit metapackage version/kind selection')
    expected_paths = {META_MANIFEST.as_posix(), META_RECIPE.as_posix(), META_SELECTION.as_posix()}
    if set(meta.source.paths) != expected_paths:
        raise SelectionError('metapackage source provenance must cover manifest, list and recipe')
    verify_local_source(Source('', 'git-tree', 'local', tuple(sorted(expected_paths))),
                        source, revision)
    selected = {item.name: item.version for item in load_native_catalog(CATALOG)}
    if len(selected) != 19 or len(set(selected)) != 19:
        raise SelectionError('FS-004 reviewed payload inventory is incomplete')
    required = tuple(meta.runtime_dependencies)
    if len(required) != len(set(required)) or set(required) != set(selected):
        raise SelectionError('metapackage manifest must explicitly select every native payload')
    native_manifests = load_native_manifests()
    expected = {}
    for name in selected:
        item = native_manifests[name]
        if item.dependencies:
            raise SelectionError(f'{name}: legacy dependencies not classified')
        needs = set(item.build_link_dependencies) | set(item.runtime_dependencies)
        if name in needs or not needs.issubset(selected):
            raise SelectionError(f'{name}: invalid installed requirements')
        expected[name] = [{'name': dep, 'version': selected[dep]} for dep in sorted(needs)]
    relationships = [{'name': name, 'version': selected[name]} for name in sorted(required)]
    return selected, expected, {'schema_version': 1,
        'identity': {'name': META_NAME, 'version': META_VERSION,
                     'architecture': 'x86_64', 'revision': 1},
        'relationships': relationships}


def _verify_repository_selection(repository: Path, selected: dict,
                                 expected: dict, metapackage: dict) -> bool:
    index = verify_repository(repository)
    by_name = {}
    for record in index['packages']:
        name = record['identity']['name']
        if name in by_name:
            raise SelectionError(f'ambiguous published identity: {name}')
        by_name[name] = record
    if set(by_name) - set(selected) - {META_NAME}:
        raise SelectionError('unselected package records present in candidate repository')
    if not set(selected).issubset(by_name):
        raise SelectionError('missing selected native payload artifact')
    for name, version in selected.items():
        record = by_name[name]
        if record['identity'] != {'name': name, 'version': version,
                                  'architecture': 'x86_64', 'revision': 1}:
            raise SelectionError(f'{name}: published identity is not the selected revision')
        if record['relationships'] != expected[name]:
            raise SelectionError(f'{name}: published relationships differ from authoritative manifest')
    if META_NAME in by_name:
        record = by_name[META_NAME]
        if (record['identity'] != metapackage['identity'] or
                record['relationships'] != metapackage['relationships'] or record['paths']):
            raise SelectionError('existing metapackage differs from selected authority')
    return META_NAME in by_name


def _publish_metapackage(source: Path, repository: Path, workspace: Path,
                         selection: dict) -> None:
    """Standard Build-to-Manage empty staging exchange; Manage owns archive bytes."""
    exchange = workspace / 'metapackage' / META_NAME
    exchange.mkdir(parents=True)
    (exchange / 'payload').mkdir()
    (exchange / 'selection.json').write_bytes(_json_bytes(selection))
    manage = source / 'product/scripts/manage'
    _run_manage(manage, 'create', '--package', META_NAME, '--build', str(exchange))
    _run_manage(manage, 'publish', '--package', META_NAME,
                '--repo', str(repository), '--build', str(exchange))
    _run_manage(manage, 'verify-repo', '--repo', str(repository))


def prove_candidate(workspace: Path, repository: Path, verification_repository: Path) -> None:
    """Install published closure, rebuild Sed without Stage 1B, remain unaccepted."""
    if sys.platform != 'linux':
        raise SelectionError('FS-004 candidate proof requires Linux')
    from build.host_requirements import qualify_host
    qualify_host()
    workspace = _regular_directory(workspace, empty=True)
    repository = _regular_directory(repository)
    verification_repository = Path(verification_repository).absolute()
    source = Path(__file__).resolve().parents[3]
    source = _regular_directory(source)
    if (verification_repository == source or verification_repository.is_relative_to(source)
            or source.is_relative_to(verification_repository) or
            workspace == repository or workspace.is_relative_to(repository)
            or repository.is_relative_to(workspace) or
            workspace == source or workspace.is_relative_to(source) or
            source.is_relative_to(workspace) or
            verification_repository == repository or
            verification_repository.is_relative_to(repository) or
            repository.is_relative_to(verification_repository) or
            verification_repository == workspace or
            verification_repository.is_relative_to(workspace) or
            workspace.is_relative_to(verification_repository)):
        raise SelectionError('FS-004 source, workspaces and repositories must be separate')
    revision = subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD^{commit}'],
                                       text=True,timeout=30).strip()
    selected, expected, meta = _validated_selection(source, revision)
    already_published = _verify_repository_selection(repository, selected, expected, meta)
    if not already_published:
        _publish_metapackage(source, repository, workspace, meta)
        if not _verify_repository_selection(repository, selected, expected, meta):
            raise SelectionError('new metapackage not verified after publication')

    # This installs repository artifacts only. The Stage 1B path is never
    # supplied to Manage or exposed to the native construction sandbox.
    installed = workspace / 'candidate-root'
    manage = source / 'product/scripts/manage'
    _run_manage(manage, 'install-candidate', '--repo', str(repository), '--root', str(installed))
    # Native recipe mounts are empty, private destinations. They must exist
    # before provider preservation baselines and the strict installed-root gate.
    for name in ('dev','proc','tmp','run','work','install','recipe'):
        _mountpoint(installed, name)
    initial = authenticate_managed_candidate(installed, repository)
    if len(initial.identities) != len(selected) + 1:
        raise SelectionError('installed candidate identities do not cover selected closure')
    print(f'[distro-buildroot] Authenticated Manage-installed candidate: {len(initial.identities)} identities', flush=True)

    if verification_repository.exists() or verification_repository.is_symlink():
        raise SelectionError('verification repository must not already exist')
    try:
        _regular_directory(verification_repository.parent)
    except PackageError as exc:
        raise SelectionError('verification repository parent missing or unsafe') from exc
    verification_repository.mkdir()

    binding = next((b for b in verify_native_recipe_revision(source, revision)
                    if b.name == 'sed' and b.version == selected['sed']), None)
    if binding is None or binding.checksum is None:
        raise SelectionError('verified selected Sed recipe/source unavailable')
    relationships = tuple((e['name'], e['version']) for e in expected['sed'])
    sed_step = NativePackageStep(
        Step('sed', 'sed', selected['sed'], binding.recipe, binding.checksum, {}),
        'sed', selected['sed'], binding.recipe, relationships, 'upstream')
    package_workspace = workspace / 'verification' / 'sed'
    package_workspace.mkdir(parents=True)

    def before_publication() -> None:
        after = authenticate_managed_candidate(installed, repository)
        if after.identities != initial.identities or after.root != initial.root:
            raise SelectionError('Manage-installed candidate changed during verification')
        verify_staged_sed(installed, package_workspace / 'exchange/sed/payload')

    # Packaging revision 2 and separate repository: the initial bootstrap Sed
    # remains immutable. No complete-collection selector is promoted here.
    produce_one_native_package(
        sed_step, workspace=package_workspace,
        repository_root=verification_repository, selected_provider=installed,
        source_repository=source, manage=manage, jobs=_host_jobs(),
        revision=2, before_publish=before_publication)
    result = verify_repository(verification_repository)['packages']
    if len(result) != 1 or result[0]['identity'] != {
            'name': 'sed', 'version': selected['sed'],
            'architecture': 'x86_64', 'revision': 2}:
        raise SelectionError('independent Sed verification artifact is missing or incorrect')
    print('[distro-buildroot] Independent managed-root Sed build and publication PASS', flush=True)
    print('[distro-buildroot] Candidate NOT promoted: completion selector and semantic acceptance remain pending', flush=True)
