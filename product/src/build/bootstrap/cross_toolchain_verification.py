"""Functional checks for a constructed cross-toolchain, inside its build sandbox."""
from __future__ import annotations
import os
from pathlib import Path
import re
import subprocess
from build.host_sandbox import _base_command, _workspace_mounts, SandboxError


class CrossToolchainVerificationError(RuntimeError):
    """The constructed compiler, linker or target runtime failed verification."""


# C/C++ binaries are linked but not run: they belong to the target system.
# The sandbox mounts the build tree at /work and target sysroot at /toolchain.
CHECK_SCRIPT = r'''set -euo pipefail
TARGET="$1"
if [[ -n "${DISTRO_ORIGINAL_HOST_PATH:-}" && -e "$DISTRO_ORIGINAL_HOST_PATH" ]]; then
    echo "original workspace unexpectedly accessible" >&2; exit 1
fi
TOOLS="/toolchain/tools/bin"
SYSROOT="/toolchain"
for tool in gcc g++ ld readelf; do
    test -x "$TOOLS/$TARGET-$tool" || { echo "missing target tool: $tool" >&2; exit 1; }
done
for tool in gcc g++; do
    test "$("$TOOLS/$TARGET-$tool" -dumpmachine)" = "$TARGET" || {
        echo "incorrect compiler target: $tool" >&2; exit 1;
    }
    test "$("$TOOLS/$TARGET-$tool" -print-sysroot)" = "$SYSROOT" || {
        echo "incorrect compiler sysroot: $tool" >&2; exit 1;
    }
done
# FS-001 Issue #8: enforce the Arch x86-64 merged-/usr layout in both
# the original sysroot and independently restored artifact. Do not trust
# directory existence alone: check link type, exact target, and containment.
for spec in \
    'bin:usr/bin' \
    'sbin:usr/bin' \
    'lib:usr/lib' \
    'lib64:usr/lib' \
    'usr/sbin:bin' \
    'usr/lib64:lib'; do
    name="${spec%%:*}"
    expected="${spec#*:}"
    link="$SYSROOT/$name"
    if [[ ! -L "$link" || "$(readlink -- "$link")" != "$expected" ]]; then
        echo "incorrect merged-/usr link: $name (expected $expected)" >&2; exit 1
    fi
done
for name in bin lib; do
    [[ -d "$SYSROOT/usr/$name" && ! -L "$SYSROOT/usr/$name" ]] || {
        echo "missing canonical real directory: /usr/$name" >&2; exit 1;
    }
done
for name in libc.so.6 ld-linux-x86-64.so.2 libstdc++.so.6; do
    [[ -f "$SYSROOT/usr/lib/$name" ]] || {
        echo "missing canonical runtime file: /usr/lib/$name" >&2; exit 1;
    }
    resolved="$(readlink -f -- "$SYSROOT/usr/lib/$name")" || exit 1
    case "$resolved" in
        "$SYSROOT/usr/lib/"*) [[ -f "$resolved" ]] || exit 1 ;;
        *) echo "runtime library escapes canonical sysroot: $name => $resolved" >&2; exit 1 ;;
    esac
done
loader="$(readlink -f -- "$SYSROOT/lib64/ld-linux-x86-64.so.2")" || exit 1
[[ "$loader" == "$SYSROOT/usr/lib/ld-linux-x86-64.so.2" ]] || {
    echo "target /lib64 loader does not resolve to canonical glibc" >&2; exit 1;
}
# Resolve only *within the mounted target*, never against host /lib64.
# Resolve every header actually used by a C/C++ standard-library include.
# Compiler-private headers under /toolchain/tools are permitted; host fallback
# and symlinks resolving outside the mounted target are not.
for language in c c++; do
    if [[ "$language" = c ]]; then
        driver="$TOOLS/$TARGET-gcc"
        header=stdio.h
    else
        driver="$TOOLS/$TARGET-g++"
        header=iostream
    fi
    dependencies="$(printf '#include <%s>\n' "$header" | "$driver" -x "$language" -M -MT target_headers -)"
    # Remove GCC backslash-newline continuations before splitting paths.
    dependencies="$(printf '%s\n' "$dependencies" | sed 's/\\$//' | tr '\n' ' ')"
    case "$dependencies" in
        'target_headers:'*) ;;
        *) echo "invalid compiler dependency output: $language" >&2; exit 1 ;;
    esac
    saw_target=false
    for dependency in ${dependencies#target_headers:}; do
        case "$dependency" in
            /toolchain/*) ;;
            *) echo "non-toolchain header dependency: $dependency" >&2; exit 1 ;;
        esac
        real="$(readlink -f -- "$dependency")"
        case "$real" in
            /toolchain/*) test -f "$real" || exit 1 ;;
            *) echo "header resolves outside target root: $dependency => $real" >&2; exit 1 ;;
        esac
        case "$real" in
            /toolchain/usr/include/*) saw_target=true ;;
        esac
    done
    if [[ "$saw_target" != true ]]; then
        echo "no target C library headers observed: $language" >&2; exit 1
    fi
done
# The following actual C/C++ links exercise the startup objects and target
# linker resolution without assuming GCC prints absolute -print-file-name paths.
"$TOOLS/$TARGET-ld" --version >/dev/null
"$TOOLS/$TARGET-readelf" --version >/dev/null
test -d "$SYSROOT/usr/include" || { echo "missing target headers" >&2; exit 1; }
tmp="$(mktemp -d /work/cross-verify.XXXXXXXX)"
trap 'rm -rf "$tmp"' EXIT
# FS-001 Issue #6: GCC's limits.h must integrate with target glibc.
# Run in this common verification path, including relocated handoff checks.
cat > "$tmp/limits.c" <<'TARGET_LIMITS'
#include <limits.h>
#include <wchar.h>
#include <stdlib.h>
#if MB_LEN_MAX != 16
#error "cross-toolchain: incorrect target MB_LEN_MAX"
#endif
int target_limits_probe(void) { return MB_LEN_MAX; }
TARGET_LIMITS
"$TOOLS/$TARGET-gcc" --sysroot="$SYSROOT" -O2 -D_FORTIFY_SOURCE=2 \
    -c "$tmp/limits.c" -o "$tmp/limits.o"
test -s "$tmp/limits.o" || { echo "fortified target limits probe missing" >&2; exit 1; }
printf '#include <stdio.h>\nint main(void){puts("target-c");return 0;}\n' > "$tmp/check.c"
printf '#include <iostream>\nint main(){std::cout << "target-cxx";return 0;}\n' > "$tmp/check.cpp"
"$TOOLS/$TARGET-gcc" "$tmp/check.c" -o "$tmp/check-c"
"$TOOLS/$TARGET-g++" "$tmp/check.cpp" -o "$tmp/check-cxx"
for binary in "$tmp/check-c" "$tmp/check-cxx"; do
    header="$("$TOOLS/$TARGET-readelf" -h "$binary")"
    printf '%s\n' "$header" | grep -Eq 'Class:[[:space:]]+ELF64' || exit 1
    printf '%s\n' "$header" | grep -Eq 'Machine:[[:space:]]+Advanced Micro Devices X86-64' || exit 1
    printf '%s\n' "$header" | grep -Eq 'Type:[[:space:]]+(DYN|EXEC)' || exit 1
    program_headers="$("$TOOLS/$TARGET-readelf" -l "$binary")"
    printf '%s\n' "$program_headers" | grep -q 'Requesting program interpreter' || {
        echo "missing dynamic interpreter" >&2; exit 1;
    }
    interp="$(printf '%s\n' "$program_headers" | sed -n 's/.*Requesting program interpreter: \([^]]*\)\].*/\1/p')"
    [[ "$interp" == /lib64/ld-linux-x86-64.so.2 ]] || {
        echo "unexpected target interpreter: $interp" >&2; exit 1;
    }
    [[ "$(readlink -f -- "$SYSROOT$interp")" == "$SYSROOT/usr/lib/ld-linux-x86-64.so.2" ]] || {
        echo "linked binary interpreter absent from target sysroot" >&2; exit 1;
    }
    dynamic="$("$TOOLS/$TARGET-readelf" -d "$binary")"
    if printf '%s\n' "$dynamic" | grep -E 'NEEDED.*\[/' ; then
        echo "absolute library dependency" >&2; exit 1
    fi
done
'''


