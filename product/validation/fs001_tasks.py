"""Native FS-001 product requirement evaluation (not a regression suite)."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BUILD_SRC = ROOT / "product" / "src"


def _run_selection():
    code = r'''from build.bootstrap.cross_toolchain import stage_selection
from build.host_requirements import load_host_policy
from build.construction import upstream_step
from fs006_validation_fixture import fixture_frozen
manifests,selection=stage_selection(frozenset(t.name for t in load_host_policy().tools),frozen=fixture_frozen())
steps=tuple(upstream_step(o.selection) for o in selection.operations)
expected = (
    ("binutils-pass1", "binutils", "2.47"),
    ("gcc-pass1", "gcc", "16.2.0"),
    ("linux-headers", "linux-headers", "7.1.8"),
    ("glibc", "glibc", "2.44"),
    ("gcc-libstdcpp", "gcc", "16.2.0"),
)
actual = tuple((s.id, s.name, s.version) for s in steps)
assert actual == expected, (actual, expected)
assert len({s.id for s in steps}) == len(steps)
assert all(s.name in manifests and s.recipe.is_file() and
           s.recipe.suffix == ".sh" and len(s.checksum) == 64 and
           s.checksum == s.checksum.lower() for s in steps)
assert set(steps[1].supplements) == {"gmp", "mpfr", "mpc"}
assert not steps[4].supplements
assert steps[1].recipe != steps[4].recipe
assert steps[1].checksum == steps[4].checksum
'''
    env = {"PATH": os.defpath, "PYTHONPATH": os.pathsep.join((str(BUILD_SRC),str(ROOT/"product/validation"))), "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, "-B", "-c", code],
                          cwd=ROOT, env=env, capture_output=True, text=True)


def selection_contract() -> bool:
    """Evaluate authoritative manifest/list/recipe resolution and exact ordering."""
    result = _run_selection()
    if result.returncode:
        print(result.stderr or result.stdout, file=sys.stderr)
        return False
    return True


def entrypoint_contract() -> bool:
    """Evaluate the documented CLI's command contract without constructing tools."""
    env = {"PATH": os.defpath, "PYTHONPATH": os.pathsep.join((str(BUILD_SRC),str(ROOT/"product/validation"))), "PYTHONDONTWRITEBYTECODE": "1"}
    cmd = [sys.executable, "-B", "-m", "build.cli", "cross-toolchain", "--help"]
    result = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    if result.returncode or "--root" not in result.stdout or "--check-host" not in result.stdout:
        print(result.stderr or result.stdout, file=sys.stderr)
        return False
    # The real build path must go through the shared Build construction entrypoint.
    cli = (BUILD_SRC / "build" / "cli.py").read_text(encoding="utf-8")
    return "run_stage(args.root, certificates=args.certificates)" in cli and "preflight_bootstrap(qualified.capabilities)" in cli


