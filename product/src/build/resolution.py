"""Common selection resolution; provider authentication and execution are external.

Inputs are explicit. A provider record describes caller-authenticated evidence,
not proof that the provider was authenticated. Never construct these from YAML.
"""
from __future__ import annotations

from presentation import Presenter
from dataclasses import dataclass
from collections.abc import Mapping
from build.configuration import OperationSelection
from build.selection import Manifest, SelectionError, _name, _version


@dataclass(frozen=True)
class PackageIdentity:
    name: str
    version: str
    architecture: str
    revision: int


@dataclass(frozen=True)
class PrerequisiteProvider:
    name: str
    version: str
    origin: str  # imported or installed; host tools are separate capabilities
    evidence: str
    identity: PackageIdentity | None = None


@dataclass(frozen=True)
class ResolvedPrerequisite:
    name: str
    origin: str
    reference: str  # operation ID, host capability or authenticated provider evidence
    version: str | None


@dataclass(frozen=True)
class ResolvedOperation:
    selection: OperationSelection
    manifest: Manifest
    prerequisites: tuple[ResolvedPrerequisite, ...]
    installed_relationships: tuple[PackageIdentity, ...]


@dataclass(frozen=True)
class ResolvedSelection:
    operations: tuple[ResolvedOperation, ...]
    installed_order: tuple[PackageIdentity, ...]


def _order(graph: dict[str, set[str]]) -> tuple[str, ...]:
    remaining = {key: set(deps) for key, deps in graph.items()}
    result = []
    while remaining:
        ready = sorted(key for key, deps in remaining.items() if not deps)
        if not ready:
            raise SelectionError('cyclic dependency graph: ' + ', '.join(sorted(remaining)))
        result.extend(ready)
        for key in ready:
            del remaining[key]
        for deps in remaining.values():
            deps.difference_update(ready)
    return tuple(result)


def _categories(manifest: Manifest):
    if manifest.native is not None:
        if manifest.build_tools or manifest.build_link_dependencies or manifest.runtime_dependencies:
            raise SelectionError('competing native dependency categories')
        m = manifest.native
        return m.build_tools, m.build_link_dependencies, m.runtime_dependencies
    if not manifest.categorized or manifest.dependencies:
        raise SelectionError('explicit native dependency classification required')
    return manifest.build_tools, manifest.build_link_dependencies, manifest.runtime_dependencies


def _identity_valid(identity, manifests):
    return (isinstance(identity, PackageIdentity) and _name(identity.name)
            and identity.name in manifests and _version(identity.version)
            and identity.architecture == 'x86_64' and type(identity.revision) is int
            and identity.revision > 0)


def resolve_installed_graph(identities: tuple[PackageIdentity, ...], manifests: Mapping[str, Manifest]):
    """Resolve exact installed identities and relationships without provider claims."""
    exact = {}
    for identity in identities:
        if not _identity_valid(identity, manifests) or identity.name in exact:
            raise SelectionError('invalid or ambiguous installed identity')
        exact[identity.name] = identity
    graph = {}
    for name in exact:
        _, link, runtime = _categories(manifests[name])
        needs = set(link) | set(runtime)
        if name in needs or not needs.issubset(exact):
            raise SelectionError('missing or self-referential installed prerequisite: ' + name)
        graph[name] = needs
    order = tuple(exact[n] for n in _order(graph))
    relationships = {name: tuple(exact[n] for n in sorted(needs))
                     for name, needs in graph.items()}
    return order, relationships


