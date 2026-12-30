"""Content-bound exact Bootstrap selection carried by verified local handoffs.

The digest detects alterations within the existing trusted handoff boundary.
Recorded provenance is checked for consistency with committed policy; this is
not a replacement for cryptographic upstream verification at initial resolution,
or for verification of actual archive bytes before later construction.
"""
from __future__ import annotations

from presentation import Presenter, presentation_options

from dataclasses import asdict, dataclass, fields
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit
from collections.abc import Mapping

from build.bootstrap.arch_discovery import parse_installed_version, resolve_release
from build.bootstrap.selection import (
    BootstrapConfiguration, BootstrapInputs, bind_bootstrap_operations,
    load_bootstrap_configuration,
)
from build.configuration import (
    OperationSelection, SourceCatalog, _fields, parse_source_catalog,
)
from build.local_provenance import verify_local_source
from build.selection import SelectionError
from build.upstream_verification import (
    VerifiedSource, SignatureEvidence, _ARCHIVE_LIMIT, _METADATA_LIMIT,
)
from build.verification_policy import FINGERPRINT, https_url, render_url


@dataclass(frozen=True)
class FrozenBootstrapSelection:
    configuration: BootstrapConfiguration
    catalog: SourceCatalog
    operations: Mapping[str, tuple[OperationSelection, ...]]
    sha256: str


def _json_bytes(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                          allow_nan=False).encode('ascii')
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise SelectionError('invalid frozen Bootstrap JSON') from exc


def selection_sha256(payload):
    return hashlib.sha256(_json_bytes(payload)).hexdigest()


def _digest(value, length=64):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{%d}' % length, value):
        raise SelectionError('invalid frozen verification digest')


def _bounded_integer(value, maximum):
    if type(value) is not int or not 0 < value <= maximum:
        raise SelectionError('invalid frozen numeric verification field')


def _records(raw, expected_urls, *, baseline=None):
    if not isinstance(raw, list) or len(raw) != len(expected_urls):
        raise SelectionError('incomplete frozen metadata acquisition records')
    for record, expected in zip(raw, expected_urls):
        if not isinstance(record, list) or len(record) != 4 or record[0] != expected:
            raise SelectionError('unexpected frozen metadata acquisition identity')
        url, final, size, digest = record
        https_url(url)
        https_url(final)
        if url != baseline and urlsplit(url).netloc != urlsplit(final).netloc:
            raise SelectionError('unexpected frozen metadata acquisition authority')
        _bounded_integer(size, _METADATA_LIMIT)
        _digest(digest)


def _signature(raw, policy, frozen_at):
    _fields(raw, tuple(field.name for field in fields(SignatureEvidence)))
    if (raw['primary'] != policy.primary_fingerprint
            or not isinstance(raw['signer'], str) or not FINGERPRINT.fullmatch(raw['signer'])
            or raw['trust_basis'] != policy.trust_basis):
        raise SelectionError('frozen signature identity or trust basis mismatch')
    digest = raw['digest']
    if digest not in ('sha1', 'sha256', 'sha384', 'sha512') or (digest == 'sha1' and not policy.allow_sha1):
        raise SelectionError('unapproved frozen signature digest')
    _digest(raw['key_sha256'])
    signed = raw['asserted_time']
    _bounded_integer(signed, frozen_at)
    expired = False
    for kind in ('signer', 'primary'):
        created, expires = raw[kind+'_created'], raw[kind+'_expires']
        _bounded_integer(created, signed)
        if expires is not None:
            if type(expires) is not int or expires <= signed:
                raise SelectionError('frozen signature outside credential validity')
            expired |= expires <= frozen_at
    if raw['signer'] == raw['primary'] and (
            raw['signer_created'], raw['signer_expires']) != (raw['primary_created'], raw['primary_expires']):
        raise SelectionError('inconsistent frozen primary credential dates')
    if expired and not policy.allow_expired_credential:
        raise SelectionError('unapproved frozen credential expiration')
    exceptions = (['legacy-sha1'] if digest == 'sha1' else []) + (
        ['expired-credential-asserted-time'] if expired else [])
    if raw['exceptions'] != exceptions:
        raise SelectionError('inconsistent frozen signature exception record')


