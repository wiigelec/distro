"""Common construction lifecycle foundation for resolved Build requests.

This slice implements controlled host execution into a private temporary root.
Native staging and Manage outputs are not yet supported. A completed operation
records successful recipe execution, not a verified or published stage artifact.
Callers must perform the existing stage functional and publication gates.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from build.resolution import ResolvedSelection
from build.selection import SelectionError, Step
from build.source_preparation import prepare_step
from build.host_sandbox import run_recipe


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


@dataclass(frozen=True)
class CompletedOperation:
    id: str
    package: str
    version: str
    source_dir: Path
    build_dir: Path


def _real_directory(path: Path) -> Path:
    path = Path(path).absolute()
    if not path.is_dir() or path.resolve() != path or path.is_symlink():
        raise SelectionError('construction requires canonical real directories')
    return path


def construct(request: ConstructionRequest) -> tuple[CompletedOperation, ...]:
    """Execute precisely the resolved order; stop on the first failed operation.

    The caller has qualified the host and, for an imported provider, verified
    and restored the handoff. A provider label alone cannot authenticate it.
    This function cannot publish an artifact or bypass the caller's stage gates.
    """
    if (request.execution, request.destination, request.output) != (
            'host', 'shared-root', 'archive') or request.provider not in ('fresh', 'imported'):
        raise SelectionError('unsupported construction parameter combination')
    if (type(request.jobs) is not int or request.jobs < 1 or
            not isinstance(request.target, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', request.target)):
        raise SelectionError('invalid construction target or parallelism')
    build, root, cache = map(_real_directory, (request.build, request.root, request.cache))
    if (build == root or build.is_relative_to(root) or root.is_relative_to(build)
            or cache != build / 'sources'):
        raise SelectionError('invalid construction workspace separation')
    if request.provider == 'fresh' and any(root.iterdir()):
        raise SelectionError('fresh construction root must be empty')
    if not request.selection.operations or request.selection.installed_order:
        raise SelectionError('invalid temporary construction selection')
    # Validate the complete ordered selection before any recipe executes.
    seen = set()
    for resolved in request.selection.operations:
        op, manifest = resolved.selection, resolved.manifest
        if (op.id in seen or op.output is not None or op.source.checksum is None
                or manifest.name != op.source.package or manifest.source.kind != 'upstream'
                or resolved.installed_relationships):
            raise SelectionError('invalid resolved temporary operation')
        if any(p.origin not in ('host', 'operation', 'imported') or
               (p.origin == 'operation' and p.reference not in seen) or
               (p.origin == 'imported' and request.provider != 'imported')
               for p in resolved.prerequisites):
            raise SelectionError('incompatible or unsatisfied resolved prerequisite')
        if (not op.recipe.is_file() or op.recipe.resolve() != op.recipe.absolute()
                or any(s.package != manifest.name or s.name not in manifest.supplements
                       for s in op.supplements)):
            raise SelectionError('invalid selected recipe or supplementary input')
        seen.add(op.id)
    steps_root = build / 'steps'
    if steps_root.is_symlink() or (steps_root.exists() and
            (not steps_root.is_dir() or any(steps_root.iterdir()))):
        raise SelectionError('construction requires fresh operation workspaces')
    completed = []
    for resolved in request.selection.operations:
        op = resolved.selection
        step = Step(op.id, op.source.package, op.source.version, op.recipe,
                    op.source.checksum, {s.name: (s.version, s.checksum) for s in op.supplements})
        try:
            source, work = prepare_step(step, resolved.manifest, build, cache)
            run_recipe(build, root, step.recipe,
                       source_dir='/work/' + source.relative_to(build).as_posix(),
                       build_dir='/work/' + work.relative_to(build).as_posix(),
                       package=step.name, version=step.version, step_id=step.id,
                       target=request.target, jobs=request.jobs)
        except Exception as exc:
            raise RuntimeError(f'{step.id} failed: {exc}') from exc
        completed.append(CompletedOperation(step.id, step.name, step.version, source, work))
    return tuple(completed)
