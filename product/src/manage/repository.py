"""FS-003 local Manage repository publication, one authoritative index.

The repository index is the only publication authority. Artifact files are
immutable; orphan candidates are nonselectable after an interrupted publish.
No remote transport, installation, or dependency resolution is implied.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import tempfile

from manage.package import PackageError, _identity, _json_bytes, _parse_json, _regular_directory, verify
from manage.layout import canonical_claims

INDEX = "index.json"
ARTIFACTS = "artifacts"
LOCK = ".publish.lock"


def _digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def _sync_dir(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _validate_record(record: dict, directory: Path) -> None:
    if not isinstance(record, dict) or set(record) != {"identity", "relationships", "paths", "artifact"}:
        raise PackageError("invalid repository package record")
    _identity({"schema_version": 1, "identity": record["identity"], "relationships": record["relationships"]})
    artifact = record["artifact"]
    if not isinstance(artifact, dict) or set(artifact) != {"filename", "size_bytes", "sha256"}:
        raise PackageError("invalid repository artifact reference")
    name = artifact["filename"]
    ident = record["identity"]
    expected = f"{ident['name']}-{ident['version']}-{ident['architecture']}-r{ident['revision']}.tar.xz"
    if name != expected or type(artifact["size_bytes"]) is not int or artifact["size_bytes"] < 1:
        raise PackageError("invalid repository artifact identity or size")
    digest = artifact["sha256"]
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
        raise PackageError("invalid repository artifact checksum")
    path = directory / ARTIFACTS / name
    if path.is_symlink() or not path.is_file() or path.stat().st_size != artifact["size_bytes"] or _digest(path) != digest:
        raise PackageError("referenced repository artifact missing or corrupted")
    metadata = verify(path)
    for key in ("identity", "relationships", "paths"):
        if metadata[key] != record[key]:
            raise PackageError("repository record differs from verified artifact")


def verify_repository(repo: Path) -> dict:
    """Re-verify all authoritative selections from repository files alone."""
    repo = _regular_directory(repo)
    index = repo / INDEX
    if index.is_symlink():
        raise PackageError("repository index is a symlink")
    if not index.exists():
        raise PackageError("repository has no authoritative index")
    data = _parse_json(index.read_bytes())
    if set(data) != {"schema_version", "packages"} or data["schema_version"] != 1 or not isinstance(data["packages"], list):
        raise PackageError("invalid repository index schema")
    artifacts = _regular_directory(repo / ARTIFACTS)
    records = data["packages"]
    identities: set[tuple] = set()
    for record in records:
        _validate_record(record, repo)
        ident = record['identity']
        key = (ident['name'], ident['version'], ident['architecture'], ident['revision'])
        if key in identities:
            raise PackageError('duplicate published identity')
        identities.add(key)
    canonical_claims(records)
    if records != sorted(records, key=lambda r: (r['identity']['name'], r['identity']['version'], r['identity']['architecture'], r['identity']['revision'])):
        raise PackageError("repository records are not canonically ordered")
    return data


def publish(package: str, repo: Path, exchange: Path) -> Path:
    """Publish a verified Manage-created artifact through a single-writer index.

    The explicit Build exchange is an FS-003 transport extension to DP-004's
    create/publish operations; it never changes the selected package identity.
    """
    repo = _regular_directory(repo)
    exchange = _regular_directory(exchange)
    if repo == exchange or repo in exchange.parents or exchange in repo.parents:
        raise PackageError("repository and Build exchange must be separate roots")
    selected = exchange / "selection.json"
    if selected.is_symlink() or not selected.is_file():
        raise PackageError("missing Build selection.json")
    selection = _parse_json(selected.read_bytes())
    ident = _identity(selection)
    if package != ident["name"]:
        raise PackageError("publish package differs from selected identity")
    name = f"{ident['name']}-{ident['version']}-{ident['architecture']}-r{ident['revision']}.tar.xz"
    source = exchange / name
    if source.is_symlink() or not source.is_file():
        raise PackageError("verified package artifact is missing from Build exchange")
    metadata = verify(source)
    if metadata['identity'] != ident or metadata['relationships'] != selection['relationships']:
        raise PackageError("artifact identity or relationships differ from Build selection")
    # A lock is exclusive, persistent on interruption, and deliberately
    # requires manual resolution if stale; no unsafe automatic lock takeover.
    try:
        lock_fd = os.open(repo / LOCK, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    except FileExistsError as exc:
        raise PackageError("repository publish lock exists; concurrent or interrupted publisher") from exc
    index_promoted = False
    failure: Exception | None = None
    result: Path | None = None
    try:
        with os.fdopen(lock_fd, 'w') as f:
            f.write('FS-003 exclusive publisher\n')
            f.flush(); os.fsync(f.fileno())
        index = repo / INDEX
        if index.is_symlink():
            raise PackageError("repository index is a symlink")
        if index.exists():
            data = verify_repository(repo)
        else:
            data = {'schema_version': 1, 'packages': []}
        key = (ident['name'], ident['version'], ident['architecture'], ident['revision'])
        if any((r['identity']['name'], r['identity']['version'],
                r['identity']['architecture'], r['identity']['revision']) == key
               for r in data['packages']):
            raise PackageError('published identity already exists; use a new packaging revision')
        candidate = {'identity': ident, 'relationships': metadata['relationships'],
                     'paths': metadata['paths']}
        canonical_claims(data['packages'] + [candidate])
        if (repo / ARTIFACTS).is_symlink():
            raise PackageError("repository artifacts directory is a symlink")
        (repo / ARTIFACTS).mkdir(exist_ok=True)
        artifacts = _regular_directory(repo / ARTIFACTS)
        target = artifacts / name
        if target.exists() or target.is_symlink():
            raise PackageError("artifact filename already present; refusing replacement")
        # Stage bytes in their final filesystem and verify independently before
        # making the index authoritative. An orphan on failure is not published.
        with tempfile.NamedTemporaryFile(dir=artifacts, prefix='.candidate-', delete=False) as tmp:
            candidate = Path(tmp.name)
        try:
            with source.open('rb') as inp, candidate.open('wb') as out:
                shutil.copyfileobj(inp, out)
                out.flush(); os.fsync(out.fileno())
            if candidate.stat().st_size != source.stat().st_size or _digest(candidate) != _digest(source):
                raise PackageError("candidate copy differs from created package")
            # verify() admits an exact target filename or .package- candidate.
            # A temporary candidate uses a strict .package- prefix during check.
            verification = artifacts / ('.package-' + candidate.name.removeprefix('.'))
            candidate.rename(verification)
            candidate = verification
            if verify(candidate) != metadata:
                raise PackageError("published candidate differs from verified package")
            os.link(candidate, target)
            with target.open('rb') as f:
                os.fsync(f.fileno())
            _sync_dir(artifacts)
        finally:
            candidate.unlink(missing_ok=True)
        record = {'identity': ident, 'relationships': metadata['relationships'], 'paths': metadata['paths'],
                  'artifact': {'filename': name, 'size_bytes': target.stat().st_size, 'sha256': _digest(target)}}
        new_records = sorted(data['packages'] + [record], key=lambda r: (r['identity']['name'],r['identity']['version'],r['identity']['architecture'],r['identity']['revision']))
        updated = {'schema_version': 1, 'packages': new_records}
        with tempfile.NamedTemporaryFile(dir=repo, prefix='.index-', delete=False) as tmp:
            candidate_index = Path(tmp.name)
        try:
            with candidate_index.open('wb') as f:
                f.write(_json_bytes(updated)); f.flush(); os.fsync(f.fileno())
            # All referenced bytes are complete before the index promotion.
            candidate_index.replace(index)
            index_promoted = True
            _sync_dir(repo)
        finally:
            candidate_index.unlink(missing_ok=True)
        result = target
    except Exception as exc:
        failure = exc
    finally:
        # Release the lock even when publication or directory durability fails.
        # Preserve the original failure if lock cleanup also encounters an error.
        try:
            (repo / LOCK).unlink(missing_ok=True)
            _sync_dir(repo)
        except OSError as exc:
            if failure is None:
                failure = exc
    if failure is not None:
        if index_promoted:
            # The authoritative index may already be visible and valid. Never
            # misreport this as a clean pre-commit failure or retry implicitly.
            raise PackageError(
                "repository index already promoted; post-commit durability or "
                "cleanup failed; verify repository state before any retry"
            ) from failure
        raise failure
    assert result is not None
    return result

# FS-004 complete-collection authority is deliberately separate from the
# existing individual-package index. A metapackage index record is not proof
# that its closure has passed the independent production-construction gate.
COMPLETED_COLLECTION = 'completed-collection.json'


def _selected_completion(repo: Path) -> list[dict]:
    """Re-verify the published metapackage's exact, closed Manage selection."""
    from manage.install import resolve_candidate
    records = list(resolve_candidate(repo))
    metas = [r for r in records if r['identity']['name'] == 'distro-buildroot']
    if len(records) != 20 or len(metas) != 1 or len(metas[0]['relationships']) != 19:
        raise PackageError('FS-004 requires 19 payload identities and one metapackage')
    if metas[0]['paths']:
        raise PackageError('distro-buildroot metapackage must have no payload')
    if len({r['identity']['name'] for r in records}) != 20:
        raise PackageError('ambiguous complete collection identities')
    return sorted(records, key=lambda r: (r['identity']['name'], r['identity']['version'],
                                           r['identity']['architecture'], r['identity']['revision']))


