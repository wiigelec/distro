"""Ordered direct cross-chroot construction and independent verification."""
from __future__ import annotations

from presentation import Presenter, presentation_options

from pathlib import Path
import json
import os
import shutil
import stat
import re

from build.target import TARGET
from build.host_resources import host_jobs as _host_jobs
from build.host_requirements import HostQualification
from build.construction import ConstructionRequest, construct, upstream_step
from build.resolution import ResolvedSelection
from build.filesystem_inventory import snapshot_imported_root
from build.selection import SelectionError


def verify_native_root(candidate: Path, staging_root: Path, *, python_version: str, presenter=None) -> dict:
    """Smoke-test target-native utilities and C/C++ inside the candidate root.

    Bubblewrap exposes NO host /usr, /bin, /lib, /lib64 or /etc. A read-only
    candidate is the sandbox /, with only an isolated scratch directory writable.
    Functional verification alone does not authorize publication.
    """
    import subprocess

    from build.host_sandbox import _bwrap, _workspace_mounts

    if not isinstance(python_version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", python_version):
        raise SelectionError("selected Python release must be an exact numeric version")
    p = Presenter.silent() if presenter is None else presenter
    candidate = Path(candidate).absolute()
    staging_root = Path(staging_root).absolute()
    if not candidate.is_dir() or candidate.is_symlink():
        raise SelectionError("native GCC candidate must be a real directory")
    before_candidate = snapshot_imported_root(candidate)
    scratch = staging_root / "native-gcc-verification-scratch"
    if scratch.exists() or scratch.is_symlink():
        raise SelectionError("native GCC verification scratch already exists")
    scratch.mkdir(mode=0o700)
    # Apply the established no-symlink / no-overlap writable-root guard.
    _workspace_mounts(scratch, candidate)
    (scratch / "smoke.c").write_text(
        "#include <stdio.h>\nint main(void){puts(\"NATIVE_C_OK\");return 0;}\n",
        encoding="utf-8",
    )
    (scratch / "smoke.cpp").write_text(
        '#include <iostream>\n#include <string>\n'
        'int main(){std::string s="NATIVE_CPP_OK";std::cout<<s<<"\\n";return 0;}\n',
        encoding="utf-8",
    )
    checks = r"""
set -euo pipefail
export PATH=/usr/bin:/bin LC_ALL=C HOME=/verify TMPDIR=/verify
for tool in bash sh cat grep sed gawk make diff tar find xargs rsync m4 bison python3 as ld ar readelf gcc g++; do
    command -v "$tool" >/dev/null || { printf 'MISSING:%s\n' "$tool"; exit 20; }
done
printf 'alpha\n' | /usr/bin/sed 's/alpha/beta/' | /usr/bin/grep -qx beta
printf '1 2\n' | /usr/bin/gawk '{exit ($1+$2 == 3 ? 0 : 1)}'
printf 'hello\n' > /verify/a.txt
[[ "$(/usr/bin/find /verify -maxdepth 1 -name a.txt -print)" == /verify/a.txt ]]
[[ "$(printf 'alpha\n' | /usr/bin/xargs)" == alpha ]]
/usr/bin/cat /verify/a.txt > /verify/b.txt
# Exercise a real local transfer, not only --version or the file's existence.
/usr/bin/mkdir -p /verify/rsync-dest
/usr/bin/rsync -a /verify/a.txt /verify/rsync-dest/
/usr/bin/diff -q /verify/a.txt /verify/rsync-dest/a.txt >/dev/null
# Check native gzip as used in Glibc locale installation, plus M4/Bison/Python.
/usr/bin/printf 'GZIP_NATIVE_OK\n' > /verify/gzip-roundtrip.txt
/usr/bin/gzip -9n /verify/gzip-roundtrip.txt
[[ "$(/usr/bin/gzip -dc /verify/gzip-roundtrip.txt.gz)" == GZIP_NATIVE_OK ]]
[[ "$(/usr/bin/m4 <<'M4'
define(`FOO', `BAR')FOO
M4
)" == BAR ]]
cat > /verify/parser.y <<'YACC'
%{
#include <stdio.h>
int yylex(void);
void yyerror(const char *s);
%}
%token NUMBER
%%
input: NUMBER { puts("BISON_NATIVE_OK"); } ;
%%
int yylex(void) { static int called=0; return called++ ? 0 : NUMBER; }
void yyerror(const char *s) { (void)s; }
int main(void) { return yyparse(); }
YACC
/usr/bin/bison -o /verify/parser.c /verify/parser.y
/usr/bin/gcc -O0 -o /verify/parser /verify/parser.c
[[ "$(/verify/parser)" == BISON_NATIVE_OK ]]
/usr/bin/python3 -I -c 'import sys,json,pathlib,hashlib,re; assert sys.version_info[:3] == tuple(map(int,sys.argv[1].split("."))); assert json.loads("{\"ok\":true}")["ok"]; assert hashlib.sha256(b"abc").hexdigest().startswith("ba7816"); assert re.fullmatch(r"[a-z]+", "test")' "$1"
/usr/bin/diff -q /verify/a.txt /verify/b.txt >/dev/null
/usr/bin/tar -cf /verify/test.tar -C /verify a.txt
/usr/bin/gcc -O0 -o /verify/smoke-c /verify/smoke.c
/usr/bin/g++ -O0 -o /verify/smoke-cpp /verify/smoke.cpp
[[ "$(/verify/smoke-c)" == NATIVE_C_OK ]]
[[ "$(/verify/smoke-cpp)" == NATIVE_CPP_OK ]]
/usr/bin/readelf -h /verify/smoke-c | /usr/bin/grep -q 'ELF64'
/usr/bin/readelf -l /verify/smoke-c | /usr/bin/grep -q 'Requesting program interpreter'
/usr/bin/readelf -l /verify/smoke-cpp | /usr/bin/grep -q 'Requesting program interpreter'
printf 'NATIVE_BASH_UTILITIES_C_CPP_OK\n'
"""
    # Bubblewrap requires mount targets to exist before it can mount /dev,
    # /proc, /tmp, /run and /verify. The candidate itself must remain immutable:
    # construct a private verification copy and add only missing mountpoints.
    verification_root = staging_root / "native-gcc-verification-root"
    if verification_root.exists() or verification_root.is_symlink():
        raise SelectionError("native GCC verification root already exists")
    shutil.copytree(candidate, verification_root, symlinks=True)
    verification_snapshot = snapshot_imported_root(verification_root)
    if verification_snapshot != before_candidate:
        raise SelectionError("native GCC verification copy differs from candidate")
    for name in ("dev", "proc", "tmp", "run", "verify"):
        mountpoint = verification_root / name
        if mountpoint.is_symlink():
            raise SelectionError(f"verification mountpoint is a symlink: {name}")
        if mountpoint.exists():
            if not mountpoint.is_dir():
                raise SelectionError(f"verification mountpoint is not a directory: {name}")
        else:
            mountpoint.mkdir(mode=0o755)
    # No host userspace mounts: only the target-derived verification copy is /
    # and a separate scratch mount is writable. The candidate stays unchanged.
    cmd = [
        _bwrap(), "--die-with-parent", "--unshare-user", "--unshare-pid",
        "--unshare-net", "--new-session", "--clearenv",
        "--ro-bind", str(verification_root), "/", "--dev", "/dev",
        "--proc", "/proc", "--tmpfs", "/tmp", "--tmpfs", "/run",
        "--bind", str(scratch), "/verify",
        "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "LC_ALL", "C",
        "--setenv", "HOME", "/verify", "--setenv", "TMPDIR", "/verify",
        "--chdir", "/verify", "--", "/bin/bash", "-c", checks, "verify", python_version,
    ]
    report = staging_root / "native-gcc-functional-verification.json"
    try:
        result = subprocess.run(
            cmd, env={"PATH": os.defpath}, text=True, capture_output=True,
            timeout=180,
        )
        success = result.returncode == 0 and "NATIVE_BASH_UTILITIES_C_CPP_OK" in result.stdout
        payload = {
            "schema_version": 1, "step_id": "native-gcc",
            "state": "diagnostic-functional-smoke-not-accepted",
            "isolated_candidate_root": str(candidate),
            "host_userspace_mounted": False,
            "exit_code": result.returncode,
            "success": success,
            "stdout": result.stdout[-16000:], "stderr": result.stderr[-16000:],
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        success = False
        payload = {
            "schema_version": 1, "step_id": "native-gcc",
            "state": "diagnostic-functional-smoke-not-accepted",
            "isolated_candidate_root": str(candidate),
            "host_userspace_mounted": False, "success": False,
            "error": str(exc),
        }
    # Record the representative ELF interpreter and dependency closure using
    # candidate paths only. The same check runs after independent restoration.
    if success:
        from build.bootstrap.cross_chroot_elf_audit import audit_native_elf
        audit_report = staging_root / "native-gcc-elf-dependencies.json"
        audit = audit_native_elf(candidate, scratch, audit_report)
        p.report(f"ELF verification evidence: {audit_report}; success={audit['success']}")
        payload["elf_dependencies"] = {
            "success": audit["success"],
            "dependency_graph_sha256": audit["dependency_graph_sha256"],
            "elf_object_count": audit["elf_object_count"],
            "errors": audit["errors"],
        }
        if not audit["success"]:
            success = False
            payload["success"] = False
            payload["state"] = "diagnostic-elf-dependency-audit-failed"
    # Verification must not change the completed construction filesystem.
    if snapshot_imported_root(candidate) != before_candidate:
        raise SelectionError("native functional check modified candidate filesystem")
    with report.open("x", encoding="utf-8") as output:
        json.dump(payload, output, indent=2, sort_keys=True)
        output.write("\n")
    p.report(f"Functional verification evidence: {report}; success={success}")
    if not success:
        raise SelectionError(f"native GCC candidate functional smoke failed; inspect {report}")
    shutil.rmtree(verification_root)
    return payload



def verify_native_relocation(candidate: Path, staging_root: Path, *, python_version: str, presenter=None) -> dict:
    """Verify a candidate archive through independent restoration and native smoke tests.

    This MUST NOT publish an artifact or a completion marker. The restored root
    resides outside the construction workspace, and its sandbox receives no
    mounts from that workspace or the host's userspace.
    """
    import hashlib
    import subprocess
    import tempfile
    from build.bootstrap.cross_toolchain import _validate_candidate_archive

    p = Presenter.silent() if presenter is None else presenter
    candidate, staging_root = map(lambda p: Path(p).absolute(), (candidate, staging_root))
    if not candidate.is_dir() or candidate.is_symlink():
        raise SelectionError("missing native GCC relocation candidate")
    if (staging_root / "native-gcc-functional-verification.json").is_file() is False:
        raise SelectionError("native functional verification evidence is missing")
    smoke = json.loads((staging_root / "native-gcc-functional-verification.json").read_text())
    if smoke.get("success") is not True:
        raise SelectionError("native functional smoke has not passed")
    before_candidate = snapshot_imported_root(candidate)
    archive = staging_root / "native-gcc-relocation-candidate.tar.xz"
    report = staging_root / "native-gcc-relocation-verification.json"
    if archive.exists() or archive.is_symlink() or report.exists() or report.is_symlink():
        raise SelectionError("relocation archive or evidence already exists")
    payload = {
        "schema_version": 1, "step_id": "native-gcc",
        "state": "diagnostic-relocation-not-published",
        "success": False, "archive": str(archive),
        "independent_restoration": True,
        "host_userspace_mounted": False,
    }
    try:
        # GNU tar emits a filesystem-only archive. Fail before restoration if
        # member names, symlink traversal, or hardlink targets are unsafe.
        subprocess.run(
            ["tar", "--format=posix", "-cJf", str(archive), "-C", str(candidate), "."],
            check=True, env={"PATH": os.defpath}, timeout=600,
        )
        p.report(f"Retained relocation candidate archive (not published): {archive}")
        _validate_candidate_archive(archive)
        digest = hashlib.sha256()
        with archive.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        payload.update({"archive_size": archive.stat().st_size,
                        "archive_sha256": digest.hexdigest()})
        p.observed(f"Candidate: {payload['archive_size']} bytes; SHA-256 {payload['archive_sha256']}")
        # tmpdir is outside staging; neither construction nor original root is
        # available inside the sandbox used by verify_native_root().
        with tempfile.TemporaryDirectory(prefix="distro-cross-chroot-relocation-", dir=staging_root.parent.parent) as tmp:
            restore_staging = Path(tmp) / "staging"
            restore_staging.mkdir()
            restored = restore_staging / "native-gcc-candidate-root"
            restored.mkdir()
            subprocess.run(
                ["tar", "-xJf", str(archive), "-C", str(restored),
                 "--no-same-owner", "--no-overwrite-dir"],
                check=True, env={"PATH": os.defpath}, timeout=600,
            )
            if snapshot_imported_root(restored) != before_candidate:
                raise SelectionError("restored candidate identity differs from archived candidate")
            relocated_smoke = verify_native_root(restored, restore_staging, python_version=python_version)
            if relocated_smoke.get("success") is not True:
                raise SelectionError("restored candidate functional verification failed")
            if (smoke.get("elf_dependencies", {}).get("dependency_graph_sha256") !=
                    relocated_smoke.get("elf_dependencies", {}).get("dependency_graph_sha256")):
                raise SelectionError("ELF dependency graph changed after independent restoration")
            payload["relocated_smoke"] = {
                "success": True,
                "exit_code": relocated_smoke.get("exit_code"),
                "stdout": relocated_smoke.get("stdout", "")[-4000:],
                "elf_dependencies": relocated_smoke.get("elf_dependencies"),
            }
        if snapshot_imported_root(candidate) != before_candidate:
            raise SelectionError("relocation changed the native GCC candidate")
        payload["success"] = True
    except Exception as exc:
        payload["error"] = str(exc)
        raise
    finally:
        # This is verification evidence, not cross-chroot handoff metadata.
        with report.open("x", encoding="utf-8") as output:
            json.dump(payload, output, sort_keys=True, indent=2)
            output.write("\n")
        p.report(f"Relocation verification evidence: {report}; success={payload['success']}")
    return payload


def verify_native_binutils_structure(root: Path) -> None:
    """Check native Binutils executables without running target binaries.

    ELF structure is only an initial sanity gate, not functional verification.
    """
    for name in ("as", "ld", "ar", "nm", "objdump", "readelf"):
        path = root / "usr/bin" / name
        try:
            meta = path.lstat()
        except FileNotFoundError as exc:
            raise SelectionError(f"missing native Binutils executable: {path}") from exc
        if not stat.S_ISREG(meta.st_mode) or not meta.st_mode & 0o111:
            raise SelectionError(f"native Binutils executable must be a regular executable file: {path}")
        with path.open("rb") as executable:
            header = executable.read(64)
        # ELF64, little-endian, x86-64; executable or position-independent executable.
        if (len(header) < 64 or header[:4] != b"\x7fELF" or
                header[4] != 2 or header[5] != 1 or
                int.from_bytes(header[16:18], "little") not in (2, 3) or
                int.from_bytes(header[18:20], "little") != 62):
            raise SelectionError(f"invalid native x86-64 ELF executable: {path}")


def run_selected_recipes(workspace: Path, selection: ResolvedSelection,
                         *, parent_metadata: dict, qualified: HostQualification, presenter=None) -> Path:
    """Construct the temporary filesystem directly, then verify and publish it."""
    workspace = Path(workspace).absolute()
    if workspace.is_symlink() or not workspace.is_dir() or workspace.resolve() != workspace:
        raise SelectionError("cross-chroot workspace must be a real directory")
    build, installed = workspace / "build", workspace / "root"
    if not build.is_dir() or build.is_symlink() or not installed.is_dir() or installed.is_symlink():
        raise SelectionError("cross-chroot build and installed roots are required")
    steps = tuple(upstream_step(op.selection) for op in selection.operations)
    python_versions = {step.version for step in steps if step.name == 'python'}
    if len(python_versions) != 1:
        raise SelectionError('cross-chroot verification requires a selected Python release')
    python_version, = python_versions
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", python_version):
        raise SelectionError('selected Python release must be an exact numeric version')
    cache = build / "sources"
    cache.mkdir(exist_ok=False)
    jobs = _host_jobs()
    p = Presenter.silent() if presenter is None else presenter
    p.section(4, "CONSTRUCTION", total=5)
    p.observed(f"Selected {len(steps)} operations; target {TARGET}; parallel jobs {jobs}")
    verification = workspace / "verification"

    def verify_completed() -> None:
        verification.mkdir()
        p.section(5, "FUNCTIONAL VERIFICATION AND HANDOFF PUBLICATION", total=5)
        with p.activity("Verify native Binutils structure and isolated native tool functionality"):
            verify_native_binutils_structure(installed)
            verify_native_root(installed, verification, python_version=python_version, **presentation_options(presenter))

    construct(ConstructionRequest(selection, build, installed, cache, TARGET, jobs,
                                  'host', 'imported', 'shared-root', 'archive',
                                  qualified_host=qualified,
                                  verify_host_output=verify_completed, presenter=presenter, log_directory=workspace / 'logs'))
    with p.activity("Create relocation candidate and verify independent restoration"):
        verify_native_relocation(installed, verification, python_version=python_version, **presentation_options(presenter))
    from build.bootstrap.cross_chroot_handoff import publish_cross_chroot
    with p.activity("Verify candidate and publish metadata-last handoff"):
        result = publish_cross_chroot(workspace, verification, installed, steps, parent_metadata, **presentation_options(presenter))
    return result
