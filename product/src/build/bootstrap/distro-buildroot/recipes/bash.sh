#!/usr/bin/env bash
set -euo pipefail
# FS-004 stage-specific target-native recipe. Never executes on the host.
: "${DISTRO_SOURCE_DIR:?missing verified source directory}"
: "${DISTRO_BUILD_DIR:?missing build directory}"
: "${DISTRO_ROOT_DIR:?missing independent stage directory}"
: "${DISTRO_JOBS:?missing bounded parallelism}"
# This transition is permitted only with Stage 1B's authenticated tools.
: "${DISTRO_BOOTSTRAP_BASH:?missing Stage 1B shell}"
: "${DISTRO_BOOTSTRAP_MAKE:?missing Stage 1B make}"
export CC=/usr/bin/gcc CXX=/usr/bin/g++ AR=/usr/bin/ar RANLIB=/usr/bin/ranlib
export SHELL="$DISTRO_BOOTSTRAP_BASH" CONFIG_SHELL="$DISTRO_BOOTSTRAP_BASH"
cd "$DISTRO_BUILD_DIR"
"$DISTRO_BOOTSTRAP_BASH" "$DISTRO_SOURCE_DIR/configure" --prefix=/usr --without-bash-malloc
"$DISTRO_BOOTSTRAP_MAKE" SHELL="$DISTRO_BOOTSTRAP_BASH" -j"$DISTRO_JOBS"
"$DISTRO_BOOTSTRAP_MAKE" SHELL="$DISTRO_BOOTSTRAP_BASH" DESTDIR="$DISTRO_ROOT_DIR" install
# Bash owns the POSIX shell entrypoint. The filesystem package already
# supplies /bin -> usr/bin; therefore /bin/sh resolves to this link.
sh_link="$DISTRO_ROOT_DIR/usr/bin/sh"
[[ ! -e "$sh_link" && ! -L "$sh_link" ]] || {
    echo 'Bash sh alias already exists in independent stage' >&2
    exit 1
}
ln -s bash "$sh_link"
