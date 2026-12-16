#!/usr/bin/env bash
set -euo pipefail
# Metadata-only selection. The common Manage writer receives empty staging.
# This recipe has no payload to install; no source files are copied.
: "${DISTRO_ROOT_DIR:?missing isolated staging root}"
[[ -d "$DISTRO_ROOT_DIR" && ! -L "$DISTRO_ROOT_DIR" ]] || exit 1
