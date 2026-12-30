"""Common construction lifecycle foundation for resolved Build requests.

Host and native operations share one resolved lifecycle. Host construction
requires a maintained completion check before returning to its coordinator.
Archive handoff verification and publication remain in the coordinator.
Native outputs use Manage and independently verify the provider and staged payload.
"""
from __future__ import annotations

from presentation import Presenter, presentation_options

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
import re
import time

from build.recipe_log import RecipeLog
from build.resolution import ResolvedSelection, PackageIdentity
from build.configuration import OperationSelection
from build.selection import SelectionError, Step, _name, _version, _DIGEST
from build.native_output import NativeOutput, verify_recipe, prepare_local, execute_staged, manage_output, selection_record
from build.source_preparation import prepare_step
from build.host_sandbox import run_recipe
from build.host_requirements import HostQualification


@dataclass(frozen=True)
class ConstructionRequest:
    selection: ResolvedSelection
    build: Path
    root: Path
    cache: Path
    target: str
    jobs: int
    execution: str
    provider: str
    destination: str
    output: str
    native: NativeOutput | None = None
    qualified_host: HostQualification | None = None
    # Maintained coordinator capability, bound to the selected verification inputs.
    # Never supplied by user configuration or interpreted as a verification result.
    verify_host_output: Callable[[], None] | None = None
    presenter: Presenter | None = None
    log_directory: Path = field(kw_only=True)


@dataclass(frozen=True)
class CompletedOperation:
    id: str
    package: str
    version: str
    source_dir: Path | None
    build_dir: Path | None
    artifact: Path | None = None
    reused: bool = False
    log_path: Path | None = None


def _real_directory(path: Path) -> Path:
    path = Path(path).absolute()
    if not path.is_dir() or path.resolve() != path or path.is_symlink():
        raise SelectionError('construction requires canonical real directories')
    return path


def upstream_step(op: OperationSelection) -> Step:
    """Lossless adapter for existing source preparation and handoff schema."""
    if op.source.checksum is None:
        raise SelectionError('upstream operation requires a fixed checksum')
    return Step(op.id, op.source.package, op.source.version, op.recipe,
                op.source.checksum, {s.name: (s.version, s.checksum) for s in op.supplements})


