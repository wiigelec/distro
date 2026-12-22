"""FS-002 mechanical contract checks; no toolchain rebuild or network access.

Functional/relocation completion is independently evidenced by a qualified host
run; this module checks the implementation contracts and failure boundaries.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / 'product/src'


def _check(code: str) -> bool:
    env = {'PATH': os.defpath, 'PYTHONPATH': os.pathsep.join((str(SRC),str(ROOT/'product/validation'))), 'PYTHONDONTWRITEBYTECODE': '1'}
    completed = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                               env=env, text=True, capture_output=True)
    if completed.returncode:
        print(completed.stderr or completed.stdout, file=sys.stderr)
    return completed.returncode == 0


def invocation_selection_contract() -> bool:
    """NR-001,004,005,007: CLI, manifest/list identity and imported prerequisites."""
    return _check('''
import subprocess,sys
from build.bootstrap.cross_toolchain import PACKAGES
from build.bootstrap.cross_chroot import STAGE,stage_selection
from fs006_validation_fixture import fixture_frozen
from build.selection import load_manifests,SelectionError
from build.host_requirements import load_host_policy, HostQualification, ToolObservation
from build.resolution import PrerequisiteProvider
from build.construction import upstream_step
m=load_manifests(PACKAGES)
tools=frozenset(t.name for t in load_host_policy().tools)
provider=PrerequisiteProvider('binutils','2.47','imported','fixture')
frozen=fixture_frozen()
resolved=stage_selection(tools,(provider,),frozen=frozen)
steps=tuple(upstream_step(o.selection) for o in resolved.operations)
expected=[('bash','bash','5.3'),('coreutils','coreutils','9.10'),
 ('findutils','findutils','4.10.0'),('rsync','rsync','3.5.2'),('gzip','gzip','1.15'),
 ('m4','m4','1.4.21'),('bison','bison','3.8.2'),('python','python','3.13.11'),('sed','sed','4.10'),('grep','grep','3.12'),('gawk','gawk','5.4.0'),
 ('make','make','4.4.1'),('diffutils','diffutils','3.12'),('tar','tar','1.35'),
 ('native-binutils','binutils','2.47'),('native-gcc','gcc','16.2.0')]
assert [(s.id,s.name,s.version) for s in steps]==expected
assert len({s.id for s in steps})==16
assert all(s.recipe.is_file() and s.recipe.suffix=='.sh' and len(s.checksum)==64 for s in steps)
assert set(steps[-1].supplements)=={'gmp','mpfr','mpc'}
assert all(not hasattr(v,'version') and not hasattr(v,'recipe') for v in m.values())
# The full list builds native Binutils before native GCC, so an empty imported
# prerequisite map is valid for that list. Test actual missing dependency by
# selecting GCC alone, with no earlier Binutils step and no imported capability.
from unittest.mock import patch
from dataclasses import replace
ops=tuple(o.selection for o in resolved.operations)
with patch.dict(frozen.operations,{'1B':(ops[-1],)}):
    try: stage_selection(tools,frozen=frozen)
    except SelectionError: pass
    else: raise AssertionError('GCC without Binutils prerequisite accepted')
try: stage_selection(tools,(replace(provider,version='2.46'),),frozen=frozen)
except SelectionError: pass
else: raise AssertionError('mismatched imported Binutils version accepted')
p=subprocess.run([sys.executable,'-B','-m','build.cli','cross-chroot','--help'],capture_output=True,text=True)
assert p.returncode==0 and '--root' in p.stdout and '--cross-toolchain' in p.stdout
''')


def import_contract() -> bool:
    """NR-002,003,007: reject partial handoffs and mismatched imported capability."""
    return _check('''
from pathlib import Path
from tempfile import TemporaryDirectory
from build.bootstrap.cross_chroot_import import restore_cross_toolchain,CrossChrootImportError
from build.bootstrap.cross_chroot_prerequisites import imported_prerequisites,ImportedPrerequisiteError
from build.bootstrap.cross_toolchain import TARGET
with TemporaryDirectory(prefix='fs002-import-') as d:
    base=Path(d); root=base/'root'; root.mkdir()
    def reject(fn,typ):
        try: fn()
        except typ: return
        raise AssertionError('invalid handoff accepted')
    archive=base/'cross-toolchain.tar.xz'
    reject(lambda:restore_cross_toolchain(archive,root),CrossChrootImportError)
    archive.write_bytes(b'incomplete')
    reject(lambda:restore_cross_toolchain(archive,root),CrossChrootImportError)
    (base/'cross-toolchain.json').write_text('{}')
    reject(lambda:restore_cross_toolchain(archive,root),CrossChrootImportError)
    assert not list(root.iterdir())
    metadata={'toolchain':{'target':TARGET,'sysroot':'/toolchain','tools_prefix':'/toolchain/tools'},
              'sources':[{'package':'binutils','version':'2.47','sha256':'a'*64}]}
    reject(lambda:imported_prerequisites(metadata,root),ImportedPrerequisiteError)
    b=root/'tools/bin'; b.mkdir(parents=True)
    for name in (TARGET+'-as',TARGET+'-ld'): (b/name).write_bytes(b'present')
    assert imported_prerequisites(metadata,root)=={'binutils':'2.47'}
    metadata['toolchain']['sysroot']='/wrong'
    reject(lambda:imported_prerequisites(metadata,root),ImportedPrerequisiteError)
''')


def sandbox_install_contract() -> bool:
    """NR-006,008,016: direct Bash sandbox wiring, order and failure propagation."""
    return _check('''
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from types import SimpleNamespace
from build.host_sandbox import recipe_command,run_recipe,SandboxError
from build.bootstrap.cross_chroot import STAGE,stage_selection
from fs006_validation_fixture import fixture_frozen
from build.host_requirements import load_host_policy, HostQualification, ToolObservation
from build.resolution import PrerequisiteProvider
from build.bootstrap import cross_chroot_construction as c
from build.bootstrap import cross_chroot_handoff as h
import subprocess
with TemporaryDirectory(prefix='fs002-install-') as d:
    base=Path(d); work=base/'build'; root=base/'root'
    for x in (work,root):x.mkdir()
    (work/'source').mkdir(); (work/'build').mkdir()
    with patch('build.host_sandbox._bwrap',return_value='/usr/bin/bwrap'):
        cmd=recipe_command(work,root,STAGE/'recipes/bash.sh',source_dir='/work/source',build_dir='/work/build',package='bash',version='5.3',step_id='bash')
    assert '--unshare-net' in cmd and '--clearenv' in cmd
    assert ['--bind',str(root),'/toolchain'] == cmd[cmd.index(str(root))-1:cmd.index(str(root))+2]
    assert ['--setenv','DISTRO_ROOT_DIR','/toolchain'] == cmd[cmd.index('DISTRO_ROOT_DIR')-1:cmd.index('DISTRO_ROOT_DIR')+2]
    assert '/install' not in cmd and cmd[-2:]==['/bin/bash','/recipe/selected.sh']
    assert all(cmd[i]=='--ro-bind' for i in range(len(cmd)-2) if cmd[i+1]==cmd[i+2] and cmd[i+1] in ('/usr','/bin','/etc','/lib','/lib64'))
    with patch('build.host_sandbox.recipe_command',return_value=cmd),patch('build.host_sandbox.subprocess.run',side_effect=subprocess.CalledProcessError(1,cmd)) as call:
        try:run_recipe()
        except SandboxError:pass
        else:raise AssertionError('failed sandbox accepted')
        assert call.call_count==1
with TemporaryDirectory(prefix='fs002-direct-') as d:
    parent=Path(d); base=parent/'workspace'; base.mkdir(); work=base/'build'; root=base/'root'
    work.mkdir(); root.mkdir(); (root/'existing').write_text('original')
    archive=parent/'cross-toolchain.tar.xz'; archive.write_bytes(b'input')
    marker=parent/'cross-toolchain.json'; marker.write_bytes(b'metadata')
    policy=load_host_policy()
    qualified=HostQualification('Linux','x86_64','fixture','x86_64-fixture-linux',
        tuple(ToolObservation(t.name,Path('/usr/bin')/t.command,'fixture',t.minimum) for t in policy.tools),
        tuple((c,Path('/usr/bin')/c) for c in policy.required_commands))
    selection=stage_selection(qualified.capabilities,(PrerequisiteProvider('binutils','2.47','imported','fixture'),),frozen=fixture_frozen())
    expected=[o.selection.id for o in selection.operations]
    observed=[]
    def prepare(step,manifest,build,cache):
        source=build/'steps'/step.id/'source'; source.mkdir(parents=True); construction=source.parent/'build'; construction.mkdir(); return source,construction
    def recipe(build,installed,script,**kw):
        assert installed==root and build==work
        observed.append(kw['step_id']); (installed/'existing').write_text(kw['step_id'])
    def verify(installed,verification,*,python_version):
        assert python_version=='3.13.11'
        assert (installed/'existing').read_text()==expected[-1]; assert observed==expected
    with patch.object(c,'_host_jobs',return_value=1),patch('build.construction.prepare_step',side_effect=prepare),patch('build.construction.run_recipe',side_effect=recipe),patch.object(c,'verify_native_binutils_structure'),patch.object(c,'verify_native_root',side_effect=verify) as smoke,patch.object(c,'verify_native_relocation') as reloc,patch.object(h,'publish_cross_chroot',return_value=base/'artifacts/cross-chroot.tar.xz') as publish:
        c.run_selected_recipes(base,selection,parent_metadata={},qualified=qualified)
        assert smoke.call_count==reloc.call_count==publish.call_count==1
    assert archive.read_bytes()==b'input' and marker.read_bytes()==b'metadata'
    assert not (base/'staging').exists()
    # A failed recipe must not reach verification or publication.
    import shutil
    shutil.rmtree(work/'sources'); shutil.rmtree(work/'steps')
    with patch.object(c,'_host_jobs',return_value=1),patch('build.construction.prepare_step',side_effect=prepare),patch('build.construction.run_recipe',side_effect=SandboxError('failed')) as execute,patch.object(c,'verify_native_root') as smoke,patch.object(h,'publish_cross_chroot') as publish:
        try:c.run_selected_recipes(base,selection,parent_metadata={},qualified=qualified)
        except RuntimeError:pass
        else:raise AssertionError('failed recipe accepted')
        execute.assert_called_once()
        assert not smoke.called and not publish.called
''')


def native_verification_contract() -> bool:
    """NR-010,011,016: completed native/ELF gate construction."""
    return _check('''
import inspect
from build.bootstrap import cross_chroot_construction as c
from build.bootstrap import cross_chroot_elf_audit as elf
smoke=inspect.getsource(c.verify_native_root)
for fragment in ('--unshare-net','--ro-bind','/bin/bash','smoke.c','smoke.cpp',
 '/usr/bin/gcc','/usr/bin/g++','/usr/bin/find','/usr/bin/xargs','/usr/bin/rsync',
 '/usr/bin/m4','/usr/bin/bison','/usr/bin/python3','/usr/bin/gzip',
 'NATIVE_BASH_UTILITIES_C_CPP_OK','audit_native_elf'):
    assert fragment in smoke, fragment
assert '/usr/bin/rsync -a /verify/a.txt /verify/rsync-dest/' in smoke
assert '/usr/bin/bison -o /verify/parser.c /verify/parser.y' in smoke
assert '/usr/bin/python3 -I -c' in smoke
assert 'sys.argv[1]' in smoke and 'python_version' in smoke and '(3,13,11)' not in smoke
assert '/usr/bin/gzip -9n /verify/gzip-roundtrip.txt' in smoke
assert '/usr/bin/gzip -dc /verify/gzip-roundtrip.txt.gz' in smoke
assert {'/usr/bin/bash','/usr/bin/gcc','/usr/bin/g++','/verify/smoke-c','/verify/smoke-cpp'} <= set(elf.BINARIES)
reloc=inspect.getsource(c.verify_native_relocation)
assert 'TemporaryDirectory' in reloc and 'verify_native_root' in reloc
''')


def publication_failure_contract() -> bool:
    """NR-011,012: handoff marker rejection, exact identity and publish ordering."""
    return _check('''
import copy,io,tarfile,inspect
from pathlib import Path
from tempfile import TemporaryDirectory
from build.bootstrap.cross_chroot_handoff import ARCHIVE_NAME,validate_cross_chroot_handoff,validate_published_cross_chroot,publish_cross_chroot,_validate_archive_contract
from build.bootstrap.cross_toolchain_metadata import sha256_file
from build.selection import SelectionError
with TemporaryDirectory(prefix='fs002-publish-') as d:
    root=Path(d); archive=root/ARCHIVE_NAME
    with tarfile.open(archive,'w:xz',format=tarfile.PAX_FORMAT) as t:
        directory=tarfile.TarInfo('./usr');directory.type=tarfile.DIRTYPE;directory.mode=0o755;t.addfile(directory)
        payload=b'content'; entry=tarfile.TarInfo('./usr/example');entry.size=len(payload)
        t.addfile(entry,io.BytesIO(payload))
    m={'schema_version':1,'artifact':{'type':'cross-chroot','stage':'1B',
       'filename':ARCHIVE_NAME,'format':'tar.xz','sha256':sha256_file(archive),'size_bytes':archive.stat().st_size},
       'parent_stage_1a':{'filename':'cross-toolchain.tar.xz','sha256':'a'*64},
       'toolchain':{'target':'x86_64-distro-linux-gnu','runtime_root':'/'},
       'sources':[{'step':id,'package':pkg,'version':'2.47','sha256':'b'*64,
                   'recipe':id+'.sh','supplements':[]} for id,pkg in
                   [('native-binutils','binutils'),('native-gcc','gcc')]],
       'verification':{'functional':'passed','relocation':'passed','elf_dependencies':'passed','dependency_graph_sha256':'d'*64}}
    _validate_archive_contract(archive,m)
    try:validate_cross_chroot_handoff(archive,m)
    except SelectionError:pass
    else:raise AssertionError("legacy handoff accepted")
    def reject(m):
        try:_validate_archive_contract(archive,m)
        except (SelectionError,RuntimeError):return
        raise AssertionError('invalid handoff accepted')
    for section,key,value in [('artifact','sha256','0'*64),('artifact','size_bytes',0),
      ('verification','functional','failed'),('verification','relocation','failed'),
      ('verification','elf_dependencies','failed'),('parent_stage_1a','sha256','invalid')]:
        bad=copy.deepcopy(m);bad[section][key]=value;reject(bad)
    try:validate_published_cross_chroot(root)
    except (SelectionError,FileNotFoundError):pass
    else:raise AssertionError('archive without metadata accepted')
    source=inspect.getsource(publish_cross_chroot)
    assert source.index('temp_archive.replace(final_archive)')<source.index('temp_metadata.replace(final_metadata)')
    assert 'validate_published_cross_chroot(artifacts)' in source
    assert 'final_archive.unlink(missing_ok=True)' in source
''')


def traceability_contract() -> bool:
    """NR-014: each active mechanical FS-002 requirement has registered bindings."""
    from validate_product import TASKS
    spec = (ROOT/'product/specs/FS-002-cross-chroot.md').read_text()
    evaluation = json.loads((ROOT/'product/validation/requirement-evaluation.json').read_text())
    expected = {f'FS-002-NR-{n:03}' for n in [1,2,3,4,6,7,8,10,11,12,14,16]}
    sections = re.split(r'(?=^### FS-002-NR-\d{3})',spec,flags=re.M)
    actual = set()
    seen = set()
    for section in sections:
        found = re.match(r'### (FS-002-NR-\d{3})',section)
        if not found:continue
        rid=found.group(1)
        if rid in seen:return False
        seen.add(rid)
        if '**State: Inactive**' in section:continue
        if '**Classification: B**' in section or '**Classification: M**' in section:
            actual.add(rid)
    if seen != {f'FS-002-NR-{n:03}' for n in range(1,17)} or actual != expected:return False
    bindings=[item for item in evaluation['bindings'] if item['requirement'].startswith('FS-002-')]
    bound={item['requirement']:item['tasks'] for item in bindings}
    return (len(bound)==len(bindings) and set(bound)==expected and
            all(tasks and len(tasks)==len(set(tasks)) and all(t in TASKS and t.startswith('fs002-') for t in tasks) for tasks in bound.values()))
