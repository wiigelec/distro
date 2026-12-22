"""Exercise the actual maintained Stage 1 configuration with synthetic verification.

Network and compilation are replaced at explicit boundaries. Archives, metadata,
Git provenance, configuration binding, dependency resolution, publication and
restoration are real fixture operations; this is not qualified-host evidence.
"""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from build.bootstrap import cross_toolchain as ct, cross_chroot as cc
from build.bootstrap import cross_toolchain_metadata as ma, cross_chroot_handoff as mb
from build.bootstrap import handoff_selection as hs
from build.bootstrap.arch_discovery import parse_installed_inventory
from build.bootstrap.source_catalog import UpstreamProvenance
from build.host_requirements import load_host_policy
from build.native_collection_controller import prepare_collection
from build.native_imported_capabilities import _REQUIRED_TOOLS, _ADDITIONAL_TOOLS
from build.native_production import materialize_general_selection
from build.native_request import load_native_request, repository_selections
from build.selection import SelectionError
from build.upstream_verification import VerifiedSource, SignatureEvidence
from build.verification_policy import render_url
from build.construction import upstream_step
import build.native_imported_capabilities as nic

# Recorded host observations used only as deterministic fixture inputs.
OBSERVATIONS = """bash 5.3.20-1
binutils 2.47-4
bison 3.8.2-8
coreutils 9.12-3
diffutils 3.12-2
findutils 4.11.0-1
gawk 5.4.1-1
gcc 16.2.1+r23+gd564253eb6c8-1
glibc 2.44+r95+ga19add984c22-1
grep 3.12-2
gzip 1.15-1
linux-api-headers 7.3-1
m4 1.4.21-2
make 4.4.1-3
python 3.14.10-1
rsync 3.5.2-3
sed 4.10-2
tar 1.35-5
gmp 6.3.0-3
libmpc 1.4.1-1
mpfr 4.2.2-1
unrelated 1.0-1
"""