def _selection_document(records: list[dict], proof: dict) -> dict:
    return {'schema_version': 1, 'collection': 'distro-buildroot',
            'packages': [
                {'identity': r['identity'], 'relationships': r['relationships'],
                 'artifact': r['artifact']}
                for r in records], 'production_verification': proof}


def _verify_completion_proof(repo: Path, verification_repo: Path, records: list[dict]) -> dict:
    """Verify independent output bytes; Build is responsible for executing proof.

    Manage cannot infer construction provenance merely from artifact metadata.
    The coordinating Build command MUST have just run the ordinary Sed build.
    """
    repo = _regular_directory(repo)
    verification_repo = _regular_directory(verification_repo)
    if (repo == verification_repo or repo in verification_repo.parents
            or verification_repo in repo.parents):
        raise PackageError('verification repository must be independent')
    output = verify_repository(verification_repo)['packages']
    if len(output) != 1 or output[0]['identity'] != {
            'name': 'sed', 'version': '4.10', 'architecture': 'x86_64', 'revision': 1}:
        raise PackageError('independent production verification must publish only Sed 4.10 r1')
    sed = [r for r in records if r['identity']['name'] == 'sed']
    if len(sed) != 1 or sed[0]['identity'] != output[0]['identity'] or sed[0]['relationships'] != output[0]['relationships']:
        raise PackageError('verification Sed identity or installed relationships differ from collection')
    if output[0]['paths'] != sed[0]['paths']:
        raise PackageError('verification Sed installed-path inventory differs from collection')
    return {'identity': output[0]['identity'], 'artifact': output[0]['artifact']}


