"""FS-004 bounded mechanical contracts; qualified-host evidence is separate.

Run individually through product Validation until reviewed Planning activates
and binds the applicable requirements. No network or toolchain rebuild here.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fs003_tasks import _check

ROOT = Path(__file__).resolve().parents[2]


def selection_contract() -> bool:
    return _check('''
from dataclasses import replace
from build.native_catalog import load_native_catalog
VERSIONS = {
    'filesystem': '1', 'bash': '5.3', 'coreutils': '9.10', 'sed': '4.10',
    'grep': '3.12', 'gawk': '5.4.0', 'make': '4.4.1',
    'diffutils': '3.12', 'tar': '1.35', 'binutils': '2.47',
    'gcc': '16.2.0', 'linux-headers': '7.1.8', 'glibc': '2.44',
    'findutils': '4.10.0',
    'rsync': '3.5.2',
    'gzip': '1.15',
    'm4': '1.4.21',
    'bison': '3.8.2',
    'python': '3.13.11',

}
from build.native_manifest import CATALOG, load_native_manifests, plan_selected_native_dependencies
from build.native_recipe_bindings import inspect_native_recipe_bindings
from build.native_selection import resolve_native_dependencies
from build.selection import SelectionError
catalog=load_native_catalog(CATALOG)
assert len(catalog)==19 and {p.name:p.version for p in catalog}==VERSIONS
assert {p.name for p in catalog if p.kind=='local'}=={'filesystem'}
assert all(p.checksum and len(p.checksum)==64 for p in catalog if p.kind=='upstream')
bindings=inspect_native_recipe_bindings()
assert {(b.name,b.version,b.checksum) for b in bindings}=={(p.name,p.version,p.checksum) for p in catalog}
from pathlib import Path
assert all(b.recipe.name==b.name+'.sh' for b in bindings)
assert all(b.recipe.parent==Path('product/src/build/recipes').resolve() for b in bindings)
manifest=load_native_manifests()
imported={n:VERSIONS[n] for n in ('gcc','make','bash','binutils')}
plan=plan_selected_native_dependencies(imported=imported)
assert plan==plan_selected_native_dependencies(imported=imported)
assert set(plan.installed_order)==set(VERSIONS)==set(plan.construction_order)
assert plan.installed_order[0]=='filesystem'
for name,m in manifest.items():
    assert not m.dependencies
    expected=tuple((n,VERSIONS[n]) for n in sorted(set(m.runtime_dependencies)|set(m.build_link_dependencies)))
    assert plan.installed_relationships[name]==expected
    for dep,_ in expected:assert plan.installed_order.index(dep)<plan.installed_order.index(name)
    for dep in set(m.build_tools)|set(m.build_link_dependencies):
        if dep not in imported:assert plan.construction_order.index(dep)<plan.construction_order.index(name)
def rejects(fn):
    try:fn()
    except SelectionError:pass
    else:raise AssertionError('invalid native dependency selection accepted')
rejects(lambda:resolve_native_dependencies(VERSIONS,manifest,imported={**imported,'gcc':'0'}))
rejects(lambda:resolve_native_dependencies({n:v for n,v in VERSIONS.items() if n!='filesystem'},manifest,imported={**imported,'filesystem':'1'}))
for field in ('runtime_dependencies','build_tools'):
    changed=dict(manifest)
    changed['filesystem']=replace(manifest['filesystem'],**{field:('sed',)})
    # Sed needs filesystem at runtime; for construction explicitly add the reverse edge.
    if field=='build_tools':changed['sed']=replace(manifest['sed'],build_tools=('filesystem',))
    rejects(lambda:resolve_native_dependencies(VERSIONS,changed,imported=imported))
from pathlib import Path
from types import SimpleNamespace
from build.configuration import load_source_catalog, load_operations
from build.selection import load_manifests
from build.native_request import NativeRequest, repository_selections, resolve_installed_request
from build.resolution import PackageIdentity
build=Path('product/src/build').resolve()
all_manifests=load_manifests(build/'packages')
ops=load_operations(build/'lists/native-production.yaml',load_source_catalog(build/'lists/sources.yaml',all_manifests),build,publishable=True)
assert len(ops)==20 and all(o.recipe.parent==build/'recipes' for o in ops)
assert all(o.recipe.read_bytes().startswith(b'#!/usr/bin/env bash\\n') for o in ops)
ids=tuple(PackageIdentity(o.source.package,o.source.version,o.output.architecture,o.output.revision) for o in ops)
request=NativeRequest(ops,all_manifests,ids,'0'*40)
records=repository_selections(request)
assert set(records)==set(VERSIONS)|{'distro-buildroot'}
for name in VERSIONS:
    ident,relations,policy=records[name]
    assert ident==dict(name=name,version=VERSIONS[name],architecture='x86_64',revision=1)
    assert relations==[dict(name=n,version=v) for n,v in plan.installed_relationships[name]]
    assert policy=='required'
installed=tuple((i.name,i.version,i.architecture,i.revision) for i in ids)
resolved=resolve_installed_request(request,SimpleNamespace(identities=installed),evidence='a'*64,package='sed')
operation,=resolved.operations
assert operation.selection.id=='sed'
assert all(p.origin=='installed' and p.reference=='a'*64 for p in operation.prerequisites)
assert [(i.name,i.version) for i in operation.installed_relationships]==list(plan.installed_relationships['sed'])
rejects(lambda:resolve_installed_request(request,SimpleNamespace(identities=installed[:-1]),evidence='a'*64,package='sed'))
rejects(lambda:resolve_installed_request(request,SimpleNamespace(identities=installed+(installed[0],)),evidence='a'*64,package='sed'))
''')


def bootstrap_input_contract() -> bool:
    return _check('''
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from build.native_collection_controller import prepare_collection
from build.bootstrap.distro_buildroot_import import BuildrootImportError
from build.selection import SelectionError
with TemporaryDirectory(prefix='fs004-input-') as d:
    base=Path(d).resolve(); work=base/'work';work.mkdir()
    (work/'occupied').write_text('preserve')
    with patch('build.native_collection_controller.restore_cross_chroot') as restore:
        try:prepare_collection(work,base/'cross-chroot.tar.xz',base,'0'*40)
        except SelectionError:pass
        else:raise AssertionError('nonempty workspace accepted')
        restore.assert_not_called()
    assert (work/'occupied').read_text()=='preserve'
    (work/'occupied').unlink()
    with patch('build.native_collection_controller.plan_native_packages_from_handoff') as plan:
        try:prepare_collection(work,base/'cross-chroot.tar.xz',base,'0'*40)
        except BuildrootImportError:pass
        else:raise AssertionError('missing handoff accepted')
        plan.assert_not_called()
''')


def shared_execution_contract() -> bool:
    return _check('''
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from build.native_sandbox import native_recipe_command, SandboxError
from build.native_recipe_bindings import STAGE
from build.native_collection_controller import produce_one_native_package
from build.native_package_execution import NativePackageStep
from build.selection import SelectionError
from build import native_production, native_closure
from build.construction import construct
from build.native_output import execute_staged
from build import native_output, native_package_execution
assert native_production.construct is construct
assert native_output.run_native_recipe is native_package_execution.run_native_recipe
assert native_closure.construct is construct
with TemporaryDirectory(prefix='fs004-sandbox-') as d:
    base=Path(d).resolve(); work=base/'work'; stage=base/'stage'
    work.mkdir();stage.mkdir();(work/'source').mkdir();(work/'build').mkdir()
    recipe=STAGE/'recipes/sed.sh'
    commands=[]
    with patch('build.native_sandbox._bwrap',return_value='/usr/bin/bwrap'):
        for provider in ('bootstrap','managed'):
            root=base/provider;root.mkdir()
            cmd=native_recipe_command(work,root,stage,recipe,source_dir='/work/source',build_dir='/work/build',package='sed',version='4.10',step_id='sed',target='x86_64-distro-linux-gnu')
            binds=[tuple(cmd[i:i+3]) for i,value in enumerate(cmd) if value in ('--bind','--ro-bind')]
            assert binds==[('--ro-bind',str(root),'/'),('--bind',str(work),'/work'),('--bind',str(stage),'/install'),('--ro-bind',str(recipe.resolve()),'/recipe/selected.sh')]
            assert '--clearenv' in cmd and '--unshare-net' in cmd
            assert cmd[-2:]==['/bin/bash','/recipe/selected.sh']
            commands.append([('<provider>' if x==str(root) else x) for x in cmd])
        assert commands[0]==commands[1]
        (stage/'occupied').write_text('preserve')
        try:native_recipe_command(work,root,stage,recipe,source_dir='/work/source',build_dir='/work/build',package='sed',version='4.10',step_id='sed',target='x86_64-distro-linux-gnu')
        except SandboxError:pass
        else:raise AssertionError('nonempty stage accepted')
    assert (stage/'occupied').read_text()=='preserve'
''')


def manage_install_contract() -> bool:
    return _check('''
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from manage.package import create, verify, PackageError, _json_bytes
from manage.repository import publish, verify_repository, verified_publication_records, match_selected_records, repository_index_digest
from manage.install import install_package, resolve_package
from manage.installed_state import verify_installed_package
from manage.layout import LINKS,DIRECTORIES,canonical_claims
from manage.cli import main
from build.native_managed_provider import authenticate_installed_buildroot
from build.selection import SelectionError

def rejects(fn, error=PackageError):
    try:fn()
    except error:pass
    else:raise AssertionError('invalid operation accepted')

def identity(name,version='1',arch='x86_64'):
    return dict(name=name,version=version,architecture=arch,revision=1)
def rec(name,needs=(),paths=(),version='1',arch='x86_64'):
    return dict(identity=identity(name,version,arch),relationships=[dict(name=n,version=v) for n,v in sorted(needs)],paths=list(paths))
# Exercise dependency resolution separately from archive verification using
# synthetic verified-index fixtures; the real archive tests follow below.
a=rec('alpha');b=rec('beta',[('alpha','1')]);c=rec('distro-buildroot',[('beta','1')])
for records in ([c,b,a],[a,c,b]):
    with patch('manage.install.verify_repository',return_value={'packages':records}):
        assert [r['identity']['name'] for r in resolve_package(Path('/unused'),'distro-buildroot')]==['alpha','beta','distro-buildroot']
for records in ([c,b], [a,a,b,c], [rec('alpha',[('beta','1')]),b,c], [rec('alpha',version='2'),b,c], [rec('alpha',arch='aarch64'),b,c]):
    with patch('manage.install.verify_repository',return_value={'packages':records}):
        rejects(lambda:resolve_package(Path('/unused'),'distro-buildroot'))
fs=rec('filesystem',paths=[dict(path=n,type='directory',mode=m) for n,m in DIRECTORIES.items()]+[dict(path=n,type='symlink',mode=0o777,target=t[0]) for n,t in LINKS.items()])
def leaf(name,path):return rec(name,paths=[dict(path=path,type='file',mode=0o755)])
canonical_claims([fs,leaf('alpha','bin/tool')])
rejects(lambda:canonical_claims([fs,leaf('alpha','bin/tool'),leaf('beta','usr/bin/tool')]))
rejects(lambda:canonical_claims([fs,rec('alpha',paths=[dict(path='usr/bin',type='directory',mode=0o700)])]))
rejects(lambda:canonical_claims([leaf('alpha','.distro/installed.json')]))
with TemporaryDirectory(prefix='fs004-manage-') as d:
    base=Path(d).resolve();repo=base/'repo';repo.mkdir()
    def exchange(name,needs=(),payload=True,policy=None):
        p=base/('exchange-'+name);(p/'payload').mkdir(parents=True)
        if payload:
            f=p/'payload/usr/bin'/name;f.parent.mkdir(parents=True);f.write_bytes(name.encode())
        selection=dict(schema_version=1,identity=identity(name),relationships=[dict(name=n,version='1') for n in sorted(needs)])
        if policy is not None:selection['payload_policy']=policy
        (p/'selection.json').write_bytes(_json_bytes(selection))
        return p
    # Cygwin cannot supply the Linux fsync contract; keep actual filesystem
    # operations and test transaction ordering, not durability on this host.
    with patch('manage.repository.os.fsync',return_value=None):
        for name,needs,payload in [('alpha',(),True),('beta',('alpha',),True),('distro-buildroot',('beta',),False),('unrelated',(),True)]:
            e=exchange(name,needs,payload,'empty' if not payload else None);artifact=create(name,e)
            if not payload:assert verify(artifact)['paths']==[] and verify(artifact)['payload_policy']=='empty'
            publish(name,repo,e)
        rejects(lambda:create('empty',exchange('empty',payload=False)))
        rejects(lambda:create('missing-policy',exchange('missing-policy',('alpha',),False)))
        rejects(lambda:create('bad-policy',exchange('bad-policy',('alpha',),False,'invalid')))
        rejects(lambda:create('no-deps',exchange('no-deps',(),False,'empty')))
        rejects(lambda:create('unexpected-payload',exchange('unexpected-payload',('alpha',),True,'empty')))
        alternate=exchange('alternate-meta',('alpha',),False,'empty')
        assert verify(create('alternate-meta',alternate))['payload_policy']=='empty'
        # A valid alternate metapackage can publish and install by ordinary name.
        alternate_repo=base/'alternate-repo';alternate_repo.mkdir()
        publish('alpha',alternate_repo,base/'exchange-alpha')
        publish('alternate-meta',alternate_repo,alternate)
        alternate_root=base/'alternate-root'
        install_package(alternate_repo,alternate_root,'alternate-meta')
        assert (alternate_root/'usr/bin/alpha').read_bytes()==b'alpha'
        selection=json.loads((alternate/'selection.json').read_bytes())
        selection.pop('payload_policy')
        (alternate/'selection.json').write_bytes(_json_bytes(selection))
        rejects(lambda:publish('alternate-meta',repo,alternate))
        before=(repo/'index.json').read_bytes();root=base/'installed'
        records=verified_publication_records(repo)
        wanted={'alpha':(identity('alpha'),[],'required'),
                'distro-buildroot':(identity('distro-buildroot'),
                 [dict(name='beta',version='1')],'empty')}
        assert set(match_selected_records(records,wanted,require_all=True))==set(wanted)
        assert len(records)==4
        rejects(lambda:match_selected_records(records+[
            next(r for r in records if r['identity']['name']=='alpha')],wanted))
        rejects(lambda:match_selected_records(records,{'alpha':(identity('alpha','2'),[],'required')}))
        rejects(lambda:match_selected_records(records,{'alpha':(identity('alpha'),[],'empty')}))
        rejects(lambda:match_selected_records(records,{'alpha':(identity('alpha'),[dict(name='beta',version='1')],'required')}))
        rejects(lambda:match_selected_records(records,{'missing':(identity('missing'),[],'required')},require_all=True))
        assert not match_selected_records(records,{'missing':(identity('missing'),[],'required')})
        assert verified_publication_records(base/'absent')==[] and not (base/'absent').exists()
        blocked=base/'blocked';blocked.mkdir();(blocked/'.publish.lock').write_text('stale')
        rejects(lambda:verified_publication_records(blocked))
        (blocked/'.publish.lock').unlink();(blocked/'orphan').write_text('orphan')
        rejects(lambda:verified_publication_records(blocked))
        assert repository_index_digest(repo)==__import__('hashlib').sha256(before).hexdigest()
        assert main(['install','--package','distro-buildroot','--repo',str(repo),'--root',str(root)])==0
        state=json.loads((root/'.distro/installed.json').read_text())
        assert state['status']=='installed' and state['selection']=='distro-buildroot'
        assert [r['identity']['name'] for r in state['packages']]==['alpha','beta','distro-buildroot']
        assert (root/'usr/bin/alpha').read_bytes()==b'alpha'
        assert (root/'usr/bin/beta').read_bytes()==b'beta'
        assert verify_installed_package(root,repo,"distro-buildroot")==authenticate_installed_buildroot(root,repo)
        assert main(["verify-installed","--package","distro-buildroot","--repo",str(repo),"--root",str(root)])==0
        (root/'usr/bin/alpha').write_bytes(b'tampered')
        rejects(lambda:verify_installed_package(root,repo,'distro-buildroot'))
        rejects(lambda:authenticate_installed_buildroot(root,repo),SelectionError)
        assert main(['verify-installed','--package','distro-buildroot','--repo',str(repo),'--root',str(root)])!=0
        rejects(lambda:install_package(repo,root,'distro-buildroot'))
        assert (root/'usr/bin/alpha').read_bytes()==b'tampered'
        interrupted=base/'interrupted'
        with patch('manage.install._install_payload',side_effect=OSError('injected extraction failure')):
            rejects(lambda:install_package(repo,interrupted,'distro-buildroot'),OSError)
        assert not interrupted.exists() and not (base/'.interrupted.install.lock').exists()
        locked=base/'locked';lock=base/'.locked.install.lock';lock.write_text('stale')
        rejects(lambda:install_package(repo,locked,'distro-buildroot'))
        assert lock.read_text()=='stale' and not locked.exists()
        index=verify_repository(repo)
        artifact=repo/'artifacts'/next(r['artifact']['filename'] for r in index['packages'] if r['identity']['name']=='alpha')
        artifact.write_bytes(b'corrupt')
        rejects(lambda:install_package(repo,base/'corrupt','distro-buildroot'))
        assert not (base/'corrupt').exists() and (repo/'index.json').read_bytes()==before
''')


def production_dispatch_contract() -> bool:
    return _check('''
import sys
from importlib.abc import MetaPathFinder
class DenyBootstrap(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'build.bootstrap' or fullname.startswith('build.bootstrap.') or fullname in ('build.native_production', 'build.native_collection_controller', 'build.native_imported_capabilities'):
            raise AssertionError('ordinary Build loaded Bootstrap: ' + fullname)
blocker = DenyBootstrap()
sys.meta_path.insert(0, blocker)
from build.cli import main
from build import native_closure
from build.target import TARGET
from unittest.mock import patch
with patch('build.cli.build_package') as produce:
    assert main(['--package','sed','--root','/work','--repo','/input','--publish','/output'])==0
    produce.assert_called_once()
assert not any(n == 'build.bootstrap' or n.startswith('build.bootstrap.') for n in sys.modules)
assert native_closure.TARGET == TARGET
sys.meta_path.remove(blocker)
from pathlib import Path
from unittest.mock import patch
from build.cli import main
from build.native_collection_controller import produce_one_native_package
from build import native_production, native_closure
from build.construction import construct
assert native_production.construct is construct
assert native_closure.construct is construct
args=['--package','sed','--root','/work','--repo','/input','--publish','/output']
with patch('build.cli.build_package') as produce:
    assert main(args)==0
    produce.assert_called_once_with('sed',Path('/work'),Path('/input'),Path('/output'))
with patch('build.cli.build_package',side_effect=RuntimeError('injected failure')):
    assert main(args)!=0
args=['distro-buildroot','--root','/work','--cross-chroot','/archive','--publish','/output']
with patch('build.cli.run_package_production') as bootstrap:
    try:main(args[:-2])
    except SystemExit as exc:assert exc.code==2
    else:raise AssertionError('bootstrap accepted missing publication destination')
    bootstrap.assert_not_called()
    assert main(args)==0
    bootstrap.assert_called_once_with(Path('/work'),Path('/archive'),Path('/output'))
with patch('build.cli.run_package_production',side_effect=RuntimeError('injected failure')):
    assert main(args)!=0
''')



def payload_policy_contract() -> bool:
    """Exercise the real shared constructor with a simulated recipe boundary."""
    return _check('''
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from build.native_collection_controller import produce_one_native_package
from build.native_package_execution import NativePackageStep
from build.selection import SelectionError
import json
with TemporaryDirectory(prefix='fs004-payload-') as d:
    base=Path(d).resolve(); provider=base/'provider';provider.mkdir()
    manage=base/'manage';manage.touch(); repo=base/'repo';repo.mkdir()
    (provider/'sentinel').write_text('unchanged')
    for i,(policy,emit,mutate,success) in enumerate([
            ('empty',False,False,True),('required',True,False,True),
            ('empty',True,False,False),('required',False,False,False),
            ('required',True,True,False)]):
        work=base/str(i);work.mkdir()
        step=NativePackageStep(None,'sample','1',base/'recipe',(), 'local',policy)
        def prepare(step,build,cache,repository):
            source=build/'source'; construction=build/'construction'
            source.mkdir();construction.mkdir();return source,construction
        def recipe(build,root,stage,selected,**kwargs):
            if emit:(stage/'output').write_text('payload')
            if mutate:(root/'sentinel').write_text('modified')
        with patch('build.native_collection_controller.prepare_native_package',side_effect=prepare), patch('build.native_package_execution.run_native_recipe',side_effect=recipe) as execute, patch('build.native_collection_controller._manage_create_publish') as publish:
            try:
                exchange=produce_one_native_package(step,workspace=work,repository_root=repo,selected_provider=provider,source_repository=base,manage=manage,jobs=1)
            except (SelectionError,RuntimeError,ValueError):
                assert not success
                publish.assert_not_called()
            else:
                assert success
                publish.assert_called_once()
                assert bool(list((exchange/'payload').iterdir()))==emit
                selection=json.loads((exchange/'selection.json').read_text())
                assert selection['identity']['name']=='sample'
                assert selection.get('payload_policy','required')==policy
            execute.assert_called_once()
        (provider/'sentinel').write_text('unchanged')
        # Exercise the migrated native boundary as well as the transitional ordinary path.
        from types import SimpleNamespace
        from build.native_output import execute_staged
        stage=work/'new-stage';stage.mkdir()
        op=SimpleNamespace(selection=SimpleNamespace(
            recipe=base/'recipe',source=SimpleNamespace(package='sample',version='1'),
            id='sample',output=SimpleNamespace(payload_policy=policy)))
        with patch('build.native_output.run_native_recipe',side_effect=recipe) as execute:
            try:
                execute_staged(op,work,provider,stage,work/'source',work/'construction',
                               target='x86_64-distro-linux-gnu',jobs=1)
            except SelectionError:
                assert not success
            else:
                assert success
            execute.assert_called_once()
        (provider/'sentinel').write_text('unchanged')
''')


def publication_integrity_contract() -> bool:
    """Retain ordinary publication interruption and ownership coverage."""
    from fs003_tasks import publication_integrity_contract as ordinary_contract
    return ordinary_contract()

def _historical_qualified_host_evidence_contract() -> bool:
    """Check the recorded evidence, not replay the qualified-host build."""
    path = ROOT / 'product/validation/fs004-qualified-host-evidence.json'
    try:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != 'ef3c0cb9be13baf689b057891c521472014ca49fa9acf1c2b140adb2af81ce62':
            return False
        data = json.loads(raw)
        clean = data['clean_production']
        standalone = data['standalone_production']
        elf = data['elf_audit']
        output = data['representative_output']
        negative = data['negative_tests']
        return (
            data['functional_set'] == 'FS-004'
            and data['source_revision'] == '1f535a1b3f329478671dc1edd781e3b9a724347d'
            and data['design_revision'] == '78dfe0072e6e7f2f6978276b86bd7a7dc16b94e2'
            and clean['published_payloads_reused'] == 0
            and clean['payload_packages_published'] == 19
            and len(clean['artifact_sha256']) == 20
            and clean['controller_pass_marker_observed'] is True
            and clean['shell_exit_status'] is None
            and standalone['exit_status'] == 0
            and standalone['original_stage1b_and_bootstrap_paths_unavailable'] is True
            and standalone['verified_installed_packages'] == 20
            and standalone['input_index_before_sha256'] == standalone['input_index_after_sha256'] == clean['repository_index_sha256']
            and standalone['output'] == clean['independent_proof']
            and elf['reported_files_checked'] == elf['reported_dynamic_closure_verified'] + elf['reported_no_dt_needed']
            and elf['reported_files_checked'] > 0
            and elf['reported_failures'] == 0
            and elf['reported_pipeline_statuses'] == [0, 0]
            and output['staged_executable_sha256'] == output['published_executable_sha256']
            and output['artifact_sha256'] == standalone['output']['artifact_sha256']
            and output['archive_member'] == 'payload/usr/bin/sed'
            and output['archive_member_mode'] == 0o755
            and output['interpreter'] == '/lib64/ld-linux-x86-64.so.2'
            and output['needed'] == ['libc.so.6']
            and output['functional_substitution_passed'] is True
            and output['published_repository_verified'] is True
            and output['verified_provider_packages'] == 20
            and output['runtime_pipeline_statuses'] == output['correspondence_pipeline_statuses'] == [0, 0]
            and negative['input_index_preserved'] is True
            and negative['verified_original_packages'] == 20
            and negative['pipeline_statuses'] == [0, 0]
            and len(data['supplemental_transcript_sha256']) == 5
        )
    except (OSError, ValueError, KeyError, TypeError):
        return False


def qualified_host_evidence_contract() -> bool:
    """Check the recorded evidence, not replay the qualified-host build."""
    path = ROOT / 'product/validation/fs004-final-qualified-host-evidence.json'
    try:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != '568df268b1ae3bead8f1d47218811ecfd016c3ed3179eb60fcdc308e16f5e527':
            return False
        data = json.loads(raw)
        clean = data['clean_production']
        standalone = data['standalone_production']
        elf = data['elf_audit']
        output = data['representative_output']
        negative = data['negative_tests']
        return (
            data['functional_set'] == 'FS-004'
            and data['source_revision'] == 'f2dbd76d1fcea77021501229f2df0776186328e1'
            and data['design_revision'] == '78dfe0072e6e7f2f6978276b86bd7a7dc16b94e2'
            and clean['published_payloads_reused'] == 0
            and clean['payload_packages_published'] == 19
            and len(clean['artifact_sha256']) == 20
            and clean['controller_pass_marker_observed'] is True
            and clean['shell_exit_status'] == 0
            and clean['pipeline_statuses'] == clean['integrity_pipeline_statuses'] == [0, 0]
            and clean['verified_repository_packages'] == clean['verified_installed_packages'] == 20
            and clean['metapackage_payload_policy'] == 'empty'
            and clean['metapackage_paths'] == []
            and clean['metapackage_members'] == ['control/manifest.json']
            and clean['metapackage_relationship_count'] == 19
            and standalone['exit_status'] == 0
            and standalone['original_stage1b_and_bootstrap_paths_unavailable'] is True
            and standalone['verified_installed_packages'] == 20
            and standalone['input_index_before_sha256'] == standalone['input_index_after_sha256'] == clean['repository_index_sha256']
            and standalone['output'] == clean['independent_proof']
            and elf['reported_files_checked'] == elf['reported_dynamic_closure_verified'] + elf['reported_no_dt_needed']
            and elf['reported_files_checked'] > 0
            and elf['reported_failures'] == 0
            and elf['reported_pipeline_statuses'] == [0, 0]
            and output['staged_executable_sha256'] == output['published_executable_sha256']
            and output['artifact_sha256'] == standalone['output']['artifact_sha256']
            and output['archive_member'] == 'payload/usr/bin/sed'
            and output['interpreter'] == '/lib64/ld-linux-x86-64.so.2'
            and output['needed'] == ['libc.so.6']
            and output['functional_substitution_passed'] is True
            and output['published_repository_verified'] is True
            and output['verified_provider_packages'] == 20
            and output['combined_pipeline_statuses'] == [0, 0]
            and negative['input_index_preserved'] is True
            and negative['verified_original_packages'] == 20
            and negative['pipeline_statuses'] == [0, 0]
            and len(data['supplemental_transcript_sha256']) == 6
            and standalone['pipeline_statuses'] == [0, 0]
            and standalone['original_inputs_restored'] is True
            and output['verification_revision'] == data['source_revision']
            and negative['rejected_exit_status'] == 1
            and len(negative['rejected']) == 5
            and set(negative['qualified_host_regression_tasks']) == {'fs004-payload-policy', 'fs004-manage-install', 'fs004-publication-integrity'}
            and all(data['mechanical_tasks'].get(task) == 0 for task in negative['qualified_host_regression_tasks'])
            and _historical_qualified_host_evidence_contract()
        )
    except (OSError, ValueError, KeyError, TypeError):
        return False


def traceability_contract() -> bool:
    """Require exact active mechanical coverage, without binding semantic-only requirements."""
    import re
    from validate_product import TASKS, manifest_tasks
    try:
        spec = (ROOT / 'product/specs/FS-004-stage1c-native-buildroot-completion.md').read_text(encoding='utf-8')
        bindings = json.loads((ROOT / 'product/validation/requirement-evaluation.json').read_text(encoding='utf-8'))['bindings']
        sections = re.split(r'(?=^### FS-004-NR-\d{3})', spec, flags=re.M)
        classified = {}
        active = set()
        for section in sections:
            match = re.match(r'### (FS-004-NR-\d{3})', section)
            if not match:
                continue
            name = match.group(1)
            classification = re.findall(r'^\*\*Classification: ([MBS])\*\*$', section, re.M)
            state = re.findall(r'^\*\*State: (.*?)\*\*$', section, re.M)
            if name in classified or len(classification) != 1 or state not in ([], ['Inactive']):
                return False
            classified[name] = classification[0]
            if not state and classification[0] in ('M', 'B'):
                active.add(name)
        expected = {f'FS-004-NR-{n:03d}': ('S' if n in (16, 17) else 'M' if n == 15 else 'B') for n in range(1, 20)}
        if classified != expected:
            return False
        bound = {}
        for binding in bindings:
            name = binding['requirement']
            if not name.startswith('FS-004-'):
                continue
            required = binding['tasks']
            if name in bound or not required or len(required) != len(set(required)):
                return False
            if not all(t in TASKS and t.startswith('fs004-') for t in required):
                return False
            bound[name] = required
        if set(bound) != active:
            return False
        if 'FS-004-NR-015' in active and bound['FS-004-NR-015'] != ['fs004-traceability']:
            return False
        scheduled = set(manifest_tasks())
        return all(set(required) <= scheduled for required in bound.values())
    except (OSError, ValueError, KeyError, TypeError):
        return False
