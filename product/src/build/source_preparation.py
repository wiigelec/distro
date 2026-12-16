"""Shared verified upstream source cache and per-operation workspace preparation."""
from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile

from build.selection import SelectionError
from build.sources import fetch_verified, extract_verified


def _archive(source, version, checksum, cache: Path):
    """Reuse only matching verified bytes; never trust a cache filename alone."""
    destination = cache / (checksum.lower() + ".tar.xz")
    if destination.is_file():
        digest = hashlib.sha256()
        with destination.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() == checksum.lower():
            return destination
        destination.unlink()
    return fetch_verified(source, version, destination, checksum)


def _extract_single(archive: Path, dest: Path):
    """Extract into a private directory, accepting one upstream top-level tree."""
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix="extract-") as tmp:
        stage = Path(tmp) / "payload"
        extract_verified(archive, stage)
        entries = list(stage.iterdir())
        if len(entries) != 1 or not entries[0].is_dir() or entries[0].is_symlink():
            raise SelectionError("upstream archive must contain one real source directory")
        entries[0].rename(dest)


def prepare_step(step, manifest, build: Path, cache: Path):
    """Fresh source tree and build directory for each selected execution step."""
    step_root = build / "steps" / step.id
    if step_root.exists() or step_root.is_symlink():
        raise SelectionError(f"step workspace already exists: {step.id}")
    step_root.mkdir(parents=True)
    source_dir = step_root / "source"
    construction_dir = step_root / "build"
    archive = _archive(manifest.source, step.version, step.checksum, cache)
    _extract_single(archive, source_dir)
    for identity, (version, checksum) in sorted(step.supplements.items()):
        if identity not in manifest.supplements:
            raise SelectionError(f"undeclared supplement: {identity}")
        supplement = _archive(manifest.supplements[identity], version, checksum, cache)
        _extract_single(supplement, source_dir / identity)
    construction_dir.mkdir()
    return source_dir, construction_dir
