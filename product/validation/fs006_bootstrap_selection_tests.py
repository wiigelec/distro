"""Version-independent Stage 1 selection, using no network or recipe execution."""
from dataclasses import replace
from copy import deepcopy
import json
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from build.bootstrap.arch_discovery import parse_installed_inventory
from build.bootstrap.selection import (
    bind_bootstrap_operations, load_bootstrap_configuration, resolve_bootstrap_inputs,
)
from build.selection import SelectionError, load_manifests
from build.configuration import SourcePin
from build.bootstrap.frozen_selection import (
    freeze_bootstrap_selection, restore_bootstrap_selection, selection_sha256, _signature, _upstream,
)


class Response(io.BytesIO):
    def __init__(self, data, url):
        super().__init__(data)
        self.url = url

    def geturl(self):
        return self.url


class BootstrapSelectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repository = Path(tmp.name) / 'repo'
        self.repository.mkdir()
        self.root = self.repository / 'product/src/build'
        self.cache = Path(tmp.name) / 'cache'
        self.store = Path(tmp.name) / 'certificates'
        self.cache.mkdir()
        self.store.mkdir()

        def write(path, body):
            path = self.root / path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body)

        upstream = {
            'url': 'https://example.org/demo-{version}.tar.xz',
            'verification': 'sha256',
            'discovery': {'host_package': 'host-demo',
                          'normalization': [{'pattern': r'([0-9]+)\.([0-9]+)', 'release': '{1}.{2}'}],
                          'verification': {'method': 'sha256-list', 'evidence_url': 'https://example.org/checksums'}},
        }
        extra = {**upstream, 'url': 'https://example.org/extra-{version}.tar.xz',
                 'discovery': {**upstream['discovery'], 'host_package': 'host-extra'}}
        write('packages/demo.yaml', yaml.safe_dump({
            'name': 'demo', 'source': upstream, 'supplements': {'extra': extra}}))
        write('packages/local.yaml', yaml.safe_dump({
            'name': 'local', 'source': {'kind': 'local', 'paths': ['payload']}}))
        (self.repository / 'payload').write_text('Distro local payload')
        for stage in ('cross-toolchain', 'cross-chroot'):
            context = 'bootstrap/'+stage
            recipe = context+'/recipes/demo.sh'
            write(recipe, '#!/bin/bash\n')
            operations = [{'id': stage, 'source': 'demo', 'recipe': recipe,
                           'supplements': ['demo.extra'] if stage == 'cross-toolchain' else []}]
            write(context+'/lists/dynamic-construction.yaml',
                  yaml.safe_dump({'schema_version': 1, 'operations': operations}))
        operations = []
        for name in ('demo', 'local'):
            recipe = 'recipes/'+name+'.sh'
            write(recipe, '#!/bin/bash\n')
            operations.append({'id': name, 'source': name, 'recipe': recipe,
                               'supplements': ['demo.extra'] if name == 'demo' else [],
                               'identity': {'architecture': 'x86_64', 'revision': 1},
                               'payload_policy': 'required'})
        write('lists/bootstrap-native.yaml', yaml.safe_dump({'schema_version': 1, 'operations': operations}))
        write('lists/bootstrap-local.yaml', "schema_version: 1\nversions: {local: '7'}\n")
        self.git('init', '-q')
        self.revision = self.commit()
        self.version = '1.2'
        self.calls = []

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repository), *args], text=True).strip()

    def commit(self):
        self.git('add', '.')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 'commit', '-qm', 'fixture')
        return self.git('rev-parse', 'HEAD')

    def fetch(self, url, timeout):
        self.calls.append(url)
        archives = {f'demo-{self.version}.tar.xz': self.version.encode(), 'extra-3.4.tar.xz': b'extra'}
        if url == 'https://example.org/checksums':
            body = ''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n'
                           for name, data in archives.items()).encode()
        else:
            body = archives[url.rsplit('/', 1)[-1]]
        return Response(body, url)

    def resolve(self):
        inventory = parse_installed_inventory(f'host-demo {self.version}-1\nhost-extra 3.4-1\n')
        with patch('build.bootstrap.selection.read_installed_inventory', return_value=inventory) as read, \
                patch('build.sources.urlopen', side_effect=self.fetch):
            result = resolve_bootstrap_inputs(self.repository, self.revision, cache=self.cache,
                                              certificates=self.store)
        read.assert_called_once_with()
        return result

    def test_union_and_rebind_without_observation(self):
        inputs = self.resolve()
        catalog = inputs.resolved.catalog
        self.assertEqual(set(catalog.sources), {'demo', 'local'})
        self.assertEqual(set(catalog.supplements), {'demo.extra'})
        self.assertEqual(inputs.operations['1C'][1].source.version, '7')
        for stage in ('1A', '1B', '1C'):
            self.assertIs(inputs.operations[stage][0].source, catalog.sources['demo'])
        self.assertEqual(inputs.operations['1B'][0].supplements, ())
        self.assertIs(inputs.operations['1A'][0].supplements[0], catalog.supplements['demo.extra'])
        self.assertEqual(inputs.operations['1C'][0].output.revision, 1)
        self.assertIn('product/src/build/recipes/demo.sh', inputs.configuration.configuration_sha256)
        self.version = '8.9'
        with patch('build.bootstrap.selection.read_installed_inventory', side_effect=AssertionError('no re-observation')), \
                patch('build.sources.urlopen', side_effect=AssertionError('no acquisition')):
            rebound = bind_bootstrap_operations(inputs.configuration, catalog)
            self.assertEqual(rebound['1B'][0].source.version, '1.2')
        newer = self.resolve()
        self.assertEqual(newer.operations['1A'][0].source.version, '8.9')
        self.assertEqual(newer.operations['1A'][0].source.checksum, hashlib.sha256(b'8.9').hexdigest())
        self.assertEqual(newer.configuration.configuration_sha256, inputs.configuration.configuration_sha256)

    def test_freeze_restore_without_discovery_or_cache(self):
        result = self.resolve()
        with self.assertRaisesRegex(SelectionError, 'differs from resolved construction operations'):
            freeze_bootstrap_selection(replace(result, operations={}), self.repository)
        record = freeze_bootstrap_selection(result, self.repository)
        self.assertEqual(record['sha256'], selection_sha256(record['payload']))
        record = json.loads(json.dumps(record))
        for archive in self.cache.iterdir():
            archive.unlink()
        self.version = '8.9'
        with patch('build.bootstrap.selection.read_installed_inventory', side_effect=AssertionError('no observation')), \
                patch('build.sources.urlopen', side_effect=AssertionError('no acquisition')):
            restored = restore_bootstrap_selection(record, self.repository, self.revision)
        self.assertEqual(restored.catalog, result.resolved.catalog)
        self.assertEqual(restored.operations, result.operations)
        self.assertEqual(restored.sha256, record['sha256'])

    def test_frozen_tampering_and_policy_mismatches(self):
        inputs = self.resolve()
        original = freeze_bootstrap_selection(inputs, self.repository)
        record = deepcopy(original)
        record['payload']['catalog']['sources']['demo']['version'] = '8.9'
        with self.assertRaisesRegex(SelectionError, 'digest mismatch'):
            restore_bootstrap_selection(record, self.repository, self.revision)
        # Even a recalculated digest cannot authorize inconsistent selections.
        changes = (
            lambda p: p['catalog']['sources']['demo'].update(version='8.9'),
            lambda p: p['upstream'].pop('demo.extra'),
            lambda p: p['upstream']['demo']['verification'].update(expected_digest='f'*64),
            lambda p: p['upstream']['demo']['verification'].update(evidence_final_url='https://other.example/checksums'),
            lambda p: p['upstream']['demo']['observation']['installed'].update(pkgrel='9'),
            lambda p: p['local']['local'].update(paths=[]),
            lambda p: p['configuration_sha256'].clear(),
            lambda p: p['catalog']['sources']['demo'].update(checksum=p['catalog']['sources']['demo']['checksum'].upper()),
        )
        for change in changes:
            with self.subTest(change=change), patch(
                    'build.bootstrap.frozen_selection.load_bootstrap_configuration',
                    return_value=inputs.configuration):
                record = deepcopy(original)
                change(record['payload'])
                record['sha256'] = selection_sha256(record['payload'])
                with self.assertRaises(SelectionError):
                    restore_bootstrap_selection(record, self.repository, self.revision)
        record = deepcopy(original)
        record['schema_version'] = 2
        with self.assertRaises(SelectionError):
            restore_bootstrap_selection(record, self.repository, self.revision)
        (self.root/'recipes/demo.sh').write_text('changed')
        with self.assertRaises(SelectionError):
            restore_bootstrap_selection(original, self.repository, self.revision)
        revision = self.commit()
        with self.assertRaisesRegex(SelectionError, 'revision mismatch'):
            restore_bootstrap_selection(original, self.repository, revision)

    def test_incomplete_and_conflicting_catalog_rejected(self):
        inputs = self.resolve()
        catalog = inputs.resolved.catalog
        for modified in (
                replace(catalog, supplements={}),
                replace(catalog, sources={**catalog.sources, 'demo': replace(catalog.sources['demo'], checksum='bad')}),
                replace(catalog, sources={**catalog.sources, 'demo': replace(catalog.sources['demo'], package='local')}),
                replace(catalog, sources={**catalog.sources, 'local': replace(catalog.sources['local'], version='8')})):
            with self.assertRaises(SelectionError):
                bind_bootstrap_operations(inputs.configuration, modified)

    def test_changed_recipe_and_bad_identity_before_discovery(self):
        (self.root/'recipes/demo.sh').write_text('changed')
        with patch('build.bootstrap.selection.read_installed_inventory', side_effect=AssertionError('no observation')):
            with self.assertRaisesRegex(SelectionError, 'uncommitted local source'):
                resolve_bootstrap_inputs(self.repository, self.revision, cache=self.cache, certificates=self.store)
        path = self.root/'lists/bootstrap-native.yaml'
        path.write_text(path.read_text().replace('source: demo\n', 'source: demo-1.2\n'))
        self.revision = self.commit()
        with self.assertRaisesRegex(SelectionError, 'unknown Bootstrap package reference'):
            load_bootstrap_configuration(self.repository, self.revision)