def handoff_contract() -> bool:
    "Exercise archive and metadata acceptance/rejection without a toolchain rebuild."
    code = r'''import copy
import io
import json
from pathlib import Path
import tarfile
import tempfile
from build.bootstrap.cross_toolchain import _validate_candidate_archive
from build.bootstrap.cross_toolchain_metadata import (
    ARCHIVE_NAME, METADATA_NAME, sha256_file, validate_handoff, _validate_archive_contract,
    validate_published_handoff,
)

with tempfile.TemporaryDirectory(prefix="fs001-handoff-gate-") as tmp:
    folder = Path(tmp)
    archive = folder / ARCHIVE_NAME
    with tarfile.open(archive, "w:xz", format=tarfile.PAX_FORMAT) as t:
        directory = tarfile.TarInfo("./usr")
        directory.type = tarfile.DIRTYPE
        directory.mode = 0o755
        t.addfile(directory)
        data = b"synthetic target payload"
        regular = tarfile.TarInfo("./usr/example")
        regular.size = len(data)
        regular.mode = 0o755
        t.addfile(regular, io.BytesIO(data))
        link = tarfile.TarInfo("./usr/example-link")
        link.type = tarfile.SYMTYPE
        link.linkname = "example"
        t.addfile(link)
    _validate_candidate_archive(archive)
    metadata = {
        "schema_version": 1,
        "artifact": {"type": "cross-toolchain", "stage": "1A",
                     "filename": ARCHIVE_NAME, "format": "tar.xz",
                     "sha256": sha256_file(archive), "size_bytes": archive.stat().st_size},
        "toolchain": {"target": "x86_64-distro-linux-gnu",
                      "sysroot": "/toolchain", "tools_prefix": "/toolchain/tools"},
        "sources": [{"step": "synthetic", "package": "example", "version": "1.0",
                     "sha256": "a" * 64, "recipe": "example.sh", "supplements": []}],
        "verification": {"functional": "passed", "relocation": "passed"},
    }
    _validate_archive_contract(archive, metadata)
    (folder / METADATA_NAME).write_text(json.dumps(metadata), encoding="utf-8")
    try: validate_published_handoff(folder)
    except ValueError: pass
    else: raise AssertionError("legacy handoff accepted")
    def rejected(m):
        try:
            _validate_archive_contract(archive, m)
        except ValueError:
            return True
        return False
    broken = copy.deepcopy(metadata)
    broken["artifact"]["sha256"] = "0" * 64
    assert rejected(broken), "corrupted digest accepted"
    broken = copy.deepcopy(metadata)
    broken["artifact"]["size_bytes"] += 1
    assert rejected(broken), "wrong size accepted"
    broken = copy.deepcopy(metadata)
    broken["verification"]["relocation"] = "failed"
    assert rejected(broken), "incomplete verification accepted"
    (folder / METADATA_NAME).unlink()
    try:
        validate_published_handoff(folder)
    except ValueError:
        pass
    else:
        raise AssertionError("missing metadata completion marker accepted")
    with tarfile.open(archive, "w:xz", format=tarfile.PAX_FORMAT) as t:
        a = tarfile.TarInfo("./unsafe")
        a.type = tarfile.SYMTYPE
        a.linkname = "/etc"
        t.addfile(a)
        b = tarfile.TarInfo("./unsafe/escape")
        b.size = 1
        t.addfile(b, io.BytesIO(b"x"))
    try:
        _validate_candidate_archive(archive)
    except RuntimeError:
        pass
    else:
        raise AssertionError("archive containing child beneath symlink accepted")
'''
    env = {"PATH": os.defpath, "PYTHONPATH": os.pathsep.join((str(BUILD_SRC),str(ROOT/"product/validation"))), "PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT,
                            env=env, capture_output=True, text=True)
    if result.returncode:
        print(result.stderr or result.stdout, file=sys.stderr)
        return False
    return True



def _contract_subprocess(code: str) -> bool:
    env = {"PATH": os.defpath, "PYTHONPATH": os.pathsep.join((str(BUILD_SRC),str(ROOT/"product/validation"))), "PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT,
                            env=env, capture_output=True, text=True)
    if result.returncode:
        print(result.stderr or result.stdout, file=sys.stderr)
        return False
    return True


def workspace_recipe_sandbox_contract() -> bool:
    """Exercise per-step roots, sandbox invocation, environment, and mount rejection."""
    code = r'''from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import subprocess
from build.bootstrap import cross_toolchain as ct
from build import host_sandbox as hs
from build import source_preparation as sp
from build.selection import Step, Source, Manifest

with TemporaryDirectory(prefix="fs001-native-contract-") as directory:
    root = Path(directory)
    work = root / "build"
    work.mkdir()
    installed = root / "root"
    installed.mkdir()
    cache = work / "sources"
    cache.mkdir()
    recipe = root / "step.sh"
    recipe.write_text("#!/bin/bash\nexit 0\n")
    manifest = Manifest("gcc", Source("https://example.invalid/{version}","sha256"), (), (), {})
    step1 = Step("gcc-pass1", "gcc", "16.2.0", recipe, "a"*64, {})
    step2 = Step("gcc-libstdcpp", "gcc", "16.2.0", recipe, "a"*64, {})
    extracted = []
    def extract(_archive, dest):
        dest.mkdir()
        extracted.append(dest)
    with patch.object(sp,"_archive",return_value=root/"download.tar.xz"), patch.object(sp,"_extract_single",side_effect=extract):
        first = sp.prepare_step(step1,manifest,work,cache)
        second = sp.prepare_step(step2,manifest,work,cache)
    assert first[0] != second[0] and first[1] != second[1]
    assert first[0].parent == work/"steps"/"gcc-pass1"
    assert second[0].parent == work/"steps"/"gcc-libstdcpp"
    assert all(p.is_dir() for p in (*first,*second))
    try:
        sp.prepare_step(step1,manifest,work,cache)
    except Exception:
        pass
    else:
        raise AssertionError("reused step workspace accepted")
    with patch.object(hs,"_bwrap",return_value="/usr/bin/bwrap"):
        cmd = hs.recipe_command(work,installed,recipe,source_dir="/work/steps/gcc-pass1/source",
               build_dir="/work/steps/gcc-pass1/build",package="gcc",version="16.2.0",
               step_id="gcc-pass1",target="x86_64-distro-linux-gnu",jobs=2)
        for flag in ("--unshare-user","--unshare-pid","--unshare-net","--clearenv","--ro-bind","--bind","--setenv"):
            assert flag in cmd, flag
        assert cmd.count("--bind") == 2
        assert cmd[cmd.index("--bind")+2] == "/work"
        assert cmd[cmd.index("--bind",cmd.index("--bind")+1)+2] == "/toolchain"
        assert cmd[-2:] == ["/bin/bash","/recipe/selected.sh"]
        for label,value in (("DISTRO_ROOT_DIR","/toolchain"),("DISTRO_PACKAGE_VERSION","16.2.0"),
                            ("DISTRO_TARGET","x86_64-distro-linux-gnu"),("HOME","/work")):
            assert ["--setenv",label,value] == cmd[cmd.index(label)-1:cmd.index(label)+2]
        assert "LD_LIBRARY_PATH" not in cmd and "CPATH" not in cmd
        assert "--" in cmd
        try:
            hs.recipe_command(work,installed,recipe,source_dir="/etc",build_dir="/work/steps/gcc-pass1/build",
                   package="gcc",version="16.2.0",step_id="gcc-pass1")
        except hs.SandboxError:
            pass
        else:
            raise AssertionError("outside source directory accepted")
        try:
            hs._workspace_mounts(work,work)
        except hs.SandboxError:
            pass
        else:
            raise AssertionError("overlapping writable mounts accepted")
    # A missing sandbox executable cannot fall through to unrestricted execution.
    with patch.object(hs.shutil,"which",return_value=None):
        try:
            hs._base_command()
        except hs.SandboxError:
            pass
        else:
            raise AssertionError("missing bwrap accepted")
    # Recipe invocation must use the constructed sandbox command, never bare bash.
    with patch.object(hs,"recipe_command",return_value=["false"]), patch.object(hs.subprocess,"run",side_effect=subprocess.CalledProcessError(1,"false")) as runner:
        try:
            hs.run_recipe()
        except hs.SandboxError:
            pass
        else:
            raise AssertionError("failed sandbox command accepted")
        runner.assert_called_once()
'''
    return _contract_subprocess(code)


