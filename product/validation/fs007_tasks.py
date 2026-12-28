"""Required FS-007 behavioral evaluations; qualified-host evidence is not yet bound."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


def suite(name: str) -> bool:
    """Exercise actual operational boundaries using the bounded fixture suites.

    Missing, empty, skipped or failing required evaluations are not a pass.
    The canonical dispatcher schedules each shared suite only once even when
    more than one active requirement binds it. These are mechanical checks,
    not the revision-specific qualification evidence required by NR-016.
    """
    sys.path.insert(0, str(ROOT / 'product/src'))
    tests = unittest.defaultTestLoader.loadTestsFromName(f'fs007_{name}_tests')
    result = unittest.TextTestRunner(verbosity=1, buffer=True).run(tests)
    return result.testsRun > 0 and not result.skipped and result.wasSuccessful()
