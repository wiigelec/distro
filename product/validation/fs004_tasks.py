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


def common_source_configuration_contract() -> bool:
    """Exercise shared source authority and controlled selection variation."""
    return _check(r'''
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import yaml
from build.configuration import load_source_catalog, load_operations
from build.selection import load_manifests, SelectionError

root = Path('product/src/build').resolve()
manifests = load_manifests(root / 'packages')
source_path = root / 'lists/sources.yaml'
source_data = yaml.safe_load(source_path.read_text())
catalog = load_source_catalog(source_path, manifests)
from fs006_validation_fixture import fixture_frozen
frozen=fixture_frozen()
native = root / 'lists/native-production.yaml'
cross_ops = frozen.operations['1A']
native_ops = load_operations(native, catalog, root, publishable=True)
gcc = [o for o in cross_ops if o.source.package == 'gcc']
assert len(gcc) == 2 and gcc[0].id != gcc[1].id
assert gcc[0].source is gcc[1].source
assert next(o for o in frozen.operations['1C'] if o.source.package == 'gcc').source is gcc[0].source

def rejects(fn):
    try:
        fn()
    except SelectionError:
        return
    raise AssertionError('invalid configuration accepted')

with TemporaryDirectory(prefix='fs005-selection-') as d:
    base = Path(d)
    sources = base / 'sources.yaml'
    operations = base / 'operations.yaml'
    def write(path, data):
        path.write_text(yaml.safe_dump(data), encoding='utf-8')
    original = {'schema_version':1,'operations':[
        {'id':o.id,'source':next(k for k,v in catalog.sources.items() if v==o.source),
         'recipe':o.recipe.relative_to(root).as_posix(),'supplements':[next(k for k,v in catalog.supplements.items() if v==p) for p in o.supplements]}
        for o in cross_ops]}
    # Synthetic pins only: no source acquisition or upstream authenticity claim.
    varied = deepcopy(source_data)
    gcc_ref = next(k for k, v in catalog.sources.items() if v == gcc[0].source)
    gmp_ref = next(k for k, v in catalog.supplements.items() if v.package == 'gcc' and v.name == 'gmp')
    varied['sources']['gcc-fixture'] = dict(package='gcc', version='99.1', checksum='a'*64)
    varied['supplements']['gcc-gmp-fixture'] = dict(package='gcc', name='gmp', version='99.2', checksum='b'*64)
    write(sources, varied)
    alternate = load_source_catalog(sources, manifests)
    changed = deepcopy(original)
    for op in changed['operations']:
        if op['source'] == gcc_ref:
            op['source'] = 'gcc-fixture'
            op['id'] += '-fixture'
            op['supplements'] = ['gcc-gmp-fixture' if s == gmp_ref else s for s in op['supplements']]
    write(operations, changed)
    selected = load_operations(operations, alternate, root, publishable=False)
    varied_gcc = [o for o in selected if o.source.package == 'gcc']
    assert len(varied_gcc) == 2 and all(o.source.version == '99.1' for o in varied_gcc)
    assert varied_gcc[0].source is varied_gcc[1].source
    assert any(s.name == 'gmp' and s.version == '99.2' for s in varied_gcc[0].supplements)
    assert [o.id for o in varied_gcc] == [o.id + '-fixture' for o in gcc]
    assert [o.recipe for o in selected] == [o.recipe for o in cross_ops]
    for checksum in (gcc[0].source.checksum, 'f'*64):
        invalid = deepcopy(source_data)
        invalid['sources']['duplicate-gcc'] = dict(package='gcc', version=gcc[0].source.version, checksum=checksum)
        write(sources, invalid)
        rejects(lambda: load_source_catalog(sources, manifests))
    for field, value in [('source', 'missing'), ('recipe', '../outside.sh'), ('supplements', ['missing']), ('verify', False)]:
        invalid = deepcopy(original)
        invalid['operations'][0][field] = value
        write(operations, invalid)
        rejects(lambda: load_operations(operations, catalog, root, publishable=False))
    invalid = deepcopy(original)
    invalid['operations'][1]['id'] = invalid['operations'][0]['id']
    write(operations, invalid)
    rejects(lambda: load_operations(operations, catalog, root, publishable=False))
    sources.write_text('schema_version: 1\nschema_version: 1\nsources: {}\nsupplements: {}\n')
    rejects(lambda: load_source_catalog(sources, manifests))
''')


