#!/usr/bin/env bash
set -euo pipefail

# Runs only inside Build's isolated target-native execution environment.
# The construction root must remain read-only; DESTDIR is a separate stage.
: "${DISTRO_SOURCE_DIR:?missing verified source directory}"
: "${DISTRO_BUILD_DIR:?missing build directory}"
: "${DISTRO_ROOT_DIR:?missing isolated package staging destination}"
: "${DISTRO_JOBS:?missing bounded build parallelism}"

cd "$DISTRO_BUILD_DIR"
"$DISTRO_SOURCE_DIR/configure" --prefix=/usr
make -j"$DISTRO_JOBS"
make DESTDIR="$DISTRO_ROOT_DIR" install

# Verify the newly staged executable using only the selected native runtime.
program="$DISTRO_ROOT_DIR/usr/bin/sed"
test -f "$program" && test ! -L "$program" && test -x "$program" || exit 1
printf 'foo\n' > "$DISTRO_BUILD_DIR/sed-proof-input"
printf 'bar\n' > "$DISTRO_BUILD_DIR/sed-proof-expected"
timeout 60 "$program" -e 's/foo/bar/' < "$DISTRO_BUILD_DIR/sed-proof-input" > "$DISTRO_BUILD_DIR/sed-proof-output"
cmp "$DISTRO_BUILD_DIR/sed-proof-expected" "$DISTRO_BUILD_DIR/sed-proof-output"
