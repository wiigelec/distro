"""Exact mechanical task coverage for FS-006; live evidence is a later gate."""
from pathlib import Path
import json
import re
import unittest
import sys

ROOT = Path(__file__).resolve().parents[2]
BINDINGS = {
    'FS-006-NR-001': ('fs006-discovery', 'fs006-cli'),
    'FS-006-NR-002': ('fs006-discovery', 'fs006-catalog'),
    'FS-006-NR-003': ('fs006-verification', 'fs006-catalog', 'fs006-integration'),
    'FS-006-NR-004': ('fs006-selection', 'fs006-catalog', 'fs006-integration', 'fs006-cli'),
    'FS-006-NR-005': ('fs006-handoff', 'fs006-integration', 'fs006-cli'),
    'FS-006-NR-006': ('fs006-selection', 'fs006-handoff', 'fs006-integration', 'fs006-cli'),
    'FS-006-NR-009': ('fs006-traceability',),
    'FS-006-NR-011': ('fs006-verification', 'fs006-selection'),
}
SUPERSEDED = {'FS-001-NR-004', 'FS-001-NR-005', 'FS-001-NR-008',
              'FS-002-NR-005', 'FS-004-NR-001', 'FS-005-NR-002'}


def suite(name):
    sys.path.insert(0, str(ROOT/'product/src'))
    tests = unittest.defaultTestLoader.loadTestsFromName('fs006_'+name+'_tests')
    result = unittest.TextTestRunner(verbosity=1).run(tests)
    return result.testsRun > 0 and result.wasSuccessful()


def traceability_contract():
    from validate_product import TASKS, manifest_tasks
    bindings = json.loads((ROOT/'product/validation/requirement-evaluation.json').read_text())['bindings']
    all_bound = {b['requirement']: tuple(b['tasks']) for b in bindings}
    if len(all_bound) != len(bindings) or SUPERSEDED & all_bound.keys():
        return False
    actual = {k:v for k,v in all_bound.items() if k.startswith('FS-006-')}
    if actual != BINDINGS:
        return False
    specs = ROOT/'product/specs'
    active, classified, inactive = set(), {}, set()
    for path in specs.glob('FS-00[1-6]-*.md'):
        for section in re.split(r'(?=^### FS-\d+-NR-\d+)',path.read_text(encoding='utf-8'),flags=re.M):
            match = re.match(r'### (FS-\d+-NR-\d+)',section)
            if not match:
                continue
            rid = match.group(1)
            if rid in classified:
                return False
            classes = re.findall(r'^\*\*Classification: ([MBS])\*\*$',section,re.M)
            states = re.findall(r'^\*\*State: (.*?)\*\*$',section,re.M)
            if len(classes)!=1 or states not in ([],['Inactive']):
                return False
            classified[rid]=classes[0]
            if states:
                inactive.add(rid)
            elif classes[0] in ('M','B'):
                active.add(rid)
    if not SUPERSEDED <= inactive or 'FS-006-NR-008' not in inactive:
        return False
    if {k for k in active if k.startswith('FS-006-')} != set(BINDINGS):
        return False
    if {k:v for k,v in classified.items() if k.startswith('FS-006-')} != {
            f'FS-006-NR-{n:03d}': 'S' if n in (7,10) else 'M' if n==9 else 'B'
            for n in range(1,12)}:
        return False
    # Preserve all active mechanical coverage across the cumulative sets.
    if active != set(all_bound):
        return False
    required = {t for tasks in BINDINGS.values() for t in tasks}
    return required == {k for k in TASKS if k.startswith('fs006-')} and required <= set(manifest_tasks())
