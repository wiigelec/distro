"""Complete identity-only Stage 1 selection before source construction.

This is a preconstruction coordinator, not the dependency resolver or executor.
A later handoff consumer can load the same committed configuration and bind
the frozen exact catalog without consulting the host inventory again.
"""
from __future__ import annotations

from presentation import Presenter, presentation_options

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from build.bootstrap.arch_discovery import read_installed_inventory
from build.bootstrap.source_catalog import (
    ResolvedBootstrapCatalog, SourceRequirement, _required_sources, resolve_catalog,
)
from build.configuration import (
    OperationSelection, OperationTemplate, SourceCatalog, _read,
    bind_operations, load_operation_templates,
)
from build.local_provenance import verify_local_source
from build.selection import Manifest, SelectionError, Source, load_manifests, _DIGEST, _version

# Context-specific recipe directories, not package-specific selection dispatch.
_STAGE_LISTS = (
    ('1A', 'bootstrap/cross-toolchain/lists/dynamic-construction.yaml',
     'bootstrap/cross-toolchain/recipes', False),
    ('1B', 'bootstrap/cross-chroot/lists/dynamic-construction.yaml',
     'bootstrap/cross-chroot/recipes', False),
    ('1C', 'lists/bootstrap-native.yaml', 'recipes', True),
)


@dataclass(frozen=True)
class BootstrapConfiguration:
    revision: str
    manifests: Mapping[str, Manifest]
    templates: Mapping[str, tuple[OperationTemplate, ...]]
    requirements: tuple[SourceRequirement, ...]
    local_versions: Mapping[str, str]
    configuration_sha256: Mapping[str, str]


@dataclass(frozen=True)
class BootstrapInputs:
    configuration: BootstrapConfiguration
    resolved: ResolvedBootstrapCatalog
    operations: Mapping[str, tuple[OperationSelection, ...]]


def load_bootstrap_configuration(repository: Path, revision: str) -> BootstrapConfiguration:
    """Load and bind the maintained operation requirements to an exact Git tree."""
    repository = Path(repository).absolute()
    root = repository / 'product/src/build'
    packages = root / 'packages'
    local_path = root / 'lists/bootstrap-local.yaml'
    templates, requirements = {}, []
    paths = {local_path, *packages.glob('*.yaml')}
    manifests = load_manifests(packages)
    for stage, list_path, recipe_dir, publishable in _STAGE_LISTS:
        path = root / list_path
        paths.add(path)
        operations = load_operation_templates(path, root, publishable=publishable)
        for op in operations:
            manifest = manifests.get(op.source)
            if manifest is None:
                raise SelectionError('unknown Bootstrap package reference: ' + op.source)
            if not op.recipe.is_relative_to(root / recipe_dir):
                raise SelectionError('Bootstrap recipe outside selected context: ' + op.id)
            if not publishable and manifest.source.kind != 'upstream':
                raise SelectionError('temporary Bootstrap construction requires upstream source')
            prefix = op.source + '.'
            if any(not ref.startswith(prefix) or ref[len(prefix):] not in manifest.supplements
                   for ref in op.supplements):
                raise SelectionError('incompatible Bootstrap supplement reference: ' + op.id)
            names = tuple(ref[len(prefix):] for ref in op.supplements)
            requirements.append(SourceRequirement(op.source, names))
            paths.add(op.recipe)
        templates[stage] = operations
    chosen = _required_sources(requirements, manifests)
    native = [op.source for op in templates['1C']]
    if len(set(native)) != len(native) or set(native) != set(chosen):
        raise SelectionError('Bootstrap native collection must contain each selected package once')
    versions = _read(local_path, ('versions',))['versions']
    local_names = {name for name in chosen if manifests[name].source.kind == 'local'}
    if (not isinstance(versions, dict) or set(versions) != local_names
            or any(not _version(version) for version in versions.values())):
        raise SelectionError('invalid Distro-owned Bootstrap version selection')
    relative_paths = tuple(sorted(path.relative_to(repository).as_posix() for path in paths))
    evidence = verify_local_source(
        Source('', 'git-tree', 'local', relative_paths), repository, revision)
    return BootstrapConfiguration(
        revision, MappingProxyType(manifests), MappingProxyType(templates),
        tuple(requirements), MappingProxyType(versions), MappingProxyType(evidence))


def bind_bootstrap_operations(configuration: BootstrapConfiguration, catalog: SourceCatalog):
    """Bind all three ordered lists to the same exact complete source catalog."""
    chosen = _required_sources(configuration.requirements, configuration.manifests)
    expected_supplements = {name + '.' + supplement for name, names in chosen.items()
                            for supplement in names}
    if set(catalog.sources) != set(chosen) or set(catalog.supplements) != expected_supplements:
        raise SelectionError('incomplete or unexpected Bootstrap catalog reference')
    def digest(value):
        return isinstance(value, str) and bool(_DIGEST.fullmatch(value)) and value == value.lower()

    for name, pin in catalog.sources.items():
        if pin.package != name or not _version(pin.version):
            raise SelectionError('Bootstrap source identity mismatch: ' + name)
        if name in configuration.local_versions and (
                pin.version != configuration.local_versions[name] or pin.checksum is not None):
            raise SelectionError('Bootstrap local source selection mismatch: ' + name)
        if name not in configuration.local_versions and not digest(pin.checksum):
            raise SelectionError('invalid Bootstrap upstream source checksum: ' + name)
    for ref, pin in catalog.supplements.items():
        if ref != pin.package + '.' + pin.name or not _version(pin.version) or not digest(pin.checksum):
            raise SelectionError('Bootstrap supplement identity mismatch: ' + ref)
    return MappingProxyType({stage: bind_operations(operations, catalog)
                             for stage, operations in configuration.templates.items()})