@unittest.skipUnless(sys.platform == "linux", "Linux Stage 1 archive integration fixture")
class CollectionIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='fs006-collection-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repository = self.base/'repository'
        self.root = self.repository/'product/src/build'
        current = Path(__file__).resolve().parents[1]/'src/build'
        # Copy only maintained inputs, never prior handoff evidence.
        for relative in ('packages', 'recipes', 'lists', 'bootstrap/cross-toolchain',
                         'bootstrap/cross-chroot'):
            shutil.copytree(current/relative, self.root/relative)
        self.git('init', '-q')
        self.git('add', '.')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 'commit', '-qm', 'maintained configuration fixture')
        self.revision = self.git('rev-parse', 'HEAD')
        self.identity = {'revision': self.revision, 'working_tree_clean': True}
        self.certificates = self.directory('certificates')
        self.calls = []
        self.inventory = parse_installed_inventory(OBSERVATIONS)
        self.qualified = SimpleNamespace(
            capabilities=frozenset(t.name for t in load_host_policy().tools),
            host_triplet='x86_64-fixture-linux-gnu')
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        def mock(path, **kw):
            return self.stack.enter_context(patch(path, **kw))
        self.mock = mock
        for module in ('cross_toolchain', 'cross_chroot'):
            mock('build.bootstrap.'+module+'.qualify_host', return_value=self.qualified)
            mock('build.bootstrap.'+module+'.probe_bubblewrap')
        mock('build.bootstrap.arch_discovery.qualify_discovery_tools')
        mock('build.bootstrap.cross_toolchain.PACKAGES', new=self.root/'packages')
        mock('build.bootstrap.cross_toolchain.STAGE', new=self.root/'bootstrap/cross-toolchain')
        mock('build.bootstrap.cross_chroot.STAGE', new=self.root/'bootstrap/cross-chroot')
        mock('build.native_imported_capabilities.BUILD', new=self.root)
        for module in (ct, ma, mb):
            self.stack.enter_context(patch.object(module, 'repository_revision', return_value=self.identity))
        real_validate = hs.validate_stage_selection
        def validate(metadata, stage):
            return real_validate(metadata, stage, repository=self.repository)
        for module in (hs, ma, mb, nic):
            self.stack.enter_context(patch.object(module, 'validate_stage_selection', side_effect=validate))
        self.observe = mock('build.bootstrap.selection.read_installed_inventory', return_value=self.inventory)
        self.acquire = mock('build.bootstrap.source_catalog._resolve_upstream', side_effect=self.synthetic_verify)
        self.network = mock('build.sources.urlopen', side_effect=AssertionError('unexpected network'))
        mock('build.bootstrap.cross_toolchain.verify_cross_toolchain')
        self.construct = mock('build.bootstrap.cross_toolchain.construct', side_effect=self.toolchain_fixture)

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repository), *args],
                                       text=True).strip()

    def directory(self, name):
        path = self.base/name
        path.mkdir()
        return path

    def synthetic_verify(self, source, observation, cache, certificates):
        version = observation.upstream_version
        url = source.archive_url(version)
        policy = source.discovery.verification
        self.calls.append((source.discovery.host_package, version))
        checksum = hashlib.sha256(url.encode()).hexdigest()
        evidence = render_url(policy.evidence_url, version, urlsplit(url).path.rsplit('/', 1)[-1])
        signature, records, expected = None, (), None
        if policy.method == 'openpgp':
            fp = policy.primary_fingerprint
            digest = 'sha1' if policy.allow_sha1 else 'sha256'
            expiry = 300 if policy.allow_expired_credential else None
            exceptions = (('legacy-sha1',) if policy.allow_sha1 else ()) + (
                ('expired-credential-asserted-time',) if expiry else ())
            signature = SignatureEvidence(fp, fp, digest, 200, 100, expiry, 100, expiry,
                                          exceptions, 'f'*64, policy.trust_basis)
            urls = tuple(u for u in (policy.baseline_url, policy.project_key_url) if u) + policy.refresh_urls
            records = tuple((u, u, 1, 'e'*64) for u in urls)
        else:
            expected = 'd'*128 if policy.method == 'sha512-list' else checksum
        return UpstreamProvenance(observation, VerifiedSource(
            version, url, url, 1, checksum, evidence, evidence,
            'c'*64, policy.method, expected, signature), records)

    def toolchain_fixture(self, request):
        self.assertEqual(len(self.calls), 21)
        self.assertEqual([o.selection.id for o in request.selection.operations],
                         ['binutils-pass1', 'gcc-pass1', 'linux-headers', 'glibc', 'gcc-libstdcpp'])
        tools = request.root/'tools/bin'
        tools.mkdir(parents=True)
        for suffix in ('as', 'ld'):
            (tools/(ct.TARGET+'-'+suffix)).write_bytes(b'fixture only')
        request.verify_host_output()

    def cross_chroot_fixture(self, workspace, selection, *, parent_metadata, qualified):
        # Simulate the verification boundary, then exercise actual metadata-last
        # publication using the verified candidate format.
        root = workspace/'root'
        tools = root/'usr/bin'
        tools.mkdir(parents=True)
        for program in {p for group in (*_REQUIRED_TOOLS.values(), *_ADDITIONAL_TOOLS.values()) for p in group} | {'python3.14'}:
            p = tools/program
            p.write_bytes(b'fixture only')
            p.chmod(0o755)
        verification = workspace/'verification'
        verification.mkdir()
        archive = verification/'native-gcc-relocation-candidate.tar.xz'
        subprocess.run(['tar', '--format=posix', '-cJf', str(archive), '-C', str(root), '.'], check=True)
        elf = {'success': True, 'dependency_graph_sha256': 'a'*64}
        functional = {'success': True, 'elf_dependencies': elf}
        relocation = {'success': True, 'relocated_smoke': functional,
                      'independent_restoration': True, 'host_userspace_mounted': False,
                      'archive_size': archive.stat().st_size, 'archive_sha256': ma.sha256_file(archive)}
        for kind, record in [('functional', functional), ('relocation', relocation)]:
            (verification/f'native-gcc-{kind}-verification.json').write_text(json.dumps(record))
        return mb.publish_cross_chroot(workspace, verification, root,
                                       tuple(upstream_step(o.selection) for o in selection.operations),
                                       parent_metadata)

    def test_complete_selection_and_handoff_chain(self):
        a = ct.run_stage(self.directory('stage-a'), certificates=self.certificates)
        meta_a = ma.validate_published_handoff(a.parent)
        self.assertEqual(len(meta_a['selection']['payload']['catalog']['sources']), 20)
        self.assertEqual(len(meta_a['selection']['payload']['upstream']), 21)
        self.assertEqual(len(self.calls), len(set(self.calls)))
        # Move the handoff away from its producer; remove its workspace and
        # make later observations impossible.
        transferred = self.directory('transferred-a')
        for p in a.parent.iterdir():
            shutil.copy2(p, transferred/p.name)
        shutil.rmtree(a.parent.parent)
        self.observe.side_effect = AssertionError('later inventory observation')
        self.acquire.side_effect = AssertionError('later source resolution')
        self.mock('build.bootstrap.cross_chroot.run_selected_recipes',
                  side_effect=self.cross_chroot_fixture)
        b = cc.prepare_stage(self.directory('stage-b'), transferred/a.name)
        meta_b = mb.validate_published_cross_chroot(b.parent)
        self.assertEqual(meta_b['selection'], meta_a['selection'])
        self.assertEqual(meta_b['parent_stage_1a']['sha256'], meta_a['artifact']['sha256'])
        self.assertEqual(len(meta_b['sources']), 16)
        shutil.rmtree(transferred)
        transferred_b = self.directory('transferred-b')
        for p in b.parent.iterdir():
            shutil.copy2(p, transferred_b/p.name)
        shutil.rmtree(b.parent.parent)
        plan = prepare_collection(self.directory('stage-c'), transferred_b/b.name,
                                  self.repository, self.revision)
        self.assertEqual(len(plan.selection.operations), 20)
        self.assertEqual(plan.frozen.sha256, meta_a['selection']['sha256'])
        files = materialize_general_selection(plan.frozen, self.repository, self.directory('ordinary'))
        # Ordinary request has no access to either handoff or Bootstrap lists.
        shutil.rmtree(transferred_b)
        for path in ('bootstrap/cross-toolchain', 'bootstrap/cross-chroot', 'lists/bootstrap-native.yaml',
                     'lists/bootstrap-local.yaml', 'lists/sources.yaml'):
            entry = self.root/path
            shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
        request = load_native_request(self.repository, self.revision, source_catalog=files[0], operations=files[1])
        self.assertEqual(request.operations, plan.frozen.operations['1C'])
        self.assertEqual(repository_selections(request)['sed'][0],
                         {'name': 'sed', 'version': '4.10', 'architecture': 'x86_64', 'revision': 1})
        self.observe.assert_called_once_with()
        self.network.assert_not_called()

    def test_compatible_alternate_observation_changes_full_selection(self):
        initial = ct.run_stage(self.directory('initial'), certificates=self.certificates)
        original = ma.validate_published_handoff(initial.parent)['selection']
        self.calls.clear()
        self.observe.return_value = parse_installed_inventory(
            OBSERVATIONS.replace('sed 4.10-2', 'sed 4.11-1').replace('gcc 16.2.1+r23+gd564253eb6c8-1', 'gcc 17.1.3-1'))
        alternate = ct.run_stage(self.directory('alternate'), certificates=self.certificates)
        revised = ma.validate_published_handoff(alternate.parent)['selection']
        self.assertNotEqual(original['sha256'], revised['sha256'])
        self.assertEqual(original['payload']['configuration_sha256'], revised['payload']['configuration_sha256'])
        for name, version in [('sed', '4.11'), ('gcc', '17.1.3')]:
            self.assertEqual(revised['payload']['catalog']['sources'][name]['version'], version)
            self.assertNotEqual(original['payload']['catalog']['sources'][name]['checksum'],
                                revised['payload']['catalog']['sources'][name]['checksum'])
        rows = ma.validate_published_handoff(alternate.parent)['sources']
        gcc = [row for row in rows if row['package'] == 'gcc']
        self.assertEqual(len(gcc), 2)
        self.assertEqual({row['version'] for row in gcc}, {'17.1.3'})
        self.assertEqual(len({row['sha256'] for row in gcc}), 1)

    def test_failed_complete_resolution_does_not_construct_or_publish(self):
        original = self.synthetic_verify
        def fail(source, observation, *args):
            if source.discovery.host_package == 'tar':
                raise SelectionError('fixture verification failure')
            return original(source, observation, *args)
        self.acquire.side_effect = fail
        workspace = self.directory('failed-stage')
        with self.assertRaisesRegex(SelectionError, 'fixture verification failure'):
            ct.run_stage(workspace, certificates=self.certificates)
        self.construct.assert_not_called()
        self.assertFalse((workspace/'artifacts').exists())



