"""Increment 5: real artifact/promotion boundaries and functional workflow presentation.

No network, upstream builds or qualified-host proof. The Manage fixtures use real
package, index and installed-state bytes. Bootstrap fixture checks replace only
the external qualification/provenance/compilation boundaries stated below.
"""
from contextlib import ExitStack
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from presentation import Presenter
from manage import cli, package, repository, install
from manage.installed_state import verify_installed_package
from build import native_closure, native_production
from build.bootstrap import cross_toolchain as ct, cross_toolchain_metadata as cm
from build.bootstrap import cross_chroot as cc, cross_chroot_construction as cbc
from build.bootstrap import cross_chroot_handoff as ch
from build.host_requirements import HostQualification, ToolObservation, load_host_policy
from build.selection import SelectionError
from fs006_validation_fixture import fixture_stage_a, fixture_frozen


def context(output=None):
    out, err = io.StringIO() if output is None else output, io.StringIO()
    return Presenter(output=out, diagnostic=err), out, err


def sections(test, text, names):
    lines = [line for line in text.splitlines() if line.startswith('[')]
    test.assertEqual([line.split('] ',1)[1] for line in lines], names)
    test.assertEqual(text.count('===== SUMMARY ====='), 1)
    test.assertNotIn('\r', text)


class ManageWorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix='fs007-workflow-')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.repo = self.base/'repo'
        self.repo.mkdir()
        self.exchange = self.base/'exchange'
        payload = self.exchange/'payload/usr/bin'
        payload.mkdir(parents=True)
        (payload/'sample').write_bytes(b'fixture-payload')
        self.identity = dict(name='sample',version='1',architecture='x86_64',revision=1)
        (self.exchange/'selection.json').write_bytes(package._json_bytes(
            dict(schema_version=1,identity=self.identity,relationships=[])))
        self.artifact = self.exchange/'sample-1-x86_64-r1.tar.xz'
        self.published = self.repo/'artifacts'/self.artifact.name
        self.root = self.base/'installed'
        if sys.platform != 'linux':
            # Match historical mechanical contracts: actual renames/index
            # semantics, not Linux durability on Cygwin or another host.
            patcher = patch('os.fsync',return_value=None)
            patcher.start()
            self.addCleanup(patcher.stop)

    def invoke(self, argv, expected=0, output=None):
        p,out,err = context(output)
        self.assertEqual(cli.main(argv,presenter=p),expected,err.getvalue())
        self.assertIsNone(p._thread)
        return out.getvalue(),err.getvalue()

    def test_all_six_manage_forms_real_artifacts_and_order(self):
        arguments = [
            (['create','--package','sample','--build',str(self.exchange)],
             ['INPUT AND SELECTION VERIFICATION','PACKAGE CREATION AND VERIFICATION'], self.artifact),
            (['verify','--artifact',str(self.artifact)],['PACKAGE VERIFICATION'],self.artifact),
            (['publish','--package','sample','--build',str(self.exchange),'--repo',str(self.repo)],
             ['INPUT AND REPOSITORY VERIFICATION','PUBLICATION'],self.published),
            (['verify-repo','--repo',str(self.repo)],['REPOSITORY VERIFICATION'],self.repo/'index.json'),
            (['install','--package','sample','--repo',str(self.repo),'--root',str(self.root)],
             ['REPOSITORY AND DEPENDENCY VERIFICATION','INSTALLATION'],self.root/'.distro/installed.json'),
            (['verify-installed','--package','sample','--repo',str(self.repo),'--root',str(self.root)],
             ['INSTALLED STATE AND REPOSITORY VERIFICATION'],self.root/'.distro/installed.json'),
        ]
        for argv, headings, path in arguments:
            with self.subTest(operation=argv[0]):
                out,err = self.invoke(argv)
                sections(self,out,headings)
                self.assertEqual(err,'')
                self.assertTrue(path.exists())
                self.assertIn(str(path),out)
                self.assertIn('Outcome: PASS',out)
                if argv[0] == 'publish':
                    summary = out.split('===== SUMMARY =====')[1]
                    self.assertNotIn('not yet indexed',summary)
                    self.assertNotIn('pending',summary)
        self.assertEqual(package.verify(self.artifact)['identity'],self.identity)
        self.assertEqual(repository.verify_repository(self.repo)['packages'][0]['identity'],self.identity)
        self.assertEqual(verify_installed_package(self.root,self.repo,'sample').identities,
                         (('sample','1','x86_64',1),))
        self.assertEqual((self.root/'usr/bin/sample').read_bytes(),b'fixture-payload')

    def test_nested_repository_aggregate_preserves_all_record_checks(self):
        self.invoke(['create','--package','sample','--build',str(self.exchange)])
        self.invoke(['publish','--package','sample','--build',str(self.exchange),'--repo',str(self.repo)])
        p, out, err = context()
        p.start("Build", "collection")
        with patch.object(repository, "_validate_record", wraps=repository._validate_record) as gate:
            repository.verify_repository(self.repo, presenter=p)
            repository.verify_repository(self.repo, presenter=p)
            self.assertEqual(gate.call_count, 2)
        self.assertNotIn("PASS Verify repository record 1/1", out.getvalue())
        self.assertEqual(out.getvalue().count("Verified 1/1 repository package(s)"), 2)
        with patch.object(repository, "_validate_record", side_effect=package.PackageError("fixture bad digest")) as gate:
            with self.assertRaisesRegex(package.PackageError, "fixture bad digest"):
                repository.verify_repository(self.repo, presenter=p)
            gate.assert_called_once()
        self.assertIn("FAIL Verify repository record 1/1", out.getvalue())
        self.assertEqual(out.getvalue().count("Verified 1/1 repository package(s)"), 2)
        standalone, _ = self.invoke(['verify-repo','--repo',str(self.repo)])
        self.assertIn("PASS 1/1 sample", standalone)
        self.assertIn(str(self.published), " ".join(standalone.split()))

    def test_create_failure_does_not_claim_creation_or_later_section(self):
        out,err = self.invoke(['create','--package','wrong','--build',str(self.exchange)],1)
        sections(self,out,['INPUT AND SELECTION VERIFICATION'])
        self.assertIn('NOT RUN: 1 later functional section(s)',out)
        self.assertIn('differs from selected identity',err)
        self.assertNotIn('Created and verified package:',out)
        self.assertFalse(self.artifact.exists())

    def test_publication_post_commit_failure_reports_actual_index_and_artifact(self):
        package.create('sample',self.exchange)
        original = repository._sync_dir
        calls = []
        def fail_after_index(path):
            if path == self.repo and (self.repo/'index.json').exists() and not calls:
                calls.append(path)
                raise OSError('injected post-index fsync failure')
            original(path)
        with patch.object(repository,'_sync_dir',side_effect=fail_after_index):
            out,err = self.invoke(['publish','--package','sample','--build',str(self.exchange),'--repo',str(self.repo)],1)
        self.assertEqual(calls,[self.repo])
        self.assertTrue(self.published.is_file())
        self.assertEqual(repository.verify_repository(self.repo)['packages'][0]['identity'],self.identity)
        self.assertIn('Repository index promoted: '+str(self.repo/'index.json'),out)
        self.assertIn('Repository artifact indexed: '+str(self.published),out)
        self.assertIn('verify repository state before any retry',err)
        self.assertNotIn('Outcome: PASS',out)
        self.assertFalse((self.repo/repository.LOCK).exists())

    def test_install_post_promotion_failure_reports_state_no_retry(self):
        package.create('sample',self.exchange)
        repository.publish('sample',self.repo,self.exchange)
        original = install._sync_dir
        calls = []
        def fail_after_root(path):
            if path == self.base and self.root.exists() and not calls:
                calls.append(path)
                raise OSError('injected post-root fsync failure')
            original(path)
        with patch.object(install,'_sync_dir',side_effect=fail_after_root):
            out,err = self.invoke(['install','--package','sample','--repo',str(self.repo),'--root',str(self.root)],1)
        self.assertEqual(calls,[self.base])
        self.assertTrue((self.root/'.distro/installed.json').is_file())
        self.assertEqual(len(verify_installed_package(self.root,self.repo,'sample').identities),1)
        self.assertIn('Installation root promoted: '+str(self.root),out)
        self.assertIn('inspect state before retry',err)
        self.assertFalse((self.base/'.installed.install.lock').exists())
        self.assertNotIn('Outcome: PASS',out)

    def test_terminal_failure_at_actual_publish_and_install_promotion(self):
        class Loss(io.StringIO):
            def __init__(self, phrase):
                super().__init__()
                self.phrase = phrase
            def write(self, value):
                if self.phrase in value:
                    raise BrokenPipeError('fixture terminal loss')
                return super().write(value)
        package.create('sample',self.exchange)
        out,err = self.invoke(['publish','--package','sample','--build',str(self.exchange),'--repo',str(self.repo)],
                              1,Loss('Repository index promoted:'))
        self.assertIn('operational outcome: PASS',err)
        self.assertIn('Published: '+str(self.published),err)
        self.assertEqual(len(repository.verify_repository(self.repo)['packages']),1)
        out,err = self.invoke(['install','--package','sample','--repo',str(self.repo),'--root',str(self.root)],
                              1,Loss('Installation root promoted:'))
        self.assertIn('operational outcome: PASS',err)
        self.assertIn(str(self.root/'.distro/installed.json'),err)
        self.assertIn('Installed sample and dependencies',err)
        self.assertEqual(len(verify_installed_package(self.root,self.repo,'sample').identities),1)

    def test_nested_manage_shared_summary_and_subordinate_sections(self):
        p,out,err = context()
        p.start('Build','fixture native')
        p.section(1,'CONSTRUCTION AND PACKAGE PUBLICATION',total=1)
        with p.activity('Build fixture'):
            with p.subordinate('Manage','Create'):
                package.create('sample',self.exchange,presenter=p)
            with p.subordinate('Manage','Publish'):
                repository.publish('sample',self.repo,self.exchange,presenter=p)
        self.assertEqual(p.finish('PASS'),0)
        sections(self,out.getvalue(),['CONSTRUCTION AND PACKAGE PUBLICATION'])
        self.assertIn('Manage: Create',out.getvalue())
        self.assertIn('Manage: Publish',out.getvalue())
        self.assertIn(str(self.published),out.getvalue())


class BuildWorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix='fs007-build-workflow-')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.qualified = HostQualification('Linux','x86_64','99.1','x86_64-fixture-linux',
            tuple(ToolObservation(t.name,Path('/usr/bin')/t.command,'fixture',t.minimum)
                  for t in load_host_policy().tools),
            tuple((c,Path('/usr/bin')/c) for c in load_host_policy().required_commands))
    def dir(self,name):
        path = self.base/name
        path.mkdir()
        return path

    def test_cross_toolchain_controller_sections_and_real_handoff_transaction(self):
        workspace = self.dir('toolchain')
        p,out,err = context()
        p.start('Build','cross-toolchain fixture')
        def constructed(request):
            (request.root/'sentinel').write_bytes(b'fixture')
            request.verify_host_output()
        # Compilation, host and exact external provenance are controlled. The
        # actual tar creation/restoration, metadata and rename gates execute.
        def verify(archive,metadata,**kwargs):
            cm._validate_archive_contract(archive,metadata)
        def verify_published(folder):
            metadata=json.loads((folder/cm.METADATA_NAME).read_text())
            verify(folder/cm.ARCHIVE_NAME,metadata)
            return metadata
        with fixture_stage_a(workspace) as certs, patch.object(ct.sys,'platform','linux'), \
             patch.object(ct,'qualify_host',return_value=self.qualified), patch.object(ct,'probe_bubblewrap'), \
             patch.object(ct,'_host_jobs',return_value=1), patch.object(ct,'construct',side_effect=constructed), \
             patch.object(ct,'verify_cross_toolchain') as gate, patch.object(ct,'validate_handoff',side_effect=verify), \
             patch.object(ct,'validate_published_handoff',side_effect=verify_published):
            archive=ct.run_stage(workspace,certificates=certs,presenter=p)
        self.assertEqual(gate.call_count,2)
        self.assertEqual(p.finish('PASS'),0)
        sections(self,out.getvalue(),['HOST QUALIFICATION','INPUT AND SOURCE SELECTION','CONSTRUCTION',
            'FUNCTIONAL VERIFICATION','HANDOFF CREATION, RELOCATION VERIFICATION AND PUBLICATION'])
        self.assertIn('Published handoff: '+str(archive),out.getvalue())
        self.assertIn('Completion metadata: '+str(archive.parent/cm.METADATA_NAME),out.getvalue())
        self.assertTrue(archive.is_file())
        self.assertFalse(any(archive.parent.glob('handoff-*')))

    def test_cross_chroot_sections_follow_functional_gate_before_handoff(self):
        workspace = self.dir('chroot')
        p,out,err = context()
        p.start('Build','cross-chroot fixture')
        frozen = fixture_frozen()
        metadata={'toolchain':{'target':cc.TARGET}}
        # Actual controller and run_selected_recipes, with selection resolution
        # and external build/verification replaced by bounded fixture results.
        selection = SimpleNamespace(operations=tuple(SimpleNamespace(selection=op) for op in frozen.operations['1B']))
        archive=workspace/'artifacts'/'cross-chroot.tar.xz'
        def construct(request):
            request.verify_host_output()
        def publish(*args,**options):
            self.assertIn('PASS Create relocation candidate and verify independent restoration',out.getvalue())
            archive.parent.mkdir()
            archive.write_bytes(b'fixture')
            return archive
        with patch.object(cc.sys,'platform','linux'), patch.object(cc,'qualify_host',return_value=self.qualified), \
             patch.object(cc,'probe_bubblewrap'), patch.object(cc,'restore_cross_toolchain',return_value=metadata), \
             patch('build.bootstrap.handoff_selection.validate_stage_selection',return_value=frozen), \
             patch.object(cc,'authenticated_providers',return_value=()), patch.object(cc,'stage_selection',return_value=selection), \
             patch.object(cbc,'_host_jobs',return_value=1), patch.object(cbc,'construct',side_effect=construct), \
             patch.object(cbc,'verify_native_binutils_structure'), patch.object(cbc,'verify_native_root'), \
             patch.object(cbc,'verify_native_relocation'), patch.object(ch,'publish_cross_chroot',side_effect=publish):
            self.assertEqual(cc.prepare_stage(workspace,self.base/'input.tar.xz',presenter=p),archive)
        p.finish('PASS')
        sections(self,out.getvalue(),['WORKSPACE AND HOST QUALIFICATION','HANDOFF VERIFICATION AND RESTORATION',
            'IMPORTED CAPABILITIES AND SELECTION','CONSTRUCTION','FUNCTIONAL VERIFICATION AND HANDOFF PUBLICATION'])

    def test_cross_chroot_real_handoff_publication_and_cleanup(self):
        frozen=fixture_frozen()
        from build.construction import upstream_step
        steps=tuple(upstream_step(op) for op in frozen.operations['1B'])
        parent={'artifact':{'type':'cross-toolchain','stage':'1A','sha256':'a'*64},
                'selection':{'sha256':'b'*64}}
        real_replace=Path.replace
        for fail in (False,True):
            with self.subTest(metadata_failure=fail):
                workspace=self.dir('handoff-fail' if fail else 'handoff-pass')
                root=workspace/'root'
                root.mkdir();(root/'sentinel').touch()
                staging=workspace/'verification'
                staging.mkdir()
                candidate=staging/'native-gcc-relocation-candidate.tar.xz'
                subprocess.run(['tar','--format=posix','-cJf',str(candidate),'-C',str(root),'.'],check=True)
                elf={'success':True,'dependency_graph_sha256':'d'*64}
                functional={'success':True,'elf_dependencies':elf}
                relocated={'success':True,'relocated_smoke':functional,
                           'independent_restoration':True,'host_userspace_mounted':False,
                           'archive_size':candidate.stat().st_size,'archive_sha256':cm.sha256_file(candidate)}
                for kind,data in [('functional',functional),('relocation',relocated)]:
                    (staging/f'native-gcc-{kind}-verification.json').write_text(json.dumps(data))
                p,out,err=context()
                p.start('Build','handoff publication fixture')
                def replace(path,target):
                    if fail and path.name==ch.METADATA_NAME:
                        raise OSError('injected metadata rename failure')
                    return real_replace(path,target)
                with patch.object(ch,'validate_stage_selection'), patch.object(ch,'repository_revision',return_value={}), \
                     patch.object(Path,'replace',new=replace):
                    if fail:
                        with self.assertRaisesRegex(OSError,'metadata rename'):
                            ch.publish_cross_chroot(workspace,staging,root,steps,parent,presenter=p)
                        p.finish('FAIL')
                    else:
                        result=ch.publish_cross_chroot(workspace,staging,root,steps,parent,presenter=p)
                        p.finish('PASS')
                        self.assertEqual(ch.validate_published_cross_chroot(result.parent)['artifact']['sha256'],cm.sha256_file(result))
                if fail:
                    self.assertFalse((workspace/'artifacts'/ch.ARCHIVE_NAME).exists())
                    self.assertFalse((workspace/'artifacts'/ch.METADATA_NAME).exists())
                    self.assertIn('Unpublished handoff: final archive and metadata removed',out.getvalue())
                    self.assertNotIn('Published handoff:',out.getvalue())
                else:
                    self.assertIn('Published handoff: '+str(result),out.getvalue())
                    self.assertIn('Completion metadata: '+str(result.parent/ch.METADATA_NAME),out.getvalue())
                self.assertTrue(candidate.is_file())
                self.assertFalse(any((workspace/'artifacts').glob('handoff-*')))

    def test_ordinary_reuse_stops_before_host_and_workspace_mutation(self):
        workspace,repo,publication = (self.dir(name) for name in ('ordinary','input','output'))
        p,out,err = context()
        p.start('Build','ordinary reuse fixture')
        identity=dict(name='sample',version='1',architecture='x86_64',revision=1)
        record=dict(identity=identity,relationships=[],paths=['fixture'],artifact=dict(filename='sample-1-x86_64-r1.tar.xz'))
        wanted={'sample':(identity,[],'required')}
        with patch.object(native_closure.sys,'platform','linux'), \
             patch.object(native_closure,'verified_publication_records',return_value=[record]), \
             patch.object(native_closure.subprocess,'check_output',return_value='a'*40), \
             patch.object(native_closure,'load_native_request'), patch.object(native_closure,'repository_selections',return_value=wanted), \
             patch.object(native_closure,'verify_repository',return_value={'packages':[record]}), \
             patch.object(native_closure,'repository_index_digest',return_value='b'*64), \
             patch('build.host_requirements.qualify_host') as qualify, patch.object(native_closure,'construct') as construct, \
             patch.object(native_closure,'_run_manage') as manage:
            native_closure.build_package('sample',workspace,repo,publication,presenter=p)
        p.finish('PASS')
        sections(self,out.getvalue(),['INPUT QUALIFICATION AND REPOSITORY/SELECTION VERIFICATION','OUTPUT REUSE EVALUATION'])
        self.assertIn(str(publication/'artifacts'/record['artifact']['filename']),out.getvalue())
        self.assertIn('no new recipe log',out.getvalue())
        self.assertFalse(any(workspace.iterdir()))
        qualify.assert_not_called();construct.assert_not_called();manage.assert_not_called()

    def test_native_collection_sections_and_independent_proof_artifact(self):
        workspace = self.dir('collection')
        archive = self.base/'handoff.tar.xz'
        archive.touch()
        publication = self.base/'published'
        p,out,err = context()
        p.start('Build','collection fixture')
        frozen = fixture_frozen()
        sed = next(op for op in frozen.operations['1C'] if op.source.package == 'sed')
        resolved = SimpleNamespace(selection=sed,installed_relationships=())
        selection = SimpleNamespace(operations=(resolved,))
        def prepare(work,source_archive,source,revision,**options):
            provider=work/'bootstrap-root'
            provider.mkdir()
            return SimpleNamespace(selection=selection,bootstrap_root=provider,frozen=frozen)
        def make_package(exchange,repo,**options):
            (exchange/'payload').mkdir(parents=True)
            (exchange/'payload/sed').write_bytes(b'fixture')
            (exchange/'selection.json').write_bytes(package._json_bytes(native_production.selection_record(resolved)))
            package.create('sed',exchange,**options)
            return repository.publish('sed',repo,exchange,**options)
        def construct(request):
            with p.subordinate('Manage','Collection package'):
                make_package(request.native.exchange_root/'sed',request.native.publication,presenter=p)
        proofs=[]
        def proof(name,work,repo,out_repo,*,source_catalog,operations,presenter):
            self.assertEqual(name,'sed')
            self.assertTrue(source_catalog.is_file() and operations.is_file())
            self.assertEqual(repo,publication)
            self.assertNotEqual(out_repo,publication)
            presenter.section(1,'ORDINARY PRODUCTION FIXTURE',total=1)
            with presenter.subordinate('Manage','Proof package'):
                proofs.append(make_package(work/'exchange',out_repo,presenter=presenter))
        with ExitStack() as stack:
            if sys.platform != 'linux':
                stack.enter_context(patch('os.fsync',return_value=None))
            for name,kwargs in [
                ('sys.platform',{'new':'linux'}),
                ('qualify_host',{'return_value':self.qualified}),
                ('subprocess.check_output',{'return_value':'a'*40}),
                ('prepare_collection',{'side_effect':prepare}),
                ('_host_jobs',{'return_value':1}),
                ('construct',{'side_effect':construct}),
            ]:
                owner,attribute=(native_production.sys,'platform') if name=='sys.platform' else ((native_production.subprocess,'check_output') if name=='subprocess.check_output' else (native_production,name))
                stack.enter_context(patch.object(owner,attribute,**kwargs))
            stack.enter_context(patch.object(native_closure,'build_package',side_effect=proof))
            native_production.run_package_production(workspace,archive,publication,presenter=p)
        p.finish('PASS')
        sections(self,out.getvalue(),['HOST QUALIFICATION AND INITIAL REPOSITORY VERIFICATION',
            'HANDOFF RESTORATION AND NATIVE SELECTION','CONSTRUCTION AND PACKAGE PUBLICATION',
            'REPOSITORY VERIFICATION','INDEPENDENT NATIVE PRODUCTION VERIFICATION'])
        self.assertEqual(len(proofs),1)
        self.assertTrue(proofs[0].is_file())
        self.assertIn('Independent proof artifact: '+str(proofs[0]),out.getvalue())
        self.assertIn('Independent ordinary package production',out.getvalue())
        self.assertEqual(len(repository.verify_repository(publication)['packages']),1)

    def test_materialized_selection_documents_report_actual_paths(self):
        p,out,err=context()
        p.start('Build','selection fixture')
        dest=self.dir('general')
        root=Path(__file__).resolve().parents[2]
        files=native_production.materialize_general_selection(fixture_frozen(),root,dest,presenter=p)
        p.finish('PASS')
        for path in files:
            self.assertTrue(path.is_file())
            self.assertIn(str(path),out.getvalue())


if __name__ == '__main__':
    unittest.main()