def resolve_selection(operations: tuple[OperationSelection, ...],
                      manifests: Mapping[str, Manifest], *, ordering: str,
                      providers: tuple[PrerequisiteProvider, ...] = (),
                      host_tools: frozenset[str] = frozenset(),
                      identities: tuple[PackageIdentity, ...] = (),
                      after: Mapping[str, tuple[str, ...]] | None = None, presenter=None) -> ResolvedSelection:
    """Resolve exactly the selected operations, never expand the construction set.

    Prescribed order uses prior operations; dependency order prefers explicitly
    supplied authenticated external providers over scheduled operations (matching
    legacy native bootstrap). `after` expresses explicit scheduling constraints,
    not additional package dependency declarations. Native installed identities
    are independently selected, never inferred from imported capabilities.
    """
    reporter = Presenter.silent() if presenter is None else presenter
    with reporter.check("Exact operation selection", f"{ordering} ordering; selected identities and qualified prerequisite providers"):
        if ordering not in ('prescribed', 'dependency') or not operations:
            raise SelectionError('unsupported ordering or empty construction selection')
        native = ordering == 'dependency'
        if (native and host_tools) or (not native and identities):
            raise SelectionError('incompatible execution selection inputs')
        if any(not _name(name) for name in host_tools):
            raise SelectionError('invalid qualified host capability')
        by_id, by_name, versions = {}, {}, {}
        for op in operations:
            name, version = op.source.package, op.source.version
            if (not _name(op.id) or op.id in by_id or name not in manifests
                    or not _version(version) or (op.output is not None) != native):
                raise SelectionError('invalid or duplicate construction operation')
            if name in versions and versions[name] != version:
                raise SelectionError('conflicting selected package versions')
            versions[name] = version
            by_id[op.id] = op
            by_name.setdefault(name, []).append(op.id)
        if native and any(len(ids) != 1 for ids in by_name.values()):
            raise SelectionError('ambiguous publishable construction provider')
        installed_order, installed_relationships = resolve_installed_graph(identities, manifests)
        exact = {identity.name: identity for identity in installed_order}
        if native:
            for op in operations:
                name = op.source.package
                expected = PackageIdentity(name, op.source.version, op.output.architecture, op.output.revision)
                if exact.get(name) != expected:
                    raise SelectionError('construction output differs from selected installed identity')
        external = {}
        for p in providers:
            if (not _name(p.name) or p.name not in manifests or not _version(p.version)
                    or not isinstance(p.evidence, str) or not p.evidence
                    or p.name in external or p.origin not in ('imported', 'installed')):
                raise SelectionError('invalid or ambiguous prerequisite provider')
            if p.origin == 'installed':
                if not native or not _identity_valid(p.identity, manifests) or p.identity != exact.get(p.name) or p.identity.version != p.version:
                    raise SelectionError('installed provider differs from exact selected identity')
            elif p.identity is not None:
                raise SelectionError('imported capability cannot establish installed identity')
            if p.name in versions and versions[p.name] != p.version:
                raise SelectionError('selected/provider version conflict')
            if p.name in exact and exact[p.name].version != p.version:
                raise SelectionError('identity/provider version conflict')
            external[p.name] = p
        graph = {sid: set() for sid in by_id}
        if after is not None:
            for sid, deps in after.items():
                if sid not in graph or any(dep not in graph or dep == sid for dep in deps):
                    raise SelectionError('invalid explicit operation ordering constraint')
                graph[sid].update(deps)
        resolved = {}
        prior = {}
        for op in operations:
            name = op.source.package
            m = manifests[name]
            if native:
                tools, link, runtime = _categories(m)
                needs = set(tools) | set(link)
                if name in needs:
                    raise SelectionError('self-referential construction prerequisite')
            else:
                needs = set(m.dependencies)
            bindings = []
            if not native:
                for tool in m.host_tools:
                    if tool not in host_tools:
                        raise SelectionError('missing qualified host tool: ' + tool)
                    bindings.append(ResolvedPrerequisite(tool, 'host', tool, None))
            for dep in sorted(needs):
                p = external.get(dep)
                candidates = by_name.get(dep, ()) if native else (() if dep not in prior else (prior[dep],))
                if p is not None:
                    bindings.append(ResolvedPrerequisite(dep, p.origin, p.evidence, p.version))
                elif len(candidates) == 1:
                    sid = candidates[0]
                    graph[op.id].add(sid)
                    bindings.append(ResolvedPrerequisite(dep, 'operation', sid, by_id[sid].source.version))
                else:
                    raise SelectionError('missing or ambiguous construction prerequisite: ' + dep)
            prior[name] = op.id
            relationships = installed_relationships[name] if native else ()
            resolved[op.id] = ResolvedOperation(op, m, tuple(bindings), relationships)
        if native:
            sequence = _order(graph)
        else:
            seen = set()
            sequence = tuple(by_id)
            for sid in sequence:
                if not graph[sid].issubset(seen):
                    raise SelectionError('prescribed order violates prerequisites')
                seen.add(sid)
        result = ResolvedSelection(tuple(resolved[sid] for sid in sequence), installed_order)
        reporter.observed(f"{len(result.operations)} resolved operations; {len(installed_order)} selected installed identities")
        for item in result.operations:
            op = item.selection
            identity = f"{op.source.package} {op.source.version}"
            if op.output is not None:
                identity += f" {op.output.architecture} r{op.output.revision}"
            reporter.line(f"  Selected: {op.id} — {identity}")
            groups = {}
            for binding in item.prerequisites:
                groups.setdefault((binding.origin, binding.reference), []).append(binding)
            for (origin, reference), bindings in groups.items():
                if len(bindings) == 1:
                    binding = bindings[0]
                    reporter.line(f"    Required {binding.name}; provider {origin}: {reference}"
                                  + (f" ({binding.version})" if binding.version is not None else ""))
                else:
                    reporter.observed(f"Provider {origin}: {reference}")
                    reporter.observed("Required: " + ", ".join(
                        b.name + (f" {b.version}" if b.version is not None else "") for b in bindings))
        return result
