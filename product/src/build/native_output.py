"""Native destination, provenance and Manage output capabilities for Build.

Only Manage creates/verifies packages or updates repository records. Provider
checks are supplied by the authenticated coordinator, never YAML configuration.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
import json

from build.filesystem_inventory import snapshot_imported_root
from build.local_provenance import verify_local_source
from build.native_sandbox import run_native_recipe
from build.recipe_log import RecipeLog
from presentation import Presenter, presentation_options
from build.resolution import ResolvedOperation
from build.selection import SelectionError, Source


@dataclass(frozen=True)
class NativeOutput:
    source_repository: Path
    revision: str
    exchange_root: Path
    verify_provider: Callable[[], None]
    publication: Path | None = None  # None retains a verified unpublished package
    reuse_publication: bool = False


def verify_recipe(op: ResolvedOperation, context: NativeOutput) -> None:
    repository = context.source_repository
    recipe = op.selection.recipe
    if not recipe.is_relative_to(repository):
        raise SelectionError('selected native recipe outside source repository')
    verify_local_source(Source('', 'git-tree', 'local',
                              (recipe.relative_to(repository).as_posix(),)),
                        repository, context.revision)
    if op.manifest.source.kind == 'local':
        if recipe.relative_to(repository).as_posix() not in op.manifest.source.paths:
            raise SelectionError('local provenance omits selected recipe')
        verify_local_source(op.manifest.source, repository, context.revision)


def prepare_local(op: ResolvedOperation, build: Path) -> tuple[Path, Path]:
    location = build / 'steps' / op.selection.id
    location.mkdir(parents=True, exist_ok=False)
    source, work = location / 'source', location / 'build'
    source.mkdir(); work.mkdir()
    return source, work


def selection_record(op: ResolvedOperation) -> dict:
    choice = op.selection
    output = choice.output
    if output is None:
        raise SelectionError('native output requires package identity')
    data = {'schema_version': 1,
            'identity': {'name': choice.source.package, 'version': choice.source.version,
                         'architecture': output.architecture, 'revision': output.revision},
            'relationships': [{'name': i.name, 'version': i.version}
                              for i in op.installed_relationships]}
    if output.payload_policy == 'empty':
        data['payload_policy'] = 'empty'
    return data


def execute_staged(op: ResolvedOperation, build: Path, root: Path, stage: Path,
                   source: Path, work: Path, *, target: str, jobs: int, log: RecipeLog, presenter=None) -> None:
    """Read-only native provider, independent writable stage, mandatory integrity."""
    choice = op.selection
    # Coordinators establish required mountpoints before provider authentication.
    p = Presenter.silent() if presenter is None else presenter
    with p.activity(f'Snapshot native provider for {choice.id}'):
        baseline = snapshot_imported_root(root)
    try:
        run_native_recipe(build, root, stage, choice.recipe,
                          source_dir='/work/' + source.relative_to(build).as_posix(),
                          build_dir='/work/' + work.relative_to(build).as_posix(),
                          package=choice.source.package, version=choice.source.version,
                          step_id=choice.id, target=target, jobs=jobs, log=log, presenter=presenter)
    finally:
        with p.activity(f'Check native provider integrity for {choice.id}'):
            if snapshot_imported_root(root) != baseline:
                raise SelectionError('native construction provider changed')
    with p.activity(f'Check staged payload for {choice.id}'):
        inventory = snapshot_imported_root(stage)
        if bool(inventory) != (choice.output.payload_policy == 'required'):
            raise SelectionError('native staged payload disagrees with selected policy')
    p.report(f"Verified staged payload: {stage}; {len(inventory)} entries; policy {choice.output.payload_policy}", summary=False)


def manage_output(op: ResolvedOperation, exchange: Path, context: NativeOutput, *, presenter=None) -> Path:
    """Use public Manage operations; verify even when retaining without publication."""
    p = Presenter.silent() if presenter is None else presenter
    options = presentation_options(presenter)
    from manage.package import create, verify
    data = selection_record(op)
    with (exchange / 'selection.json').open('x', encoding='ascii') as stream:
        json.dump(data, stream, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
        stream.write('\n')
    p.report(f"Created Build selection record: {exchange / 'selection.json'}", summary=False)
    context.verify_provider()
    with p.subordinate('Manage', 'Create and independently verify package'):
        artifact = create(op.selection.source.package, exchange, **options)
        with p.activity(f'Independently verify {artifact}'):
            metadata = verify(artifact)
    if (metadata['identity'] != data['identity'] or metadata['relationships'] != data['relationships']
            or metadata.get('payload_policy', 'required') != data.get('payload_policy', 'required')):
        raise SelectionError('Manage-created package differs from resolved selection')
    context.verify_provider()
    if context.publication is None:
        return artifact
    from manage.repository import publish, verify_repository, match_selected_records
    with p.subordinate("Manage", "Publish and verify repository selection"):
        published = publish(op.selection.source.package, context.publication, exchange, **options)
    wanted = {op.selection.source.package: (data['identity'], data['relationships'],
                                            data.get('payload_policy', 'required'))}
    with p.activity('Verify published repository selection'):
        match_selected_records(verify_repository(context.publication, **options)['packages'], wanted, require_all=True)
    p.observed(f'Published package selection verified: {published}')
    return published
