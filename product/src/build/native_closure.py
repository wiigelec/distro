"""FS-004 production Build: only Manage artifacts, no Stage 1B construction root.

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
from build.native_managed_provider import authenticate_installed_buildroot
from build.native_manifest import load_native_manifests
from build.native_package_execution import NativePackageStep, selected_gcc_supplements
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



def publish_buildroot_metapackage(*, workspace: Path, repository: Path,
                                  manage: Path, selection: dict) -> None:
    """Publish one manifest-derived, payload-free ordinary package via Manage.

    Caller authenticates selection against the selected Git revision and verifies
    all payload packages before reaching this step. No alternate archive writer.
    """
    if selection.get('identity') != {
            'name': META_NAME, 'version': META_VERSION,
            'architecture': 'x86_64', 'revision': 1}:
        raise SelectionError('invalid selected buildroot metapackage identity')
    if not selection.get('relationships'):
        raise SelectionError('missing manifest-derived metapackage relationships')
    exchange = workspace / 'packages' / META_NAME / 'exchange' / META_NAME
    if exchange.exists() or exchange.is_symlink():
        raise SelectionError('refusing to reuse metapackage exchange')
    exchange.mkdir(parents=True)
    (exchange / 'payload').mkdir()
    (exchange / 'selection.json').write_bytes(_json_bytes(selection))
    for arguments in (
            ('create', '--package', META_NAME, '--build', str(exchange)),
            ('publish', '--package', META_NAME, '--repo', str(repository),
             '--build', str(exchange)),
            ('verify-repo', '--repo', str(repository))):
        _run_manage(manage, *arguments)


def build_package(package: str, workspace: Path, repository: Path,
                  publication: Path) -> None:
    """Produce one selected native package through a fresh managed root.

    --repo is read-only input; --publish is the output/reuse authority.
    Neither this path nor its result promotes an FS-004 completion selector.
    """
    if sys.platform != 'linux':
        raise SelectionError('native production Build requires Linux')
    if not isinstance(package, str) or not package or '/' in package or package.startswith('.'):
        raise SelectionError('invalid selected package name')
    source = _regular_directory(Path(__file__).resolve().parents[3])
    repository = _regular_directory(repository)
    workspace = _regular_directory(Path(workspace).absolute(), empty=True)
    publication = Path(publication).absolute()

    # A simple pairwise disjointness rule prevents publication into source,
    # workspace or --repo, and prevents ever mutating the input repository.
    roots = (source, workspace, repository, publication)
    for i, one in enumerate(roots):
        for two in roots[i + 1:]:
            if one == two or one.is_relative_to(two) or two.is_relative_to(one):
                raise SelectionError('source, workspace, input and output repositories must be separate')
    if publication.is_symlink() or not publication.parent.is_dir() or publication.parent.is_symlink():
        raise SelectionError('unsafe publication destination or missing parent')
    if publication.exists():
        _regular_directory(publication)
        if (publication / '.publish.lock').exists() or (publication / '.publish.lock').is_symlink():
            raise SelectionError('publication lock exists; manual recovery required')
        if (publication / 'index.json').exists() or (publication / 'index.json').is_symlink():
            published = verify_repository(publication)['packages']
        elif any(publication.iterdir()):
            raise SelectionError('nonempty publication has no verified Manage index')
        else:
            published = []
    else:
        published = []

    revision = subprocess.check_output(
        ['git', '-C', str(source), 'rev-parse', '--verify', 'HEAD^{commit}'],
        text=True, timeout=30).strip()
    selected, expected, meta = _validated_selection(source, revision)
    if package not in selected:
        raise SelectionError(f'unselected native package: {package}')
    if not _verify_repository_selection(repository, selected, expected, meta):
        raise SelectionError('input repository is missing published distro-buildroot metapackage')
    expected_identity = {'name': package, 'version': selected[package],
                         'architecture': 'x86_64', 'revision': 1}
    expected_relationships = expected[package]
    for record in published:
        identity = record['identity']
        if identity['name'] != package:
            continue
        if identity != expected_identity or record['relationships'] != expected_relationships:
            raise SelectionError('conflicting published identity or relationships; fail closed')
        print(f'[build] Skipping verified {package} {selected[package]} r1 in --publish',
              flush=True)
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
    if len(initial.identities) != len(selected) + 1:
        raise SelectionError('installed managed closure does not match source selection')
    bindings = [b for b in verify_native_recipe_revision(source, revision)
                if b.name == package and b.version == selected[package]]
    if len(bindings) != 1:
        raise SelectionError('missing or ambiguous selected native recipe')
    binding = bindings[0]
    catalog = {s.name: s for s in load_native_catalog(CATALOG)}
    choice = catalog[package]
    if binding.checksum != choice.checksum:
        raise SelectionError('production recipe binding checksum mismatch')
    relationships = tuple((item['name'], item['version']) for item in expected_relationships)
    if choice.kind == 'local':
        source_step = None
    elif choice.kind == 'upstream':
        source_step = Step(package, package, selected[package], binding.recipe,
                           binding.checksum,
                           selected_gcc_supplements() if package == 'gcc' else {})
    else:
        raise SelectionError('unsupported selected source kind')
    step = NativePackageStep(source_step, package, selected[package], binding.recipe,
                             relationships, choice.kind)
    package_workspace = workspace / 'packages' / package
    package_workspace.mkdir(parents=True)

    def before_publication() -> None:
        after = authenticate_installed_buildroot(installed, repository)
        if after.identities != initial.identities or after.root != initial.root:
            raise SelectionError('Manage-installed provider changed during production')
        if package == 'sed':
            verify_staged_sed(installed, package_workspace / 'exchange/sed/payload')

    produce_one_native_package(
        step, workspace=package_workspace, repository_root=publication,
        selected_provider=installed, source_repository=source,
        manage=manage, jobs=_host_jobs(), revision=1,
        before_publish=before_publication)
    final_records = verify_repository(publication)['packages']
    matching = [r for r in final_records if r['identity']['name'] == package]
    if len(matching) != 1 or matching[0]['identity'] != expected_identity or matching[0]['relationships'] != expected_relationships:
        raise SelectionError('published native package identity or relationships mismatch')
    print(f'[build] Published independently produced {package} {selected[package]} r1',
          flush=True)
    print('[build] Native package publication verified; FS-004 Acceptance remains separate',
          flush=True)
