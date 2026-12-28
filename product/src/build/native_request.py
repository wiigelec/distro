"""Common native selection and immutable source authority, without execution."""
from __future__ import annotations

from presentation import Presenter, presentation_options
from dataclasses import dataclass
from pathlib import Path
from collections.abc import Mapping
from types import MappingProxyType
from build.configuration import OperationSelection, load_operations, load_source_catalog
from build.selection import Manifest, Source, SelectionError, load_manifests
from build.local_provenance import verify_local_source
from build.resolution import PackageIdentity, PrerequisiteProvider, resolve_selection, resolve_installed_graph


@dataclass(frozen=True)
class NativeRequest:
    operations: tuple[OperationSelection, ...]
    manifests: Mapping[str, Manifest]
    identities: tuple[PackageIdentity, ...]
    revision: str


def load_native_request(repository: Path, revision: str, *, source_catalog: Path | None = None, operations: Path | None = None, presenter=None) -> NativeRequest:
    """Authenticate selected configuration, manifests and recipes against Git HEAD."""
    p = Presenter.silent() if presenter is None else presenter
    with p.check("Native selection documents", "exact source catalog, operations and committed manifest/recipe authority"):
        repository = Path(repository).absolute()
        build = repository / 'product/src/build'
        source_file = build / 'lists/sources.yaml'
        operation_file = build / 'lists/native-production.yaml'
        manifest_files = tuple(sorted((build / 'packages').glob('*.yaml')))
        def verify(paths):
            return verify_local_source(Source('', 'git-tree', 'local', tuple(
                p.relative_to(repository).as_posix() for p in paths)), repository, revision)
        if (source_catalog is None) != (operations is None):
            raise SelectionError('explicit source catalog and operations must be supplied together')
        if source_catalog is None:
            verify((source_file, operation_file, *manifest_files))
        else:
            source_file, operation_file = (Path(p).absolute() for p in (source_catalog, operations))
            if source_file == operation_file or any(
                    p.is_symlink() or not p.is_file() or p.resolve() != p
                    for p in (source_file, operation_file)):
                raise SelectionError('explicit selections must be distinct regular canonical files')
            verify(manifest_files)
        p.observed(f"catalog {source_file}; operations {operation_file}; revision {revision}")
        manifests = load_manifests(build / 'packages')
        catalog = load_source_catalog(source_file, manifests)
        operations = load_operations(operation_file, catalog, build, publishable=True)
        result = validate_native_request(repository, revision, operations, manifests, **presentation_options(presenter))
        p.observed(f"{len(result.operations)} exact operations; {len(result.identities)} identities")
        return result


def validate_native_request(repository: Path, revision: str, operations, manifests, *, presenter=None) -> NativeRequest:
    """Apply identical native recipe, identity and dependency gates to exact selections."""
    p = Presenter.silent() if presenter is None else presenter
    repository = Path(repository).absolute()
    build = repository / 'product/src/build'
    def verify(paths):
        return verify_local_source(Source('', 'git-tree', 'local', tuple(
            p.relative_to(repository).as_posix() for p in paths)), repository, revision)
    identities = []
    names = set()
    for op in operations:
        name = op.source.package
        manifest = manifests[name]
        if name in names:
            raise SelectionError('ambiguous native package operation identity')
        names.add(name)
        if set(s.name for s in op.supplements) != set(manifest.supplements):
            raise SelectionError('native supplementary source selection mismatch: ' + name)
        if not op.recipe.is_relative_to(build / 'recipes'):
            raise SelectionError('native recipe outside maintained context')
        if not op.recipe.read_bytes().startswith(b'#!/usr/bin/env bash\n') or b'\x00' in op.recipe.read_bytes():
            raise SelectionError('invalid native Bash recipe source')
        if manifest.source.kind == 'local':
            if op.recipe.relative_to(repository).as_posix() not in manifest.source.paths:
                raise SelectionError('local source provenance omits selected recipe')
            with p.check(f"Local source {name} {op.source.version}", f"committed paths at {revision}"):
                evidence = verify_local_source(manifest.source, repository, revision)
                p.observed(f"{len(evidence)} verified local paths")
                for path, digest in sorted(evidence.items()):
                    p.observed(f"{path}; SHA-256 {digest}")
        identities.append(PackageIdentity(name, op.source.version, op.output.architecture, op.output.revision))
    with p.check("Recipe provenance", f"selected recipes at revision {revision}"):
        evidence = verify(tuple(o.recipe for o in operations))
        p.observed(f"{len(evidence)} verified recipe paths")
    meta = [o for o in operations if o.source.package == 'distro-buildroot']
    if len(meta) != 1 or meta[0].output.payload_policy != 'empty' or manifests['distro-buildroot'].source.kind != 'local':
        raise SelectionError('missing selected local payload-free metapackage')
    payload = names - {'distro-buildroot'}
    m = manifests['distro-buildroot']
    if set(m.runtime_dependencies) != payload or m.build_tools or m.build_link_dependencies or m.dependencies:
        raise SelectionError('metapackage must select every native payload')
    if any(o.output.payload_policy != 'required' for o in operations if o.source.package in payload):
        raise SelectionError('native payload selection must require content')
    return NativeRequest(operations, MappingProxyType(manifests), tuple(identities), revision)


def resolve_native_request(request: NativeRequest, *, providers: tuple[PrerequisiteProvider, ...],
                           package: str | None = None, presenter=None):
    """Resolve the explicit collection, or exactly one ordinary package."""
    if package is None:
        operations = request.operations
        meta_ids = tuple(o.id for o in operations if o.source.package == 'distro-buildroot')
        if len(meta_ids) != 1:
            raise SelectionError('missing or ambiguous metapackage operation')
        meta_id, = meta_ids
        after = {meta_id: tuple(o.id for o in operations if o.id != meta_id)}
    else:
        operations = tuple(o for o in request.operations if o.source.package == package)
        after = None
        if len(operations) != 1 or any(p.origin != 'installed' for p in providers):
            raise SelectionError('ordinary construction requires a selected package and installed providers')
    return resolve_selection(operations, request.manifests, ordering='dependency',
                             identities=request.identities, providers=providers, after=after, **presentation_options(presenter))


def repository_selections(request: NativeRequest) -> dict:
    """Expected Manage records, not evidence of an installed provider."""
    _, relationships = resolve_installed_graph(request.identities, request.manifests)
    return {op.source.package: (
        {'name': op.source.package, 'version': op.source.version,
         'architecture': op.output.architecture, 'revision': op.output.revision},
        [{'name': i.name, 'version': i.version} for i in relationships[op.source.package]],
        op.output.payload_policy) for op in request.operations}


def resolve_installed_request(request: NativeRequest, installation, *,
                              evidence: str, package: str, presenter=None):
    """Consume identities returned by the authenticated Manage installation gate."""
    identities = tuple(PackageIdentity(*i) for i in installation.identities)
    if len(identities) != len(request.identities) or set(identities) != set(request.identities):
        raise SelectionError('installed managed closure does not match source selection')
    providers = tuple(PrerequisiteProvider(i.name, i.version, 'installed', evidence, i)
                      for i in identities)
    return resolve_native_request(request, providers=providers, package=package, **presentation_options(presenter))
