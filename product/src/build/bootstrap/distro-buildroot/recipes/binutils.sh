#!/usr/bin/env bash
set -euo pipefail
# FS-004 stage-specific target-native recipe. Never executes on the host.
: "${DISTRO_SOURCE_DIR:?missing verified source directory}"
: "${DISTRO_BUILD_DIR:?missing build directory}"
: "${DISTRO_ROOT_DIR:?missing independent stage directory}"
: "${DISTRO_JOBS:?missing bounded parallelism}"
# Build with the complete authenticated Stage 1B compiler, headers,
# assembler, linker, and C library. No Manage-installed seed is required.
cd "$DISTRO_BUILD_DIR"
# gprofng is an optional profiler, not required for the selected native
# assembler/linker tools. Its C++ build currently fails on isolated headers;
# exclude it explicitly rather than weakening the verified sysroot.
"$DISTRO_SOURCE_DIR/configure" --prefix=/usr --disable-nls --disable-werror \
  --disable-gprofng --enable-shared
# Keep shared libbfd/opcodes/sframe. Feed the origin-relative search path
# directly to GNU ld via its environment, avoiding Make's expansion of $O.
# Export through build AND install: Libtool may relink during make install.
# No bootstrap mount path is embedded in published ELF objects.
export LD_RUN_PATH='$ORIGIN/../lib'
make -j"$DISTRO_JOBS"
make DESTDIR="$DISTRO_ROOT_DIR" install
# Fail closed if the installed assembler/linker cannot find packaged shared libs.
for tool in as ld; do
    binary="$DISTRO_ROOT_DIR/usr/bin/$tool"
    [[ -x "$binary" ]] || { echo "missing native Binutils $tool" >&2; exit 1; }
    /usr/bin/readelf -d "$binary" | /usr/bin/grep -Fq '$ORIGIN/../lib' || {
        echo "native Binutils $tool lacks relative RUNPATH" >&2; exit 1;
    }
done
