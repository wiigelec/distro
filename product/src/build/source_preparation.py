"""Shared verified upstream source cache and per-operation workspace preparation."""
from __future__ import annotations

from presentation import Presenter, presentation_options

import hashlib
from pathlib import Path
import tempfile

from build.selection import SelectionError
from build.sources import fetch_verified, extract_verified


def _archive(source, version, checksum, cache: Path, *, presenter=None):
    """Reuse only matching verified bytes; never trust a cache filename alone."""
    p = Presenter.silent() if presenter is None else presenter
    with p.check(f"Exact source bytes {version}", f"cache {cache}; SHA-256 {checksum}"):
        destination = cache / (checksum.lower() + ".tar.xz")
        if destination.is_file():
            digest = hashlib.sha256()
            with destination.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            actual = digest.hexdigest()
            p.observed(f"cache {destination}; SHA-256 {actual}")
            if actual == checksum.lower():
                p.status("REUSED", "verified exact cache bytes")
                p.remember(f"Reused verified exact source cache: {destination.absolute()}; SHA-256 {actual}", summary=False)
                return destination
            p.status("WARN", "cache digest mismatch; existing policy replaces invalid bytes")
            destination.unlink()
        return fetch_verified(source, version, destination, checksum, **presentation_options(presenter))


def _extract_single(archive: Path, dest: Path):
    """Extract into a private directory, accepting one upstream top-level tree."""
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix="extract-") as tmp:
        stage = Path(tmp) / "payload"
        extract_verified(archive, stage)
        entries = list(stage.iterdir())
        if len(entries) != 1 or not entries[0].is_dir() or entries[0].is_symlink():
            raise SelectionError("upstream archive must contain one real source directory")
        entries[0].rename(dest)


def prepare_step(step, manifest, build: Path, cache: Path, *, presenter=None):
    """Fresh source tree and build directory for each selected execution step."""
    p = Presenter.silent() if presenter is None else presenter
    options = presentation_options(presenter)
    step_root = build / "steps" / step.id
    if step_root.exists() or step_root.is_symlink():
        raise SelectionError(f"step workspace already exists: {step.id}")
    step_root.mkdir(parents=True)
    source_dir = step_root / "source"
    construction_dir = step_root / "build"
    with p.check(f"Prepare {step.name} {step.version}", f"verified exact archive and one real source directory: {source_dir}"):
        archive = _archive(manifest.source, step.version, step.checksum, cache, **options)
        _extract_single(archive, source_dir)
        p.observed(f"extracted {source_dir}")
    for identity, (version, checksum) in sorted(step.supplements.items()):
        if identity not in manifest.supplements:
            raise SelectionError(f"undeclared supplement: {identity}")
        with p.check(f"Prepare supplement {step.name}.{identity} {version}", f"verified exact archive: SHA-256 {checksum}"):
            supplement = _archive(manifest.supplements[identity], version, checksum, cache, **options)
            _extract_single(supplement, source_dir / identity)
            p.observed(f"extracted {source_dir / identity}")
    construction_dir.mkdir()
    return source_dir, construction_dir
