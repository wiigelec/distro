"""Configuration-driven pinned native source and recipe selection."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from build.selection import SelectionError, _yaml, _keys, _name, _version, _DIGEST

@dataclass(frozen=True)
class NativePackageSelection:
    name: str
    version: str
    checksum: str | None
    kind: str
    recipe: str
    supplements: dict[str, tuple[str, str]]
    payload_policy: str = "required"


def load_native_catalog(path: Path) -> tuple[NativePackageSelection, ...]:
    d = _yaml(path)
    _keys(d, {'packages'})
    raw = d['packages']
    if not isinstance(raw, list) or not raw:
        raise SelectionError('native catalog must select at least one package')
    found = {}
    for item in raw:
        if not isinstance(item, dict):
            raise SelectionError('native package selection must be a mapping')
        _keys(item, {'name', 'version', 'kind', 'recipe'}, {'checksum', 'supplements', 'payload_policy'})
        name, version, kind, recipe = (item[k] for k in ('name', 'version', 'kind', 'recipe'))
        if not _name(name) or not _version(version) or name in found:
            raise SelectionError('invalid or duplicate native package selection')
        if (not isinstance(recipe, str) or not recipe.endswith('.sh') or '\\' in recipe
                or Path(recipe).is_absolute() or '..' in Path(recipe).parts
                or Path(recipe).as_posix() != recipe or not recipe.startswith('recipes/')):
            raise SelectionError('unsafe native recipe selection')
        checksum = item.get('checksum')
        if kind == 'local':
            if 'checksum' in item or 'supplements' in item:
                raise SelectionError('local source cannot select upstream archives')
        elif kind == 'upstream':
            if not isinstance(checksum, str) or not _DIGEST.fullmatch(checksum):
                raise SelectionError('native upstream package requires fixed source SHA-256')
            checksum = checksum.lower()
        else:
            raise SelectionError('unknown native source kind')
        raw_supp = item.get('supplements', {})
        if not isinstance(raw_supp, dict):
            raise SelectionError('invalid supplementary selections')
        supplements = {}
        for key, pin in raw_supp.items():
            if not _name(key) or not isinstance(pin, dict):
                raise SelectionError('invalid supplementary source selection')
            _keys(pin, {'version', 'checksum'})
            if not _version(pin['version']) or not isinstance(pin['checksum'], str) or not _DIGEST.fullmatch(pin['checksum']):
                raise SelectionError('invalid supplementary source pin')
            supplements[key] = (pin['version'], pin['checksum'].lower())
        policy = item.get("payload_policy", "required")
        if policy not in ("required", "empty"):
            raise SelectionError("invalid native payload policy")
        found[name] = NativePackageSelection(name, version, checksum, kind, recipe, supplements, policy)
    return tuple(found.values())
