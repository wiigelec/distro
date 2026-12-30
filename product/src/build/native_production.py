"""Selected package loop using one verified cross-chroot provider.

Every selected native recipe uses the same construction and Build-to-Manage
exchange. The Bootstrap command succeeds only after independent production
construction from ordinary verified Manage packages has succeeded.
"""
from __future__ import annotations

from presentation import Presenter, presentation_options

from pathlib import Path
import subprocess
import sys
import tempfile
from dataclasses import asdict
import yaml

from build.host_resources import host_jobs as _host_jobs
from build.host_requirements import qualify_host
from build.native_collection_controller import prepare_collection
from build.construction import ConstructionRequest, construct
from build.native_output import NativeOutput, selection_record
from build.target import TARGET
from build.filesystem_inventory import snapshot_imported_root, require_preserved_imports
from build.native_sandbox import _mountpoint
from build.selection import SelectionError
from manage.repository import (verify_repository, verified_publication_records,
                               match_selected_records, repository_index_digest)


def _separate(workspace: Path, source: Path, publication: Path, archive: Path) -> None:
    for p in (source, publication, archive):
        if workspace == p or workspace.is_relative_to(p) or p.is_relative_to(workspace):
            raise SelectionError('workspace overlaps an input or publication destination')
    if source == publication or source.is_relative_to(publication) or publication.is_relative_to(source):
        raise SelectionError('publication must be separate from immutable source repository')
    if publication == archive or publication.is_relative_to(archive) or archive.is_relative_to(publication):
        raise SelectionError('publication overlaps cross-chroot handoff')


def materialize_general_selection(frozen, repository: Path, destination: Path, *, presenter=None):
    """Write ordinary exact selection documents, without Bootstrap metadata dependencies."""
    if frozen is None or not destination.is_dir() or destination.is_symlink() or any(destination.iterdir()):
        raise SelectionError('general selection requires a frozen catalog and empty directory')
    p = Presenter.silent() if presenter is None else presenter
    root = repository / 'product/src/build'
    catalog = frozen.catalog
    catalog_doc = {
        'schema_version': 1,
        'sources': {ref: {k: v for k, v in asdict(pin).items() if v is not None}
                    for ref, pin in catalog.sources.items()},
        'supplements': {ref: asdict(pin) for ref, pin in catalog.supplements.items()},
    }
    operations = []
    for op in frozen.operations['1C']:
        operations.append({
            'id': op.id, 'source': op.source.package,
            'recipe': op.recipe.relative_to(root).as_posix(),
            'supplements': [pin.package+'.'+pin.name for pin in op.supplements],
            'identity': {'architecture': op.output.architecture, 'revision': op.output.revision},
            'payload_policy': op.output.payload_policy,
        })
    catalog_file, operations_file = destination/'sources.yaml', destination/'operations.yaml'
    for path, document in ((catalog_file, catalog_doc),
                           (operations_file, {'schema_version': 1, 'operations': operations})):
        with path.open('x', encoding='utf-8') as output:
            yaml.safe_dump(document, output, sort_keys=False)
        p.report(f"Created exact general selection document: {path.absolute()}")
    return catalog_file, operations_file


