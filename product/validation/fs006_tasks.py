"""FS-006 mechanical suites and retained qualified-host evidence integrity."""
from pathlib import Path
import hashlib
import json
import unittest
import sys

ROOT = Path(__file__).resolve().parents[2]


def suite(name):
    sys.path.insert(0, str(ROOT/'product/src'))
    module = 'fs006_'+name+'_tests'
    # Only active verification obligations in canonical Validation.
    names = ([module+'.VerificationTests', module+'.B3Tests']
             if name == 'verification' else [module+'.CatalogTests']
             if name == 'catalog' else [module])
    tests = unittest.defaultTestLoader.loadTestsFromNames(names)
    result = unittest.TextTestRunner(verbosity=1, buffer=True).run(tests)
    return result.testsRun > len(result.skipped) and result.wasSuccessful()


def qualified_host_evidence_contract():
    """Bind the complete reviewed historical record; do not replay qualification.

    The canonical content digest protects all recorded observations, commands,
    selections, artifacts and results. Functional truth and sufficiency belong
    to qualified-host execution and Semantic Review, not this integrity check.
    """
    try:
        data = json.loads((ROOT/'product/validation/fs006-qualified-host-evidence.json').read_text(encoding='utf-8'))
        encoded = json.dumps(data, sort_keys=True, separators=(',', ':'),
                             ensure_ascii=True, allow_nan=False).encode('ascii')
        return (data['functional_set'] == 'FS-006'
                and data['revision'] == '3a136a0f32e8b88a9f239db7a0e8d2c0c0fc333b'
                and hashlib.sha256(encoded).hexdigest() ==
                'bcf45e42efe628408a030c5294b0b0648488dcea3a094658a69d1382bd6beca4')
    except (OSError, ValueError, TypeError, KeyError):
        return False
