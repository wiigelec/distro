#!/usr/bin/env bash
set -euo pipefail
# FS-004 stage-specific target-native recipe. Never executes on the host.
: "${DISTRO_SOURCE_DIR:?missing verified source directory}"
: "${DISTRO_BUILD_DIR:?missing build directory}"
: "${DISTRO_ROOT_DIR:?missing independent stage directory}"
: "${DISTRO_JOBS:?missing bounded parallelism}"
# One full Stage 1B provider for every selected package.
export CC=/usr/bin/gcc CXX=/usr/bin/g++ AR=/usr/bin/ar RANLIB=/usr/bin/ranlib
export SHELL=/bin/bash CONFIG_SHELL=/bin/bash
cd "$DISTRO_BUILD_DIR"
/bin/bash "$DISTRO_SOURCE_DIR/configure" --prefix=/usr
make -j"$DISTRO_JOBS"
make DESTDIR="$DISTRO_ROOT_DIR" install