class MaintainedListTests(unittest.TestCase):
    def test_frozen_legacy_signature_consistency(self):
        root = Path(__file__).resolve().parents[1] / 'src/build'
        policy = load_manifests(root/'packages')['tar'].source.discovery.verification
        fp = policy.primary_fingerprint
        proof = {'primary': fp, 'signer': fp, 'digest': 'sha1',
                 'asserted_time': 1689664619, 'signer_created': 1013006457,
                 'primary_created': 1013006457, 'signer_expires': None,
                 'primary_expires': None, 'exceptions': ['legacy-sha1'],
                 'key_sha256': 'a'*64, 'trust_basis': policy.trust_basis}
        _signature(proof, policy, 1797958691)
        for changed in ({'primary': 'B'*40}, {'exceptions': []},
                        {'trust_basis': 'other'}, {'signer_expires': 100},
                        {'digest': 'md5'}, {'key_sha256': 'bad'}):
            with self.subTest(changed=changed), self.assertRaises(SelectionError):
                _signature({**proof, **changed}, policy, 1797958691)
        with self.assertRaises(SelectionError):
            _signature(proof, replace(policy, allow_sha1=False), 1797958691)
        # Synthetic shape fixture based on the configured Tar policy. No
        # claim of live signature or archive verification is made here.
        source = load_manifests(root/'packages')['tar'].source
        pin = SourcePin('tar', '1.35', 'b'*64)
        url = source.archive_url(pin.version)
        record = {
            'observation': {'installed': {'name': 'tar', 'full_version': '1.35-5',
                                           'epoch': None, 'pkgver': '1.35', 'pkgrel': '5'},
                            'upstream_version': '1.35'},
            'verification': {'version': '1.35', 'archive_url': url, 'archive_final_url': url,
                             'archive_bytes': 123, 'sha256': pin.checksum, 'evidence_url': url+'.sig',
                             'evidence_final_url': url+'.sig', 'evidence_sha256': 'c'*64,
                             'method': 'openpgp', 'expected_digest': None, 'signature': proof,
                             'lookup_evidence': []},
            'certificate_acquisition': [
                [policy.baseline_url, 'https://mirror.example/gnu-keyring.gpg', 123, 'd'*64],
                [policy.refresh_urls[0], policy.refresh_urls[0], 123, 'e'*64]],
        }
        _upstream('tar', pin, source, record, 1797958691, {})
        for altered in ('certificate', 'signature'):
            bad = deepcopy(record)
            if altered == 'certificate':
                bad['certificate_acquisition'][1][1] = 'https://other.example/key'
            else:
                bad['verification']['signature']['exceptions'] = []
            with self.assertRaises(SelectionError):
                _upstream('tar', pin, source, bad, 1797958691, {})

    def test_maintained_bootstrap_configuration(self):
        root = Path(__file__).resolve().parents[1] / 'src/build'
        def read(path):
            return yaml.safe_load((root/path).read_text())
        from build.configuration import load_operation_templates
        from build.bootstrap.selection import _STAGE_LISTS
        manifests = load_manifests(root/'packages')
        selected = set()
        for stage, path, context, publishable in _STAGE_LISTS:
            operations = load_operation_templates(root/path, root, publishable=publishable)
            for op in operations:
                self.assertIn(op.source, manifests)
                self.assertTrue(op.recipe.is_relative_to(root/context))
                self.assertTrue(all(ref.startswith(op.source+'.') and
                                    ref[len(op.source)+1:] in manifests[op.source].supplements
                                    for ref in op.supplements))
                if manifests[op.source].source.kind == 'upstream':
                    policy = manifests[op.source].source.discovery
                    self.assertIsNotNone(policy)
                    self.assertFalse(policy.verification.authorization_pending)
                for ref in op.supplements:
                    policy = manifests[op.source].supplements[ref[len(op.source)+1:]].discovery
                    self.assertIsNotNone(policy)
                    self.assertFalse(policy.verification.authorization_pending)
            if stage == '1C':
                native = [op.source for op in operations]
                self.assertEqual(len(native), len(set(native)))
                self.assertTrue(selected <= set(native))
                selected.update(native)
            else:
                selected.update(op.source for op in operations)
        local = {name for name in selected if manifests[name].source.kind == 'local'}
        self.assertEqual(set(read('lists/bootstrap-local.yaml')['versions']), local)



if __name__ == '__main__':
    unittest.main()
