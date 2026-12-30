"""Resolve exact Bootstrap source pins before any construction operation.

The coordinator supplies the union of requested operations, one installed host
observation, explicit local versions and a persistent certificate store. This
module does not discover packages beyond those requests, schedule recipes,
resolve dependencies, or publish a completed Bootstrap handoff.
"""
from __future__ import annotations

from presentation import Presenter, presentation_options

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import hashlib
from pathlib import Path
import tempfile
from types import MappingProxyType

from build.bootstrap.arch_discovery import InstalledPackage, ReleaseObservation, resolve_release
from build.configuration import SourceCatalog, SourcePin, SupplementPin
from build.local_provenance import verify_local_source
from build.selection import Manifest, SelectionError, Source, _name, _version, _DIGEST
from build.upstream_verification import VerifiedSource, acquire_key_material, verify_upstream
from build.verification_policy import FINGERPRINT


@dataclass(frozen=True)
class SourceRequirement:
    package: str
    supplements: tuple[str, ...] = ()


@dataclass(frozen=True)
class UpstreamProvenance:
    observation: ReleaseObservation
    verification: VerifiedSource
    certificate_acquisition: tuple = ()


@dataclass(frozen=True)
class LocalProvenance:
    version: str
    revision: str
    paths: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class ResolvedBootstrapCatalog:
    catalog: SourceCatalog
    upstream: Mapping[str, UpstreamProvenance]
    local: Mapping[str, LocalProvenance]


def _directory(path: Path) -> Path:
    path = Path(path).absolute()
    if not path.is_dir() or path.resolve() != path:
        raise SelectionError('catalog requires a real canonical directory')
    return path


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _required_sources(requests: Iterable[SourceRequirement], manifests: Mapping[str, Manifest]):
    chosen = {}
    for request in requests:
        if not isinstance(request, SourceRequirement) or not _name(request.package):
            raise SelectionError('invalid Bootstrap source requirement')
        manifest = manifests.get(request.package)
        if manifest is None or manifest.name != request.package:
            raise SelectionError('unknown Bootstrap source requirement')
        supplements = request.supplements
        if (not isinstance(supplements, tuple) or any(not _name(name) for name in supplements)
                or len(set(supplements)) != len(supplements)
                or set(supplements) - manifest.supplements.keys()):
            raise SelectionError('undeclared or duplicate Bootstrap supplement')
        chosen.setdefault(request.package, set()).update(supplements)
    if not chosen:
        raise SelectionError('no Bootstrap source requirements')
    for name, supplements in chosen.items():
        if supplements != set(manifests[name].supplements):
            raise SelectionError('incomplete requested Bootstrap supplements: ' + name)
    return chosen


def _certificate(source: Source, certificates: Path, work: Path):
    policy = source.discovery.verification
    fingerprint = policy.primary_fingerprint
    if not fingerprint or not FINGERPRINT.fullmatch(fingerprint):
        raise SelectionError('missing authorized certificate identity')
    # A caller-owned store survives independent Bootstrap workspaces, and is
    # never replaced by a keyserver response alone. Preserve merged certificate
    # material even when a subsequent archive verification fails.
    path = certificates / (fingerprint + '.gpg')
    retained = None
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 8 * 1024**2:
            raise SelectionError('invalid retained certificate file')
        retained = path.read_bytes()
        if not retained:
            raise SelectionError('empty retained certificate file')
    material, records = acquire_key_material(policy, work, retained=retained)
    with tempfile.TemporaryDirectory(prefix='.certificate-', dir=certificates) as tmp:
        candidate = Path(tmp) / 'certificate.gpg'
        candidate.write_bytes(material)
        candidate.replace(path)
    return material, records


def _resolve_upstream(source: Source, observation: ReleaseObservation, cache: Path, certificates: Path, *, presenter=None, source_ref=None):
    p = Presenter.silent() if presenter is None else presenter
    options = presentation_options(presenter)
    version = observation.upstream_version
    url = source.archive_url(version)
    with tempfile.TemporaryDirectory(prefix='.catalog-source-', dir=cache) as tmp:
        work = Path(tmp)
        key_material, records = None, ()
        if source.discovery.verification.method == 'openpgp':
            with p.check("Certificate acquisition", f"authorized primary {source.discovery.verification.primary_fingerprint}; store {certificates}"):
                key_material, records = _certificate(source, certificates, work)
                p.report(f"Retained merged certificate: {certificates / (source.discovery.verification.primary_fingerprint + '.gpg')}; "
                         f"{len(records)} acquisition records; SHA-256 {hashlib.sha256(key_material).hexdigest()}", summary=False)
        archive = work / 'verified-archive'
        result = verify_upstream(url, version, source.discovery.verification,
                                 archive, key_material=key_material, **options, **({"source_ref": source_ref} if source_ref else {}))
        if (result.version != version or result.archive_url != url
                or not _DIGEST.fullmatch(result.sha256) or result.sha256 != result.sha256.lower()
                or not archive.is_file() or archive.is_symlink()):
            raise SelectionError('verified archive identity mismatch')
        actual = _file_sha256(archive)
        p.observed(f"staged archive SHA-256 {actual}; expected {result.sha256}")
        if actual != result.sha256:
            raise SelectionError('verified archive identity mismatch')
        destination = cache / (result.sha256 + '.tar.xz')
        if destination.exists() or destination.is_symlink():
            if destination.is_symlink() or not destination.is_file():
                raise SelectionError('conflicting verified source cache entry')
            actual = _file_sha256(destination)
            p.observed(f"existing cache {destination}; SHA-256 {actual}")
            if actual != result.sha256:
                raise SelectionError('conflicting verified source cache entry')
            p.report(f"matching existing cache bytes: {destination}; SHA-256 {result.sha256}", summary=False)
        else:
            archive.replace(destination)
            p.report(f"newly verified cache bytes: {destination}; SHA-256 {result.sha256}", summary=False)
        return UpstreamProvenance(observation, result, records)