def verify_completed_collection(repo: Path) -> dict:
    """Only this distinct, verified pointer is collection-completion authority."""
    repo = _regular_directory(repo)
    pointer = repo / COMPLETED_COLLECTION
    if pointer.is_symlink() or not pointer.is_file():
        raise PackageError('repository has no verified completed-collection selection')
    document = _parse_json(pointer.read_bytes())
    if not isinstance(document, dict) or set(document) != {
            'schema_version', 'collection', 'packages', 'production_verification'}:
        raise PackageError('invalid completed-collection selection schema')
    if document['schema_version'] != 1 or document['collection'] != 'distro-buildroot':
        raise PackageError('unsupported completed-collection selection')
    proof = document['production_verification']
    if not isinstance(proof, dict) or set(proof) != {'identity', 'artifact'}:
        raise PackageError('invalid recorded production verification')
    current = _selected_completion(repo)
    if document['packages'] != _selection_document(current, proof)['packages']:
        raise PackageError('completed selection differs from currently verified artifacts')
    sed = next(r for r in current if r['identity']['name'] == 'sed')
    if proof['identity'] != sed['identity'] or not isinstance(proof['artifact'], dict):
        raise PackageError('completed selection has invalid production identity')
    if set(proof['artifact']) != {'filename', 'sha256', 'size_bytes'}:
        raise PackageError('completed selection has invalid verification digest metadata')
    if (proof['artifact']['filename'] != 'sed-4.10-x86_64-r1.tar.xz'
            or type(proof['artifact']['size_bytes']) is not int
            or proof['artifact']['size_bytes'] < 1
            or not isinstance(proof['artifact']['sha256'], str)
            or len(proof['artifact']['sha256']) != 64
            or any(x not in '0123456789abcdef' for x in proof['artifact']['sha256'])):
        raise PackageError('malformed verification artifact identity or digest')
    return document


def promote_completed_collection(repo: Path, verification_repo: Path) -> Path:
    """Atomically promote only a verified closed candidate, retaining old pointer.

    Called by ordinary Build after its fresh independent functional Sed build.
    A failed pre-promotion step never replaces an existing pointer. A failure
    after rename is ambiguous and requires explicit re-verification.
    """
    repo = _regular_directory(repo)
    verification_repo = _regular_directory(verification_repo)
    if (repo / LOCK).exists() or (repo / LOCK).is_symlink():
        raise PackageError('Manage publish lock exists')
    fd = os.open(repo / LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                 getattr(os, 'O_NOFOLLOW', 0), 0o600)
    promoted = False
    failure = None
    candidate = None
    target = repo / COMPLETED_COLLECTION
    try:
        with os.fdopen(fd, 'w') as f:
            f.write('Manage FS-004 collection promotion\n')
            f.flush()
            os.fsync(f.fileno())
        if target.is_symlink():
            raise PackageError('completed selection pointer is a symlink')
        if target.exists():
            verify_completed_collection(repo)
        records = _selected_completion(repo)
        proof = _verify_completion_proof(repo, verification_repo, records)
        document = _selection_document(records, proof)
        with tempfile.NamedTemporaryFile(dir=repo, prefix='.collection-', delete=False) as f:
            candidate = Path(f.name)
            f.write(_json_bytes(document))
            f.flush()
            os.fsync(f.fileno())
        candidate.replace(target)
        promoted = True
        _sync_dir(repo)
    except Exception as exc:
        failure = exc
    finally:
        try:
            if candidate is not None:
                candidate.unlink(missing_ok=True)
            (repo / LOCK).unlink(missing_ok=True)
            _sync_dir(repo)
        except OSError as exc:
            if failure is None:
                failure = exc
    if failure is not None:
        if promoted:
            raise PackageError('collection selection was promoted but durability/cleanup failed; verify state before retry') from failure
        raise failure
    verify_completed_collection(repo)
    return target
