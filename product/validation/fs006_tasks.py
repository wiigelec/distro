"""Exact mechanical task coverage for FS-006 and recorded qualification evidence."""
from pathlib import Path
import json
import re
import unittest
import sys

ROOT = Path(__file__).resolve().parents[2]
BINDINGS = {
    'FS-006-NR-001': ('fs006-discovery', 'fs006-cli'),
    'FS-006-NR-002': ('fs006-discovery', 'fs006-catalog'),
    'FS-006-NR-003': ('fs006-verification', 'fs006-catalog', 'fs006-cli'),
    'FS-006-NR-004': ('fs006-selection', 'fs006-catalog', 'fs006-cli'),
    'FS-006-NR-005': ('fs006-handoff', 'fs006-cli'),
    'FS-006-NR-006': ('fs006-selection', 'fs006-handoff', 'fs006-cli', 'fs006-qualified-host-evidence'),
    'FS-006-NR-008': ('fs006-discovery', 'fs006-verification', 'fs006-catalog', 'fs006-selection', 'fs006-handoff', 'fs006-qualified-host-evidence'),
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
    if not SUPERSEDED <= inactive or 'FS-006-NR-008' in inactive:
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


def qualified_host_evidence_contract():
    """Evaluate the retained historical record; do not replay host construction."""
    import hashlib
    import yaml

    def digest(value, size=64):
        return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{%d}' % size, value) is not None

    try:
        data = json.loads((ROOT/'product/validation/fs006-qualified-host-evidence.json').read_text(encoding='utf-8'))
        revision = '3a136a0f32e8b88a9f239db7a0e8d2c0c0fc333b'
        a, b = data['stage1a'], data['stage1b']
        selection = a['selection']
        payload = selection['payload']
        catalog = payload['catalog']
        sources, supplements = catalog['sources'], catalog['supplements']
        local, upstream = payload['local'], payload['upstream']
        encoded = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                             allow_nan=False).encode('ascii')
        if not (data['functional_set'] == 'FS-006'
                and data['revision'] == payload['revision'] == revision
                and data['git_status'] == ''
                and data['frozen_selection_identical'] is True
                and hashlib.sha256(encoded).hexdigest() == selection['sha256']
                and payload['configuration_sha256'] and all(digest(sha) for sha in payload['configuration_sha256'].values())
                and b['parent_stage_1a']['sha256'] == a['artifact']['sha256']
                and b['parent_stage_1a']['selection_sha256'] == selection['sha256']
                and b['verification']['elf_dependencies'] == 'passed'):
            return False
        digests = data['artifact_digests']
        for stage, record, count in (('stage1a', a, 5), ('stage1b', b, 16)):
            if not (record['schema_version'] == 2
                    and record['build']['revision'] == revision
                    and record['build']['working_tree_clean'] is True
                    and record['verification']['functional'] == record['verification']['relocation'] == 'passed'
                    and len(record['sources']) == count
                    and digests[stage+'/artifacts/'+record['artifact']['filename']] == record['artifact']['sha256']):
                return False
            for step in record['sources']:
                pin = sources[step['package']]
                if (step['version'], step['sha256']) != (pin['version'], pin['checksum']):
                    return False
                for supplement in step['supplements']:
                    pin = supplements[step['package']+'.'+supplement['package']]
                    if (supplement['version'], supplement['sha256']) != (pin['version'], pin['checksum']):
                        return False
        if not (len(sources) == 20 and len(supplements) == 3
                and set(local) == {'filesystem', 'distro-buildroot'}
                and set(upstream) == (set(sources)-set(local)) | set(supplements)):
            return False
        for name, record in local.items():
            if not (record['revision'] == revision and record['version'] == sources[name]['version']
                    and record['paths'] and all(path and digest(sha) for path, sha in record['paths'])):
                return False
        for name, record in upstream.items():
            pin = (sources | supplements)[name]
            proof = record['verification']
            if not (record['observation']['installed']['full_version']
                    and record['observation']['upstream_version'] == proof['version'] == pin['version']
                    and proof['sha256'] == pin['checksum'] and digest(proof['sha256'])
                    and proof['archive_bytes'] > 0 and digest(proof['evidence_sha256'])
                    and all(proof[k].startswith('https://') for k in (
                        'archive_url', 'archive_final_url', 'evidence_url', 'evidence_final_url'))):
                return False
            if proof['method'] == 'openpgp':
                sig = proof['signature']
                if not (record['certificate_acquisition'] and sig['trust_basis']
                        and re.fullmatch('[0-9A-F]{40}', sig['primary'])
                        and re.fullmatch('[0-9A-F]{40}', sig['signer'])
                        and digest(sig['key_sha256'])):
                    return False
            elif proof['method'] == 'sha512-list':
                if not digest(proof['expected_digest'], 128):
                    return False
            elif proof['method'] == 'sha256-html-table':
                if proof['expected_digest'] != proof['sha256']:
                    return False
            else:
                return False
        native, independent = data['native_repository'], data['independent_sed_repository']
        packages = native['packages']
        names = {p['identity']['name'] for p in packages}
        if not (len(packages) == 20 and names == set(sources)
                and native['index_sha256'] == digests['repository/index.json']):
            return False
        for package in packages:
            ident, artifact = package['identity'], package['artifact']
            if not (ident['architecture'] == 'x86_64' and ident['revision'] == 1
                    and ident['version'] == sources[ident['name']]['version']
                    and digests['repository/artifacts/'+artifact['filename']] == artifact['sha256']
                    and artifact['size_bytes'] > 0):
                return False
            if any(rel['name'] not in names or sources[rel['name']]['version'] != rel['version']
                   for rel in package['relationships']):
                return False
            if ident['name'] == 'distro-buildroot' and (len(package['relationships']) != 19
                    or {rel['name'] for rel in package['relationships']} != names - {'distro-buildroot'}):
                return False
        general = data['general_selection']
        operations = yaml.safe_load(general['operations.yaml'])['operations']
        if not (yaml.safe_load(general['sources.yaml']) == catalog
                and len(operations) == 20 and {op['source'] for op in operations} == names):
            return False
        for stage, count in (('stage1a', 5), ('stage1b', 16), ('stage1c', 21)):
            log = data['logs'][stage]
            if not (log['sha256'] == digests[stage+'.log']
                    and sum('Operation complete' in m for m in log['messages']) == count):
                return False
        if not any('[distro-buildroot] PASS:' in m for m in data['logs']['stage1c']['messages']):
            return False
        standalone = data['standalone_production']
        output = data['representative_output']
        sed, = independent['packages']
        native_sed, = [p for p in packages if p['identity']['name'] == 'sed']
        fixture = data['fixture_review']
        return (
            sed['identity'] == native_sed['identity'] and sed['relationships'] == native_sed['relationships']
            and standalone['revision'] == revision
            and all(standalone[k] is True for k in ('clean_sparse_checkout', 'bootstrap_configuration_excluded',
                                                   'original_workspace_withheld', 'original_workspace_restored'))
            and standalone['input_index_before_sha256'] == standalone['input_index_after_sha256'] == native['index_sha256']
            and standalone['output_index_sha256'] == independent['index_sha256']
            and independent['index_sha256'] == digests['stage1c/fs004-proof-publish-75wufyiz/index.json']
            and sed['artifact']['sha256'] == digests['stage1c/fs004-proof-publish-75wufyiz/artifacts/'+sed['artifact']['filename']]
            and data['installed_state_sha256'] == digests['stage1c/fs004-proof-work-8xg_mpf4/managed-root/.distro/installed.json']
            and standalone['artifact_sha256'] == sed['artifact']['sha256']
            and digest(standalone['build_log_sha256'])
            and digest(data['installed_state_sha256'])
            and standalone['controller_pass_marker'] == 'PASS: Standalone production'
            and standalone['verified_installed_packages'] == output['verified_installed_packages'] == 20
            and output['artifact'] == sed['artifact']['filename']
            and digest(output['staged_sha256']) and output['staged_sha256'] == output['published_sha256']
            and all(output[k] is True for k in ('cmp_passed', 'isolated_readonly_root',
                                               'staged_functional_passed', 'published_functional_passed'))
            and output['elf_class'] == 'ELF64' and output['machine'] == 'x86-64'
            and output['interpreter'] == '/lib64/ld-linux-x86-64.so.2'
            and output['needed'] == ['libc.so.6'] and output['resolved_libc'] == '/lib64/libc.so.6'
            and fixture['tests_run'] == fixture['passed'] + fixture['skipped'] == 48
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError, yaml.YAMLError):
        return False