def resolve_catalog(requests: Iterable[SourceRequirement], manifests: Mapping[str, Manifest],
                    inventory: Mapping[str, InstalledPackage], *, local_versions: Mapping[str, str],
                    repository: Path, revision: str, cache: Path,
                    certificates: Path, presenter=None) -> ResolvedBootstrapCatalog:
    """Return the shared exact catalog only after complete source verification.

    All configured correspondence and authorization gates are evaluated before
    acquisition. The explicit local versions belong to Distro, not the host.
    Repeated operations share verified source pins (package and package.supplement
    references); construction still creates fresh per-operation source trees.
    An incomplete call returns no catalog, although independently verified
    cache bytes and refreshed certificates may remain available.
    """
    p = Presenter.silent() if presenter is None else presenter
    options = presentation_options(presenter)
    cache, certificates = _directory(cache), _directory(certificates)
    if cache == certificates or cache.is_relative_to(certificates) or certificates.is_relative_to(cache):
        raise SelectionError('certificate store must be separate from source cache')
    chosen = _required_sources(requests, manifests)
    local_names = {name for name in chosen if manifests[name].source.kind == 'local'}
    if (set(local_versions) != local_names or any(not _version(v) for v in local_versions.values())):
        raise SelectionError('missing or unexpected Distro-owned version selection')
    pending = {}
    local = {}
    sources, supplements, upstream = {}, {}, {}
    for name in sorted(chosen):
        manifest = manifests[name]
        if name in local_names:
            if manifest.supplements:
                raise SelectionError('local source cannot have upstream supplements')
            with p.check(f"Local source {name}", f"committed source at {revision}"):
                evidence = verify_local_source(manifest.source, repository, revision)
                version = local_versions[name]
                p.observed(f"Distro-owned version {version}; {len(evidence)} verified paths")
                for path, digest in sorted(evidence.items()):
                    p.observed(f"{path}; SHA-256 {digest}")
            sources[name] = SourcePin(name, version, None)
            local[name] = LocalProvenance(version, revision, tuple(sorted(evidence.items())))
            continue
        entries = [(name, manifest.source, None)]
        entries.extend((name + '.' + supplement, manifest.supplements[supplement], supplement)
                       for supplement in sorted(chosen[name]))
        for ref, source, supplement in entries:
            with p.check(f"Source policy {ref}", "enabled discovery and verification; exact archive identity"):
                policy = source.discovery
                if source.kind != 'upstream' or source.verification != 'sha256' or policy is None or policy.verification is None:
                    raise SelectionError('missing configured source discovery or verification: ' + ref)
                if policy.verification.authorization_pending:
                    raise SelectionError('signer authorization pending review: ' + ref)
                p.observed(f"enabled {policy.verification.method}; counterpart {policy.host_package}")
                observation = resolve_release(policy, inventory, **options, **({"within_check": True} if presenter is not None else {}))
                # Validate resolved archive identity before any network activity.
                url = source.archive_url(observation.upstream_version)
                p.observed(f"{ref} {observation.upstream_version}: {url}")
                pending[ref] = (name, supplement, source, observation)
    for ref, (name, supplement, source, observation) in pending.items():
        with p.check(f"Acquire and verify {ref} {observation.upstream_version}", f"configured upstream evidence; cache {cache}"):
            evidence = _resolve_upstream(source, observation, cache, certificates, **options, **({"source_ref": ref} if presenter is not None else {}))
        version, checksum = observation.upstream_version, evidence.verification.sha256
        upstream[ref] = evidence
        if supplement is None:
            sources[ref] = SourcePin(name, version, checksum)
        else:
            supplements[ref] = SupplementPin(name, supplement, version, checksum)
    p.report(f"Verified source selection: {len(sources)} sources, {len(supplements)} supplements; cache {cache}")
    return ResolvedBootstrapCatalog(
        SourceCatalog(MappingProxyType(sources), MappingProxyType(supplements)),
        MappingProxyType(upstream), MappingProxyType(local))
