"""Manage dependency resolution and fresh-root package installation.

Installed state records the completed package operation, not repository-level
Acceptance. No host package installer or extraction into an existing root is used.
"""
from __future__ import annotations

from presentation import Presenter, presentation_options

import json
import hashlib
import os
from pathlib import Path
import stat
import tarfile
import tempfile

from manage.package import PackageError, _json_bytes, _parse_json, _regular_directory, verify, identity_label
from manage.repository import ARTIFACTS, _digest, _sync_dir, verify_repository
from manage.layout import LINKS, canonical_path, canonical_claims

STATE_DIR = '.distro'
STATE_NAME = 'installed.json'


def _identity_key(record: dict) -> tuple:
    identity = record['identity']
    return (identity['name'], identity['version'], identity['architecture'], identity['revision'])


def resolve_package(repo: Path, package: str, *, presenter=None) -> tuple[dict, ...]:
    """Resolve one unambiguous package and its declared installed closure.

    Repository integrity, versions, architectures, cycles and ownership are
    checked before installation. Dependencies precede their dependents.
    """
    p = Presenter.silent() if presenter is None else presenter
    with p.activity("Verify repository and resolve requested closure"):
        index = verify_repository(repo, **presentation_options(presenter))
    records = index['packages']
    by_name: dict[str, list[dict]] = {}
    for record in records:
        by_name.setdefault(record['identity']['name'], []).append(record)
    if not by_name.get(package) or len(by_name[package]) != 1:
        raise PackageError(f'missing or ambiguous selected package: {package}')
    root_record = by_name[package][0]
    visiting: set[str] = set()
    finished: set[str] = set()
    order: list[dict] = []
    target_arch = root_record['identity']['architecture']

    def visit(name: str, version: str) -> None:
        options = by_name.get(name, [])
        if len(options) != 1 or options[0]['identity']['version'] != version:
            raise PackageError(f'missing or ambiguous selected dependency: {name} {version}')
        record = options[0]
        if record['identity']['architecture'] != target_arch:
            raise PackageError(f'mixed architectures in installation: {name}')
        if name in visiting:
            raise PackageError(f'installed dependency cycle at {name}')
        if name in finished:
            return
        visiting.add(name)
        for relationship in record['relationships']:
            visit(relationship['name'], relationship['version'])
        visiting.remove(name)
        finished.add(name)
        order.append(record)

    visit(package, root_record['identity']['version'])
    canonical_claims(order)  # Preflight all ownership before a private root exists.
    identity = tuple(_identity_key(record) for record in order)
    p.observed(f"Resolved {len(order)} package(s) for {package}")
    if p.first_detail(("installed-closure", repo, package, identity)):
        p.observed(", ".join(identity_label(record["identity"]) for record in order))
    return tuple(order)


def _directory(root: Path, rel: str) -> Path:
    """Create or inspect a real directory without following any symlink ancestor."""
    node = root
    for part in rel.split('/'):
        node = node / part
        if node.is_symlink():
            raise PackageError(f'installation path has symlink ancestor: {rel}')
        if node.exists():
            if not node.is_dir():
                raise PackageError(f'installation path has non-directory ancestor: {rel}')
        else:
            node.mkdir(mode=0o700)
    return node


