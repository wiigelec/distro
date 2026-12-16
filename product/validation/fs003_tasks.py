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


def manage_publication_invocation_contract() -> bool:
    """NR-009: explicit source exchange for standard Manage publication."""
    return _check('''
from pathlib import Path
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
with TemporaryDirectory(prefix='fs003-import-') as d:
    base=Path(d); dest=base/'root'; dest.mkdir(); archive=base/'cross-chroot.tar.xz'
    for create in (False,True):
        if create:archive.write_bytes(b'not an archive')
        try:restore_cross_chroot(archive,dest)
        except BuildrootImportError:pass
        else:raise AssertionError('unverified Stage 1B input accepted')
        assert not list(dest.iterdir())
from unittest.mock import patch
from build.native_collection_controller import prepare_collection, produce_one_native_package
from build.native_package_execution import NativePackageStep
from build.native_production import _separate
from build.selection import SelectionError, load_manifests
from build.configuration import load_source_catalog, load_operations
from build.resolution import PackageIdentity, resolve_selection
from types import SimpleNamespace
with TemporaryDirectory(prefix='fs003-dispatch-') as d:
    base=Path(d).resolve(); archive=base/'archive'; work=base/'workspace';work.mkdir()
    repository=base/'repository';repository.mkdir()
    source=base/'source';source.mkdir()
    manage=source/'manage';manage.touch()
    step=NativePackageStep(None,'sed','4.10',Path('/recipe'),(),'local')
    build_root=Path('product/src/build').resolve()
    manifests=load_manifests(build_root/'packages')
    catalog=load_source_catalog(build_root/'lists/sources.yaml',manifests)
    operations=load_operations(build_root/'lists/native-production.yaml',catalog,build_root,publishable=True)
    operation,=(o for o in operations if o.id=='filesystem')
    identity=PackageIdentity(operation.source.package,operation.source.version,
                             operation.output.architecture,operation.output.revision)
    selection=resolve_selection((operation,),manifests,ordering='dependency',identities=(identity,))
    _separate(work,source,repository,archive)
    try:_separate(work,source,work/'repository',archive)
    except SelectionError:pass
    else:raise AssertionError('overlapping publication accepted')
    with patch('build.native_collection_controller.restore_cross_chroot') as restore, patch('build.native_collection_controller.plan_native_packages_from_handoff',return_value=(SimpleNamespace(archive_sha256='a'*64),selection)) as plan:
        result=prepare_collection(work,archive,source,'0'*40)
        restore.assert_called_once_with(archive,work/'bootstrap-root')
        plan.assert_called_once_with(source,'0'*40,archive=archive,restored_root=work/'bootstrap-root')
        assert result.bootstrap_root==work/'bootstrap-root' and result.selection is selection
        assert result.archive_sha256=='a'*64
    package_work=work/'packages/sed';package_work.mkdir(parents=True)
    with patch('build.native_collection_controller.prepare_native_package',return_value=(Path('/source'),Path('/build'))), patch('build.native_collection_controller.execute_native_package') as execute, patch('build.native_collection_controller._manage_create_publish') as publish:
        exchange=produce_one_native_package(step,workspace=package_work,repository_root=repository,selected_provider=result.bootstrap_root,source_repository=source,manage=manage,jobs=1)
        assert exchange==package_work/'exchange/sed'
        assert (exchange/'payload').is_dir()
        assert execute.call_args.args==(step,package_work/'build',result.bootstrap_root,exchange/'payload')
        publish.assert_called_once_with(step,exchange,repository,manage)
        assert not list(result.bootstrap_root.iterdir()) and not list(repository.iterdir())
''')


def native_staging_contract() -> bool:
    """NR-005,006,012: target-only native command, isolated stage, runtime gate."""
    return _check('''
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import inspect
from build.native_sandbox import native_recipe_command
from build.native_recipe_bindings import STAGE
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
from build import native_production, native_closure, native_output, native_package_execution
from build.construction import construct
assert native_production.construct is construct
assert native_closure.produce_one_native_package is produce_one_native_package
assert native_output.run_native_recipe is native_package_execution.run_native_recipe
migrated=inspect.getsource(native_output.execute_staged)
assert 'run_native_recipe(' in migrated and 'snapshot_imported_root(stage)' in migrated
assert 'snapshot_imported_root(root) != baseline' in migrated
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
    # Sequential verification must reject missing, extra, duplicate and corrupt members.
    import io, tarfile
    with tarfile.open(package, 'r:xz') as original:
        members = [(m, original.extractfile(m).read() if m.isfile() else None) for m in original.getmembers()]
    for case, records in enumerate((members[:-1], members+[members[-1]],
                                    members[:-1]+[members[-2]],
                                    members[:-1]+[(members[-1][0], b'x'*len(members[-1][1]))])):
        invalid=base/('.package-invalid-'+str(case)+'.tar.xz')
        with tarfile.open(invalid,'w:xz') as out:
            for member, content in records:
                out.addfile(member, io.BytesIO(content) if content is not None else None)
        try:verify(invalid)
        except PackageError:pass
        else:raise AssertionError('invalid archive accepted by sequential verification')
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
    """Require exact active mechanical coverage, without binding semantic-only requirements."""
    import re
    from validate_product import TASKS, manifest_tasks
    try:
        spec = (ROOT / 'product/specs/FS-003-stage1c-initial-native-package.md').read_text(encoding='utf-8')
        bindings = json.loads((ROOT / 'product/validation/requirement-evaluation.json').read_text(encoding='utf-8'))['bindings']
        sections = re.split(r'(?=^### FS-003-NR-\d{3})', spec, flags=re.M)
        classified = {}
        active = set()
        for section in sections:
            match = re.match(r'### (FS-003-NR-\d{3})', section)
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
        expected = {f'FS-003-NR-{n:03d}': ('S' if n in (14, 15) else 'M' if n == 13 else 'B') for n in range(1, 16)}
        if classified != expected:
            return False
        bound = {}
        for binding in bindings:
            name = binding['requirement']
            if not name.startswith('FS-003-'):
                continue
            required = binding['tasks']
            if name in bound or not required or len(required) != len(set(required)):
                return False
            if not all(t in TASKS and t.startswith('fs003-') for t in required):
                return False
            bound[name] = required
        if set(bound) != active:
            return False
        if 'FS-003-NR-013' in active and bound['FS-003-NR-013'] != ['fs003-traceability']:
            return False
        scheduled = set(manifest_tasks())
        return all(set(required) <= scheduled for required in bound.values())
    except (OSError, ValueError, KeyError, TypeError):
        return False
