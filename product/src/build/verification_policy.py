"""Closed upstream evidence policy; ordinary SHA-256 pins remain independent."""
from __future__ import annotations
from dataclasses import dataclass
import re
from urllib.parse import urlsplit
from build.selection import SelectionError

FINGERPRINT = re.compile(r"[A-F0-9]{40}")
METHODS = {'sha256-list', 'sha512-list', 'sha256-html-table', 'sha256-announcement', 'openpgp'}


def https_url(url: str) -> str:
    if not isinstance(url, str) or not url.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        raise SelectionError('invalid HTTPS source URL')
    try:
        parts = urlsplit(url)
        if parts.scheme != 'https' or not parts.hostname or parts.username is not None or parts.password is not None or parts.fragment or '\\' in url:
            raise ValueError('unsafe URL')
        _ = parts.port
    except ValueError as exc:
        raise SelectionError('invalid HTTPS source URL') from exc
    return url


def render_url(template: str, version: str, filename: str) -> str:
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)*', version) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]*', filename):
        raise SelectionError('invalid upstream release or archive identity')
    values = {'version': version, 'major': version.split('.')[0], 'version_digits': version.replace('.', ''), 'archive': filename}
    for name, value in values.items():
        template = template.replace('{' + name + '}', value)
    if '{' in template or '}' in template:
        raise SelectionError('unknown upstream URL template field')
    return https_url(template)


@dataclass(frozen=True)
class VerificationPolicy:
    method: str
    evidence_url: str
    primary_fingerprint: str | None = None
    trust_basis: str | None = None
    signature_target: str = 'archive'
    allow_sha1: bool = False
    allow_expired_credential: bool = False
    release_title: str | None = None


def load_verification_policy(raw: object) -> VerificationPolicy:
    if not isinstance(raw, dict) or not all(isinstance(k, str) for k in raw):
        raise SelectionError('verification policy must be a mapping')
    method = raw.get('method')
    if not isinstance(method, str) or method not in METHODS:
        raise SelectionError('unsupported verification method')
    required = {'method', 'evidence_url'}
    optional = set()
    if method == 'openpgp':
        required |= {'primary_fingerprint', 'trust_basis'}
        optional |= {'signature_target', 'allow_sha1', 'allow_expired_credential'}
    elif method == 'sha256-announcement':
        required.add('release_title')
    if not required <= set(raw) or set(raw) - required - optional:
        raise SelectionError('invalid verification policy fields')
    url = raw['evidence_url']
    if not isinstance(url, str) or len(url) > 2048:
        raise SelectionError('invalid evidence URL template')
    render_url(url, '1.2.3', 'archive.tar.xz')
    if method == 'openpgp':
        fp, basis = raw['primary_fingerprint'], raw['trust_basis']
        if not isinstance(fp, str) or not FINGERPRINT.fullmatch(fp) or not isinstance(basis, str) or not basis.strip() or len(basis) > 2048:
            raise SelectionError('missing authorized signer or trust basis')
        if raw.get('signature_target', 'archive') not in ('archive', 'xz-tar'):
            raise SelectionError('unsupported signature target')
        if any(type(raw.get(k, False)) is not bool for k in ('allow_sha1', 'allow_expired_credential')):
            raise SelectionError('legacy authorization must be boolean')
    if method == 'sha256-announcement':
        title = raw['release_title']
        if not isinstance(title, str) or not title.strip() or len(title) > 256 or title.count('{version}') != 1 or '{' in title.replace('{version}', '') or '}' in title.replace('{version}', ''):
            raise SelectionError('announcement must declare exact release title template')
    return VerificationPolicy(**raw)