def run_package_production(workspace: Path, archive: Path, publication: Path, *, presenter=None) -> None:
    """Produce selected packages and verify the independent production buildroot."""
    p = Presenter.silent() if presenter is None else presenter
    p.section(1, 'HOST QUALIFICATION AND INITIAL REPOSITORY VERIFICATION', total=5)
    if sys.platform != 'linux':
        raise SelectionError('native package production requires Linux')
    options = presentation_options(presenter)
    with p.activity("Qualify host and source inputs"):
        qualify_host(**options)
        workspace = Path(workspace).absolute()
        archive = Path(archive).absolute()
        publication = Path(publication).absolute()
        # Package selection and script provenance are tied to the actual
        # checked-out commit; users do not provide arbitrary source revisions.
        source = Path(__file__).resolve().parents[3]
        if source.is_symlink() or not source.is_dir() or source.resolve(strict=True) != source:
            raise SelectionError('invalid selected source repository')
        if archive.is_symlink() or not archive.is_file():
            raise SelectionError('cross-chroot handoff must be a real archive')
    with p.activity('Verify existing output repository (if present)'):
        records = verified_publication_records(publication, **options)
    _separate(workspace, source, publication, archive)
    manage = source / 'product/scripts/manage'
    if manage.is_symlink() or not manage.is_file():
        raise SelectionError('Manage CLI unavailable')
    revision = subprocess.check_output(
        ['git', '-C', str(source), 'rev-parse', '--verify', 'HEAD^{commit}'],
        text=True, timeout=30).strip()
    p.section(2, 'HANDOFF RESTORATION AND NATIVE SELECTION', total=5)
    with p.activity('Verify and restore cross-chroot / resolve native selection'):
        plan = prepare_collection(workspace, archive, source, revision, **options)
    all_selections = {}
    for operation in plan.selection.operations:
        record = selection_record(operation)
        all_selections[operation.selection.source.package] = (
            record['identity'], record['relationships'], record.get('payload_policy', 'required'))
    match_selected_records(records, all_selections)
    if not publication.exists():
        publication.mkdir()
    for mount in ('dev', 'proc', 'tmp', 'run', 'work', 'install', 'recipe'):
        _mountpoint(plan.bootstrap_root, mount)
    with p.activity('Snapshot verified construction provider'):
        bootstrap_baseline = snapshot_imported_root(plan.bootstrap_root)

    def guard_bootstrap() -> None:
        with p.activity('Verify preserved imported provider'):
            require_preserved_imports(plan.bootstrap_root, bootstrap_baseline)

    build = workspace / 'build'
    cache = build / 'sources'
    exchange = workspace / 'exchange'
    cache.mkdir(parents=True)
    exchange.mkdir()
    context = NativeOutput(source, revision, exchange, guard_bootstrap, publication,
                           reuse_publication=True)
    p.section(3, 'CONSTRUCTION AND PACKAGE PUBLICATION', total=5)
    with p.activity('Construct or reuse selected native packages'):
        construct(ConstructionRequest(plan.selection, build, plan.bootstrap_root, cache,
                                      TARGET, _host_jobs(), 'native', 'imported',
                                      'staged', 'package', context, presenter=presenter, log_directory=workspace / 'logs'))
    p.section(4, 'REPOSITORY VERIFICATION', total=5)
    with p.activity('Verify output repository and match complete selection'):
        final_records = match_selected_records(verify_repository(publication, **options)['packages'],
                                               all_selections, require_all=True)
    p.report(f'Verified selected output repository: {publication}; {len(final_records)} selected package(s); artifacts {publication / "artifacts"}')

    # Independent production proof uses the ordinary Build package constructor,
    # which verifies/resolves the metapackage, installs a fresh Manage root,
    # authenticates that root and rebuilds Sed without access to cross-chroot.
    # Both proof paths live in the Build workspace, never in --publish.
    from build.native_closure import build_package
    p.section(5, 'INDEPENDENT NATIVE PRODUCTION VERIFICATION', total=5)
    with p.activity('Independent Manage-installed Sed r1 rebuild'):
        proof_work = Path(tempfile.mkdtemp(prefix='fs004-proof-work-', dir=workspace))
        proof_repo = Path(tempfile.mkdtemp(prefix='fs004-proof-publish-', dir=workspace))
        p.report(f'Independent proof workspace created: {proof_work}')
        p.report(f'Independent proof repository destination created: {proof_repo}; not yet verified', key=('proof-repo', proof_repo))
        baseline_index = repository_index_digest(publication)
        explicit = Path(tempfile.mkdtemp(prefix='fs006-proof-selection-', dir=workspace))
        catalog_file, operations_file = materialize_general_selection(plan.frozen, source, explicit, **options)
        with p.subordinate('Build', 'Independent ordinary package production'):
            build_package('sed', proof_work, publication, proof_repo,
                          source_catalog=catalog_file, operations=operations_file, **options)
        proof_records = verify_repository(proof_repo, **options)['packages']
        if (len(proof_records) != 1 or proof_records[0]['identity'] != all_selections['sed'][0]):
            raise SelectionError('independent proof repository must contain only selected Sed')
        bootstrap_sed = final_records['sed']
        if proof_records[0]['relationships'] != bootstrap_sed['relationships']:
            raise SelectionError('independent Sed installed relationships mismatch')
        if repository_index_digest(publication) != baseline_index:
            raise SelectionError('production proof changed the input package repository index')
        verify_repository(publication, **options)

    p.report(f'Independent proof repository verified: {proof_repo}', key=('proof-repo', proof_repo))
    p.report(f'Independent proof artifact: {proof_repo / "artifacts" / proof_records[0]["artifact"]["filename"]}')
