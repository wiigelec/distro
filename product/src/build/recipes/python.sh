#!/usr/bin/env bash
set -euo pipefail
# FS-004 selected target-native recipe; runs only in the isolated native executor.
: "${DISTRO_SOURCE_DIR:?missing verified source directory}"
: "${DISTRO_BUILD_DIR:?missing build directory}"
: "${DISTRO_ROOT_DIR:?missing independent stage directory}"
: "${DISTRO_JOBS:?missing bounded parallelism}"
# Derive the installed executable series from the frozen source release.
: "${DISTRO_PACKAGE_VERSION:?missing selected Python release}"
if [[ ! "$DISTRO_PACKAGE_VERSION" =~ ^([0-9]+)\.([0-9]+)\.([0-9]+)$ ]]; then
  echo "Unsupported Python release: $DISTRO_PACKAGE_VERSION" >&2
  exit 1
fi
python_series="${BASH_REMATCH[1]}.${BASH_REMATCH[2]}"
cd "$DISTRO_BUILD_DIR"
# Native construction uses the authenticated selected toolchain; no
# separately constructed host interpreter or host-userspace mount.
"$DISTRO_SOURCE_DIR/configure" --prefix=/usr --without-ensurepip \
  --disable-test-modules --with-pkg-config=no
make -j"$DISTRO_JOBS"
make DESTDIR="$DISTRO_ROOT_DIR" install
[[ -x "$DISTRO_ROOT_DIR/usr/bin/python$python_series" ]]
