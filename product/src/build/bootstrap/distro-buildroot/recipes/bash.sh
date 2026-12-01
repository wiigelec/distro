#!/usr/bin/env bash
set -euo pipefail
# FS-004 stage-specific target-native recipe. Never executes on the host.
: "${DISTRO_SOURCE_DIR:?missing verified source directory}"
: "${DISTRO_BUILD_DIR:?missing build directory}"
: "${DISTRO_ROOT_DIR:?missing independent stage directory}"
: "${DISTRO_JOBS:?missing bounded parallelism}"
# The complete authenticated Stage 1B environment provides the shell,
# compiler, make, and every other temporary construction utility.
export CC=/usr/bin/gcc CXX=/usr/bin/g++ AR=/usr/bin/ar RANLIB=/usr/bin/ranlib
export SHELL=/bin/bash CONFIG_SHELL=/bin/bash
cd "$DISTRO_BUILD_DIR"
/bin/bash "$DISTRO_SOURCE_DIR/configure" --prefix=/usr --without-bash-malloc
make -j"$DISTRO_JOBS"
make DESTDIR="$DISTRO_ROOT_DIR" install
# Bash owns the POSIX shell entrypoint. The filesystem package already
# supplies /bin -> usr/bin; therefore /bin/sh resolves to this link.
sh_link="$DISTRO_ROOT_DIR/usr/bin/sh"
[[ ! -e "$sh_link" && ! -L "$sh_link" ]] || {
    echo 'Bash sh alias already exists in independent stage' >&2
    exit 1
}
ln -s bash "$sh_link"
