"""Required FS-007 behavioral evaluations and revision-bound qualification evidence."""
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


def qualified_host_evidence_contract() -> bool:
    """Check the reviewed revision-bound record; do not replay host qualification.

    The canonical digest binds the complete consolidated record. Checks below
    independently exercise its cross-record relations and embedded live bytes.
    Recorded measurements are evidence, not independently observed execution
    by this task; semantic sufficiency remains a review decision.
    """
    import base64
    import hashlib
    import json
    import re

    def sha(data):
        return hashlib.sha256(data).hexdigest()

    revision = 'a61c767c45a94a37c0cd4ec7e84c82682fd3ea6b'
    expected = {
        'initial-validation': 0, 'host-check': 0,
        'stage1a': 0, 'stage1b': 0, 'stage1c': 0,
        'collection-verify': 0, 'builtin-proof-verify': 0,
        'builtin-proof-installed': 0, 'standalone-sed': 0,
        'standalone-verify': 0, 'standalone-installed': 0,
        'sed-binary-compare': 0, 'sed-elf': 0, 'sed-isolated-functional': 0,
        'ordinary-reuse': 0, 'manage-create': 0, 'manage-verify': 0,
        'manage-publish': 0, 'manage-verify-repo': 0, 'manage-install': 0,
        'manage-verify-installed': 0, 'closure-install': 0, 'closure-verify': 0,
        'collection-reuse': 0, 'negative-missing-handoff': 1,
        'negative-missing-artifact': 1, 'negative-arguments': 2,
        'final-validation': 0,
    }
    try:
        data = json.loads((ROOT / 'product/validation/fs007-qualified-host-evidence.json')
                          .read_text(encoding='utf-8'))
        encoded = json.dumps(data, sort_keys=True, separators=(',', ':'),
                             ensure_ascii=True, allow_nan=False).encode('ascii')
        if sha(encoded) != '046d8d4dfdf700f481f2fea154c545f76ac90363f25cae256e7791342cdb01fc':
            return False
        q, s = data['qualification'], data['supplement']
        commands = q['commands']
        if (data['schema_version'] != 1 or data['functional_set'] != 'FS-007'
                or data['revision'] != revision
                or q['bootstrap_completed'] != revision
                or q['post_completed'] != revision or s['completed'] != revision
                or {k: v['exit'] for k, v in commands.items()} != expected
                or s['build']['exit'] != 0 or s['verify']['exit'] != 0):
            return False
        # Required workflow construction counts distinguish collection reuse
        # from the separate independently constructed proof.
        for name, constructed, reused in (
                ('stage1a', 5, 0), ('stage1b', 16, 0), ('stage1c', 20, 0),
                ('standalone-sed', 1, 0), ('collection-reuse', 0, 20)):
            total = constructed + reused
            line = f'Construction: {constructed} constructed, {reused} reused; {total}/{total} operations completed'
            if line not in commands[name]['outcome_lines']:
                return False
        if ('Construction: 1 constructed, 0 reused; 1/1 operations completed'
                not in commands['collection-reuse']['outcome_lines']
                or not any('no new recipe log' in line for line in commands['ordinary-reuse']['outcome_lines'])):
            return False
        for name, item in commands.items():
            # The validation runner and external ELF/cmp/isolated probes are
            # not maintained Build/Manage invocations and have no HMI bound.
            if not (name in ('host-check', 'stage1a', 'stage1b', 'stage1c',
                             'standalone-sed', 'ordinary-reuse', 'collection-reuse',
                             'negative-missing-handoff', 'negative-missing-artifact',
                             'negative-arguments', 'collection-verify', 'builtin-proof-verify',
                             'builtin-proof-installed', 'standalone-verify', 'standalone-installed',
                             'closure-install', 'closure-verify') or name.startswith('manage-')):
                continue
            if not 0 <= item['first_output_seconds'] <= 1:
                return False
            if item['mode'] == 'pty':
                if not (item['ansi_line_clears'] > 0 and item['max_output_gap_seconds'] <= 1):
                    return False
            elif (item['max_output_gap_seconds'] > 5 or item['ansi_line_clears']
                  or item['carriage_returns_without_newline']):
                return False
        for key in ('initial_validation_transcript', 'final_validation_transcript'):
            report = q[key]
            if ('Product Validation: PASS' not in report
                    or [int(x) for x in re.findall(r'Ran (\d+) tests? in', report)][-4:] != [19, 13, 12, 14]):
                return False
        records = q['authoritative_records']
        inventory = q['inventory']
        logs = {k: v for k, v in inventory.items() if k.endswith('.log')}
        if len(inventory) != 158 or len(records) != 45 or len(logs) != 44:
            return False
        if not all(x['mode'] == '0o600' and x['bytes'] >= 0 for x in logs.values()):
            return False
        a = records['bootstrap/stage1a/artifacts/cross-toolchain.json']
        b = records['bootstrap/stage1b/artifacts/cross-chroot.json']
        for meta, stem in ((a, 'bootstrap/stage1a/artifacts/'), (b, 'bootstrap/stage1b/artifacts/')):
            artifact = meta['artifact']
            stored = inventory[stem + artifact['filename']]
            if (meta['build']['revision'] != revision or meta['build']['working_tree_clean'] is not True
                    or meta['selection']['payload']['revision'] != revision
                    or meta['verification']['functional'] != 'passed'
                    or meta['verification']['relocation'] != 'passed'
                    or artifact['sha256'] != stored['sha256']
                    or artifact['size_bytes'] != stored['bytes']):
                return False
        if (b['parent_stage_1a']['sha256'] != a['artifact']['sha256']
                or b['parent_stage_1a']['selection_sha256'] != a['selection']['sha256']
                or b['selection']['sha256'] != a['selection']['sha256']):
            return False
        for suffix in ('native-gcc-functional-verification.json', 'native-gcc-relocation-verification.json'):
            if records['bootstrap/stage1b/verification/' + suffix]['success'] is not True:
                return False
        for name in ('bootstrap/repository/index.json', 'standalone/input-repo/index.json',
                     'reuse-repo/index.json', 'closure-root/.distro/installed.json',
                     'standalone/work/managed-root/.distro/installed.json'):
            if len(records[name]['packages']) != 20:
                return False
        index_digest = inventory['bootstrap/repository/index.json']['sha256']
        if (index_digest != inventory['standalone/input-repo/index.json']['sha256']
                or index_digest != inventory['reuse-repo/index.json']['sha256']
                or q['standalone'].count(index_digest) != 3
                or index_digest not in q['collection_reuse']):
            return False
        # Actual observed live bytes and offsets are retained, not just a PASS flag.
        obs = s['inventory']['observation']
        live = base64.b64decode(s['live_capture_base64'], validate=True)
        log = base64.b64decode(s['retained_log_base64'], validate=True)
        primary = base64.b64decode(s['primary_observation_span_base64'], validate=True)
        if (obs['status'] != 'pass' or obs['elapsed_seconds'] < 15
                or obs['recipe_still_running_at_end'] is not True
                or s['primary_tty'] == s['observer_tty'] or obs['mode'] != '0o600'
                or not live or len(live) != obs['observed_bytes']
                or sha(live) != obs['capture_sha256']
                or live != log[obs['first_offset']:obs['end_offset']]
                or sha(log) != s['inventory']['log']['sha256']
                or len(log) != s['inventory']['log']['bytes']
                or obs['file_bytes_after'] <= obs['file_bytes_before']
                or len(primary) != obs['primary_transcript_bytes_after'] - obs['primary_transcript_bytes_before']
                or b'\n' in primary or primary.count(b'\x1b[2K') < 15
                or any(len(line) > 20 and line in primary for line in live.splitlines())):
            return False
        offset = obs['first_offset']
        last = -1.0
        arrivals = s['observed_arrivals']
        if len(arrivals) != obs['arrival_count']:
            return False
        for arrival in arrivals:
            elapsed = arrival['elapsed_seconds']
            if (arrival['offset'] != offset or arrival['bytes'] <= 0
                    or not last <= elapsed <= obs['elapsed_seconds']):
                return False
            offset += arrival['bytes']
            last = elapsed
        timers = re.findall(rb'RUN Recipe sed \(sed 4\.10\)  (\d\d):(\d\d):(\d\d)', primary)
        seconds = [int(h)*3600 + int(m)*60 + int(v) for h, m, v in timers]
        if (offset != obs['end_offset'] or len(seconds) < 15
                or seconds != sorted(seconds) or seconds[-1] - seconds[0] < 13):
            return False
        sed = records['standalone/output-repo/index.json']['packages']
        proof = s['repository_index']['packages']
        if not (len(sed) == len(proof) == 1 and sed == proof
                and proof[0]['identity'] == {'name': 'sed', 'version': '4.10',
                                             'architecture': 'x86_64', 'revision': 1}
                and proof[0]['artifact']['sha256'] == s['inventory']['package_archive']['sha256']
                and proof[0]['artifact']['size_bytes'] == s['inventory']['package_archive']['bytes']):
            return False
        return True
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        return False