def verified_source_contract() -> bool:
    """Exercise HTTPS source checksum rejection, successful publication, and cleanup."""
    code = r'''from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import io
import hashlib
from build.selection import Source, SelectionError
from build.sources import fetch_verified

class Response(io.BytesIO):
    def __init__(self, content, url):
        super().__init__(content)
        self.url=url
    def geturl(self): return self.url
    def __enter__(self): return self
    def __exit__(self,*args): self.close()

with TemporaryDirectory(prefix="fs001-source-contract-") as tmp:
    dest = Path(tmp)/"verified.tar.xz"
    payload = b"verified upstream archive bytes"
    digest = hashlib.sha256(payload).hexdigest()
    source = Source("https://example.invalid/archive-{version}.tar.xz","sha256")
    with patch("build.sources.urlopen",side_effect=lambda url,timeout: Response(payload,url)) as opener:
        assert fetch_verified(source,"1.2",dest,digest) == dest
        assert dest.read_bytes() == payload
        assert opener.call_args.args[0].endswith("archive-1.2.tar.xz")
    dest.unlink()
    with patch("build.sources.urlopen",side_effect=lambda url,timeout: Response(payload,url)):
        try:
            fetch_verified(source,"1.2",dest,"0"*64)
        except SelectionError:
            pass
        else:
            raise AssertionError("wrong checksum accepted")
    assert not dest.exists() and not dest.with_name(dest.name+".partial").exists()
    with patch("build.sources.urlopen",side_effect=lambda url,timeout: Response(payload,"http://example.invalid/archive")):
        try:
            fetch_verified(source,"1.2",dest,digest)
        except SelectionError:
            pass
        else:
            raise AssertionError("insecure redirect accepted")
    assert not dest.exists() and not dest.with_name(dest.name+".partial").exists()
    try:
        fetch_verified(Source("http://example.invalid/{version}","sha256"),"1.2",dest,digest)
    except SelectionError:
        pass
    else:
        raise AssertionError("insecure URL accepted")
'''
    return _contract_subprocess(code)



