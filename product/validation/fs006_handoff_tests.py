"""Frozen-stage handoff and independent ordinary selection contracts."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import tarfile
import tempfile
import io
import yaml

import fs006_bootstrap_selection_tests as fixtures
from build.bootstrap import cross_toolchain_metadata as stage_a
from build.bootstrap import cross_chroot_handoff as stage_b
from build.bootstrap.handoff_selection import read_handoff_json, source_records, validate_stage_selection
from build.bootstrap.frozen_selection import freeze_bootstrap_selection, restore_bootstrap_selection
from build.configuration import load_operations, load_source_catalog
from build.construction import upstream_step
from build.native_production import materialize_general_selection
from build.native_request import load_native_request
from build.selection import SelectionError


class HandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = fixtures.BootstrapSelectionTests()
        cls.fixture.setUp()
        cls.addClassCleanup(cls.fixture.doCleanups)
        f = cls.fixture
        path = f.root/'bootstrap/cross-chroot/lists/dynamic-construction.yaml'
        doc = yaml.safe_load(path.read_text())
        op = doc['operations'][0]
        doc['operations'] = [{**op, 'id': name} for name in ('native-binutils', 'native-gcc')]
        path.write_text(yaml.safe_dump(doc))
        f.revision = f.commit()
        cls.inputs = f.resolve()
        cls.record = freeze_bootstrap_selection(cls.inputs, f.repository)
        cls.frozen = restore_bootstrap_selection(cls.record, f.repository, f.revision)
        cls.build = {'revision': f.revision, 'working_tree_clean': True}

    def validate(self, metadata, stage):
        # The frozen record has passed the real Git-backed restore in setUpClass.
        # Preserve record/revision validation and handoff checks, avoiding repeated
        # walks of that same immutable test configuration.
        with patch('build.bootstrap.frozen_selection.load_bootstrap_configuration',
                   return_value=self.inputs.configuration):
            return validate_stage_selection(metadata, stage, repository=self.fixture.repository)

    def archive(self, name):
        path = self.fixture.cache/name
        with tarfile.open(path, 'w:xz') as tar:
            entry = tarfile.TarInfo('./sentinel')
            entry.size = 1
            tar.addfile(entry, io.BytesIO(b'x'))
        return path

    def test_schema2_stage_a_requires_frozen_provenance(self):
        archive = self.archive(stage_a.ARCHIVE_NAME)
        with patch.object(stage_a, 'repository_revision', return_value=self.build):
            meta = stage_a.make_metadata(archive, tuple(map(upstream_step, self.frozen.operations['1A'])),
                                          target='target', host_triplet='host', duration_seconds=1,
                                          frozen_selection=self.record)
        self.assertEqual(meta['schema_version'], 2)
        self.assertEqual(meta['sources'], source_records(self.frozen.operations['1A']))
        with patch.object(stage_a, 'validate_stage_selection', side_effect=self.validate), \
                patch('build.bootstrap.selection.read_installed_inventory', side_effect=AssertionError('rediscovery')), \
                patch('build.sources.urlopen', side_effect=AssertionError('network')):
            stage_a.validate_handoff(archive, meta)
            for field in ('selection', 'sources', 'build'):
                bad = deepcopy(meta)
                bad.pop(field)
                with self.assertRaises((ValueError, SelectionError)):
                    stage_a.validate_handoff(archive, bad)
            bad = deepcopy(meta)
            bad['sources'][0]['version'] = '99'
            with self.assertRaises(SelectionError):
                stage_a.validate_handoff(archive, bad)
            untracked = self.fixture.repository/'untracked'
            untracked.write_text('dirty current tree')
            with self.assertRaisesRegex(SelectionError, 'current Bootstrap revision must be clean'):
                stage_a.validate_handoff(archive, meta)
            untracked.unlink()
            legacy = {k: v for k, v in meta.items() if k != 'selection'}
            legacy['schema_version'] = 1
            with self.assertRaises(ValueError):
                stage_a.validate_handoff(archive, legacy)

    def test_schema2_stage_b_parent_binding_and_archive_gate(self):
        archive = self.archive(stage_b.ARCHIVE_NAME)
        meta = {
            'schema_version': 2, 'build': self.build, 'selection': self.record,
            'artifact': {'type': 'cross-chroot', 'stage': '1B', 'format': 'tar.xz',
                         'filename': archive.name, 'sha256': stage_a.sha256_file(archive),
                         'size_bytes': archive.stat().st_size},
            'parent_stage_1a': {'filename': stage_a.ARCHIVE_NAME, 'sha256': 'a'*64,
                                'selection_sha256': self.record['sha256']},
            'toolchain': {'target': 'x86_64-distro-linux-gnu', 'runtime_root': '/'},
            'sources': stage_b._sources(tuple(map(upstream_step, self.frozen.operations['1B']))),
            'verification': {'functional': 'passed', 'relocation': 'passed',
                             'elf_dependencies': 'passed', 'dependency_graph_sha256': 'b'*64},
        }
        with patch.object(stage_b, 'validate_stage_selection', side_effect=self.validate):
            stage_b.validate_cross_chroot_handoff(archive, meta)
            with self.assertRaises(SelectionError):
                stage_b.validate_cross_chroot_handoff(archive, {**meta, "schema_version": 1})
            bad = deepcopy(meta)
            bad['parent_stage_1a']['selection_sha256'] = '0'*64
            with self.assertRaisesRegex(SelectionError, 'parent selection identity'):
                stage_b.validate_cross_chroot_handoff(archive, bad)
            bad = deepcopy(meta)
            bad['sources'].reverse()
            with self.assertRaises(SelectionError):
                stage_b.validate_cross_chroot_handoff(archive, bad)
            archive.write_bytes(b'bad artifact')
            with self.assertRaisesRegex(SelectionError, 'digest/size'):
                stage_b.validate_cross_chroot_handoff(archive, meta)

    def test_general_selection_roundtrip_without_bootstrap_resolution(self):
        f = self.fixture
        destination = f.cache/'ordinary'
        destination.mkdir()
        with patch('build.bootstrap.selection.read_installed_inventory', side_effect=AssertionError('rediscovery')), \
                patch('build.sources.urlopen', side_effect=AssertionError('network')):
            sources, operations = materialize_general_selection(self.frozen, f.repository, destination)
            catalog = load_source_catalog(sources, self.frozen.configuration.manifests)
            self.assertEqual(catalog, self.frozen.catalog)
            self.assertEqual(load_operations(operations, catalog, f.root, publishable=True),
                             self.frozen.operations['1C'])
            with self.assertRaisesRegex(SelectionError, 'supplied together'):
                load_native_request(f.repository, f.revision, source_catalog=sources)
            with self.assertRaisesRegex(SelectionError, 'distinct regular'):
                load_native_request(f.repository, f.revision, source_catalog=sources, operations=sources)
            with self.assertRaises(SelectionError):
                materialize_general_selection(self.frozen, f.repository, destination)


class MetadataTests(unittest.TestCase):
    def test_duplicate_and_nonfinite_metadata_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'record.json'
            for content in ('{"selection":{"sha256":"one","sha256":"two"}}', '{"x":NaN}'):
                path.write_text(content)
                with self.assertRaises(SelectionError):
                    read_handoff_json(path)
            record = {"selection": {"sha256": "a"*64}}
            path.write_text(json.dumps(record))
            self.assertEqual(read_handoff_json(path), record)


if __name__ == '__main__':
    unittest.main()