def _upstream(ref, pin, source, raw, frozen_at, observations):
    _fields(raw, ('observation', 'verification', 'certificate_acquisition'))
    policy = source.discovery
    if policy is None or policy.verification is None or policy.verification.authorization_pending:
        raise SelectionError('missing enabled frozen verification policy: ' + ref)
    proof = policy.verification
    observation = _fields(raw['observation'], ('installed', 'upstream_version'))
    installed = _fields(observation['installed'], ('name', 'full_version', 'epoch', 'pkgver', 'pkgrel'))
    observed = parse_installed_version(installed['name'], installed['full_version'])
    if asdict(observed) != installed or observed.name != policy.host_package:
        raise SelectionError('invalid frozen installed observation: ' + ref)
    if observations.setdefault(observed.name, observed) != observed:
        raise SelectionError('conflicting frozen host observation: ' + observed.name)
    if resolve_release(policy, {observed.name: observed}).upstream_version != pin.version or observation['upstream_version'] != pin.version:
        raise SelectionError('frozen observation differs from selected release: ' + ref)
    verification = _fields(raw['verification'], tuple(field.name for field in fields(VerifiedSource)))
    url = source.archive_url(pin.version)
    if (verification['version'], verification['archive_url'], verification['sha256'], verification['method']) != (
            pin.version, url, pin.checksum, proof.method):
        raise SelectionError('frozen verification differs from exact source pin or policy: ' + ref)
    _digest(verification['sha256'])
    _digest(verification['evidence_sha256'])
    _bounded_integer(verification['archive_bytes'], _ARCHIVE_LIMIT)
    https_url(verification['archive_final_url'])
    evidence = https_url(verification['evidence_url'])
    final = https_url(verification['evidence_final_url'])
    if proof.method != 'openpgp' and urlsplit(evidence).netloc != urlsplit(final).netloc:
        raise SelectionError('unexpected frozen checksum authority')
    lookup = verification['lookup_evidence']
    if proof.release_history_url:
        if not isinstance(lookup, list) or len(lookup) != 2 or not isinstance(lookup[1], list) or len(lookup[1]) != 4:
            raise SelectionError('missing frozen announcement lookup')
        page = https_url(lookup[1][0])
        template = re.escape(proof.monthly_index_template).replace(re.escape('{year_month}'), r'[0-9]{4}-(?:0[1-9]|1[0-2])')
        if not re.fullmatch(template, page) or not evidence.startswith(page) or not re.fullmatch(r'msg[0-9]+\.html', evidence[len(page):]):
            raise SelectionError('unexpected frozen announcement identity')
        _records(lookup, (proof.release_history_url, page))
    elif lookup != [] or evidence != render_url(proof.evidence_url, pin.version, urlsplit(url).path.rsplit('/', 1)[-1]):
        raise SelectionError('unexpected frozen verification evidence identity: ' + ref)
    if proof.method == 'openpgp':
        if verification['expected_digest'] is not None:
            raise SelectionError('unexpected frozen checksum for OpenPGP verification')
        _signature(verification['signature'], proof, frozen_at)
        urls = tuple(u for u in (proof.baseline_url, proof.project_key_url) if u) + proof.refresh_urls
        if not proof.refresh_urls:
            raise SelectionError('missing frozen certificate refresh policy')
        _records(raw['certificate_acquisition'], urls, baseline=proof.baseline_url)
    else:
        if verification['signature'] is not None or raw['certificate_acquisition'] != []:
            raise SelectionError('unexpected frozen signature evidence for checksum method')
        expected = verification['expected_digest']
        _digest(expected, 128 if proof.method == 'sha512-list' else 64)
        if proof.method != 'sha512-list' and expected != pin.checksum:
            raise SelectionError('frozen expected checksum differs from exact pin')


def _catalog_document(catalog):
    return {
        'schema_version': 1,
        'sources': {ref: {key: value for key, value in asdict(pin).items() if value is not None}
                    for ref, pin in catalog.sources.items()},
        'supplements': {ref: asdict(pin) for ref, pin in catalog.supplements.items()},
    }


def freeze_bootstrap_selection(inputs: BootstrapInputs, repository: Path, *, presenter=None) -> dict:
    """Create a JSON-compatible record only after full initial resolution."""
    catalog = inputs.resolved.catalog
    payload = {
        'revision': inputs.configuration.revision,
        'frozen_at': int(time.time()),
        'configuration_sha256': dict(inputs.configuration.configuration_sha256),
        'catalog': _catalog_document(catalog),
        'upstream': {ref: asdict(proof) for ref, proof in inputs.resolved.upstream.items()},
        'local': {ref: asdict(proof) for ref, proof in inputs.resolved.local.items()},
    }
    # Normalize tuples to JSON arrays before validation and digest computation.
    payload = json.loads(_json_bytes(payload))
    record = {'schema_version': 1, 'sha256': selection_sha256(payload), 'payload': payload}
    restored = restore_bootstrap_selection(record, repository, inputs.configuration.revision, **presentation_options(presenter))
    if restored.operations != inputs.operations:
        raise SelectionError('frozen selection differs from resolved construction operations')
    return record