def resolve_bootstrap_inputs(repository: Path, revision: str, *, cache: Path,
                             certificates: Path, presenter=None) -> BootstrapInputs:
    """Observe the host once and resolve every required Stage 1 source."""
    p = Presenter.silent() if presenter is None else presenter
    options = presentation_options(presenter)
    with p.check("Committed Bootstrap configuration", f"source revision {revision}; exact manifests and recipes"):
        configuration = load_bootstrap_configuration(repository, revision)
        p.observed(f"{len(configuration.configuration_sha256)} committed configuration paths")
    resolved = resolve_catalog(
        configuration.requirements, configuration.manifests, read_installed_inventory(**options),
        local_versions=configuration.local_versions, repository=repository,
        revision=revision, cache=cache, certificates=certificates, **options)
    with p.check("Exact Bootstrap catalog binding", "all selected operations bind to complete verified source catalog"):
        operations = bind_bootstrap_operations(configuration, resolved.catalog)
        p.observed(f"{len(resolved.catalog.sources)} sources; {len(resolved.catalog.supplements)} supplements; "
                   f"{sum(len(ops) for ops in operations.values())} operations across Bootstrap")
    return BootstrapInputs(configuration, resolved, operations)


def preflight_bootstrap(host_tools: frozenset[str], *, presenter=None) -> None:
    """Read-only host and maintained configuration qualification, without acquisition."""
    from build.bootstrap.arch_discovery import qualify_discovery_tools, resolve_release
    from build.bootstrap.cross_toolchain_metadata import repository_revision
    p = Presenter.silent() if presenter is None else presenter
    options = presentation_options(presenter)
    p.subsection("Discovery tools and configuration")
    qualify_discovery_tools(**options)
    repository = Path(__file__).resolve().parents[4]
    with p.check("Bootstrap revision and configuration", "clean revision; committed manifests and recipes"):
        identity = repository_revision()
        p.observed(f"revision {identity['revision']}; clean: {identity['working_tree_clean']}")
        if identity['working_tree_clean'] is not True:
            raise SelectionError('dynamic Bootstrap requires a clean source revision')
        configuration = load_bootstrap_configuration(repository, identity['revision'])
        p.observed(f"{len(configuration.configuration_sha256)} committed configuration paths")
    inventory = read_installed_inventory(**options)
    p.subsection("Installed-to-upstream source correspondence")
    p.line("Required: enabled discovery and verification; exactly one correspondence; archive URLs (not acquired)")
    upstream_count = local_count = operation_count = 0
    for name, supplements in _required_sources(configuration.requirements, configuration.manifests).items():
        manifest = configuration.manifests[name]
        if manifest.source.kind == 'local':
            with p.check(f"Local source {name}", f"committed source at {identity['revision']}"):
                evidence = verify_local_source(manifest.source, repository, identity['revision'])
                p.observed(f"Distro-owned version {configuration.local_versions[name]}; {len(evidence)} verified paths")
                for path, digest in sorted(evidence.items()):
                    p.observed(f"{path}; SHA-256 {digest}")
            local_count += 1
            continue
        entries = [(name, manifest.source)] + [(name + '.' + s, manifest.supplements[s]) for s in sorted(supplements)]
        for ref, source in entries:
            with p.check(f"Source policy {ref}", "enabled configured discovery, correspondence and verification", grouped=True):
                policy = source.discovery
                if policy is None or policy.verification is None or policy.verification.authorization_pending:
                    raise SelectionError('missing enabled source discovery for ' + name)
                p.observed(f"enabled {policy.verification.method}; counterpart {policy.host_package}")
                observation = resolve_release(policy, inventory, **options, **({"within_check": True} if presenter is not None else {}))
                url = source.archive_url(observation.upstream_version)
                p.observed(f"resolved archive URL {url} (not acquired)")
                p.compact_observations(f"{observation.installed.name} {observation.installed.full_version} -> upstream release {observation.upstream_version}", policy.verification.method, url)
            upstream_count += 1
    p.subsection("Selected operation host capabilities")
    p.line("Required: all declared capabilities for selected operations")
    for stage in ('1A', '1B'):
        for op in configuration.templates[stage]:
            required = set(configuration.manifests[op.source].host_tools)
            with p.check(f"Host capabilities for {op.id}", ", ".join(sorted(required)) or "(none)", detail=False):
                missing = required - host_tools
                p.observed("all required capabilities present" if not missing else
                           "missing: " + ", ".join(sorted(missing)))
                if required - host_tools:
                    raise SelectionError('missing Bootstrap host capabilities: ' + ', '.join(sorted(required-host_tools)))
            operation_count += 1
    p.report(f'Operation capabilities: {operation_count}/{operation_count} PASS')
    p.remember(f'Upstream source policies: {upstream_count}/{upstream_count} PASS')
    p.remember(f'Local sources: {local_count}/{local_count} PASS')
