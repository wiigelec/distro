"""Standalone exact Bootstrap catalog resolution fixtures; no recipe execution."""
from dataclasses import replace
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from build.bootstrap.arch_discovery import parse_installed_inventory
from build.bootstrap.source_catalog import SourceRequirement, resolve_catalog
from build.configuration import load_operations
from build.discovery import load_discovery_policy
from build.selection import Manifest, SelectionError, Source

FP = 'A' * 40


def external(host, method='sha256-list', **kwargs):
    verification = dict(method=method, evidence_url=f'https://example.org/{host}/checksums')
    if method == 'openpgp':
        verification.update(primary_fingerprint=FP, trust_basis='synthetic fixture')
    verification.update(kwargs)
    policy = load_discovery_policy(dict(host_package=host, normalization=[
        dict(pattern=r'([0-9]+)\.([0-9]+)', release='{1}.{2}')], verification=verification))
    return Source(f'https://example.org/{host}-{{version}}.tar.xz', 'sha256', discovery=policy)


def manifest(name, source, supplements=None):
    return Manifest(name, source, (), (), supplements or {})


class Response(io.BytesIO):
    def __init__(self, data, url):
        super().__init__(data)
        self.url = url

    def geturl(self):
        return self.url


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cache = self.root / 'cache'
        self.certificates = self.root / 'certificates'
        self.cache.mkdir()
        self.certificates.mkdir()
        self.repository = self.root / 'repository'
        self.repository.mkdir()
        def git(*args):
            return subprocess.check_output(['git', '-C', str(self.repository), *args])
        git('init', '-q')
        (self.repository / 'payload').write_bytes(b'local payload')
        git('add', 'payload')
        git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
            'commit', '-qm', 'local package fixture')
        self.revision = git('rev-parse', 'HEAD').decode().strip()
        self.manifests = {
            'demo': manifest('demo', external('host-demo'), {'extra': external('host-extra')}),
            'local': manifest('local', Source('', 'git-tree', 'local', ('payload',))),
            'unused': manifest('unused', external('unused')),
        }
        self.requests = [SourceRequirement('demo', ('extra',)),
                         SourceRequirement('demo'), SourceRequirement('local')]
        self.inventory = parse_installed_inventory('host-demo 3:1.2-5\nhost-extra 4.5-1\n')
        self.calls = []
        self.archives = {'host-demo': ('1.2', b'demo bytes'), 'host-extra': ('4.5', b'extra bytes')}

    def resolve(self, **kwargs):
        args = dict(requests=self.requests, manifests=self.manifests, inventory=self.inventory,
                    local_versions={'local': '7'}, repository=self.repository,
                    revision=self.revision, cache=self.cache, certificates=self.certificates)
        return resolve_catalog(**{**args, **kwargs})

    def fetch(self, url, timeout):
        self.calls.append(url)
        for name, (version, body) in self.archives.items():
            filename = f'{name}-{version}.tar.xz'
            if url == f'https://example.org/{filename}':
                return Response(body, url)
            if url == f'https://example.org/{name}/checksums':
                return Response(f'{hashlib.sha256(body).hexdigest()}  {filename}\n'.encode(), url)
        raise AssertionError(f'unexpected acquisition: {url}')

    def test_complete_deduplicated_catalog_and_shared_operations(self):
        with patch('build.sources.urlopen', side_effect=self.fetch):
            result = self.resolve()
        catalog = result.catalog
        self.assertEqual(set(catalog.sources), {'demo', 'local'})
        self.assertEqual(set(catalog.supplements), {'demo.extra'})
        self.assertEqual(catalog.sources['demo'].version, '1.2')
        self.assertEqual(catalog.supplements['demo.extra'].version, '4.5')
        self.assertEqual(catalog.sources['local'].version, '7')
        self.assertIsNone(catalog.sources['local'].checksum)
        self.assertEqual(result.upstream['demo'].observation.installed.full_version, '3:1.2-5')
        self.assertEqual(result.local['local'].revision, self.revision)
        self.assertEqual(dict(result.local['local'].paths)['payload'], hashlib.sha256(b'local payload').hexdigest())
        self.assertEqual(len(self.calls), 4)
        self.assertEqual({p.name for p in self.cache.iterdir()}, {
            hashlib.sha256(body).hexdigest() + '.tar.xz' for _, body in self.archives.values()})
        with self.assertRaises(TypeError):
            catalog.sources['other'] = catalog.sources['demo']
        recipe = self.root / 'demo.sh'
        recipe.write_text('#!/bin/bash\n')
        operations = self.root / 'operations.yaml'
        operations.write_text('schema_version: 1\noperations:\n'
                              '- {id: first, source: demo, recipe: demo.sh, supplements: [demo.extra]}\n'
                              '- {id: second, source: demo, recipe: demo.sh, supplements: []}\n')
        selected = load_operations(operations, catalog, self.root, publishable=False)
        self.assertEqual([op.id for op in selected], ['first', 'second'])
        self.assertIs(selected[0].source, selected[1].source)
        self.assertEqual(selected[0].supplements, (catalog.supplements['demo.extra'],))
        self.assertEqual(selected[1].supplements, ())

    def test_alternate_observation_changes_pin_without_code_change(self):
        self.archives['host-demo'] = ('8.9', b'new release bytes')
        with patch('build.sources.urlopen', side_effect=self.fetch):
            result = self.resolve(inventory=parse_installed_inventory('host-demo 8.9-2\nhost-extra 4.5-1\n'))
        self.assertEqual(result.catalog.sources['demo'].version, '8.9')
        self.assertEqual(result.catalog.sources['demo'].checksum, hashlib.sha256(b'new release bytes').hexdigest())

    def test_preflight_rejects_incomplete_or_pending_inputs(self):
        pending = external('host-extra', 'openpgp', authorization_pending=True)
        manifests = {**self.manifests, 'demo': manifest('demo', external('host-demo'), {'extra': pending})}
        with patch('build.sources.urlopen', side_effect=AssertionError('network must not be used')):
            with self.assertRaisesRegex(SelectionError, 'authorization pending'):
                self.resolve(manifests=manifests)
            with self.assertRaisesRegex(SelectionError, 'incomplete requested'):
                self.resolve(requests=[SourceRequirement('demo'), SourceRequirement('local')])
            with self.assertRaisesRegex(SelectionError, 'missing required installed counterpart'):
                self.resolve(inventory=parse_installed_inventory('host-demo 1.2-1\n'))
            with self.assertRaisesRegex(SelectionError, 'Distro-owned'):
                self.resolve(local_versions={})
            (self.repository / 'payload').write_bytes(b'changed local source')
            with self.assertRaisesRegex(SelectionError, 'uncommitted local source'):
                self.resolve()
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_conflict_does_not_return_catalog(self):
        path = self.cache / (hashlib.sha256(b'demo bytes').hexdigest() + '.tar.xz')
        path.write_bytes(b'conflicting bytes')
        with patch('build.sources.urlopen', side_effect=self.fetch):
            with self.assertRaisesRegex(SelectionError, 'conflicting verified source cache'):
                self.resolve()
        self.assertEqual(path.read_bytes(), b'conflicting bytes')

    def test_retained_certificate_survives_verification_failure(self):
        source = external('host-demo', 'openpgp')
        manifests = {'demo': manifest('demo', source)}
        path = self.certificates / (FP + '.gpg')
        path.write_bytes(b'retained-certificate')
        with patch('build.bootstrap.source_catalog.acquire_key_material',
                   return_value=(b'merged-certificate', (('fixture',),))) as acquire:
            with patch('build.bootstrap.source_catalog.verify_upstream',
                       side_effect=SelectionError('verification rejected')):
                with self.assertRaisesRegex(SelectionError, 'verification rejected'):
                    self.resolve(requests=[SourceRequirement('demo')], manifests=manifests, local_versions={})
        self.assertEqual(acquire.call_args.kwargs['retained'], b'retained-certificate')
        self.assertEqual(path.read_bytes(), b'merged-certificate')
        self.assertEqual(list(self.cache.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