def _install_payload(archive: Path, records: list[dict], root: Path,
                     directory_modes: dict[str, int], leaf_owners: dict[str, tuple],
                     identity: tuple, *, filesystem: bool = False, merged_usr: bool = False,
                     expected_metadata: dict | None = None) -> None:
    """Verify and materialize each selected payload in one XZ decode.

    The authoritative repository was fully verified by the selector; verify
    the same manifest, archive membership and per-file hashes again as bytes
    are installed. The caller also verifies compressed artifact SHA-256 after
    extraction, detecting input changes since repository selection.
    """
    # Stream the compressed archive sequentially. getmembers()/extractfile()
    # with seekable XZ causes expensive repeated decompression on large GCC.
    with tarfile.open(archive, 'r|xz') as package:
        members = iter(package)
        first = next(members, None)
        if (first is None or first.name != 'control/manifest.json'
                or not first.isfile() or first.size > 8 * 1024 * 1024):
            raise PackageError('install archive control mismatch')
        control = package.extractfile(first)
        if control is None or expected_metadata is None or _parse_json(control.read()) != expected_metadata:
            raise PackageError('install archive manifest differs from selected record')
        # Inventory path ownership is checked before writing each payload.
        for record in records:
            raw = record['path']
            # Only filesystem itself creates the literal selected alias links.
            # Other packages install through approved aliases into canonical
            # /usr paths, never by traversing a symlink on the host filesystem.
            # Without the selected filesystem package, preserve literal paths.
            rel = (canonical_path(raw) if merged_usr and not (filesystem and raw in LINKS)
                   else raw)
            kind = record['type']
            parts = rel.split('/')
            for n in range(1, len(parts)):
                _directory(root, '/'.join(parts[:n]))
            target = root / rel
            item = next(members, None)
            if item is None or item.name != 'payload/' + raw:
                raise PackageError(f'install archive member mismatch: {rel}')
            if item.mode != record['mode']:
                raise PackageError(f'install archive mode mismatch: {rel}')
            if kind == 'directory':
                if not item.isdir() or item.size != 0:
                    raise PackageError(f'install archive directory mismatch: {rel}')
                current = directory_modes.setdefault(rel, record['mode'])
                if current != record['mode']:
                    raise PackageError(f'incompatible directory modes: {rel}')
                _directory(root, rel)
                continue
            if rel in leaf_owners or rel in directory_modes or target.exists() or target.is_symlink():
                raise PackageError(f'installation leaf ownership conflict: {rel}')
            if kind == 'file':
                if not item.isfile() or item.size != record['size']:
                    raise PackageError(f'install archive file mismatch: {rel}')
                stream = package.extractfile(item)
                if stream is None:
                    raise PackageError(f'verified payload file absent: {rel}')
                fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                             getattr(os, 'O_NOFOLLOW', 0), 0o600)
                digest = hashlib.sha256()
                size = 0
                with os.fdopen(fd, 'wb') as output:
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        digest.update(block)
                        size += len(block)
                        output.write(block)
                    if size != record['size'] or digest.hexdigest() != record['sha256']:
                        raise PackageError(f'install archive content checksum mismatch: {rel}')
                    os.fchmod(output.fileno(), record['mode'])
                    output.flush()
                    os.fsync(output.fileno())
            elif kind == 'symlink':
                if not item.issym() or item.linkname != record['target']:
                    raise PackageError(f'install archive symlink mismatch: {rel}')
                os.symlink(record['target'], target)
            else:
                raise PackageError(f'unsupported installation payload entry: {kind}')
            leaf_owners[rel] = identity
        if next(members, None) is not None:
            raise PackageError('install archive has undeclared trailing entries')