def failure_integrity_contract() -> bool:
    """Exercise failure propagation and incomplete handoff cleanup without rebuilding."""
    code = r'''from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from types import SimpleNamespace
import io,tarfile,subprocess
from build.bootstrap import cross_toolchain as ct
from build.bootstrap import cross_toolchain_metadata as md
from fs006_validation_fixture import fixture_stage_a, fixture_frozen
from build.host_requirements import load_host_policy, HostQualification, ToolObservation
from build.selection import SelectionError

def rejected(fn, exception):
    try: fn()
    except exception: return
    raise AssertionError("expected failure was accepted")

with TemporaryDirectory(prefix="fs001-failure-gate-") as tmp:
    root=Path(tmp)
    installed=root/"root"
    installed.mkdir()
    (installed/"sentinel").write_text("installed")
    build=root/"build"
    build.mkdir()
    artifacts=root/"artifacts"
    artifacts.mkdir()
    # Invalid partial handoffs cannot be considered completed artifacts.
    (artifacts/md.ARCHIVE_NAME).write_bytes(b"partial")
    rejected(lambda: md.validate_published_handoff(artifacts), ValueError)
    (artifacts/md.ARCHIVE_NAME).unlink()
    # Construction failures propagate and cannot publish handoff metadata.
    construction=root/"construction"
    construction.mkdir()
    with patch.object(ct.sys,"platform","cygwin"), patch.object(ct,"qualify_host") as qualify:
        try:
            ct.run_stage(construction)
        except RuntimeError as exc:
            assert "requires a Linux host" in str(exc), str(exc)
        else:
            raise AssertionError("non-Linux construction accepted")
        qualify.assert_not_called()
        assert not any(construction.iterdir())
    with patch.object(ct.sys,"platform","linux"), patch.object(ct,"qualify_host",return_value=HostQualification("Linux","x86_64","fixture","x86_64-fixture",tuple(ToolObservation(t.name,Path("/usr/bin")/t.command,"fixture",t.minimum) for t in load_host_policy().tools),tuple((c,Path("/usr/bin")/c) for c in load_host_policy().required_commands))), \
         patch.object(ct,"probe_bubblewrap"), patch.object(ct,"_host_jobs",return_value=1), \
         patch("build.construction.prepare_step",side_effect=SelectionError("source rejected")) as prepare, fixture_stage_a(construction) as certs:
        rejected(lambda: ct.run_stage(construction,certificates=certs), RuntimeError)
        prepare.assert_called_once()
    assert not (construction/"artifacts"/md.METADATA_NAME).exists()
    # Pre-existing handoffs must not be silently replaced.
    (artifacts/md.ARCHIVE_NAME).write_bytes(b"existing")
    rejected(lambda: ct.publish_archive(root,installed,target=ct.TARGET,steps=[],host_triplet="host",started=0,frozen_selection={"fixture":True}),RuntimeError)
    assert (artifacts/md.ARCHIVE_NAME).read_bytes()==b"existing"
    (artifacts/md.ARCHIVE_NAME).unlink()
    # Inject failure after archive rename and before metadata publication.
    # This tests the cleanup block at the actual two-file commit boundary.
    real_replace=Path.replace
    def fail_metadata_replace(self,target):
        if self.name == md.METADATA_NAME:
            raise OSError("simulated metadata publication failure")
        return real_replace(self,target)
    def make_archive(args,**kwargs):
        if args[0]=="tar" and "-cJf" in args:
            candidate=Path(args[args.index("-cJf")+1])
            with tarfile.open(candidate,"w:xz",format=tarfile.PAX_FORMAT) as t:
                info=tarfile.TarInfo("./sentinel")
                data=b"installed"
                info.size=len(data)
                t.addfile(info,io.BytesIO(data))
        elif args[0]=="tar" and "-xJf" in args:
            pass
        else: raise AssertionError("unexpected subprocess")
        return subprocess.CompletedProcess(args,0)
    with patch.object(ct.subprocess,"run",side_effect=make_archive), \
         patch.object(ct,"verify_cross_toolchain"), \
         patch.object(ct,"make_metadata",return_value={"synthetic":True}), \
         patch.object(ct,"validate_handoff"), \
         patch.object(Path,"replace",new=fail_metadata_replace):
        rejected(lambda: ct.publish_archive(root,installed,target=ct.TARGET,steps=[],host_triplet="host",started=0,frozen_selection={"fixture":True}),OSError)
    assert not (artifacts/md.ARCHIVE_NAME).exists(), "archive survived failed metadata publication"
    assert not (artifacts/md.METADATA_NAME).exists(), "metadata survived failed metadata publication"
    # Relocation verification failure occurs before either publication.
    with patch.object(ct.subprocess,"run",side_effect=make_archive), \
         patch.object(ct,"verify_cross_toolchain",side_effect=RuntimeError("relocation failed")):
        rejected(lambda: ct.publish_archive(root,installed,target=ct.TARGET,steps=[],host_triplet="host",started=0,frozen_selection={"fixture":True}),RuntimeError)
    assert not (artifacts/md.ARCHIVE_NAME).exists()
    assert not (artifacts/md.METADATA_NAME).exists()
'''
    return _contract_subprocess(code)