def construct(request: ConstructionRequest) -> tuple[CompletedOperation, ...]:
    """Execute precisely the resolved order; stop on the first failed operation.

    Coordinators authenticate the root and selected source authority before entry.
    Native mode requires a maintained provider re-verification capability; a label
    alone is not evidence. Host mode must complete its functional verification
    before returning; it cannot publish a stage artifact.
    """
    native = request.execution == 'native'
    if native:
        if ((request.destination, request.output) != ('staged', 'package') or
                request.provider not in ('imported', 'installed') or
                not isinstance(request.native, NativeOutput) or
                request.qualified_host is not None or
                request.verify_host_output is not None or
                not callable(request.native.verify_provider) or
                type(request.native.reuse_publication) is not bool or
                (request.native.reuse_publication and request.native.publication is None)):
            raise SelectionError('unsupported native construction parameter combination')
    elif ((request.execution, request.destination, request.output) !=
            ('host', 'shared-root', 'archive') or request.provider not in ('fresh', 'imported')
            or request.native is not None
            or not isinstance(request.qualified_host, HostQualification)
            or not callable(request.verify_host_output)):
        raise SelectionError('unsupported construction parameter combination')
    if (type(request.jobs) is not int or request.jobs < 1 or
            not isinstance(request.target, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', request.target)):
        raise SelectionError('invalid construction target or parallelism')
    build, root, cache = map(_real_directory, (request.build, request.root, request.cache))
    if (build == root or build.is_relative_to(root) or root.is_relative_to(build)
            or cache != build / 'sources'):
        raise SelectionError('invalid construction workspace separation')
    logs = request.log_directory
    if (not isinstance(logs, Path) or logs != build.parent / 'logs'
            or logs.is_relative_to(root) or root.is_relative_to(logs)):
        raise SelectionError('construction requires a separate invocation logs directory')
    if request.provider == 'fresh' and any(root.iterdir()):
        raise SelectionError('fresh construction root must be empty')
    if not request.selection.operations or bool(request.selection.installed_order) != native:
        raise SelectionError('invalid construction selection')
    if native:
        context = request.native
        exchange_root = _real_directory(context.exchange_root)
        repository = _real_directory(context.source_repository)
        paths = [build, root, exchange_root, repository, logs]
        if context.publication is not None:
            paths.append(_real_directory(context.publication))
        for i, one in enumerate(paths):
            for other in paths[i+1:]:
                if one.is_relative_to(other) or other.is_relative_to(one):
                    raise SelectionError('native construction paths overlap')
        if any(exchange_root.iterdir()):
            raise SelectionError('native exchange root must be fresh and empty')
        for mount in ('dev', 'proc', 'tmp', 'run', 'work', 'install', 'recipe'):
            _real_directory(root / mount)
        identities = {i.name: i for i in request.selection.installed_order}
        if len(identities) != len(request.selection.installed_order):
            raise SelectionError('ambiguous selected package identity')
    # Validate the entire operation sequence before recipe execution.
    seen = set()
    published_names = set()
    for resolved in request.selection.operations:
        op, manifest = resolved.selection, resolved.manifest
        if (not _name(op.id) or not _name(op.source.package) or not _version(op.source.version)
                or op.id in seen or manifest.name != op.source.package or
                (op.output is not None) != native):
            raise SelectionError('invalid resolved construction operation')
        if manifest.source.kind == 'upstream':
            if not isinstance(op.source.checksum, str) or not _DIGEST.fullmatch(op.source.checksum):
                raise SelectionError('invalid upstream source checksum')
        elif not native or manifest.source.kind != 'local' or op.source.checksum is not None or op.supplements:
            raise SelectionError('invalid local construction source')
        if native:
            if (op.source.package in published_names or op.output.architecture != 'x86_64' or
                    type(op.output.revision) is not int or op.output.revision < 1 or
                    op.output.payload_policy not in ('required', 'empty') or
                    identities.get(op.source.package) != PackageIdentity(op.source.package, op.source.version,
                                                                         op.output.architecture, op.output.revision)):
                raise SelectionError('invalid native output identity or policy')
            published_names.add(op.source.package)
            names = [i.name for i in resolved.installed_relationships]
            if (names != sorted(set(names)) or op.source.package in names or
                    any(identities.get(i.name) != i for i in resolved.installed_relationships) or
                    (op.output.payload_policy == 'empty' and not names)):
                raise SelectionError('invalid resolved installed relationships')
            origins = ('operation', request.provider)
        else:
            if resolved.installed_relationships:
                raise SelectionError('temporary operation cannot have installed relationships')
            origins = ('host', 'operation', 'imported') if request.provider == 'imported' else ('host', 'operation')
        if any(p.origin not in origins or (p.origin == 'operation' and p.reference not in seen)
               or (p.origin == 'host' and p.reference not in request.qualified_host.capabilities)
               for p in resolved.prerequisites):
            raise SelectionError('incompatible or unsatisfied resolved prerequisite')
        if (not op.recipe.is_file() or op.recipe.resolve() != op.recipe.absolute()
                or any(s.package != manifest.name or s.name not in manifest.supplements or
                       not isinstance(s.checksum, str) or not _DIGEST.fullmatch(s.checksum)
                       for s in op.supplements)):
            raise SelectionError('invalid selected recipe or supplementary input')
        if native:
            if set(s.name for s in op.supplements) != set(manifest.supplements):
                raise SelectionError('native supplementary sources are incomplete')
            verify_recipe(resolved, context)
        seen.add(op.id)
    steps_root = build / 'steps'
    if steps_root.is_symlink() or (steps_root.exists() and
            (not steps_root.is_dir() or any(steps_root.iterdir()))):
        raise SelectionError('construction requires fresh operation workspaces')
    matched = {}
    wanted = {}
    if native and context.publication is not None:
        from manage.repository import verified_publication_records, match_selected_records
        for resolved in request.selection.operations:
            record = selection_record(resolved)
            wanted[resolved.selection.source.package] = (record['identity'], record['relationships'],
                                             record.get('payload_policy', 'required'))
        if context.reuse_publication:
            matched = match_selected_records(verified_publication_records(context.publication, **presentation_options(request.presenter)), wanted)
    completed = []
    p = Presenter.silent() if request.presenter is None else request.presenter
    total = len(request.selection.operations)
    for index, resolved in enumerate(request.selection.operations, 1):
        op = resolved.selection
        started = time.monotonic()
        label = f'{op.id} — {op.source.package} {op.source.version}'
        if native:
            label += f' {op.output.architecture} r{op.output.revision}'
        with p.subordinate(f'[{index:02d}/{len(request.selection.operations):02d}] {label}'):
            artifact = None
            log = None
            try:
                with p.activity(f'Construction operation {op.id}'):
                    if native:
                        context.verify_provider()
                        verify_recipe(resolved, context)
                        if op.source.package in matched:
                            from manage.repository import match_selected_records, verified_publication_records
                            current = match_selected_records(
                                verified_publication_records(context.publication, **presentation_options(request.presenter)),
                                {op.source.package: wanted[op.source.package]}, require_all=True)
                            artifact = context.publication / 'artifacts' / current[op.source.package]['artifact']['filename']
                            p.status('REUSED', f'{artifact}; no new recipe log')
                            p.remember(f'Reused {op.id}: {artifact}; no new recipe log', summary=False)
                            completed.append(CompletedOperation(op.id, op.source.package, op.source.version,
                                                                None, None, artifact, True))
                            continue
                        if op.output.payload_policy == 'empty' and context.publication is not None:
                            from manage.repository import match_selected_records, verified_publication_records
                            required = {i.name: wanted[i.name] for i in resolved.installed_relationships
                                        if i.name in wanted}
                            match_selected_records(verified_publication_records(context.publication, **presentation_options(request.presenter)),
                                                   required, require_all=True)
                    with p.activity(f'Prepare verified sources for {op.id}'):
                        if resolved.manifest.source.kind == 'local':
                            source, work = prepare_local(resolved, build)
                        else:
                            source, work = prepare_step(upstream_step(op), resolved.manifest, build, cache,
                                                        **presentation_options(request.presenter))
                    log = RecipeLog(logs, index, op.id, op.source.package, op.source.version)
                    if native:
                        exchange = exchange_root / op.id
                        exchange.mkdir(exist_ok=False)
                        stage = exchange / 'payload'
                        stage.mkdir()
                        execute_staged(resolved, build, root, stage, source, work,
                                       target=request.target, jobs=request.jobs, log=log, presenter=p)
                        with p.activity(f'Verify and produce package {op.id}'):
                            artifact = manage_output(resolved, exchange, context, **presentation_options(request.presenter))
                    else:
                        run_recipe(build, root, op.recipe,
                                   source_dir='/work/' + source.relative_to(build).as_posix(),
                                   build_dir='/work/' + work.relative_to(build).as_posix(),
                                   package=op.source.package, version=op.source.version, step_id=op.id,
                                   target=request.target, jobs=request.jobs,
                                   qualified=request.qualified_host, log=log, presenter=p)
            except (Exception, KeyboardInterrupt) as exc:
                if log is None:
                    p.status('NOT RUN', f'{op.id} recipe; no new log created')
                p.status('FAIL', f'{label}: {exc}', seconds=time.monotonic()-started)
                p.report(f'Construction: {sum(not item.reused for item in completed)} constructed, '
                           f'{sum(item.reused for item in completed)} reused, 1 failed ({op.id}), {total-index} not run')
                if isinstance(exc, KeyboardInterrupt):
                    raise
                raise RuntimeError(f'{op.id} failed: {exc}') from exc
            completed.append(CompletedOperation(op.id, op.source.package, op.source.version,
                                                source, work, artifact, log_path=log.path))
    scope = "Nested construction" if p.in_subordinate else "Construction"
    p.report(f"{scope}: {sum(not item.reused for item in completed)} constructed, "
             f"{sum(item.reused for item in completed)} reused; {len(completed)}/{total} operations completed")
    if any(item.log_path is not None for item in completed):
        p.report(f"{scope} logs: {logs}")
    if not native:
        # A failed required functional check propagates before handoff publication.
        request.verify_host_output()
    return tuple(completed)
