"""Increment 4: real child capture through both sandbox execution adapters."""
from dataclasses import replace
import io
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from build import host_sandbox, native_sandbox, recipe_log, construction
from build.recipe_log import RecipeLog, RecipeLogError
from build.configuration import OperationSelection, SourcePin, PackageOutput
from build.host_requirements import HostQualification, ToolObservation
from build.native_output import NativeOutput
from build.resolution import ResolvedSelection, ResolvedOperation, PackageIdentity
from build.selection import Manifest, Source, SelectionError
from build.target import TARGET
from presentation import Presenter


def command(code, *args):
    return [sys.executable, '-B', '-c', code, *map(str, args)]


class Sink:
    def __init__(self, stream, fault):
        self.stream = stream
        self.fault = fault

    def write(self, data):
        if self.fault == 'write':
            self.stream.write(data[:1])
            raise OSError('injected write')
        return self.stream.write(data)

    def flush(self):
        if self.fault == 'flush':
            raise OSError('injected flush')
        self.stream.flush()

    def close(self):
        self.stream.close()
        if self.fault == 'close':
            raise OSError('injected close')


class LogTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix='fs007 recipe ')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.log = RecipeLog(self.base/'logs', 1, 'gcc-pass1', 'gcc', '16.2.0')
        self.out, self.err = io.StringIO(), io.StringIO()
        self.p = Presenter(output=self.out, diagnostic=self.err, pipe_interval=.05)
        self.p.start('Build', 'recipe fixture')

    def run_adapter(self, mode, cmd, log, presenter=None):
        module, builder, runner = ((host_sandbox, 'recipe_command', host_sandbox.run_recipe)
                                   if mode == 'host' else
                                   (native_sandbox, 'native_recipe_command', native_sandbox.run_native_recipe))
        with patch.object(module, builder, return_value=cmd):
            runner(log=log, presenter=presenter)

    def test_live_independent_reader_both_execution_modes(self):
        for ordinal, mode in enumerate(('host', 'native'), 1):
            log = replace(self.log, ordinal=ordinal, operation_id='gcc-pass'+str(ordinal))
            gate = self.base/mode
            errors = []
            cmd = command('import os,sys,time,pathlib; os.write(1,b"out\\xff\\n"); '
                          'os.write(2,b"err\\x00\\n"); gate=pathlib.Path(sys.argv[1]); '
                          'exec("while not gate.exists():\\n time.sleep(.02)"); os.write(1,b"done")', gate)
            def worker():
                try:
                    self.run_adapter(mode, cmd, log, self.p)
                except BaseException as exc:
                    errors.append(exc)
            thread = threading.Thread(target=worker)
            thread.start()
            try:
                deadline = time.monotonic()+8
                while time.monotonic()<deadline:
                    if log.path.exists() and log.path.read_bytes() == b'out\xff\nerr\x00\n':
                        break
                    time.sleep(.02)
                self.assertEqual(log.path.read_bytes(), b'out\xff\nerr\x00\n')
                self.assertTrue(thread.is_alive())
                self.assertIn(str(log.path), self.out.getvalue())
                time.sleep(.18)
                self.assertGreaterEqual(self.out.getvalue().count('RUN Recipe '+log.operation_id), 2)
                self.assertNotIn('out\\xff', self.out.getvalue())
                self.assertNotIn('err\\x00', self.out.getvalue())
            finally:
                gate.touch()
                thread.join(8)
            self.assertFalse(thread.is_alive())
            self.assertEqual(errors, [])
            self.assertEqual(log.path.read_bytes(), b'out\xff\nerr\x00\ndone')
            self.assertEqual(stat.S_IMODE(log.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.log.directory.stat().st_mode), 0o700)
        self.assertIsNone(self.p._thread)

    def test_log_available_before_launch_and_execution_policy_preserved(self):
        real_popen = subprocess.Popen
        def launch(*args, **kwargs):
            self.assertTrue(self.log.path.is_file())
            self.assertIn(str(self.log.path),self.out.getvalue())
            self.assertIn('gcc-pass1 (gcc 16.2.0)',self.out.getvalue())
            self.assertNotIn('stdin',kwargs)
            self.assertEqual(kwargs['env'],{'PATH':os.defpath})
            self.assertEqual(kwargs['stdout'],subprocess.PIPE)
            self.assertEqual(kwargs['stderr'],subprocess.STDOUT)
            return real_popen(*args,**kwargs)
        with patch.object(recipe_log.subprocess,'Popen',side_effect=launch):
            self.run_adapter('native',command('import os; os.write(1,b"ok")'),self.log,self.p)
        self.assertEqual(self.log.path.read_bytes(),b'ok')

    def test_exclusive_and_unsafe_paths_no_launch(self):
        with patch.object(recipe_log.subprocess, 'Popen') as launch:
            self.log.directory.symlink_to(self.base, target_is_directory=True)
            with self.assertRaisesRegex(RecipeLogError, 'not started'):
                self.run_adapter('host', ['unused'], self.log)
            self.log.directory.unlink()
            self.log.directory.mkdir(mode=0o700)
            self.log.path.write_bytes(b'previous')
            with self.assertRaisesRegex(RecipeLogError, 'not started'):
                self.run_adapter('native', ['unused'], self.log, Presenter.silent())
            self.assertEqual(self.log.path.read_bytes(), b'previous')
            self.log.path.unlink()
            self.log.directory.chmod(0o755)
            with self.assertRaises(RecipeLogError):
                self.run_adapter('host', ['unused'], self.log)
            self.log.directory.chmod(0o700)
            target = self.base/'untouched'
            target.write_bytes(b'original')
            self.log.path.symlink_to(target)
            with self.assertRaises(RecipeLogError):
                self.run_adapter('host', ['unused'], self.log)
            self.assertEqual(target.read_bytes(), b'original')
            launch.assert_not_called()
        with self.assertRaises(ValueError):
            replace(self.log, operation_id='../unsafe')

    def test_nonzero_exit_and_silent_success(self):
        with self.assertRaises(host_sandbox.SandboxError):
            self.run_adapter('native', command('import os; os.write(2,b"failure"); raise SystemExit(7)'), self.log)
        self.assertEqual(self.log.path.read_bytes(), b'failure')
        other = replace(self.log, ordinal=2)
        self.run_adapter('host', command('import os; os.write(1,b"success")'), other, Presenter.silent())
        self.assertEqual(other.path.read_bytes(), b'success')

    def test_write_flush_and_close_failure_reaps_real_child(self):
        original_open = recipe_log._open_log
        original_popen = subprocess.Popen
        for ordinal, fault in enumerate(('write', 'flush', 'close'), 1):
            children = []
            log = replace(self.log, ordinal=ordinal)
            def launch(*args, **kwargs):
                child = original_popen(*args, **kwargs)
                children.append(child)
                return child
            code = 'import os,time; os.write(1,b"diagnostic"); ' + ('time.sleep(30)' if fault != 'close' else '')
            with patch.object(recipe_log, '_open_log', side_effect=lambda item: Sink(original_open(item), fault)), \
                 patch.object(recipe_log.subprocess, 'Popen', side_effect=launch):
                with self.assertRaisesRegex(RecipeLogError, 'log failure.*child exit') as error:
                    self.run_adapter('host', command(code), log, self.p)
            self.assertEqual(len(children), 1)
            self.assertIsNotNone(children[0].poll())
            self.assertIn(f'exit {children[0].returncode}', str(error.exception))
            self.assertEqual(log.path.read_bytes(), b'd' if fault == 'write' else b'diagnostic')
            if fault == 'close':
                self.assertEqual(children[0].returncode, 0)
            else:
                self.assertIn('stopped during cleanup', str(error.exception))
            self.assertIsNone(self.p._thread)

    def test_interruption_preserves_partial_log_and_reaps(self):
        children = []
        real_popen = subprocess.Popen
        def launch(*args, **kwargs):
            child = real_popen(*args, **kwargs)
            children.append(child)
            return child
        def interrupt(pipe, stream):
            stream.write(pipe.read(7))
            stream.flush()
            raise KeyboardInterrupt
        with patch.object(recipe_log.subprocess, 'Popen', side_effect=launch), \
             patch.object(recipe_log, '_copy', side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            self.run_adapter('native', command('import os,time; os.write(1,b"partial"); time.sleep(30)'), self.log, self.p)
        self.assertEqual(self.log.path.read_bytes(), b'partial')
        self.assertIsNotNone(children[0].poll())
        self.assertIsNone(self.p._thread)

    def test_terminal_loss_does_not_stop_capture(self):
        class Broken(io.StringIO):
            def write(self, value):
                if 'RUN Recipe' in value:
                    raise BrokenPipeError('terminal lost')
                return super().write(value)
        p = Presenter(output=Broken(), diagnostic=self.err)
        self.assertTrue(p.start('Build', 'terminal loss'))
        self.run_adapter('host', command('import os; os.write(1,b"complete")'), self.log, p)
        self.assertEqual(self.log.path.read_bytes(), b'complete')
        self.assertEqual(p.finish('PASS'), 1)
        self.assertIn('operational outcome: PASS', self.err.getvalue())
        self.assertIn(str(self.log.path), self.err.getvalue())
        self.assertIn('child exit 0', self.err.getvalue())


class CommonTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix='fs007 construction ')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.workspace = self.base/'workspace'
        self.build = self.workspace/'build'
        self.cache = self.build/'sources'
        self.cache.mkdir(parents=True)
        self.root = self.workspace/'root'
        self.root.mkdir()
        self.repo = self.base/'source'
        self.repo.mkdir()
        self.recipe = self.repo/'sample.sh'
        self.recipe.touch()
        self.logdir = self.workspace/'logs'
        self.qualified = HostQualification('Linux','x86_64','99.1.0','x86_64-fixture-linux',
            (ToolObservation('bash',Path('/usr/bin/bash'),'bash fixture','3.2'),),
            (('bwrap',Path('/usr/bin/bwrap')),))

    def host_request(self, verifier):
        manifest = Manifest('sample', Source('https://example.invalid/sample','sha256'), (), (), {})
        ops = tuple(ResolvedOperation(OperationSelection(name, SourcePin('sample','1','a'*64),
                    self.recipe, (), None), manifest, (), ()) for name in ('pass-one','pass-two'))
        return construction.ConstructionRequest(ResolvedSelection(ops,()), self.build,self.root,self.cache,
                    TARGET,1,'host','fresh','shared-root','archive',qualified_host=self.qualified,
                    verify_host_output=verifier,log_directory=self.logdir)

    def prepare(self, step, *args, **kwargs):
        source = self.build/'steps'/step.id/'source'
        work = source.parent/'build'
        source.mkdir(parents=True)
        work.mkdir()
        return source, work

    def native_request(self, publication=None):
        for mount in ('dev','proc','tmp','run','work','install','recipe'):
            (self.root/mount).mkdir()
        exchange = self.workspace/'exchange'
        exchange.mkdir()
        manifest = Manifest('sample',Source('','git-tree','local',('sample.sh',)),(),(),{},categorized=True)
        choice = OperationSelection('sample',SourcePin('sample','1',None),self.recipe,(),
                                     PackageOutput('x86_64',1,'required'))
        op = ResolvedOperation(choice,manifest,(),())
        selection = ResolvedSelection((op,),(PackageIdentity('sample','1','x86_64',1),))
        context = NativeOutput(self.repo,'0'*40,exchange,lambda:None,publication,
                               reuse_publication=publication is not None)
        return construction.ConstructionRequest(selection,self.build,self.root,self.cache,TARGET,1,
                    'native','installed','staged','package',context,log_directory=self.logdir)

    def test_common_silent_distinct_logs_and_host_verification(self):
        events = []
        request = self.host_request(lambda:events.append('verified'))
        with patch('build.construction.prepare_step', side_effect=self.prepare), \
             patch('build.host_sandbox.recipe_command', return_value=command('import os; os.write(1,b"built")')):
            result = construction.construct(request)
        self.assertEqual(events,['verified'])
        self.assertEqual([o.log_path.name for o in result],['001-pass-one.log','002-pass-two.log'])
        self.assertTrue(all(o.log_path.read_bytes()==b'built' for o in result))
        self.assertFalse((self.build/'logs').exists())
        self.assertFalse((self.root/'logs').exists())

    def test_missing_location_and_source_failure_never_launch(self):
        request = self.host_request(lambda:self.fail('unexpected verification'))
        with patch('build.construction.prepare_step', side_effect=SelectionError('bad source')) as prep, \
             patch('build.host_sandbox.recipe_command') as cmd:
            for location in (None,self.build/'logs',self.root/'logs'):
                with self.assertRaises(SelectionError):
                    construction.construct(replace(request,log_directory=location))
            prep.assert_not_called()
            with self.assertRaisesRegex(RuntimeError,'bad source'):
                construction.construct(request)
            cmd.assert_not_called()
        self.assertFalse(self.logdir.exists())

    def test_common_log_failure_prevents_completion_without_presenter(self):
        request = self.host_request(lambda:self.fail('unexpected verification'))
        self.logdir.mkdir(mode=0o700)
        (self.logdir/'001-pass-one.log').write_bytes(b'previous')
        with patch('build.construction.prepare_step', side_effect=self.prepare), \
             patch('build.host_sandbox.recipe_command', return_value=['unused']), \
             patch.object(recipe_log.subprocess,'Popen') as launch:
            with self.assertRaisesRegex(RuntimeError,'log open failed'):
                construction.construct(request)
            launch.assert_not_called()
        self.assertEqual((self.logdir/'001-pass-one.log').read_bytes(),b'previous')
        self.assertFalse((self.logdir/'002-pass-two.log').exists())

    def test_native_log_failure_no_manage_and_provider_check(self):
        request = self.native_request()
        original_open = recipe_log._open_log
        from build.native_output import snapshot_imported_root
        with patch('build.construction.verify_recipe'), \
             patch('build.native_sandbox.native_recipe_command',return_value=command('import os; os.write(2,b"failure")')), \
             patch.object(recipe_log,'_open_log',side_effect=lambda item: Sink(original_open(item),'close')), \
             patch('build.native_output.snapshot_imported_root', wraps=snapshot_imported_root) as snapshot, \
             patch('build.construction.manage_output') as publish:
            with self.assertRaisesRegex(RuntimeError,'log failure.*child exit 0'):
                construction.construct(request)
            publish.assert_not_called()
            self.assertEqual(snapshot.call_count,2)
        self.assertEqual((self.logdir/'001-sample.log').read_bytes(),b'failure')
        self.assertFalse((request.native.exchange_root/'sample/selection.json').exists())

    def test_native_success_actual_manage_payload_excludes_log(self):
        request = self.native_request()
        stage = request.native.exchange_root/'sample/payload'
        cmd = command('import os,sys,pathlib; pathlib.Path(sys.argv[1]).write_bytes(b"payload"); '
                      'os.write(1,b"recipe diagnostics")',stage/'output')
        from manage.package import verify
        with patch('build.construction.verify_recipe'), \
             patch('build.native_sandbox.native_recipe_command',return_value=cmd):
            result, = construction.construct(replace(request,presenter=Presenter.silent()))
        self.assertEqual(result.log_path.read_bytes(),b'recipe diagnostics')
        self.assertEqual((stage/'output').read_bytes(),b'payload')
        self.assertEqual(set(p.name for p in stage.iterdir()),{'output'})
        metadata = verify(result.artifact)
        self.assertEqual(metadata['identity']['name'],'sample')
        self.assertNotIn('logs',str(metadata['paths']))
        self.assertFalse((self.root/'logs').exists())

    def test_native_provider_integrity_still_blocks_output(self):
        request = self.native_request()
        stage = request.native.exchange_root/'sample/payload'
        cmd = command('import os,sys,pathlib; pathlib.Path(sys.argv[1]).touch(); '
                      'pathlib.Path(sys.argv[2]).touch(); os.write(2,b"diagnostic")',
                      stage/'output',self.root/'unexpected')
        with patch('build.construction.verify_recipe'), \
             patch('build.native_sandbox.native_recipe_command',return_value=cmd), \
             patch('build.construction.manage_output') as publish:
            with self.assertRaisesRegex(RuntimeError,'native construction provider changed'):
                construction.construct(request)
            publish.assert_not_called()
        self.assertEqual((self.logdir/'001-sample.log').read_bytes(),b'diagnostic')

    def test_native_reuse_no_log_or_source_or_new_stage(self):
        publication = self.base/'publication'
        publication.mkdir()
        request = self.native_request(publication)
        record = dict(construction.selection_record(request.selection.operations[0]),
                      paths=['fixture'], artifact={'filename':'sample.pkg'})
        with patch('build.construction.verify_recipe'), \
             patch('manage.repository.verified_publication_records',return_value=[record]), \
             patch('build.construction.prepare_local') as prep, \
             patch('build.construction.execute_staged') as run:
            result, = construction.construct(request)
            prep.assert_not_called()
            run.assert_not_called()
        self.assertTrue(result.reused)
        self.assertIsNone(result.log_path)
        self.assertEqual(result.artifact,publication/'artifacts/sample.pkg')
        self.assertFalse(self.logdir.exists())
        self.assertFalse(any(request.native.exchange_root.iterdir()))


if __name__ == '__main__':
    unittest.main()