def functional_relocation_evidence_contract() -> bool:
    """Check immutable FS-001 handoff evidence identity; do not claim to rerun compilation."""
    import json
    from pathlib import Path
    evidence_path = ROOT / "product" / "validation" / "fs001-stage1a-evidence.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    expected = {
        "source_revision": "f9d34c58308e7d9f66033ec9256b51b79feefc3c",
        "target": "x86_64-distro-linux-gnu",
        "archive_sha256": "05eccf763bb6621553a0a738cba9e88c7b0e562194eeb535f4b9587b39ddc9b7",
        "archive_size_bytes": 469689576,
        "archive_entries": 4625,
        "functional": "passed",
        "relocation": "passed",
    }
    for key, value in expected.items():
        if evidence.get(key) != value:
            print(f"FAIL FS-001 evidence {key}: {evidence.get(key)!r}", file=sys.stderr)
            return False
    if evidence.get("evidence_kind") != "recorded-completed-build-and-independent-handoff-inspection":
        return False
    return True



def host_qualification_configuration_contract() -> bool:
    """Exercise qualification against static policy with simulated host observations."""
    code = r'''from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import yaml
from build import host_requirements as hq
from build import host_sandbox as hs


def rejected(fn, error=hq.HostRequirementsError):
    try:
        fn()
    except error:
        return
    raise AssertionError('invalid host configuration accepted')

policy = hq.load_host_policy()
raw = yaml.safe_load(hq.POLICY.read_text(encoding='utf-8'))
# Preserve the accepted LFS qualification floor and required capability inventory.
floors = {'bash': '3.2', 'binutils': '2.13.1', 'bison': '2.7',
          'coreutils': '8.1', 'diffutils': '2.8.1', 'findutils': '4.2.31',
          'gawk': '4.0.1', 'gcc': '5.4', 'gxx': '5.4', 'grep': '2.5.1a',
          'gzip': '1.3.12', 'm4': '1.4.10', 'make': '4.0', 'patch': '2.5.4',
          'perl': '5.8.8', 'python3': '3.4', 'sed': '4.1.5', 'tar': '1.22',
          'texinfo': '5.0', 'xz': '5.0.0'}
assert {t.name: t.minimum for t in policy.tools} == floors
assert policy.kernel_minimum == '5.10'
assert next(t for t in policy.tools if t.name == 'coreutils').uutils_minimum == '0.8'
with TemporaryDirectory(prefix='fs005-host-policy-') as tmp:
    p = Path(tmp) / 'policy.yaml'
    def check_invalid(change):
        data = deepcopy(raw)
        change(data)
        p.write_text(yaml.safe_dump(data), encoding='utf-8')
        rejected(lambda: hq.load_host_policy(p))
    check_invalid(lambda d: d.update(machine='aarch64'))
    check_invalid(lambda d: d.update(kernel_minimum='invalid'))
    check_invalid(lambda d: d.update(allowed_locations=['/tmp']))
    check_invalid(lambda d: d.update(skip_verification=True))
    check_invalid(lambda d: d['tools'].pop('gcc'))
    check_invalid(lambda d: d['tools']['gcc'].update(command='false'))
    check_invalid(lambda d: d['required_commands'].remove('bwrap'))
    check_invalid(lambda d: d['compatibility'].update(shell=['/bin/sh','/bin/dash']))
    check_invalid(lambda d: d['tools']['coreutils'].pop('uutils_minimum'))
    # A supported policy parameter can vary independently of the implementation.
    changed = deepcopy(raw)
    changed['tools']['gcc']['minimum'] = '6.1'
    p.write_text(yaml.safe_dump(changed), encoding='utf-8')
    alternative_policy = hq.load_host_policy(p)
    assert next(t for t in alternative_policy.tools if t.name == 'gcc').minimum == '6.1'

# Exercise the maintained parser/qualification, not actual external compiler probes.
def observe(version, override=None, selected_policy=policy):
    override = override or {}
    def capture(args):
        command = Path(args[0]).name
        return override.get(command, command + ' ' + version)
    with patch.object(hq, 'load_host_policy', return_value=selected_policy), \
         patch.object(hq.platform, 'system', return_value='Linux'), \
         patch.object(hq.platform, 'machine', return_value='x86_64'), \
         patch.object(hq.platform, 'release', return_value='99.1.0'), \
         patch.object(hq.os, 'geteuid', return_value=1000, create=True), \
         patch.object(hq, '_executable', side_effect=lambda c, p: Path('/usr/bin') / c), \
         patch.object(hq, '_capture', side_effect=capture), \
         patch.object(hq, '_check_shell_tools') as shell, \
         patch.object(hq, '_check_native_compilers', return_value='x86_64-fixture-linux') as compiler:
        result = hq.qualify_host()
        shell.assert_called_once_with(selected_policy)
        compiler.assert_called_once_with(selected_policy)
        return result

first = observe('99.1.0')
second = observe('100.2.0')
assert first.capabilities == second.capabilities == frozenset(floors)
assert first.commands == second.commands
assert first.tools != second.tools
assert all(t.banner.endswith('100.2.0') for t in second.tools)
assert second.host_triplet == 'x86_64-fixture-linux'
assert observe('99.1.0', selected_policy=alternative_policy).capabilities == first.capabilities
assert next(t for t in observe('99.1.0', {'sort': 'sort (uutils) 1.0.0'}).tools
            if t.capability == 'coreutils').minimum == '0.8'
for override in ({'gcc':'gcc 0.0.0'}, {'gcc':'unparseable'}, {'gcc':''},
                 {'sort':'sort (uutils) 0.1.0'}):
    rejected(lambda: observe('99.1.0', override))
assert hq._at_least('2.5.1a', '2.5.1a')
assert not hq._at_least('2.5.1', '2.5.1a')
with patch.object(hq.shutil, 'which', return_value=None):
    rejected(lambda: hq._executable('bwrap', policy))
# Unsupported platform, kernel and privilege must fail before any tool probing.
for system, machine, kernel, uid in (('Windows','x86_64','99.1.0',1000),
        ('Linux','aarch64','99.1.0',1000), ('Linux','x86_64','1.0.0',1000),
        ('Linux','x86_64','99.1.0',0)):
    with patch.object(hq, 'load_host_policy', return_value=policy), \
         patch.object(hq.platform, 'system', return_value=system), \
         patch.object(hq.platform, 'machine', return_value=machine), \
         patch.object(hq.platform, 'release', return_value=kernel), \
         patch.object(hq.os, 'geteuid', return_value=uid, create=True), \
         patch.object(hq, '_check_tools') as tools:
        rejected(hq.qualify_host)
        tools.assert_not_called()
assert first.executable('bwrap') == Path('/usr/bin/bwrap')
assert first.executable('bash') == Path('/usr/bin/bash')
missing = replace(first, commands=tuple((c,p) for c,p in first.commands if c != 'bwrap'))
ambiguous = replace(first, commands=first.commands+(('bwrap',Path('/bin/bwrap')),))
with patch.object(hs, '_bwrap', side_effect=AssertionError('unqualified fallback')), \
     patch.object(hs, '_host_mounts', return_value=[]):
    assert hs._base_command(first)[0] == str(first.executable('bwrap'))
    rejected(lambda: hs._base_command(missing))
    rejected(lambda: hs._base_command(ambiguous))
'''
    return _contract_subprocess(code)


