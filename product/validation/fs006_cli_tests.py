"""Mechanical cutover of the maintained Build entry points."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from build import cli
from build.bootstrap import cross_toolchain as ct, cross_chroot as cc
from build import native_production


class CLITests(unittest.TestCase):
    def test_bootstrap_cli_dispatch(self):
        with patch.object(ct,'run_stage') as run:
            self.assertEqual(cli.main(['cross-toolchain','--root','/work']),0)
            run.assert_called_once_with(Path('/work'),certificates=None)
            run.reset_mock()
            self.assertEqual(cli.main(['cross-toolchain','--root','/work','--certificates','/keys']),0)
            run.assert_called_once_with(Path('/work'),certificates=Path('/keys'))
        with patch.object(cc,'prepare_stage') as run:
            self.assertEqual(cli.main(['cross-chroot','--root','/work','--cross-toolchain','/archive']),0)
            run.assert_called_once_with(Path('/work'),Path('/archive'))
        with patch.object(native_production,'run_package_production') as run:
            self.assertEqual(cli.main(['distro-buildroot','--root','/work','--cross-chroot','/archive','--publish','/out']),0)
            run.assert_called_once_with(Path('/work'),Path('/archive'),Path('/out'))

    def test_readonly_host_preflight_dispatch(self):
        with patch.object(cli.sys,'platform','linux'), patch.object(cli,'qualify_host') as qualify, \
                patch.object(cli,'preflight_bootstrap') as preflight, patch.object(cli,'probe_bubblewrap') as probe, \
                patch.object(cli,'run_stage') as run:
            self.assertEqual(cli.main(['cross-toolchain','--check-host']),0)
            preflight.assert_called_once_with(qualify.return_value.capabilities)
            probe.assert_called_once_with(qualify.return_value)
            run.assert_not_called()

    def test_ordinary_pair(self):
        args=['--package','sed','--root','/work','--repo','/in','--publish','/out']
        with patch.object(cli,'build_package') as run:
            self.assertEqual(cli.main(args+['--source-catalog','/sources','--operations','/ops']),0)
            run.assert_called_once_with('sed',Path('/work'),Path('/in'),Path('/out'),
                                       source_catalog=Path('/sources'),operations=Path('/ops'))
            run.reset_mock()
            with self.assertRaises(SystemExit):
                cli.main(args+['--source-catalog','/sources'])
            run.assert_not_called()

    def test_failed_resolution_prevents_construction_and_publication(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from build.selection import SelectionError
        with TemporaryDirectory() as tmp:
            directory = Path(tmp).resolve()
            work, certificates = directory/'work', directory/'certificates'
            work.mkdir()
            certificates.mkdir()
            with patch.object(ct, 'sys', SimpleNamespace(platform='linux')), \
                    patch.object(ct, 'qualify_host'), patch.object(ct, 'probe_bubblewrap'), \
                    patch.object(ct, '_host_jobs', return_value=1), \
                    patch.object(ct, 'repository_revision', return_value={
                        'revision': 'a'*40, 'working_tree_clean': True}), \
                    patch('build.bootstrap.arch_discovery.qualify_discovery_tools'), \
                    patch.object(ct, '_qualify_certificate_store'), \
                    patch('build.bootstrap.selection.resolve_bootstrap_inputs',
                          side_effect=SelectionError('unverified source')) as resolve, \
                    patch.object(ct, 'construct') as construct, \
                    patch.object(ct, 'publish_archive') as publish:
                with self.assertRaisesRegex(SelectionError, 'unverified source'):
                    ct.run_stage(work, certificates=certificates)
                resolve.assert_called_once()
                construct.assert_not_called()
                publish.assert_not_called()
                self.assertFalse((work/'artifacts').exists())