def restore_bootstrap_selection(record: object, repository: Path, revision: str, *, presenter=None) -> FrozenBootstrapSelection:
    """Validate and bind frozen input without Pacman or network acquisition."""
    p = Presenter.silent() if presenter is None else presenter
    with p.check("Frozen selection recovery", f"content-bound selection and recorded provenance at {revision}; no fresh discovery or upstream verification"):
        _fields(record, ('schema_version', 'sha256', 'payload'))
        if type(record['schema_version']) is not int or record['schema_version'] != 1:
            raise SelectionError('unsupported frozen Bootstrap selection schema')
        _digest(record['sha256'])
        payload = _fields(record['payload'], ('revision', 'frozen_at', 'configuration_sha256', 'catalog', 'upstream', 'local'))
        actual_digest = selection_sha256(payload)
        p.observed(f"selection SHA-256 {actual_digest}" if actual_digest == record["sha256"] else f"actual SHA-256 {actual_digest}; declared {record['sha256']}")
        if actual_digest != record['sha256']:
            raise SelectionError('frozen Bootstrap selection digest mismatch')
        p.observed(f"recorded revision {payload['revision']}")
        if payload['revision'] != revision:
            raise SelectionError('frozen Bootstrap revision mismatch')
        frozen_at = payload['frozen_at']
        _bounded_integer(frozen_at, int(time.time()))
        configuration = load_bootstrap_configuration(repository, revision)
        if payload['configuration_sha256'] != dict(configuration.configuration_sha256):
            raise SelectionError('frozen Bootstrap configuration identity mismatch')
        catalog = parse_source_catalog(payload['catalog'], configuration.manifests)
        if payload['catalog'] != _catalog_document(catalog):
            raise SelectionError('noncanonical frozen catalog')
        operations = bind_bootstrap_operations(configuration, catalog)
        p.observed(f"revision {revision}; {len(catalog.sources)} sources; {len(catalog.supplements)} supplements")
        local_names = set(configuration.local_versions)
        refs = set(catalog.sources) - local_names | set(catalog.supplements)
        if not isinstance(payload['upstream'], dict) or set(payload['upstream']) != refs:
            raise SelectionError('incomplete frozen upstream provenance')
        if not isinstance(payload['local'], dict) or set(payload['local']) != local_names:
            raise SelectionError('incomplete frozen local provenance')
        observations = {}
        detail = p.first_detail(("frozen-selection", actual_digest))
        for ref in sorted(refs):
            if ref in catalog.sources:
                pin = catalog.sources[ref]
                source = configuration.manifests[pin.package].source
            else:
                pin = catalog.supplements[ref]
                source = configuration.manifests[pin.package].supplements[pin.name]
            with p.check(f"Frozen source {ref} {pin.version}", "recorded correspondence, exact pin and configured verification provenance", detail=detail):
                raw = payload['upstream'][ref]
                _upstream(ref, pin, source, raw, frozen_at, observations)
                proof = raw['verification']
                installed = raw['observation']['installed']
                p.observed(f"recorded {installed['name']} {installed['full_version']}; {proof['method']}; SHA-256 {pin.checksum}")
                if proof['signature'] is not None:
                    for exception in proof['signature']['exceptions']:
                        subject = f"{ref} {pin.version}"
                        p.warning(f"recorded authorized reduced assurance: {exception} — {subject}",
                                  key=("reduced-assurance", subject, exception))
        for ref in sorted(local_names):
            with p.check(f"Frozen local source {ref}", "exact committed version and path digests", detail=detail):
                raw = _fields(payload['local'][ref], ('version', 'revision', 'paths'))
                expected = verify_local_source(configuration.manifests[ref].source, repository, revision)
                if (raw['version'] != catalog.sources[ref].version or raw['revision'] != revision
                        or raw['paths'] != [[path, digest] for path, digest in sorted(expected.items())]):
                    raise SelectionError('frozen local source provenance mismatch: ' + ref)
                p.observed(f"{raw['version']}; revision {revision}; {len(expected)} verified paths")
                for path, digest in sorted(expected.items()):
                    p.observed(f"{path}; SHA-256 {digest}")
        p.observed(f"Validated {len(refs)} upstream and {len(local_names)} local provenance records")
        return FrozenBootstrapSelection(configuration, catalog, operations, record['sha256'])
