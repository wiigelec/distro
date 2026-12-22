"""Cross-toolchain Bootstrap construction and verified artifact handoff."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import os
import subprocess
import tarfile
import time

from build.host_sandbox import probe_bubblewrap
from build.bootstrap.cross_toolchain_metadata import (
    ARCHIVE_NAME, METADATA_NAME, make_metadata, validate_handoff,
    validate_published_handoff, repository_revision,
)
from build.host_requirements import qualify_host, load_host_policy
from build.bootstrap.cross_toolchain_verification import verify_cross_toolchain
from build.selection import load_manifests, SelectionError
from build.configuration import load_source_catalog, load_operations
from build.resolution import resolve_selection
from build.construction import ConstructionRequest, construct, upstream_step
from build.host_resources import host_jobs as _host_jobs

from build.target import TARGET
STAGE = Path(__file__).resolve().parent / "cross-toolchain"
PACKAGES = Path(__file__).resolve().parents[1] / "packages"


def stage_selection(host_tools: frozenset[str], *, frozen=None):
    """Resolve the explicit Stage 1A request, preserving its maintained recipe contracts."""
    if frozen is None:
        manifests = load_manifests(PACKAGES)
        build_root = PACKAGES.parent
        catalog = load_source_catalog(build_root / 'lists/sources.yaml', manifests)
        operations = load_operations(STAGE / 'lists/construction.yaml', catalog, build_root,
                                     publishable=False)
    else:
        manifests = frozen.configuration.manifests
        operations = frozen.operations['1A']
    for op in operations:
        if not op.recipe.is_relative_to(STAGE / 'recipes'):
            raise SelectionError('cross-toolchain recipe must be in its selected context')
        # Preserve the existing mandatory GCC pass-1 supplementary input gate.
        # This is a maintained recipe requirement, not a version/digest selection.
        if op.id == 'gcc-pass1' or op.recipe.name == 'gcc-pass1.sh':
            if op.source.package != 'gcc' or {s.name for s in op.supplements} != {'gmp','mpfr','mpc'}:
                raise SelectionError('GCC pass 1 requires pinned GMP/MPFR/MPC')
    return manifests, resolve_selection(operations, manifests, ordering='prescribed',
                                        host_tools=host_tools)


def selected_steps():
    """Inspect exact configuration against declared policy, not observed qualification.

    No execution is authorized by this inspection interface.
    """
    manifests, selection = stage_selection(frozenset(t.name for t in load_host_policy().tools))
    return manifests, tuple(upstream_step(op.selection) for op in selection.operations)


def _validate_candidate_archive(archive: Path) -> None:
    """Validate a GNU-tar filesystem snapshot before restoring into an empty root.

    Absolute symlink targets are valid *target-runtime* paths; the archive must
    never contain a member below any symlink, so extraction cannot write through
    one into the host. Member names have a single unambiguous GNU tar form.
    """
    import posixpath

    with tarfile.open(archive, "r:xz") as tar:
        members = tar.getmembers()
        if not members:
            raise RuntimeError("empty cross-toolchain archive")
        names = {}
        symlinks = set()
        for member in members:
            raw = member.name
            if raw == ".":
                if not member.isdir():
                    raise RuntimeError("archive root must be a directory")
                continue
            if not raw.startswith("./") or raw.startswith("././"):
                raise RuntimeError(f"noncanonical archive member name: {raw}")
            name = raw[2:].rstrip("/")
            if (not name or name.startswith("/") or
                    any(part in ("", ".", "..") for part in name.split("/")) or
                    posixpath.normpath(name) != name):
                raise RuntimeError(f"unsafe archive member name: {raw}")
            if name in names:
                raise RuntimeError(f"duplicate archive member: {raw}")
            if not (member.isdir() or member.isfile() or member.issym() or member.islnk()):
                raise RuntimeError(f"unsupported filesystem archive member: {raw}")
            names[name] = member
            if member.issym():
                if not member.linkname:
                    raise RuntimeError(f"empty symlink target: {raw}")
                symlinks.add(name)
                # Absolute links are target-root paths, not host extraction paths.
                # No archive member may descend through them (checked below).
                if not member.linkname.startswith("/"):
                    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), member.linkname))
                    if resolved in ("..",) or resolved.startswith("../"):
                        raise RuntimeError(f"escaping relative symlink: {raw}")
        for name, member in names.items():
            parent = posixpath.dirname(name)
            while parent:
                if parent in symlinks:
                    raise RuntimeError(f"archive member beneath symlink: {name}")
                parent = posixpath.dirname(parent)
            if member.islnk():
                target = member.linkname
                if target.startswith("./"):
                    target = target[2:]
                target = target.rstrip("/")
                if (not target or target.startswith("/") or
                        any(part in ("", ".", "..") for part in target.split("/"))):
                    raise RuntimeError(f"unsafe hardlink target: {name}")
                linked = names.get(target)
                if linked is None or not linked.isfile():
                    raise RuntimeError(f"hardlink target must be an archived regular file: {name}")


def publish_archive(root: Path, installed: Path, *, target: str, steps,
                    host_triplet: str, started: float, frozen_selection: dict | None = None) -> Path:
    """Publish only a candidate that works after extraction in an isolated workspace."""
    artifacts = root / "artifacts"
    if artifacts.is_symlink():
        raise RuntimeError("artifact directory must not be a symlink")
    artifacts.mkdir(exist_ok=True)
    if not artifacts.is_dir() or artifacts.resolve() != artifacts.absolute():
        raise RuntimeError("artifact directory must be a real directory")
    final = artifacts / ARCHIVE_NAME
    final_metadata = artifacts / METADATA_NAME
    if any(p.exists() or p.is_symlink() for p in (final, final_metadata)):
        raise RuntimeError("refusing to replace an existing handoff archive or metadata")
    with tempfile.TemporaryDirectory(dir=artifacts, prefix="handoff-") as candidate_dir:
        candidate = Path(candidate_dir) / ARCHIVE_NAME
        # POSIX pax format, relative paths, symlinks, hardlinks and modes preserved.
        subprocess.run(["tar", "--format=posix", "-cJf", str(candidate),
                        "-C", str(installed), "."], check=True, env={"PATH": os.defpath})
        _validate_candidate_archive(candidate)
        print("[cross-toolchain] Candidate archive created; verifying relocation", flush=True)
        # This independent host workspace is NOT mounted when the restored toolchain
        # executes. The original build/root filesystem is also NOT mounted.
        with tempfile.TemporaryDirectory(prefix="distro-cross-relocated-") as tmp:
            relocated = Path(tmp)
            scratch = relocated / "build"
            restored = relocated / "root"
            scratch.mkdir()
            restored.mkdir()
            # Validated entries have no symlinked ancestor; restored is fresh.
            # GNU tar creates absolute symlinks without dereferencing them.
            subprocess.run(["tar", "-xJf", str(candidate), "-C", str(restored),
                            "--no-same-owner", "--no-overwrite-dir"],
                           check=True, env={"PATH": os.defpath})
            verify_cross_toolchain(scratch, restored, target=target,
                                   original_workspace=root)
        # Metadata becomes the completion marker after full relocation verification.
        metadata = make_metadata(candidate, steps, target=target,
                                 host_triplet=host_triplet,
                                 duration_seconds=time.monotonic() - started,
                                 frozen_selection=frozen_selection)
        validate_handoff(candidate, metadata, require_frozen=frozen_selection is not None)
        candidate_meta = Path(candidate_dir) / METADATA_NAME
        candidate_meta.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n",
                                  encoding="utf-8")
        # Metadata last: a lone archive must never be treated as published.
        try:
            candidate.replace(final)
            candidate_meta.replace(final_metadata)
            validate_published_handoff(artifacts, require_frozen=frozen_selection is not None)
        except Exception:
            # Neither file may survive a failed handoff publication.
            final_metadata.unlink(missing_ok=True)
            final.unlink(missing_ok=True)
            raise
    print(f"[cross-toolchain] Published {final}", flush=True)
    return final


def run_stage(root: Path, *, certificates: Path | None = None):
    """Construct and verify a relocatable cross-toolchain archive."""
    if sys.platform != "linux":
        raise RuntimeError("Cross-toolchain construction requires a Linux host")
    started = time.monotonic()
    print("[cross-toolchain] Selecting package definitions", flush=True)
    # Qualify host binaries before probing sandbox or altering workspace.
    print("[cross-toolchain] Host qualification", flush=True)
    qualified = qualify_host()
    if certificates is None:
        _, selection = stage_selection(qualified.capabilities)
    print("[cross-toolchain] Sandbox preflight", flush=True)
    probe_bubblewrap(qualified)
    print("[cross-toolchain] Preflight complete", flush=True)
    jobs = _host_jobs()
    print(f"[cross-toolchain] Parallel compilation: nproc={jobs} (make -j{jobs})", flush=True)
    root = Path(root).absolute()
    if root.is_symlink() or not root.is_dir():
        raise SelectionError("workspace must be an existing real directory")
    if root.resolve() != root:
        raise SelectionError("workspace must not contain symlinked parents")
    build, installed = root / "build", root / "root"
    if build.exists() or installed.exists():
        raise SelectionError("a fresh workspace without build/ or root/ is required")
    frozen_record = None
    if certificates is not None:
        from build.bootstrap.selection import resolve_bootstrap_inputs
        from build.bootstrap.frozen_selection import freeze_bootstrap_selection, restore_bootstrap_selection
        repository = PACKAGES.parents[3]
        certificates = Path(certificates).absolute()
        if not certificates.is_dir() or certificates.is_symlink() or certificates.resolve() != certificates:
            raise SelectionError("certificate store must be an existing canonical directory")
        # Persistent certificate state must be separate from the source repository
        # and disposable construction workspace.
        if any(root == p or root.is_relative_to(p) or p.is_relative_to(root)
               for p in (repository, certificates)) or certificates.is_relative_to(repository) or repository.is_relative_to(certificates):
            raise SelectionError("dynamic Bootstrap workspace and certificate store must be separate")
        if any(root.iterdir()):
            raise SelectionError("dynamic Bootstrap workspace must be empty")
        identity = repository_revision()
        if identity["working_tree_clean"] is not True:
            raise SelectionError("dynamic Bootstrap requires a clean source revision")
        # These metadata acquisition tools are not ordinary production dependencies.
        for command in ("pacman", "gpg", "gpgv"):
            program = Path("/usr/bin") / command
            if not program.is_file() or not os.access(program, os.X_OK):
                raise SelectionError("missing dynamic Bootstrap host tool: " + command)
            subprocess.run([str(program), "--version"], check=True, capture_output=True,
                           timeout=10, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    build.mkdir()
    installed.mkdir()
    cache = build / "sources"
    cache.mkdir()
    if certificates is not None:
        inputs = resolve_bootstrap_inputs(repository, identity["revision"], cache=cache,
                                          certificates=certificates)
        frozen_record = freeze_bootstrap_selection(inputs, repository)
        frozen = restore_bootstrap_selection(frozen_record, repository, identity["revision"])
        _, selection = stage_selection(qualified.capabilities, frozen=frozen)
    steps = tuple(upstream_step(op.selection) for op in selection.operations)
    def verify_completed() -> None:
        print("[cross-toolchain] Functional verification", flush=True)
        verify_cross_toolchain(build, installed, target=TARGET)

    construct(ConstructionRequest(selection, build, installed, cache, TARGET, jobs,
                                  'host', 'fresh', 'shared-root', 'archive',
                                  qualified_host=qualified,
                                  verify_host_output=verify_completed))
    print(f"[cross-toolchain] Verification complete ({time.monotonic() - started:.1f}s total)", flush=True)
    print("[cross-toolchain] Archiving and relocation verification", flush=True)
    published = publish_archive(root, installed, target=TARGET, steps=steps,
                                host_triplet=qualified.host_triplet, started=started,
                                frozen_selection=frozen_record)
    print(f"[cross-toolchain] Construction complete ({time.monotonic() - started:.1f}s): {published}", flush=True)
    return published
