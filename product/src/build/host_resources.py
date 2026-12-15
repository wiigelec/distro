"""Shared host resource observation (not host qualification)."""
from __future__ import annotations

import os
import subprocess


def host_jobs() -> int:
    """Use host CPU affinity-aware nproc, never inherited shell variables."""
    result = subprocess.run(["nproc"], check=True, capture_output=True, text=True,
                            env={"PATH": os.defpath}, timeout=10)
    value = result.stdout.strip()
    if not value.isdecimal() or int(value) < 1:
        raise RuntimeError("nproc returned invalid processor count")
    return int(value)