def common_construction_verification_contract() -> bool:
    """Evaluate required verification and ordered execution at the common boundary."""
    code = r'''from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from build.configuration import OperationSelection, SourcePin, PackageOutput
from build.construction import ConstructionRequest, construct
from build.host_requirements import HostQualification, ToolObservation
from build.native_output import NativeOutput
from build.resolution import resolve_selection, ResolvedSelection, ResolvedOperation, PackageIdentity
from build.selection import Manifest, Source, SelectionError
from build.target import TARGET


def rejected(fn, error=SelectionError):
    try:
        fn()
    except error:
        return
    raise AssertionError('invalid construction request accepted')

qualified = HostQualification('Linux','x86_64','99.1.0','x86_64-fixture-linux',
    (ToolObservation('bash',Path('/usr/bin/bash'),'bash 99.1.0','3.2'),),
    (('bwrap',Path('/usr/bin/bwrap')),))
with TemporaryDirectory(prefix='fs005-common-gate-') as tmp:
    base = Path(tmp).resolve()
    recipe = base / 'sample.sh'
    recipe.write_text('#!/usr/bin/env bash\n', encoding='utf-8')
    manifest = Manifest('sample',Source('https://example.invalid/sample-{version}.tar.xz','sha256'),
                        (),('bash',),{})
    pin = SourcePin('sample','2.1','a'*64)
    operations = tuple(OperationSelection(name,pin,recipe,(),None) for name in ('pass-one','pass-two'))
    selection = resolve_selection(operations,{'sample':manifest},ordering='prescribed',
                                  host_tools=qualified.capabilities)
    events = []
    def prepare(step, selected_manifest, build, cache):
        assert selected_manifest is manifest and step.version == pin.version and step.checksum == pin.checksum
        assert cache == build/'sources'
        source = build/'steps'/step.id/'source'
        work = build/'steps'/step.id/'build'
        source.mkdir(parents=True, exist_ok=False)
        work.mkdir(exist_ok=False)
        events.append(('prepare',step.id))
        return source,work
    def execute(build, root, selected_recipe, **kwargs):
        assert selected_recipe == recipe
        assert kwargs['qualified'] is qualified and kwargs['jobs'] == 3 and kwargs['target'] == TARGET
        assert kwargs['package'] == 'sample' and kwargs['version'] == pin.version
        step_id = kwargs['step_id']
        assert kwargs['source_dir'] == '/work/steps/'+step_id+'/source'
        assert kwargs['build_dir'] == '/work/steps/'+step_id+'/build'
        events.append(('execute',step_id))
    def verify():
        events.append(('verify',None))
    def failing_verify():
        verify()
        raise RuntimeError('injected completion verification failure')
    def request(name, verifier):
        workspace = base/name
        build = workspace/'build'
        cache = build/'sources'
        cache.mkdir(parents=True)
        root = workspace/'root'
        root.mkdir()
        return ConstructionRequest(selection,build,root,cache,TARGET,3,
            'host','fresh','shared-root','archive',qualified_host=qualified,
            verify_host_output=verifier)
    with patch('build.construction.prepare_step', side_effect=prepare) as prep, \
         patch('build.construction.run_recipe', side_effect=execute) as run:
        initial = request('invalid',verify)
        for invalid in (replace(initial,verify_host_output=None),replace(initial,verify_host_output=True),
                        replace(initial,qualified_host=None),replace(initial,execution='native'),
                        replace(initial,provider='installed'),replace(initial,destination='staged'),
                        replace(initial,output='package'),replace(initial,jobs=0)):
            rejected(lambda: construct(invalid))
        prep.assert_not_called()
        run.assert_not_called()
        assert not events
        assert not (initial.build/'steps').exists()
        result = construct(request('valid',verify))
        expected = [('prepare','pass-one'),('execute','pass-one'),
                    ('prepare','pass-two'),('execute','pass-two'),('verify',None)]
        assert events == expected
        assert [o.id for o in result] == ['pass-one','pass-two']
        assert result[0].source_dir != result[1].source_dir
        assert result[0].build_dir != result[1].build_dir
        assert all(o.package == 'sample' and o.version == '2.1' for o in result)
        events.clear()
        rejected(lambda: construct(request('failed-verification',failing_verify)),RuntimeError)
        assert events == expected
        # Source failure cannot execute a recipe or invoke a completion verifier.
        events.clear()
        with patch('build.construction.prepare_step',side_effect=SelectionError('bad source')):
            rejected(lambda: construct(request('failed-source',verify)),RuntimeError)
        assert not events
    # Native requests cannot assert provider verification as a boolean or omit it.
    source_repository = base/'repository'
    source_repository.mkdir()
    native_recipe = source_repository/'sample.sh'
    native_recipe.write_text('#!/usr/bin/env bash\n',encoding='utf-8')
    native_manifest = Manifest('sample',Source('','git-tree','local',('sample.sh',)),
                               (),(),{},categorized=True)
    identity = PackageIdentity('sample','1','x86_64',1)
    choice = OperationSelection('sample',SourcePin('sample','1',None),native_recipe,(),
                                PackageOutput('x86_64',1,'required'))
    resolved = ResolvedSelection((ResolvedOperation(choice,native_manifest,(),()),),(identity,))
    work = base/'native'
    cache = work/'build'/'sources'
    cache.mkdir(parents=True)
    root = work/'root'
    root.mkdir()
    for mount in ('dev','proc','tmp','run','work','install','recipe'):
        (root/mount).mkdir()
    exchange = work/'exchange'
    exchange.mkdir()
    def failed_provider():
        raise SelectionError('injected provider verification failure')
    context = NativeOutput(source_repository,'0'*40,exchange,failed_provider)
    native_request = ConstructionRequest(resolved,work/'build',root,cache,TARGET,1,
                    'native','installed','staged','package',context)
    with patch('build.construction.verify_recipe'), \
         patch('build.construction.prepare_local') as prepare_local, \
         patch('build.construction.execute_staged') as staged, \
         patch('build.construction.manage_output') as output:
        for value in (None,True,False):
            rejected(lambda: construct(replace(native_request,native=replace(context,verify_provider=value))))
        rejected(lambda: construct(native_request),RuntimeError)
        prepare_local.assert_not_called()
        staged.assert_not_called()
        output.assert_not_called()
        assert not any(exchange.iterdir())
'''
    return _contract_subprocess(code)