def common_resolution_contract() -> bool:
    """Exercise provider authority, ordering and independent installed relationships."""
    return _check(r'''
from dataclasses import replace
from pathlib import Path
from build.configuration import OperationSelection, SourcePin, PackageOutput
from build.resolution import PackageIdentity, PrerequisiteProvider, resolve_selection
from build.selection import Manifest, Source, SelectionError
from build.native_request import NativeRequest, resolve_native_request, resolve_installed_request
from types import SimpleNamespace


def rejects(fn):
    try:
        fn()
    except SelectionError:
        return
    raise AssertionError('invalid resolution accepted')

source = Source('https://example.invalid/{version}.tar.xz','sha256')
recipe = Path('fixture.sh')  # Resolution does not execute or authenticate recipes.
def op(name, operation, output=None, version='1'):
    return OperationSelection(operation,SourcePin(name,version,'a'*64),recipe,(),output)

manifests = {
    'tool': Manifest('tool',source,(),('bash',),{}),
    'sample': Manifest('sample',source,('tool',),(),{}),
}
first, second, consumer = op('tool','first-pass'), op('tool','second-pass'), op('sample','consumer')
capabilities = frozenset({'bash'})
def prescribed(operations, providers=(), after=None, tools=capabilities):
    return resolve_selection(operations,manifests,ordering='prescribed',providers=providers,
                             host_tools=tools,after=after)
plan = prescribed((first,second,consumer))
assert [o.selection.id for o in plan.operations] == ['first-pass','second-pass','consumer']
assert plan.operations[-1].prerequisites[0].reference == 'second-pass'
assert not plan.installed_order and not any(o.installed_relationships for o in plan.operations)
renamed = replace(second,id='alternate-pass')
assert prescribed((first,renamed,consumer)).operations[-1].prerequisites[0].reference == 'alternate-pass'
provider = PrerequisiteProvider('tool','1','imported','b'*64)
for evidence in ('b'*64,'c'*64):
    resolved = prescribed((consumer,),(replace(provider,evidence=evidence),))
    only, = resolved.operations
    assert only.selection == consumer
    binding, = only.prerequisites
    assert (binding.name,binding.origin,binding.reference,binding.version) == ('tool','imported',evidence,'1')
    assert not only.installed_relationships
rejects(lambda: prescribed((consumer,)))
rejects(lambda: prescribed((first,),tools=frozenset()))
rejects(lambda: prescribed((consumer,first)))
rejects(lambda: prescribed((first,second),after={'first-pass':('second-pass',)}))
rejects(lambda: prescribed((first,second),after={'first-pass':('unknown',)}))
rejects(lambda: prescribed((first,replace(second,source=replace(second.source,version='2')))))
rejects(lambda: prescribed((consumer,),(provider,provider)))
rejects(lambda: prescribed((first,consumer),(replace(provider,version='2'),)))
rejects(lambda: prescribed((consumer,),(replace(provider,evidence=''),)))
rejects(lambda: prescribed((consumer,),(replace(provider,identity=PackageIdentity('tool','1','x86_64',1)),)))

# Build-tool requirements are separate from installed link/runtime relationships.
output = PackageOutput('x86_64',1,'required')
native = {
    'tool': Manifest('tool',source,(),(),{},categorized=True),
    'library': Manifest('library',source,(),(),{},categorized=True),
    'sample': Manifest('sample',source,(),(),{},build_tools=('tool',),
                       build_link_dependencies=('library',),categorized=True),
}
operations = (op('sample','build-sample',output),op('tool','build-tool',output),op('library','build-library',output))
identities = tuple(PackageIdentity(o.source.package,o.source.version,'x86_64',1) for o in operations)
def dependency(ops=operations, providers=(), ids=identities, definitions=native, after=None):
    return resolve_selection(ops,definitions,ordering='dependency',providers=providers,identities=ids,after=after)
normal = dependency()
assert normal == dependency(tuple(reversed(operations)))
assert [o.selection.id for o in normal.operations] == ['build-library','build-tool','build-sample']
sample = normal.operations[-1]
assert [i.name for i in sample.installed_relationships] == ['library']
assert {p.name for p in sample.prerequisites} == {'tool','library'}
assert all(p.origin=='operation' for p in sample.prerequisites)
rejects(lambda: dependency((operations[0],)))
rejects(lambda: dependency(after={'build-tool':('build-sample',)}))
rejects(lambda: dependency(definitions={**native,'library':replace(native['library'],runtime_dependencies=('sample',))}))
rejects(lambda: dependency(ids=identities[:-1]))
rejects(lambda: dependency(ops=operations+(replace(operations[0],id='other-sample'),)))
request = NativeRequest(operations,native,identities,'0'*40)
installation = SimpleNamespace(identities=tuple((i.name,i.version,i.architecture,i.revision) for i in identities))
ordinary = resolve_installed_request(request,installation,evidence='d'*64,package='sample')
only, = ordinary.operations
assert only.selection.id == 'build-sample'
assert only.installed_relationships == sample.installed_relationships
assert {p.name for p in only.prerequisites} == {'tool','library'}
assert all(p.origin=='installed' and p.reference=='d'*64 for p in only.prerequisites)
assert ordinary.installed_order == normal.installed_order
rejects(lambda: resolve_native_request(request,providers=(provider,),package='sample'))
rejects(lambda: resolve_installed_request(request,installation,evidence='d'*64,package='unknown'))
rejects(lambda: resolve_installed_request(request,SimpleNamespace(identities=installation.identities[:-1]),evidence='d'*64,package='sample'))
''')