def _install_selected(repo: Path, destination: Path, records: tuple[dict, ...],
                      *, selection: str, presenter=None) -> Path:
    """Install a previously resolved, verified package selection privately.

    The destination must not exist. Nothing is exposed on partial failure; a
    persistent lock rejects concurrent installers and requires manual cleanup
    after interruption. This is intentionally NOT a completed-collection gate.
    """
    p = Presenter.silent() if presenter is None else presenter
    repo = _regular_directory(repo)
    destination = Path(destination).absolute()
    parent = _regular_directory(destination.parent)
    if destination.name in ('', '.', '..') or destination.exists() or destination.is_symlink():
        raise PackageError('installation destination must not exist')
    if repo == parent or repo.is_relative_to(destination) or destination.is_relative_to(repo):
        raise PackageError('installation root must be outside repository')
    canonical_claims(list(records))
    lock = parent / ('.' + destination.name + '.install.lock')
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                     getattr(os, 'O_NOFOLLOW', 0), 0o600)
    except FileExistsError as exc:
        raise PackageError('installation lock exists') from exc
    published = False
    try:
        with os.fdopen(fd, 'w') as handle:
            handle.write('Manage package install\n')
            handle.flush()
            os.fsync(handle.fileno())
        # Private root shares a filesystem with the final destination.
        with tempfile.TemporaryDirectory(dir=parent, prefix='.manage-root-') as private:
            root = Path(private) / 'root'
            root.mkdir(mode=0o700)
            modes: dict[str, int] = {}
            leaves: dict[str, tuple] = {}
            # Snapshot all intended canonical ownership before any writes.
            canonical_claims(list(records))
            merged_usr = any(r['identity']['name'] == 'filesystem' for r in records)
            for ordinal, record in enumerate(records, 1):
                key = _identity_key(record)
                artifact = repo / ARTIFACTS / record['artifact']['filename']
                expected_metadata = {
                    'schema_version': 1, 'identity': record['identity'],
                    'relationships': record['relationships'], 'paths': record['paths'],
                }
                # Repository verification authenticates the explicit empty policy
                # in the archive; the index inventory is bound to those bytes.
                if not record['paths']:
                    expected_metadata['payload_policy'] = 'empty'
                with p.activity(f"Install {ordinal}/{len(records)} {identity_label(record['identity'])}"):
                    _install_payload(artifact, record['paths'], root, modes, leaves, key,
                                     filesystem=record['identity']['name'] == 'filesystem',
                                     merged_usr=merged_usr, expected_metadata=expected_metadata)
                    # Compressed SHA-256 binds the installed bytes to the exact
                    # previously verified Manage artifact. Never accept an archive
                    # that was replaced between repository verification and install.
                    if (_digest(artifact) != record['artifact']['sha256'] or
                            artifact.stat().st_size != record['artifact']['size_bytes'] or
                            artifact.is_symlink()):
                        raise PackageError('install artifact changed since repository verification')
            # Implicit ancestors of older packages default to 0755;
            # explicitly owned directories retain their selected exact modes.
            for walk_base, dirs, _files in os.walk(root, followlinks=False):
                for name in dirs:
                    path = Path(walk_base) / name
                    if path.is_symlink():
                        continue
                    rel = path.relative_to(root).as_posix()
                    if rel not in modes:
                        path.chmod(0o755)
            for rel in sorted(modes, key=lambda x: (-x.count('/'), x)):
                os.chmod(root / rel, modes[rel], follow_symlinks=False)
            root.chmod(0o755)
            state = {
                'schema_version': 1,
                'status': 'installed',
                'selection': selection,
                'packages': [
                    {'identity': r['identity'], 'relationships': r['relationships'],
                     'artifact': r['artifact'], 'owned_paths': r['paths']}
                    for r in records],
            }
            if (root / STATE_DIR).exists() or (root / STATE_DIR).is_symlink():
                raise PackageError('reserved installed-state path occupied')
            state_dir = root / STATE_DIR
            state_dir.mkdir(mode=0o700)
            state_file = state_dir / STATE_NAME
            with state_file.open('xb') as output:
                output.write(_json_bytes(state))
                output.flush()
                os.fsync(output.fileno())
            p.line(f"  Private installed state created: {state_file}")
            _sync_dir(state_dir)
            _sync_dir(root)
            if destination.exists() or destination.is_symlink():
                raise PackageError('installation destination became occupied')
            root.rename(destination)
            published = True
            p.report(f"Installation root promoted: {destination}; state {destination / STATE_DIR / STATE_NAME}; "+
                     f"{len(records)} package(s); durability/cleanup pending", key=("install", destination))
            _sync_dir(parent)
    except Exception as exc:
        if published:
            raise PackageError('installation root promoted; inspect state before retry') from exc
        raise
    finally:
        try:
            lock.unlink(missing_ok=True)
            _sync_dir(parent)
        except OSError as exc:
            if published:
                raise PackageError('installation promoted but install lock cleanup failed') from exc
            raise
    p.report(f"Installed {selection} and dependencies into {destination}; "+
             f"{len(records)} package(s); installed state {destination / STATE_DIR / STATE_NAME}", key=("install", destination))
    return destination


def install_package(repo: Path, destination: Path, package: str, *, presenter=None) -> Path:
    """Install the requested package and its dependencies into an absent root."""
    p = Presenter.silent() if presenter is None else presenter
    p.section(1, "REPOSITORY AND DEPENDENCY VERIFICATION", total=2)
    with p.activity("Resolve verified dependency closure"):
        records = resolve_package(repo, package, **presentation_options(presenter))
    p.section(2, "INSTALLATION", total=2)
    with p.activity("Install and promote selected root"):
        return _install_selected(repo, destination, records, selection=package, **presentation_options(presenter))