def verify_cross_toolchain(build: Path, installed: Path, *, target: str,
                           original_workspace: Path | None = None) -> None:
    """Fail closed on unavailable target tools, linking failures or wrong ELF output."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*", target):
        raise CrossToolchainVerificationError("invalid target triplet")
    build, installed = Path(build), Path(installed)
    try:
        mounts = _workspace_mounts(build, installed)
        # Verification never needs to modify the candidate installed filesystem.
        mounts[3] = "--ro-bind"
        command = _base_command() + mounts
        if original_workspace is not None:
            original = Path(original_workspace).resolve(strict=True)
            relocated = Path(installed).resolve(strict=True)
            if original == relocated or original in relocated.parents or relocated in original.parents:
                raise CrossToolchainVerificationError("relocation workspace overlaps original")
            # The sandbox exposes only /work and /toolchain, not either host path.
            # Reject accidental exposure of the original tree inside the sandbox.
            command += ["--setenv", "DISTRO_ORIGINAL_HOST_PATH", str(original)]
        command += ["--setenv", "PATH", "/toolchain/tools/bin:/usr/bin:/bin",
                    "--setenv", "HOME", "/work", "--setenv", "LC_ALL", "C",
                    "--", "/bin/bash", "-c", CHECK_SCRIPT, "cross-verify", target]
        subprocess.run(command, check=True, env={"PATH": os.defpath},
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    except (SandboxError, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        detail = exc.stderr.decode(errors='replace')[-1000:] if isinstance(exc, subprocess.CalledProcessError) and isinstance(exc.stderr, bytes) else str(exc)
        raise CrossToolchainVerificationError(f"cross-toolchain verification failed: {detail}") from exc
