"""Closed, explicit source and operation selections. No execution or scheduling.

The caller supplies the authoritative manifests and trusted Build root. A resolved
selection is not evidence of source verification or prerequisite availability.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from collections.abc import Mapping
import re
import yaml
from build.selection import Manifest, SelectionError, _name, _version, _DIGEST

_REF = re.compile(r"[a-z0-9][a-z0-9.+_-]*")


class _UniqueLoader(yaml.SafeLoader):
    pass


def _mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if not isinstance(key, str) or key in result:
            raise SelectionError("non-string or duplicate YAML key")
        result[key] = loader.construct_object(value_node, deep=True)
    return result


_UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def _fields(value, required, optional=()):
    if not isinstance(value, dict) or set(required) - value.keys() or value.keys() - set(required) - set(optional):
        raise SelectionError("missing or unknown configuration fields")
    return value


def _read(path, required):
    try:
        data = yaml.load(Path(path).read_text(encoding="utf-8"), Loader=_UniqueLoader)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise SelectionError(f"invalid configuration: {path}") from exc
    _fields(data, ("schema_version", *required))
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise SelectionError("unsupported configuration schema")
    return data


def _ref(value):
    return isinstance(value, str) and bool(_REF.fullmatch(value))


def _checksum(value):
    if not isinstance(value, str) or not _DIGEST.fullmatch(value):
        raise SelectionError("invalid expected SHA-256")
    return value.lower()


@dataclass(frozen=True)
class SourcePin:
    package: str
    version: str
    checksum: str | None


@dataclass(frozen=True)
class SupplementPin:
    package: str
    name: str
    version: str
    checksum: str


@dataclass(frozen=True)
class SourceCatalog:
    sources: Mapping[str, SourcePin]
    supplements: Mapping[str, SupplementPin]


@dataclass(frozen=True)
class PackageOutput:
    architecture: str
    revision: int
    payload_policy: str


@dataclass(frozen=True)
class OperationSelection:
    id: str
    source: SourcePin
    recipe: Path
    supplements: tuple[SupplementPin, ...]
    output: PackageOutput | None


def load_source_catalog(path: Path, manifests: Mapping[str, Manifest]) -> SourceCatalog:
    return parse_source_catalog(_read(path, ("sources", "supplements")), manifests)


def parse_source_catalog(data: object, manifests: Mapping[str, Manifest]) -> SourceCatalog:
    """Apply the same closed exact selection contract to an in-memory record."""
    _fields(data, ("schema_version", "sources", "supplements"))
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise SelectionError("unsupported configuration schema")
    if not isinstance(data["sources"], dict) or not data["sources"] or not isinstance(data["supplements"], dict):
        raise SelectionError("invalid source catalog mappings")
    sources, supplements = {}, {}
    seen = set()
    for key, raw in data["sources"].items():
        _fields(raw, ("package", "version"), ("checksum",))
        package, version = raw["package"], raw["version"]
        if not _ref(key) or not _name(package) or package not in manifests or not _version(version):
            raise SelectionError("invalid source reference or package/version")
        source = manifests[package].source
        if source.kind == "upstream" and source.verification == "sha256":
            checksum = _checksum(raw.get("checksum"))
        elif source.kind == "local" and source.verification == "git-tree" and source.paths and "checksum" not in raw:
            checksum = None
        else:
            raise SelectionError("invalid source kind or verification selection")
        identity = (package, version)
        if identity in seen:
            raise SelectionError("duplicate or conflicting source registration")
        seen.add(identity)
        sources[key] = SourcePin(package, version, checksum)
    seen.clear()
    for key, raw in data["supplements"].items():
        _fields(raw, ("package", "name", "version", "checksum"))
        package, name, version = (raw[k] for k in ("package", "name", "version"))
        if not _ref(key) or not _name(package) or package not in manifests or not _name(name) or not _version(version):
            raise SelectionError("invalid supplementary reference")
        source = manifests[package].supplements.get(name)
        if source is None or source.kind != "upstream" or source.verification != "sha256":
            raise SelectionError("undeclared or unsupported supplementary source")
        identity = (package, name, version)
        if identity in seen:
            raise SelectionError("duplicate or conflicting supplementary registration")
        seen.add(identity)
        supplements[key] = SupplementPin(package, name, version, _checksum(raw["checksum"]))
    from types import MappingProxyType
    return SourceCatalog(MappingProxyType(sources), MappingProxyType(supplements))


def _recipe(root: Path, value) -> Path:
    if not isinstance(value, str) or not value.endswith(".sh") or "\\" in value:
        raise SelectionError("invalid recipe path")
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts or relative.as_posix() != value:
        raise SelectionError("unsafe recipe path")
    path = root / relative
    if not path.is_file() or path.resolve() != path.absolute():
        raise SelectionError("missing or noncanonical recipe path")
    return path


@dataclass(frozen=True)
class OperationTemplate:
    id: str
    source: str
    recipe: Path
    supplements: tuple[str, ...]
    output: PackageOutput | None


def load_operation_templates(path: Path, build_root: Path, *, publishable: bool) -> tuple[OperationTemplate, ...]:
    """Read ordered operation references without selecting any source versions."""
    data = _read(path, ("operations",))
    raw = data["operations"]
    if not isinstance(raw, list) or not raw:
        raise SelectionError("operations must be a nonempty sequence")
    root = Path(build_root).absolute()
    if not root.is_dir() or root.resolve() != root:
        raise SelectionError("invalid Build configuration root")
    ids, templates = set(), []
    fields = ("id", "source", "recipe", "supplements")
    for item in raw:
        _fields(item, fields + (("identity", "payload_policy") if publishable else ()))
        sid, ref = item["id"], item["source"]
        if not _name(sid) or sid in ids or not _ref(ref):
            raise SelectionError("invalid operation identity or source reference")
        ids.add(sid)
        refs = item["supplements"]
        if not isinstance(refs, list) or any(not _ref(r) for r in refs) or len(set(refs)) != len(refs):
            raise SelectionError("invalid or duplicate supplementary references")
        output = None
        if publishable:
            identity = _fields(item["identity"], ("architecture", "revision"))
            arch, revision = identity["architecture"], identity["revision"]
            policy = item["payload_policy"]
            if arch != "x86_64" or type(revision) is not int or revision < 1 or policy not in ("required", "empty"):
                raise SelectionError("unsupported package output parameters")
            output = PackageOutput(arch, revision, policy)
        templates.append(OperationTemplate(sid, ref, _recipe(root, item["recipe"]), tuple(refs), output))
    return tuple(templates)


def bind_operations(templates: tuple[OperationTemplate, ...], catalog: SourceCatalog) -> tuple[OperationSelection, ...]:
    """Bind preflighted operation references to one exact source catalog."""
    outputs, operations = set(), []
    for template in templates:
        source = catalog.sources.get(template.source)
        if source is None:
            raise SelectionError("unknown source reference")
        if any(r not in catalog.supplements for r in template.supplements):
            raise SelectionError("invalid supplementary references")
        chosen = tuple(catalog.supplements[r] for r in template.supplements)
        if any(s.package != source.package for s in chosen) or len({s.name for s in chosen}) != len(chosen) or (source.checksum is None and chosen):
            raise SelectionError("incompatible or duplicate supplementary inputs")
        output = template.output
        if output is not None:
            key = (source.package, source.version, output.architecture, output.revision)
            if key in outputs:
                raise SelectionError("duplicate publishable package identity")
            outputs.add(key)
        elif source.checksum is None:
            raise SelectionError("temporary construction requires upstream source")
        operations.append(OperationSelection(template.id, source, template.recipe, chosen, output))
    return tuple(operations)


def load_operations(path: Path, catalog: SourceCatalog, build_root: Path, *, publishable: bool) -> tuple[OperationSelection, ...]:
    return bind_operations(load_operation_templates(path, build_root, publishable=publishable), catalog)