@unittest.skipUnless(sys.platform == "linux", "Linux shell recipe fixture")
class PythonReleaseRecipeTests(unittest.TestCase):
    """Run the maintained recipes with synthetic compilation and installation."""

    def run_recipe(self, recipe, selected, interpreter, installed_series):
        with tempfile.TemporaryDirectory(prefix='fs006-python-') as tmp:
            base = Path(tmp)
            source, build, root, tools = (base/name for name in
                                          ('source', 'build', 'root', 'tools'))
            for directory in (source, build, root, tools):
                directory.mkdir()

            def executable(path, content):
                path.write_text(content, encoding='utf-8')
                path.chmod(0o755)

            executable(source/'configure', "#!/bin/bash\nexit 0\n")
            executable(tools/'fixture-python', f"#!{sys.executable}\n" + """import os
import sys
assert sys.argv[1] == '-c'
code = sys.argv[2]
sys.argv = ['-c', *sys.argv[3:]]
sys.version_info = tuple(map(int, os.environ['FIXTURE_BUILD_VERSION'].split('.')))
exec(code)
""")
            executable(tools/'make', """#!/bin/bash
set -euo pipefail
case " $* " in
  *" python "*)
    cp "$FIXTURE_INTERPRETER" "$PWD/python"
    ;;
  *" install "*)
    mkdir -p "$DISTRO_ROOT_DIR/usr/bin"
    touch "$DISTRO_ROOT_DIR/usr/bin/python$FIXTURE_INSTALL_SERIES"
    chmod +x "$DISTRO_ROOT_DIR/usr/bin/python$FIXTURE_INSTALL_SERIES"
    ln -s "python$FIXTURE_INSTALL_SERIES" "$DISTRO_ROOT_DIR/usr/bin/python3"
    ;;
esac
""")
            env = dict(os.environ, PATH=str(tools)+os.pathsep+os.defpath,
                       DISTRO_SOURCE_DIR=str(source), DISTRO_BUILD_DIR=str(build),
                       DISTRO_ROOT_DIR=str(root), DISTRO_TARGET='x86_64-distro-linux-gnu',
                       DISTRO_JOBS='1', FIXTURE_INTERPRETER=str(tools/'fixture-python'),
                       FIXTURE_BUILD_VERSION=interpreter,
                       FIXTURE_INSTALL_SERIES=installed_series)
            env.pop('DISTRO_PACKAGE_VERSION', None)
            if selected is not None:
                env['DISTRO_PACKAGE_VERSION'] = selected
            path = Path(__file__).resolve().parents[1]/'src/build'/recipe
            result = subprocess.run(['/bin/bash', str(path)], env=env,
                                    cwd=build, capture_output=True, text=True)
            return result, (root/'usr/bin/python3').exists()

    recipes = ('bootstrap/cross-chroot/recipes/python.sh', 'recipes/python.sh')

    def test_selected_release_controls_both_recipes(self):
        for recipe in self.recipes:
            for release, series in [('3.13.11', '3.13'), ('3.14.10', '3.14'),
                                    ('3.15.2', '3.15')]:
                with self.subTest(recipe=recipe, release=release):
                    result, installed = self.run_recipe(recipe, release, release, series)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue(installed)

    def test_cross_recipe_rejects_mismatched_build_interpreter(self):
        result, installed = self.run_recipe(self.recipes[0], '3.14.10', '3.14.9', '3.14')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('build-side Python does not match selected release', result.stderr)
        self.assertFalse(installed)

    def test_recipes_reject_wrong_installed_series(self):
        for recipe in self.recipes:
            with self.subTest(recipe=recipe):
                result, _ = self.run_recipe(recipe, '3.14.10', '3.14.10', '3.13')
                self.assertNotEqual(result.returncode, 0)

    def test_recipes_reject_missing_or_unsupported_release(self):
        for recipe in self.recipes:
            for release in (None, '3.14', '3.14.10rc1'):
                with self.subTest(recipe=recipe, release=release):
                    result, installed = self.run_recipe(recipe, release, '3.14.10', '3.14')
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(installed)


if __name__ == '__main__':
    unittest.main()