def execution_derived_provider_contract() -> bool:
    """Exercise selected pins and observed handoff capabilities without real compilation."""
    return _check(r'''
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import tarfile
from build.bootstrap.cross_chroot import authenticated_providers
from build.bootstrap.cross_chroot_prerequisites import ImportedPrerequisiteError
from build.bootstrap.cross_chroot_handoff import ARCHIVE_NAME, METADATA_NAME
from build.configuration import load_source_catalog
from build.selection import load_manifests, SelectionError
from build.native_imported_capabilities import (authenticate_cross_chroot_provider,
    _REQUIRED_TOOLS, _ADDITIONAL_TOOLS)
from fs006_validation_fixture import fixture_frozen
from build.bootstrap.handoff_selection import source_records
from unittest.mock import patch
frozen=fixture_frozen()
from build.target import TARGET


def rejects(fn, error=SelectionError):
    try:
        fn()
    except error:
        return
    raise AssertionError('invalid handoff capability accepted')

build = Path('product/src/build').resolve()
catalog = load_source_catalog(build/'lists/sources.yaml',load_manifests(build/'packages'))
pin, = [p for p in catalog.sources.values() if p.package == 'binutils']
with TemporaryDirectory(prefix='fs005-provider-') as tmp:
    base = Path(tmp).resolve()
    cross = base/'cross'
    tools = cross/'tools/bin'
    tools.mkdir(parents=True)
    metadata = {'toolchain':{'target':TARGET,'sysroot':'/toolchain','tools_prefix':'/toolchain/tools'},
                'artifact':{'sha256':'b'*64},
                'sources':[{'package':pin.package,'version':pin.version,'sha256':pin.checksum}]}
    rejects(lambda: authenticated_providers(metadata,cross,frozen=frozen),ImportedPrerequisiteError)
    for suffix in ('as','ld'):
        (tools/(TARGET+'-'+suffix)).write_bytes(b'fixture')
    for digest in ('b'*64,'c'*64):
        metadata['artifact']['sha256'] = digest
        provider, = authenticated_providers(metadata,cross,frozen=frozen)
        assert (provider.name,provider.version,provider.origin,provider.evidence,provider.identity) == ('binutils',pin.version,'imported',digest,None)
    bad = deepcopy(metadata)
    bad['sources'][0]['sha256'] = '0'*64
    rejects(lambda: authenticated_providers(bad,cross,frozen=frozen))
    bad = deepcopy(metadata)
    bad['sources'][0]['version'] = '0'
    rejects(lambda: authenticated_providers(bad,cross,frozen=frozen))
    (tools/(TARGET+'-ld')).unlink()
    rejects(lambda: authenticated_providers(metadata,cross,frozen=frozen),ImportedPrerequisiteError)

    # Construct a bounded archive fixture and matching restored tree. The recorded
    # smoke markers are synthetic; this tests provenance/capability gates only.
    root = base/'restored'
    binaries = root/'usr/bin'
    binaries.mkdir(parents=True)
    sources = source_records(frozen.operations['1B'])
    versions = {s['package']:s['version'] for s in sources}
    python_name = 'python'+'.'.join(versions['python'].split('.')[:2])
    programs = {p for group in {**_REQUIRED_TOOLS,**_ADDITIONAL_TOOLS}.values() for p in group}|{python_name}
    for name in programs:
        path = binaries/name
        path.write_bytes(b'fixture executable')
        path.chmod(0o755)
    archive = base/ARCHIVE_NAME
    marker = base/METADATA_NAME
    def write_archive():
        with tarfile.open(archive,'w:xz',format=tarfile.PAX_FORMAT) as stream:
            for path in sorted(binaries.iterdir()):
                stream.add(path,arcname='./usr/bin/'+path.name,recursive=False)
        return hashlib.sha256(archive.read_bytes()).hexdigest()
    digest = write_archive()
    handoff = {'schema_version':2,
        'artifact':{'type':'cross-chroot','stage':'1B','filename':ARCHIVE_NAME,'format':'tar.xz',
                    'sha256':digest,'size_bytes':archive.stat().st_size},
        'parent_stage_1a':{'filename':'cross-toolchain.tar.xz','sha256':'e'*64},
        'toolchain':{'target':TARGET,'runtime_root':'/'},'sources':sources,
        'verification':{'functional':'passed','relocation':'passed','elf_dependencies':'passed',
                        'dependency_graph_sha256':'f'*64}}
    def record(value):
        marker.write_text(json.dumps(value),encoding='utf-8')
    def validate(meta,stage):
        if meta.get('sources') != source_records(frozen.operations[stage]):
            raise SelectionError('fixture source mismatch')
        return frozen
    import build.native_imported_capabilities as nic
    import build.bootstrap.cross_chroot_handoff as handoff_module
    # Synthetic frozen provenance at the validated selection boundary. The
    # full frozen-record consistency is exercised by the FS-006 fixtures.
    with patch.object(nic,'validate_stage_selection',side_effect=validate), patch.object(handoff_module,'validate_stage_selection',side_effect=validate):
        record(handoff)
        proof = authenticate_cross_chroot_provider(archive,root)
        assert proof.archive_sha256 == digest and proof.root == root
        assert proof.capabilities == tuple(sorted((n,versions[n]) for n in _REQUIRED_TOOLS))
        for change in ('source','order','digest','verification'):
            bad = deepcopy(handoff)
            if change=='source': bad['sources'][0]['sha256']='0'*64
            if change=='order': bad['sources'][0],bad['sources'][1]=bad['sources'][1],bad['sources'][0]
            if change=='digest': bad['artifact']['sha256']='0'*64
            if change=='verification': bad['verification']['functional']='failed'
            record(bad)
            rejects(lambda: authenticate_cross_chroot_provider(archive,root))
        record(handoff)
        (binaries/python_name).unlink()
        rejects(lambda: authenticate_cross_chroot_provider(archive,root))
        (binaries/python_name).write_bytes(b'changed fixture executable')
        (binaries/python_name).chmod(0o755)
        alternate = write_archive()
        assert alternate != digest
        handoff['artifact'].update(sha256=alternate,size_bytes=archive.stat().st_size)
        record(handoff)
        new = authenticate_cross_chroot_provider(archive,root)
        assert new.archive_sha256 == alternate and new.capabilities == proof.capabilities
        marker.unlink()
        rejects(lambda: authenticate_cross_chroot_provider(archive,root))
''')


