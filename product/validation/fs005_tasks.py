"""FS-005 exact mechanical evaluation correspondence.

Functional qualified-host evidence is not inferred from fixture success.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _report_digest(value) -> str:
    return hashlib.sha256((json.dumps(value, indent=2, sort_keys=True) + '\n').encode()).hexdigest()


def _sha(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def _evidence_contract(data) -> bool:
    """Check recorded results and correspondence, not execute historical builds."""
    revision = 'facdaa415dcc3cb3d3fb627a2b3372bc36a5792c'
    if data['schema_version'] != 1 or data['functional_set'] != 'FS-005' or data['source_revision'] != revision:
        return False
    h = data['original_result']
    recovery = data['recovery']
    if (h['source_revision'] != revision or h['status'] != 'failed'
            or h['errors'] != ['RuntimeError: checkout not clean']
            or recovery['original_final_guard_passed'] is not False
            or not all(recovery[k] is True for k in ('initial_checkout_guard_passed', 'tracked_diff_empty',
                'staged_diff_empty', 'post_cleanup_checkout_clean', 'post_revalidation_checkout_clean'))
            or any(recovery[k] != revision for k in ('observed_head_before_cleanup', 'post_cleanup_head', 'post_revalidation_head'))
            or recovery['revalidation_output'][-1] != 'Product Validation: PASS'
            or recovery['post_audit_integrity_output'] != ['[manage] Verified 20 repository package(s)',
                '[manage] Verified 20 installed package(s)', '[manage] Verified 1 repository package(s)']):
        return False
    positives = set(['cross-chroot', 'cross-toolchain', 'extract-sed', 'final-repository-verification', 'final-validation', 'host-observations', 'host-preflight', 'independence-preflight', 'initial-validation', 'install-closure', 'native-collection', 'ordinary-artifact-verification', 'ordinary-production', 'ordinary-provider-verification', 'ordinary-repository-verification', 'repository-verification', 'sed-elf', 'sed-functional', 'verify-closure'])
    negatives = {'reject-occupied', 'reject-unknown', 'reject-missing', 'reject-corrupt', 'reject-overlap'}
    commands = h['commands']
    if set(commands) != positives | negatives:
        return False
    for name, cmd in commands.items():
        expected = int(name in negatives)
        if (cmd['exit_status'] != expected or cmd['expected_exit_status'] != expected
                or not cmd['argv'] or not _sha(cmd['log_sha256']) or cmd['wall_seconds'] < 0):
            return False
    qualification = h['host']['observations']['qualification']
    if (qualification['system'] != 'Linux' or qualification['machine'] != 'x86_64'
            or not qualification['tools'] or h['host']['observations']['jobs'] <= 0):
        return False
    a = h['handoffs']['cross-toolchain']['metadata']
    b = h['handoffs']['cross-chroot']['metadata']
    for name, metadata, stage in (('cross-toolchain', a, '1A'), ('cross-chroot', b, '1B')):
        if (metadata['artifact']['stage'] != stage or metadata['artifact']['type'] != name
                or metadata['artifact']['filename'] != name + '.tar.xz'
                or not _sha(metadata['artifact']['sha256']) or metadata['artifact']['size_bytes'] <= 0
                or not _sha(h['handoffs'][name]['metadata_sha256'])
                or metadata['build']['revision'] != revision or metadata['build']['working_tree_clean'] is not False
                or metadata['verification']['functional'] != 'passed' or metadata['verification']['relocation'] != 'passed'
                or not metadata['sources'] or len({s['step'] for s in metadata['sources']}) != len(metadata['sources'])):
            return False
        for source in metadata['sources']:
            if not _sha(source['sha256']) or any(not _sha(s['sha256']) for s in source['supplements']):
                return False
    if (b['parent_stage_1a']['sha256'] != a['artifact']['sha256']
            or b['parent_stage_1a']['filename'] != a['artifact']['filename']
            or b['verification']['elf_dependencies'] != 'passed' or not _sha(b['verification']['dependency_graph_sha256'])):
        return False
    native = h['native_collection']
    packages = native['packages']
    by_name = {p['identity']['name']: p for p in packages}
    if len(packages) != 20 or len(by_name) != 20 or native['reuse_count'] != 0:
        return False
    meta = by_name['distro-buildroot']
    if (meta['path_count'] != 0 or meta['path_inventory_sha256'] != _digest([])
            or len(meta['relationships']) != 19 or {r['name']: r['version'] for r in meta['relationships']}
            != {n: p['identity']['version'] for n, p in by_name.items() if n != 'distro-buildroot'}):
        return False
    files = native['input_files']
    if len(files) != 21 or not _sha(files['index.json']):
        return False
    for name, package in by_name.items():
        ident = package['identity']
        artifact = package['artifact']
        if (ident['architecture'] != 'x86_64' or ident['revision'] != 1
                or artifact['filename'] != f"{name}-{ident['version']}-x86_64-r1.tar.xz"
                or not _sha(artifact['sha256']) or artifact['size_bytes'] <= 0
                or files['artifacts/' + artifact['filename']] != artifact['sha256']
                or not _sha(package['path_inventory_sha256'])
                or (name != 'distro-buildroot' and package['path_count'] <= 0)
                or any(r['version'] != by_name[r['name']]['identity']['version'] for r in package['relationships'])):
            return False
    ordinary = h['ordinary_production']
    sed = ordinary['record']
    if (ordinary['input_preserved'] is not True or sed['identity'] != by_name['sed']['identity']
            or sed['relationships'] != by_name['sed']['relationships'] or sed['path_count'] <= 0
            or not _sha(sed['path_inventory_sha256']) or not _sha(sed['artifact']['sha256'])
            or len(ordinary['output_files']) != 2 or not _sha(ordinary['output_files']['index.json'])
            or ordinary['output_files']['artifacts/' + sed['artifact']['filename']] != sed['artifact']['sha256']
            or commands['sed-functional']['log_sha256'] != hashlib.sha256(b'beta\n').hexdigest()):
        return False
    hidden = ordinary['hidden_paths']
    argv = commands['ordinary-production']['argv']
    if (len(hidden) != 4 or set(hidden[:3]) != {h['workspace'] + '/' + n for n in ('cross-toolchain','cross-chroot','native')}
            or not hidden[3].endswith('/product/src/build/bootstrap') or argv[0] != 'bwrap'
            or any(argv.count('--tmpfs') != 4 or not any(argv[i:i+2] == ['--tmpfs', p] for i in range(len(argv))) for p in hidden)
            or '--package' not in argv or argv[argv.index('--package')+1] != 'sed'):
        return False
    audits = data['elf_audit']
    prior, current = audits['original'], audits['corrected']
    if (prior['source_revision'] != revision or current['source_revision'] != revision
            or prior['root'] != current['root'] or current['root'] != h['workspace'] + '/verified-installed'
            or prior['success'] is not False or prior['failure_count'] != len(prior['errors']) or prior['failure_count'] != 54
            or current['success'] is not True or current['failure_count'] != 0 or current['errors'] != []
            or current['previous_audit_success'] is not False or current['host_userspace_mounted'] is not False
            or not all(current[k] is True for k in ('previous_inventory_preserved','target_root_read_only','clean_environment','candidate_revision_verified','checkout_clean'))
            or current['method'] != 'isolated target glibc loader --list'
            or _report_digest(prior) != audits['original_report_sha256'] or _report_digest(current) != audits['corrected_report_sha256']
            or current['previous_audit_sha256'] != audits['original_report_sha256']
            or any(_digest(audit['objects']) != audit['dependency_graph_sha256'] for audit in (prior,current))):
        return False
    failed = {r['path'] for r in prior['errors']}
    if len(failed) != 54 or any(r['error'] != 'unsupported DT_RPATH in ' + r['path'] for r in prior['errors']):
        return False
    objects = current['objects']
    if (set(prior['objects']) & failed or set(prior['objects']) | failed != set(objects)
            or len(objects) != current['files_checked'] or current['files_checked'] != prior['files_checked']):
        return False
    dynamic = sum(bool(o['needed']) for o in objects.values())
    relocatable = sum(o['elf_type'] == 'REL' for o in objects.values())
    rpath = {p for p,o in objects.items() if any(t[0] == 'RPATH' for t in o['search_paths'])}
    invoked = 0
    for obj in objects.values():
        if obj['loader_invoked'] is not bool(obj['needed'] or obj['interpreter']):
            return False
        if obj['loader_invoked']:
            invoked += 1
            if (obj['exit_status'] != 0 or not obj['stdout']
                    or re.search(r'not found|cannot open shared object', obj['stdout'] + obj['stderr'], re.I)):
                return False
    return (len(objects) == 618 and dynamic == current['dynamic_closure_verified'] == 592
            and len(objects) - dynamic == current['no_dt_needed'] == 26
            and relocatable == current['relocatable_objects'] == 23
            and rpath == failed and len(rpath) == current['rpath_objects_verified'] == 54
            and invoked == current['loader_invocations'] == 592
            and _sha(data['original_result_sha256']))


def qualified_host_evidence_contract() -> bool:
    """Require immutable recorded evidence and continued tested-source correspondence."""
    try:
        raw = (ROOT / 'product/validation/fs005-qualified-host-evidence.json').read_bytes()
        if hashlib.sha256(raw).hexdigest() != 'bef506e90d5404bce8a68cacec57716b24134d3cc1d86cc95f69e2b9fc1ac145':
            return False
        data = json.loads(raw)
        if not _evidence_contract(data):
            return False
        return _tested_source_correspondence(data['source_revision'],
                                             data['original_result']['configuration_sha256'])
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        return False


# SR-001: The tested revision still included two superseded, unconsumed
# selection lists. Permit only their removal and one catalog comment change.
# All authoritative selections and execution code must remain byte-identical.
# Historical evidence and its tested revision are not rewritten.
_LEGACY_LISTS = (
    'product/src/build/bootstrap/cross-toolchain/lists/cross-toolchain.yaml',
    'product/src/build/bootstrap/cross-chroot/lists/cross-chroot.yaml',
)
_CATALOG = 'product/src/build/lists/sources.yaml'
_OLD_HEADER = b'# Shared exact source pins; legacy consumers remain until migration.\n'
_NEW_HEADER = b'# Shared exact source pins referenced by maintained construction lists.\n'


def _tested_source_correspondence(revision, observed) -> bool:
    """Prove the bounded SR-001 cleanup preserves tested execution inputs."""
    def git(*args):
        return subprocess.run(['git', '-C', str(ROOT), *args],
                              capture_output=True, timeout=30)

    def digest(content):
        return hashlib.sha256(content).hexdigest()

    # Refuse every tracked execution change except the three exact cleanup paths.
    scopes = ('product/src', 'product/scripts/build', 'product/scripts/manage')
    exclusions = tuple(':(exclude,literal)' + p for p in (*_LEGACY_LISTS, _CATALOG))
    if git('diff', '--quiet', revision, '--', *scopes, *exclusions).returncode != 0:
        return False

    # Both legacy files must actually be absent, and must be the historical
    # files recorded by the host run, not different untested inputs.
    for name in _LEGACY_LISTS:
        path = ROOT / name
        if path.exists() or path.is_symlink():
            return False
        old = git('show', revision + ':' + name)
        if old.returncode != 0 or digest(old.stdout) != observed[name]:
            return False

    # Scan maintained executable/configuration sources, not historical evidence
    # or this guard's own literal declarations. A reference or scan error fails.
    scan = git('grep', '-n', '-F', '-e', 'cross-toolchain.yaml', '-e', 'cross-chroot.yaml',
               '--', 'product/src', 'product/scripts', 'scripts', 'repo/scripts',
               ':(glob)product/validation/**/*.py', ':(glob)repo/validation/**/*.py',
               ':(exclude,literal)product/validation/fs005_tasks.py')
    if scan.returncode != 1 or scan.stdout or scan.stderr:
        return False

    # Every remaining YAML path must match the tested inventory, modulo the
    # two deleted files. Reverse exactly the single comment edit for comparison.
    paths = {p.relative_to(ROOT).as_posix(): p for p in (ROOT / 'product/src/build').rglob('*.yaml')}
    if set(paths) != set(observed) - set(_LEGACY_LISTS) or _CATALOG not in paths:
        return False
    for name, path in paths.items():
        if not path.is_file() or path.is_symlink():
            return False
        content = path.read_bytes()
        if name == _CATALOG:
            if not content.startswith(_NEW_HEADER):
                return False
            content = _OLD_HEADER + content[len(_NEW_HEADER):]
        if digest(content) != observed[name]:
            return False
    # Ensure the excluded catalog did not also change Git's file mode.
    mode = git('diff', '--summary', revision, '--', _CATALOG)
    return mode.returncode == 0 and not mode.stdout and not mode.stderr
