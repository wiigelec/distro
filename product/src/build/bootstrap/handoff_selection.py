"""Schema-2 Bootstrap handoff binding within the trusted local artifact boundary."""
from __future__ import annotations

from presentation import Presenter, presentation_options

import json
import subprocess
from pathlib import Path

from build.bootstrap.frozen_selection import restore_bootstrap_selection
from build.selection import SelectionError


def read_handoff_json(path: Path):
    """Reject duplicate keys, including inside the frozen selection record."""
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise SelectionError('duplicate handoff metadata field')
            result[key] = value
        return result

    def invalid_constant(value):
        raise SelectionError('nonfinite handoff metadata value')

    return json.loads(Path(path).read_text(encoding='utf-8'),
                      object_pairs_hook=unique, parse_constant=invalid_constant)


def source_records(operations):
    """Expected source provenance projection of ordered temporary operations."""
    return [{
        'step': op.id, 'package': op.source.package, 'version': op.source.version,
        'sha256': op.source.checksum, 'recipe': op.recipe.name,
        'supplements': [
            {'package': pin.name, 'version': pin.version, 'sha256': pin.checksum}
            for pin in sorted(op.supplements, key=lambda pin: pin.name)
        ],
    } for op in operations]


def validate_stage_selection(metadata: dict, stage: str, *, repository: Path | None = None, presenter=None):
    """Check the same selection record and exact ordered producing-stage provenance."""
    p = Presenter.silent() if presenter is None else presenter
    with p.check("Handoff selection binding", "schema, clean revision, frozen digest, ordered producing operations and applicable parent selection"):
        if (not isinstance(metadata, dict) or stage not in ('1A', '1B')
                or type(metadata.get('schema_version')) is not int or metadata['schema_version'] != 2):
            raise SelectionError('frozen Bootstrap handoff schema required')
        build = metadata.get('build')
        if not isinstance(build, dict) or build.get('working_tree_clean') is not True:
            raise SelectionError('frozen Bootstrap handoff requires a clean source revision')
        if repository is None:
            repository = Path(__file__).resolve().parents[4]
        try:
            status = subprocess.run(['git', '-C', str(repository), 'status', '--porcelain', '--untracked-files=all'],
                                    check=True, capture_output=True, timeout=30).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            raise SelectionError('cannot establish clean current Bootstrap revision') from exc
        if status.strip():
            raise SelectionError('current Bootstrap revision must be clean')
        frozen = restore_bootstrap_selection(metadata.get('selection'), repository, build.get('revision'), **presentation_options(presenter))
        if metadata.get('sources') != source_records(frozen.operations[stage]):
            raise SelectionError('handoff producing operations differ from frozen selection')
        if stage == '1B':
            parent = metadata.get('parent_stage_1a')
            if not isinstance(parent, dict) or parent.get('selection_sha256') != frozen.sha256:
                raise SelectionError('cross-chroot parent selection identity mismatch')
        p.observed(f"selection SHA-256 {frozen.sha256}; {len(frozen.operations[stage])} ordered producing operations")
        return frozen
