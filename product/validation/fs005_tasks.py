"""FS-005 exact mechanical evaluation correspondence.

Functional qualified-host evidence is not inferred from fixture success.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def traceability_contract() -> bool:
    """Require exact FS-005 coverage and reject unscheduled or stale task identities."""
    from validate_product import TASKS, manifest_tasks
    try:
        spec = (ROOT / 'product/specs/FS-005-configuration-driven-build.md').read_text(encoding='utf-8')
        bindings = json.loads((ROOT / 'product/validation/requirement-evaluation.json').read_text(encoding='utf-8'))['bindings']
        classified = {}
        active = set()
        for section in re.split(r'(?=^### FS-005-NR-\d{3})', spec, flags=re.M):
            match = re.match(r'### (FS-005-NR-\d{3})', section)
            if not match:
                continue
            name = match.group(1)
            classes = re.findall(r'^\*\*Classification: ([MBS])\*\*$', section, re.M)
            states = re.findall(r'^\*\*State: (.*?)\*\*$', section, re.M)
            if name in classified or len(classes) != 1 or states not in ([], ['Inactive']):
                return False
            classified[name] = classes[0]
            if not states and classes[0] in ('M', 'B'):
                active.add(name)
        expected_classes = {f'FS-005-NR-{n:03d}': ('S' if n in (10, 12, 15) else 'M' if n == 14 else 'B')
                            for n in range(1, 16)}
        if classified != expected_classes:
            return False
        # This is the reviewed task correspondence for the currently activated
        # increment. Extend it alongside activation of NR-011 and NR-013, not
        # by treating the previously recorded FS-004 evidence as new evidence.
        expected = {
            'FS-005-NR-001': {
                'fs005-source-configuration',
                'fs005-host-qualification',
                'fs005-resolution',
                'fs005-execution-derived',
                'fs001-selection-contract',
                'fs002-invocation-selection',
                'fs004-selection',
            },
            'FS-005-NR-002': {
                'fs005-source-configuration',
                'fs001-verified-source',
                'fs004-selection',
                'fs003-package-creation',
            },
            'FS-005-NR-003': {
                'fs005-resolution',
                'fs005-construction-verification',
                'fs002-sandbox-install',
                'fs004-selection',
                'fs004-shared-execution',
                'fs004-payload-policy',
                'fs004-production-dispatch',
            },
            'FS-005-NR-004': {
                'fs005-resolution',
                'fs002-invocation-selection',
                'fs004-selection',
                'fs004-manage-install',
            },
            'FS-005-NR-005': {
                'fs005-resolution',
                'fs005-construction-verification',
                'fs001-workspace-recipe-sandbox',
                'fs002-sandbox-install',
            },
            'FS-005-NR-006': {
                'fs005-construction-verification',
                'fs001-review-fix-contract',
                'fs002-sandbox-install',
                'fs004-shared-execution',
                'fs004-payload-policy',
                'fs004-production-dispatch',
            },
            'FS-005-NR-007': {
                'fs005-host-qualification',
                'fs005-construction-verification',
                'fs001-workspace-recipe-sandbox',
                'fs002-sandbox-install',
                'fs004-shared-execution',
            },
            'FS-005-NR-008': {
                'fs005-execution-derived',
                'fs005-resolution',
                'fs002-input-import',
                'fs002-publication-failure',
                'fs002-sandbox-install',
                'fs004-bootstrap-input',
                'fs004-manage-install',
            },
            'FS-005-NR-009': {
                'fs005-source-configuration',
                'fs005-host-qualification',
                'fs005-construction-verification',
                'fs005-execution-derived',
                'fs001-verified-source',
                'fs001-review-fix-contract',
                'fs001-failure-integrity',
                'fs002-publication-failure',
                'fs004-payload-policy',
                'fs004-manage-install',
                'fs004-publication-integrity',
            },
            'FS-005-NR-014': {
                'fs005-traceability',
            },
        }
        actual = {}
        for binding in bindings:
            name = binding['requirement']
            if not name.startswith('FS-005-'):
                continue
            tasks = binding['tasks']
            if name in actual or not isinstance(tasks, list) or not tasks or len(set(tasks)) != len(tasks):
                return False
            actual[name] = set(tasks)
        if set(actual) != active or actual != expected:
            return False
        required = set().union(*actual.values())
        registered_fs005 = {name for name in TASKS if name.startswith('fs005-')}
        if registered_fs005 != {name for name in required if name.startswith('fs005-')}:
            return False
        return required <= set(TASKS) and required <= set(manifest_tasks())
    except (OSError, ValueError, KeyError, TypeError):
        return False