def fs001_review_fix_contract() -> bool:
    """Validate negative cases for metadata schema and failure boundaries."""
    code = r'''import copy, io, tarfile, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from types import SimpleNamespace
from build.bootstrap import cross_toolchain as ct
from build.bootstrap import cross_toolchain_metadata as md
from fs006_validation_fixture import fixture_stage_a, fixture_frozen
from build.host_requirements import load_host_policy, HostQualification, ToolObservation

def rejected(fn, exc=Exception):
    try: fn()
    except exc: return
    raise AssertionError("incorrectly accepted failure")

with TemporaryDirectory(prefix="fs001-review-gate-") as tmp:
    root = Path(tmp)
    root.joinpath("root").mkdir()
    root.joinpath("root", "sentinel").write_text("sentinel")
    archive = root / md.ARCHIVE_NAME
    with tarfile.open(archive,"w:xz") as tar:
        payload=b"sentinel"
        info=tarfile.TarInfo("./sentinel")
        info.size=len(payload)
        tar.addfile(info,io.BytesIO(payload))
    valid={
        "schema_version":1,
        "artifact":{"type":"cross-toolchain","stage":"1A", "filename":md.ARCHIVE_NAME,
                    "format":"tar.xz","sha256":md.sha256_file(archive),"size_bytes":archive.stat().st_size},
        "toolchain":{"target":"x86_64-distro-linux-gnu","sysroot":"/toolchain","tools_prefix":"/toolchain/tools"},
        "sources":[{"step":"binutils-pass1","package":"binutils","version":"2.47",
                    "sha256":"a"*64,"recipe":"binutils-pass1.sh","supplements":[]}],
        "verification":{"functional":"passed","relocation":"passed"},
    }
    md._validate_archive_contract(archive,valid)
    for change in (
        lambda d: d["sources"][0].pop("sha256"),
        lambda d: d["sources"][0].update(sha256="invalid"),
        lambda d: d["sources"][0].update(recipe="../evil.sh"),
        lambda d: d["sources"][0].update(supplements=[{"package":"gmp","version":"6.3","sha256":"bad"}]),
        lambda d: d["sources"].append(copy.deepcopy(d["sources"][0])),
        lambda d: d["sources"][0].update(unexpected="unknown"),
    ):
        altered=copy.deepcopy(valid)
        change(altered)
        rejected(lambda: md._validate_archive_contract(archive,altered),ValueError)
    # The initial functional check must stop publication even when compilation is mocked.
    workspace = root / "build-workspace"
    workspace.mkdir()
    qualified=HostQualification("Linux","x86_64","fixture","x86_64-fixture",tuple(ToolObservation(t.name,Path("/usr/bin")/t.command,"fixture",t.minimum) for t in load_host_policy().tools),tuple((c,Path("/usr/bin")/c) for c in load_host_policy().required_commands))
    with patch.object(ct.sys,"platform","linux"), patch.object(ct,"qualify_host",return_value=qualified),patch.object(ct,"probe_bubblewrap"), \
         patch.object(ct,"_host_jobs",return_value=1), \
         patch("build.construction.prepare_step",return_value=(workspace/"build"/"source",workspace/"build"/"work")), \
         patch("build.construction.run_recipe") as execute, \
         patch.object(ct,"verify_cross_toolchain",side_effect=RuntimeError("initial functional failure")) as verify, \
         patch.object(ct,"publish_archive") as publish, fixture_stage_a(workspace) as certs:
        rejected(lambda: ct.run_stage(workspace,certificates=certs),RuntimeError)
        assert execute.call_count == len(fixture_frozen().operations["1A"])
        verify.assert_called_once()
        publish.assert_not_called()
    assert not (workspace/"artifacts"/md.METADATA_NAME).exists()
    # Recipe execution failure must likewise prevent publication.
    second=root/"recipe-workspace"
    second.mkdir()
    with patch.object(ct.sys,"platform","linux"), patch.object(ct,"qualify_host",return_value=qualified),patch.object(ct,"probe_bubblewrap"), \
         patch.object(ct,"_host_jobs",return_value=1), \
         patch("build.construction.prepare_step",return_value=(second/"build"/"source",second/"build"/"work")), \
         patch("build.construction.run_recipe",side_effect=RuntimeError("recipe failed")) as execute, \
         patch.object(ct,"publish_archive") as publish, fixture_stage_a(second) as certs:
        rejected(lambda: ct.run_stage(second,certificates=certs),RuntimeError)
        execute.assert_called_once()
        publish.assert_not_called()
    # Export failures must not leave a published pair.
    output=root/"export-workspace"
    output.mkdir()
    with patch.object(ct.subprocess,"run",side_effect=subprocess.CalledProcessError(1,"tar")):
        rejected(lambda: ct.publish_archive(output,root/"root",target=ct.TARGET,steps=[],host_triplet="host",started=0,frozen_selection={"fixture":True}))
    assert not (output/"artifacts"/md.ARCHIVE_NAME).exists()
    assert not (output/"artifacts"/md.METADATA_NAME).exists()
'''
    return _contract_subprocess(code)
