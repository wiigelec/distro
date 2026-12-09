"""FS-003 required product mechanical evaluation; not a regression suite.

These bounded contracts run without network access or rebuilding the toolchain.
The qualified-host native build/publish log remains separately reviewed evidence.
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
    env = {'PATH': os.defpath, 'PYTHONPATH': str(SRC), 'PYTHONDONTWRITEBYTECODE': '1'}
    result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                            env=env, capture_output=True, text=True)
    if result.returncode:
        print(result.stderr or result.stdout, file=sys.stderr)
    return result.returncode == 0


def invocation_selection_contract() -> bool:
    """NR-001,004: selected native package and existing Build entry point."""
    return _check('''
from build.bootstrap.cross_toolchain import PACKAGES
from build.bootstrap.distro_buildroot import STAGE
from build.selection import load_manifests,select_steps
from pathlib import Path
import subprocess,sys
manifests=load_manifests(PACKAGES)
steps=select_steps(STAGE/'lists/distro-buildroot.yaml',manifests,STAGE)
assert [(s.id,s.name,s.version,s.checksum) for s in steps]==[('sed','sed','4.10','b8e72182b2ec96a3574e2998c47b7aaa64cc20ce000d8e9ac313cc07cecf28c7')]
assert steps[0].recipe==STAGE/'recipes/sed.sh'
assert not manifests['sed'].dependencies
assert not hasattr(manifests['sed'],'version')
script=steps[0].recipe.read_text()
assert '"$DISTRO_SOURCE_DIR/configure"' in script and 'DESTDIR="$DISTRO_ROOT_DIR"' in script
assert 'make -j"$DISTRO_JOBS"' in script
p=subprocess.run([sys.executable,'-B','-m','build.cli','distro-buildroot','--help'],capture_output=True,text=True)
assert p.returncode==0 and '--cross-chroot' in p.stdout and '--root' in p.stdout
# FS-003 explicitly refines the DP-004 publish transport with a required
# Build exchange source locator; never select an implicit ambient artifact.
from manage.cli import main as manage_main
from unittest.mock import patch
with patch('manage.cli.publish', side_effect=AssertionError('unexpected publish')):
    try:manage_main(['publish','--package','sed','--repo','/unused'])
    except SystemExit as exc:assert exc.code==2
    else:raise AssertionError('Manage publish silently inferred a source')
with patch('manage.cli.publish', return_value=Path('/published/sed.tar.xz')) as mock_publish:
    assert manage_main(['publish','--package','sed','--repo','/repository','--build','/exchange'])==0
    assert mock_publish.call_count==1
    args=mock_publish.call_args.args
    assert args==('sed',Path('/repository'),Path('/exchange'))
plan=(Path('product/planning/FS-003/plan.md')).read_text()
assert 'publish --package <name> --repo <repository> --build <exchange>' in plan
''')


def import_workspace_contract() -> bool:
    """NR-002,003: rejected unverified imports and separated Build roles."""
    return _check('''
from pathlib import Path
from tempfile import TemporaryDirectory
import inspect
from build.bootstrap.distro_buildroot_import import restore_cross_chroot,BuildrootImportError
from build.bootstrap import distro_buildroot
with TemporaryDirectory(prefix='fs003-import-') as d:
    base=Path(d); dest=base/'root'; dest.mkdir(); archive=base/'cross-chroot.tar.xz'
    for create in (False,True):
        if create:archive.write_bytes(b'not an archive')
        try:restore_cross_chroot(archive,dest)
        except BuildrootImportError:pass
        else:raise AssertionError('unverified Stage 1B input accepted')
        assert not list(dest.iterdir())
from unittest.mock import patch
with TemporaryDirectory(prefix='fs003-dispatch-') as d:
    base=Path(d).resolve(); archive=base/'archive'
    for diagnostic in (False,True):
        work=base/str(diagnostic);work.mkdir()
        with patch.object(distro_buildroot.sys,'platform','linux'), patch.object(distro_buildroot,'qualify_host'), patch.object(distro_buildroot,'_host_jobs',return_value=1), patch.object(distro_buildroot,'restore_cross_chroot') as restore, patch.object(distro_buildroot,'produce_one_native_package') as produce:
            try: result=distro_buildroot.run_stage(work,archive,diagnostic=diagnostic)
            except RuntimeError: assert diagnostic
            else: assert not diagnostic and result.parent.parent==work/'repository'
            restore.assert_called_once_with(archive,work/'root')
            produce.assert_called_once()
            kwargs=produce.call_args.kwargs
            assert kwargs['workspace']==work and kwargs['selected_provider']==work/'root'
            assert kwargs['repository_root']==work/'repository'
            assert kwargs['diagnostic_stage']==(work/'staging/sed' if diagnostic else None)
            assert (work/'repository').exists()!=diagnostic
''')


def native_staging_contract() -> bool:
    """NR-005,006,012: target-only native command, isolated stage, runtime gate."""
    return _check('''
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import inspect
from build.native_sandbox import native_recipe_command
from build.bootstrap.distro_buildroot import STAGE,run_stage
with TemporaryDirectory(prefix='fs003-native-') as d:
    base=Path(d);work=base/'work';root=base/'root';stage=base/'stage'
    for path in (work,root,stage):path.mkdir()
    for name in ('source','build'):(work/name).mkdir()
    with patch('build.native_sandbox._bwrap',return_value='/usr/bin/bwrap'):
        cmd=native_recipe_command(work,root,stage,STAGE/'recipes/sed.sh',source_dir='/work/source',build_dir='/work/build',package='sed',version='4.10',step_id='sed',target='x86_64-distro-linux-gnu')
    assert ['--ro-bind',str(root),'/']==cmd[cmd.index(str(root))-1:cmd.index(str(root))+2]
    assert ['--bind',str(stage),'/install']==cmd[cmd.index(str(stage))-1:cmd.index(str(stage))+2]
    assert ['--tmpfs','/recipe'] == cmd[cmd.index('/recipe')-1:cmd.index('/recipe')+1]
    assert '--unshare-net' in cmd and '--clearenv' in cmd
    assert not any(value in cmd for value in ('/toolchain','/usr/lib','/usr/bin'))
from build.native_collection_controller import produce_one_native_package
from build.native_package_execution import execute_native_package
from build.bootstrap import distro_buildroot
assert distro_buildroot.produce_one_native_package is produce_one_native_package
source=inspect.getsource(execute_native_package)
assert 'run_native_recipe(' in source and 'snapshot_imported_root(staging)' in source
assert 'require_preserved_imports(verified_root, baseline)' in source
recipe=(STAGE/'recipes/sed.sh').read_text()
assert 'set -euo pipefail' in recipe
assert recipe.index('make DESTDIR=') < recipe.index('timeout 60 "$program"')
assert 's/foo/bar/' in recipe and 'cmp "$DISTRO_BUILD_DIR/sed-proof-expected"' in recipe
assert 'DISTRO_ROOT_DIR/usr/bin/sed' in recipe
''')


def package_creation_contract() -> bool:
    """NR-007,008: immutable selection and verified independent payload archive."""
    return _check('''
from pathlib import Path
from tempfile import TemporaryDirectory
from manage.package import create,verify,restore,PackageError,_json_bytes
from build.bootstrap.distro_buildroot import run_stage
import inspect
from build.native_collection_controller import _selection, _manage_create_publish
from build.native_package_execution import NativePackageStep
from unittest.mock import patch
step=NativePackageStep(None,'sed','4.10',Path('/recipe'),(),'local')
assert _selection(step)==dict(schema_version=1,identity=dict(name='sed',version='4.10',architecture='x86_64',revision=1),relationships=[])
with patch('build.native_collection_controller.subprocess.run') as run:
    _manage_create_publish(step,Path('/exchange'),Path('/repository'),Path('/manage'))
    assert [c.args[0][2] for c in run.call_args_list]==['create','publish','verify-repo']
with TemporaryDirectory(prefix='fs003-package-') as d:
    base=Path(d);exchange=base/'exchange';payload=exchange/'payload';payload.mkdir(parents=True)
    target=payload/'usr/bin/sed';target.parent.mkdir(parents=True);target.write_bytes(b'example package data')
    identity={'name':'sed','version':'4.10','architecture':'x86_64','revision':1}
    (exchange/'selection.json').write_bytes(_json_bytes({'schema_version':1,'identity':identity,'relationships':[]}))
    package=create('sed',exchange)
    metadata=verify(package)
    assert metadata['identity']==identity and metadata['relationships']==[]
    assert [e['path'] for e in metadata['paths'] if e['type']=='file']==['usr/bin/sed']
    restored=base/'restored';restored.mkdir()
    restore(package,restored)
    assert (restored/'usr/bin/sed').read_bytes()==b'example package data'
    try:create('different',exchange)
    except PackageError:pass
    else:raise AssertionError('mismatched identity accepted')
''')


def publication_integrity_contract() -> bool:
    """NR-009,010,011: verified publication, path authority, failure integrity."""
    return _check('''
from pathlib import Path
from tempfile import TemporaryDirectory
from manage.package import create,verify,restore,PackageError,_json_bytes
from manage.repository import publish,verify_repository
from unittest.mock import patch
with TemporaryDirectory(prefix='fs003-publish-') as d:
    root=Path(d);e=root/'exchange';p=e/'payload';p.mkdir(parents=True)
    f=p/'usr/bin/sed';f.parent.mkdir(parents=True);f.write_bytes(b'synthetic content')
    selection={'schema_version':1,'identity':{'name':'sed','version':'4.10','architecture':'x86_64','revision':1},'relationships':[]}
    (e/'selection.json').write_bytes(_json_bytes(selection))
    artifact=create('sed',e)
    repo=root/'repo';repo.mkdir()
    # The Cygwin validation backend cannot fsync this repository file.
    # Exercise index ordering and integrity; Linux host evidence covers fsync.
    with patch('manage.repository.os.fsync', return_value=None):
        published=publish('sed',repo,e)
    assert published.is_file() and verify_repository(repo)['packages'][0]['identity']==selection['identity']
    previous=(repo/'index.json').read_bytes()
    try:
        with patch('manage.repository.os.fsync', return_value=None):
            publish('sed',repo,e)
    except PackageError:pass
    else:raise AssertionError('published identity silently replaced')
    assert (repo/'index.json').read_bytes()==previous
    assert verify_repository(repo)['packages'][0]['artifact']['size_bytes']==published.stat().st_size
    independent=root/'independent';independent.mkdir()
    restore(published,independent)
    assert (independent/'usr/bin/sed').read_bytes()==b'synthetic content'
    assert not (repo/'.publish.lock').exists()
    # A distinct identity claiming an already owned path must be rejected
    # without altering the authoritative repository index.
    conflict=root/'conflict';c=conflict/'payload';c.mkdir(parents=True)
    owned=c/'usr/bin/sed';owned.parent.mkdir(parents=True)
    owned.write_bytes(b'conflicting owner')
    conflicting={'schema_version':1,'identity':{'name':'awk','version':'1.0','architecture':'x86_64','revision':1},'relationships':[]}
    (conflict/'selection.json').write_bytes(_json_bytes(conflicting))
    create('awk',conflict)
    try:
        with patch('manage.repository.os.fsync', return_value=None):
            publish('awk',repo,conflict)
    except PackageError as exc:
        assert 'duplicate canonical leaf ownership' in str(exc)
    else:raise AssertionError('conflicting path owner was accepted')
    assert (repo/'index.json').read_bytes()==previous
    assert not (repo/'.publish.lock').exists()

    # A corrupt candidate must not be indexed or replace the existing record.
    candidate=conflict/'awk-1.0-x86_64-r1.tar.xz'
    candidate.write_bytes(b'corrupt archive')
    try:publish('awk',repo,conflict)
    except PackageError:pass
    else:raise AssertionError('corrupt artifact was accepted')
    assert (repo/'index.json').read_bytes()==previous
    assert not (repo/'.publish.lock').exists()
    candidate.unlink()

    # Inject a failure before the index promotion: existing selections survive.
    owned.unlink();(c/'usr/bin/awk').write_bytes(b'independent package')
    create('awk',conflict)
    with patch('manage.repository.os.fsync', return_value=None), \
         patch('manage.repository.os.link', side_effect=OSError('injected artifact promotion failure')):
        try:publish('awk',repo,conflict)
        except OSError:pass
        else:raise AssertionError('failed artifact promotion was accepted')
    assert (repo/'index.json').read_bytes()==previous
    assert verify_repository(repo)['packages'][0]['identity']==selection['identity']
    assert not (repo/'.publish.lock').exists()

    # A failure AFTER atomic index replacement must report that promotion
    # occurred; neither silently claim success nor report a clean rollback.
    calls=[0]
    def sync_with_post_commit_failure(directory):
        calls[0]+=1
        if calls[0]==2:
            raise OSError('injected index-directory sync failure')
    with patch('manage.repository.os.fsync', return_value=None), \
         patch('manage.repository._sync_dir', side_effect=sync_with_post_commit_failure):
        try:publish('awk',repo,conflict)
        except PackageError as exc:
            assert 'index already promoted' in str(exc)
        else:raise AssertionError('post-promotion failure was reported as success')
    updated=verify_repository(repo)
    assert {x['identity']['name'] for x in updated['packages']}=={'sed','awk'}
    assert not (repo/'.publish.lock').exists()
''')


def traceability_contract() -> bool:
    """NR-013: all thirteen active mechanical requirements bound to required tasks."""
    from validate_product import TASKS
    text=(ROOT/'product/specs/FS-003-stage1c-initial-native-package.md').read_text()
    bindings=json.loads((ROOT/'product/validation/requirement-evaluation.json').read_text())['bindings']
    required={f'FS-003-NR-{number:03d}' for number in range(1,14)}
    active=set()
    for section in re.split(r'(?=^### FS-003-NR-\d{3})',text,flags=re.M):
        match=re.match(r'### (FS-003-NR-\d{3})',section)
        if not match or match.group(1) not in required:continue
        if '**State: Inactive**' in section:return False
        if not any(f'**Classification: {value}**' in section for value in ('M','B')):return False
        active.add(match.group(1))
    if active!=required:return False
    bound={item['requirement']:item['tasks'] for item in bindings}
    return all(name in bound and bound[name] and
               all(task in TASKS and task.startswith('fs003-') for task in bound[name])
               for name in required)
