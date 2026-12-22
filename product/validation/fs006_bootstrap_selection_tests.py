"""Version-independent Stage 1 selection, using no network or recipe execution."""
from dataclasses import replace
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
from build.selection import SelectionError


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
        self.assertEqual(len(self.calls), 4)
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
        self.assertEqual(newer.configuration.configuration_sha256, inputs.configuration.configuration_sha256)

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
    def test_identity_only_lists_preserve_legacy_operations(self):
        root = Path(__file__).resolve().parents[1] / 'src/build'
        def read(path):
            return yaml.safe_load((root/path).read_text())
        catalog = read('lists/sources.yaml')
        for old, new in (
                ('bootstrap/cross-toolchain/lists/construction.yaml', 'bootstrap/cross-toolchain/lists/dynamic-construction.yaml'),
                ('bootstrap/cross-chroot/lists/construction.yaml', 'bootstrap/cross-chroot/lists/dynamic-construction.yaml'),
                ('lists/native-production.yaml', 'lists/bootstrap-native.yaml')):
            operations = read(old)['operations']
            for operation in operations:
                operation['source'] = catalog['sources'][operation['source']]['package']
                operation['supplements'] = [
                    catalog['supplements'][ref]['package']+'.'+catalog['supplements'][ref]['name']
                    for ref in operation['supplements']]
            self.assertEqual(read(new)['operations'], operations)
        self.assertEqual(read('lists/bootstrap-local.yaml')['versions'],
                         {'filesystem': '1', 'distro-buildroot': '1'})


if __name__ == '__main__':
    unittest.main()
