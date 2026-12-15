"""Isolated native package preparation and execution primitives.

This does not publish, install, merge, or assert complete distro-buildroot.
Execution requires a verified construction root; bootstrap planning requires
authenticated imported capability evidence.
No second recipe runner: run_native_recipe is the existing shared executor.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from collections.abc import Mapping
import time

from build.selection import Step, SelectionError, load_manifests
from build.native_catalog import load_native_catalog
from build.native_manifest import load_native_manifests, plan_selected_native_dependencies
from build.native_recipe_bindings import verify_native_recipe_revision, CATALOG
from build.bootstrap.cross_toolchain import TARGET
from build.source_preparation import prepare_step
from build.filesystem_inventory import snapshot_imported_root, require_preserved_imports
from build.native_sandbox import run_native_recipe

# GCC supplements are inherited verbatim from the accepted cross-chroot selection.
CROSS_CHROOT_SELECTION = Path(__file__).resolve().parent / 'bootstrap/cross-chroot/lists/cross-chroot.yaml'


@dataclass(frozen=True)
class NativePackageStep:
    step: Step | None
    name: str
    version: str
    recipe: Path
    relationships: tuple[tuple[str, str], ...]
    source_kind: str
    payload_policy: str = "required"


def plan_native_package_steps(repository: Path, revision: str, *,
                              verified_imported: Mapping[str, str]) -> tuple[NativePackageStep, ...]:
    """Plan an immutable recipe/identity schedule; no host or target execution.

    The caller is responsible for authenticating imported capabilities against
    the validated cross-chroot handoff, not merely accepting a declared mapping.
    """
    if not isinstance(verified_imported, Mapping) or not verified_imported:
        raise SelectionError('verified cross-chroot capability mapping required')
    repository = Path(repository).absolute()
    bindings = verify_native_recipe_revision(repository, revision)
    catalog = {s.name: s for s in load_native_catalog(CATALOG)}
    manifests = load_native_manifests()
    plan = plan_selected_native_dependencies(imported=dict(verified_imported))
    by_name = {binding.name: binding for binding in bindings}
    if set(by_name) != set(catalog) or set(manifests) != set(catalog):
        raise SelectionError('native selection/recipe/manifest disagreement')
    result = []
    for name in plan.construction_order:
        selected, binding = catalog[name], by_name[name]
        if (selected.version, selected.checksum) != (binding.version, binding.checksum):
            raise SelectionError('native selection and recipe binding mismatch')
        if selected.kind == 'local':
            step = None
        else:
            step = Step(name, name, selected.version, binding.recipe,
                        selected.checksum, selected.supplements)
        result.append(NativePackageStep(step, name, selected.version, binding.recipe,
                                        plan.installed_relationships[name], selected.kind, selected.payload_policy))
    return tuple(result)


def prepare_native_package(step: NativePackageStep, build: Path, cache: Path,
                           repository: Path) -> tuple[Path, Path]:
    """Prepare one verified upstream source or committed Distro local definition."""
    build, cache, repository = Path(build).absolute(), Path(cache).absolute(), Path(repository).absolute()
    if not build.is_dir() or not cache.is_dir() or not cache.is_relative_to(build):
        raise SelectionError('invalid fresh native construction workspace')
    if step.source_kind == 'upstream' and step.step is not None:
        manifest = load_native_manifests()[step.name]
        return prepare_step(step.step, manifest, build, cache)
    if step.source_kind != 'local' or step.step is not None:
        raise SelectionError('unsupported native local source selection')
    manifest = load_manifests(repository / 'product/src/build/packages')[step.name]
    if manifest.source.kind != 'local':
        raise SelectionError('local source selection differs from manifest')
    # The selected local definition is verified against Git before execution.
    # Local recipes construct their payload in a fresh workspace.
    location = build / 'steps' / step.name
    if location.exists() or location.is_symlink():
        raise SelectionError('native package workspace already exists')
    source = location / 'source'
    construction = location / 'build'
    source.mkdir(parents=True)
    construction.mkdir()
    return source, construction


def execute_native_package(step: NativePackageStep, build: Path,
                           verified_root: Path, staging: Path, *, jobs: int,
                           source: Path, construction: Path) -> dict:
    """Execute selected script in shared sandbox and inventory *independent* stage.

    Manage packaging/publication is deliberately absent. The restored root is
    read-only inside the native recipe sandbox, and verified again after return.
    """
    build, verified_root, staging = map(lambda x: Path(x).absolute(),
                                        (build, verified_root, staging))
    source, construction = Path(source).absolute(), Path(construction).absolute()
    if (not staging.is_dir() or staging.is_symlink() or any(staging.iterdir())
            or staging == verified_root or staging == build
            or staging.is_relative_to(verified_root) or staging.is_relative_to(build)
            or not source.is_relative_to(build) or not construction.is_relative_to(build)):
        raise SelectionError('native package stage/source/build directories invalid')
    if not isinstance(jobs, int) or isinstance(jobs, bool) or jobs < 1:
        raise SelectionError('native package parallelism must be positive')
    if step.payload_policy not in ('required', 'empty'):
        raise SelectionError('invalid native payload policy')
    started = time.monotonic()
    baseline = snapshot_imported_root(verified_root)
    print(f'[distro-buildroot] {step.name} provider baseline: '
          f'{time.monotonic() - started:.1f}s', flush=True)
    try:
        started = time.monotonic()
        run_native_recipe(build, verified_root, staging, step.recipe,
                          source_dir='/work/' + source.relative_to(build).as_posix(),
                          build_dir='/work/' + construction.relative_to(build).as_posix(),
                          package=step.name, version=step.version, step_id=step.name,
                          target=TARGET, jobs=jobs)
    finally:
        print(f'[distro-buildroot] {step.name} recipe elapsed: '
              f'{time.monotonic() - started:.1f}s', flush=True)
        started = time.monotonic()
        try:
            require_preserved_imports(verified_root, baseline)
        finally:
            print(f'[distro-buildroot] {step.name} provider preservation check: '
                  f'{time.monotonic() - started:.1f}s', flush=True)
    started = time.monotonic()
    inventory = snapshot_imported_root(staging)
    print(f'[distro-buildroot] {step.name} staged payload inventory: '
          f'{time.monotonic() - started:.1f}s', flush=True)
    if step.payload_policy == 'required' and not inventory:
        raise SelectionError(f'{step.name}: native package staged an empty payload')
    if step.payload_policy == 'empty' and inventory:
        raise SelectionError(f'{step.name}: payload-free package staged content')
    return inventory