def selection_contract() -> bool:
    return _check('''
from dataclasses import replace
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
from pathlib import Path
from types import SimpleNamespace
from build.configuration import load_source_catalog, load_operations
from build.selection import load_manifests, SelectionError
from build.native_request import NativeRequest, repository_selections, resolve_native_request, resolve_installed_request
from build.resolution import PackageIdentity, PrerequisiteProvider, resolve_selection
build=Path('product/src/build').resolve()
all_manifests=load_manifests(build/'packages')
ops=load_operations(build/'lists/native-production.yaml',load_source_catalog(build/'lists/sources.yaml',all_manifests),build,publishable=True)
assert len(ops)==20 and all(o.recipe.parent==build/'recipes' and o.recipe.name==o.id+'.sh' for o in ops)
assert all(o.recipe.read_bytes().startswith(b'#!/usr/bin/env bash\\n') for o in ops)
assert {o.source.package:o.source.version for o in ops}=={**VERSIONS,'distro-buildroot':'1'}
assert {o.id for o in ops if all_manifests[o.id].source.kind=='local'}=={'filesystem','distro-buildroot'}
assert all(o.source.checksum and len(o.source.checksum)==64 for o in ops if all_manifests[o.id].source.kind=='upstream')
ids=tuple(PackageIdentity(o.source.package,o.source.version,o.output.architecture,o.output.revision) for o in ops)
request=NativeRequest(ops,all_manifests,ids,'0'*40)
providers=tuple(PrerequisiteProvider(n,VERSIONS[n],'imported','a'*64) for n in ('gcc','make','bash','binutils'))
plan=resolve_native_request(request,providers=providers)
assert plan==resolve_native_request(request,providers=providers)
order=[o.selection.id for o in plan.operations];installed_order=[i.name for i in plan.installed_order]
assert set(order)==set(installed_order)==set(VERSIONS)|{'distro-buildroot'}
assert installed_order[0]=='filesystem' and order[-1]=='distro-buildroot'
records=repository_selections(request)
for o in plan.operations:
    name=o.selection.id;m=all_manifests[name];categories=m.native or m
    expected=sorted(set(categories.runtime_dependencies)|set(categories.build_link_dependencies))
    assert [i.name for i in o.installed_relationships]==expected
    ident,relations,policy=records[name]
    assert ident==dict(name=name,version=o.selection.source.version,architecture='x86_64',revision=1)
    assert relations==[dict(name=i.name,version=i.version) for i in o.installed_relationships]
    assert policy==('empty' if name=='distro-buildroot' else 'required')
    for dep in expected:assert installed_order.index(dep)<installed_order.index(name)
    assert {p.name for p in o.prerequisites}==set(categories.build_tools)|set(categories.build_link_dependencies)
    for p in o.prerequisites:
        if p.origin=='operation':assert order.index(p.reference)<order.index(name)
        else:assert p.origin=='imported' and p.name in {q.name for q in providers}
def rejects(fn):
    try:fn()
    except SelectionError:pass
    else:raise AssertionError('invalid native dependency selection accepted')
rejects(lambda:resolve_native_request(request,providers=tuple(replace(p,version='0') if p.name=='gcc' else p for p in providers)))
rejects(lambda:repository_selections(replace(request,identities=tuple(i for i in ids if i.name!='filesystem'))))
for field in ('runtime_dependencies','build_tools'):
    changed=dict(all_manifests)
    changed['filesystem']=replace(changed['filesystem'],**{field:('sed',)})
    if field=='build_tools':
        sed=changed['sed']
        changed['sed']=replace(sed,native=replace(sed.native,build_tools=('filesystem',))) if sed.native else replace(sed,build_tools=('filesystem',))
    rejects(lambda:resolve_native_request(replace(request,manifests=changed),providers=providers))
installed=tuple((i.name,i.version,i.architecture,i.revision) for i in ids)
resolved=resolve_installed_request(request,SimpleNamespace(identities=installed),evidence='a'*64,package='sed')
operation,=resolved.operations
assert operation.selection.id=='sed'
assert all(p.origin=='installed' and p.reference=='a'*64 for p in operation.prerequisites)
assert records['sed'][1]==[dict(name=i.name,version=i.version) for i in operation.installed_relationships]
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
STAGE=Path('product/src/build').resolve()
from build.selection import SelectionError
from build import native_production, native_closure
from build.construction import construct
from build.native_output import execute_staged
from build import native_output, native_sandbox
assert native_production.construct is construct
assert native_output.run_native_recipe is native_sandbox.run_native_recipe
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
with patch('build.cli.build_package') as produce:
    assert main(['--package','sed','--root','/work','--repo','/input','--publish','/output','--source-catalog','/sources','--operations','/operations'])==0
    assert produce.call_args.kwargs['source_catalog'].name=='sources'
    assert produce.call_args.kwargs['operations'].name=='operations'
assert not any(n == 'build.bootstrap' or n.startswith('build.bootstrap.') for n in sys.modules)
assert native_closure.TARGET == TARGET
sys.meta_path.remove(blocker)
from pathlib import Path
from unittest.mock import patch
from build.cli import main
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
from build.configuration import OperationSelection, SourcePin, PackageOutput
from build.selection import SelectionError, Manifest, Source
from build.resolution import PackageIdentity, ResolvedOperation, ResolvedSelection
from build.construction import construct, ConstructionRequest
from build.native_output import NativeOutput
from build.target import TARGET
import json
with TemporaryDirectory(prefix='fs004-payload-') as d:
    base=Path(d).resolve();provider=base/'provider';provider.mkdir();source=base/'source';source.mkdir()
    for mount in ('dev','proc','tmp','run','work','install','recipe'):(provider/mount).mkdir()
    recipe_path=source/'sample.sh';recipe_path.touch()
    (provider/'sentinel').write_text('unchanged')
    ident=PackageIdentity('sample','1','x86_64',1);dep=PackageIdentity('dependency','1','x86_64',1)
    for i,(policy,emit,mutate,success) in enumerate([
            ('empty',False,False,True),('required',True,False,True),
            ('empty',True,False,False),('required',False,False,False),
            ('required',True,True,False)]):
        work=base/str(i);work.mkdir();build=work/'build';cache=build/'sources';cache.mkdir(parents=True)
        exchange=work/'exchange';exchange.mkdir()
        choice=OperationSelection('sample',SourcePin('sample','1',None),recipe_path,(),PackageOutput('x86_64',1,policy))
        manifest=Manifest('sample',Source('','git-tree','local',('sample.sh',)),(),(),{},runtime_dependencies=('dependency',),categorized=True)
        op=ResolvedOperation(choice,manifest,(),(dep,));selection=ResolvedSelection((op,),(dep,ident))
        context=NativeOutput(source,'0'*40,exchange,lambda:None)
        def recipe(build,root,stage,selected,**kwargs):
            if emit:(stage/'output').write_text('payload')
            if mutate:(root/'sentinel').write_text('modified')
        # Exercise the actual shared lifecycle, including real Manage creation
        # and verification. Only provenance and external recipe execution are simulated.
        with patch('build.construction.verify_recipe'), patch('build.native_output.run_native_recipe',side_effect=recipe) as execute:
            try:
                result,=construct(ConstructionRequest(selection,build,provider,cache,TARGET,1,'native','installed','staged','package',context))
            except (SelectionError,RuntimeError,ValueError):
                assert not success
                assert not (exchange/'sample/selection.json').exists()
            else:
                assert success
                from manage.package import verify
                metadata=verify(result.artifact)
                assert metadata['identity']['name']=='sample'
                assert metadata.get('payload_policy','required')==policy
                assert bool(list((exchange/'sample/payload').iterdir()))==emit
                assert metadata['relationships']==[dict(name='dependency',version='1')]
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
