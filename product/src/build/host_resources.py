"""Shared host resource observation (not host qualification)."""
from __future__ import annotations

import subprocess


HOST_TOOL_PATH = "/usr/bin:/bin"


def host_jobs() -> int:
    """Use host CPU affinity-aware nproc, never inherited shell variables."""
    result = subprocess.run(["nproc"], check=True, capture_output=True, text=True,
                            env={"PATH": HOST_TOOL_PATH}, timeout=10)
    value = result.stdout.strip()
    if not value.isdecimal() or int(value) < 1:
        raise RuntimeError("nproc returned invalid processor count")
    return int(value)
