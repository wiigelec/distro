"""Resolve upstream evidence and verify the exact archive before publishing a pin."""
from __future__ import annotations

from presentation import Presenter
import base64
from dataclasses import dataclass
import hashlib
import io
from datetime import date
from html.parser import HTMLParser
import lzma
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.parse import urlsplit, urljoin
from build.selection import SelectionError
from build.sources import stream_https
from build.verification_policy import VerificationPolicy, render_url, https_url, FINGERPRINT

_METADATA_LIMIT = 8 * 1024**2
_ARCHIVE_LIMIT = 2 * 1024**3
_TAR_LIMIT = 8 * 1024**3


def checksum_list(text: str, filename: str, algorithm: str) -> str:
    length = {'sha256': 64, 'sha512': 128}[algorithm]
    matches = []
    for line in text.splitlines():
        m = re.fullmatch(r'([0-9a-fA-F]{%d})[ \t]+\*?(?:\./)?(.+)' % length, line)
        if m and m[2] == filename:
            matches.append(m[1].lower())
    if len(matches) != 1:
        raise SelectionError('missing or ambiguous exact archive checksum')
    return matches[0]


class _Tables(HTMLParser):
    """Expand bounded colspan into logical columns; reject rowspans and malformed tables."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.table = self.row = self.cell = None
        self.invalid = False
        self.span = 1

    def handle_starttag(self, tag, attrs):
        if tag == 'table':
            if self.table is not None:
                self.invalid = True
            self.table = []
        elif tag == 'tr' and self.table is not None:
            if self.row is not None or self.cell is not None:
                self.invalid = True
            self.row = []
        elif tag in ('td', 'th') and self.row is not None:
            if self.cell is not None:
                self.invalid = True
            fields = dict(attrs)
            if any(sum(k == name for k, _ in attrs) > 1 for name in ('colspan', 'rowspan')):
                self.invalid = True
            span = fields.get('colspan', '1')
            if not isinstance(span, str) or not re.fullmatch(r'[1-9][0-9]?', span) or int(span) > 32 or fields.get('rowspan', '1') != '1':
                self.invalid = True
                span = '1'
            self.span = int(span)
            self.cell = [tag, '', [], self.span]
        elif tag == 'a' and self.cell is not None:
            self.cell[2].append(dict(attrs).get('href', ''))

    def handle_data(self, data):
        if self.cell is not None:
            self.cell[1] += data

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.cell is not None:
            if self.cell[0] != tag:
                self.invalid = True
            self.row.append(self.cell)
            self.row.extend([['span', '', [], 0] for _ in range(self.span - 1)])
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            if self.cell is not None:
                self.invalid = True
            self.table.append(self.row)
            self.row = self.cell = None
        elif tag == 'table' and self.table is not None:
            if self.row is not None or self.cell is not None:
                self.invalid = True
            self.tables.append(self.table)
            self.table = self.row = self.cell = None


def html_checksum(text, page_url, archive_url):
    parser = _Tables()
    parser.feed(text)
    parser.close()
    matches = []
    for table in parser.tables:
        column = width = None
        for row in table:
            headers = [i for i,c in enumerate(row) if c[0] == 'th' and ' '.join(c[1].split()).lower() == 'sha-256 checksum']
            if headers:
                if len(headers) != 1 or column is not None or row[headers[0]][3] != 1:
                    raise SelectionError('ambiguous checksum column')
                column, width = headers[0], len(row)
                continue
            links = [i for i,c in enumerate(row) for link in c[2] if urljoin(page_url,link) == archive_url]
            if links and column is not None:
                if len(links) != 1 or links[0] == column or len(row) != width or row[column][0] != 'td' or row[column][3] != 1:
                    raise SelectionError('ambiguous archive row or checksum cell')
                value = re.sub(r'\s+', '', row[column][1])
                if not re.fullmatch(r'[0-9a-fA-F]{64}', value):
                    raise SelectionError('invalid checksum cell')
                matches.append(value.lower())
    if parser.invalid or parser.table is not None or len(matches) != 1:
        raise SelectionError('missing or ambiguous release-table checksum')
    return matches[0]


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.href, self.label = [], None, ''
    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.href = dict(attrs).get('href')
            self.label = ''
    def handle_data(self, text):
        if self.href is not None:
            self.label += text
    def handle_endtag(self, tag):
        if tag == 'a' and self.href is not None:
            self.links.append((self.href, ' '.join(self.label.split())))
            self.href = None


class _ReleaseRows(HTMLParser):
    """Collect rows without relying on page-specific presentation classes."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self.row, self.cell = [], None, None
    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.row, self.cell = [], None
        elif tag in ('td', 'th') and self.row is not None:
            self.cell = ''
    def handle_data(self, text):
        if self.cell is not None:
            self.cell += text
    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.cell is not None and self.row is not None:
            self.row.append(' '.join(self.cell.split()))
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            self.rows.append(self.row)
            self.row, self.cell = None, None


def release_month(html, version):
    parser = _ReleaseRows(); parser.feed(html); parser.close()
    dates = []
    for row in parser.rows:
        if version in row:
            exact = [cell for cell in row if re.fullmatch(r'\d{4}-\d{2}-\d{2}', cell)]
            if len(exact) != 1:
                raise SelectionError('ambiguous or missing exact release date')
            dates.append(date.fromisoformat(exact[0]).strftime('%Y-%m'))
    if len(dates) != 1:
        raise SelectionError('missing or ambiguous version in upstream release history')
    return dates[0]


def announcement_link(html, page, title):
    parser = _Links(); parser.feed(html); parser.close()
    urls = set()
    for href, label in parser.links:
        if label != title:
            continue
        target = urljoin(page, href)
        if (urlsplit(target).scheme != 'https' or urlsplit(target).netloc != urlsplit(page).netloc
                or not target.startswith(page) or not re.fullmatch(r'msg[0-9]+\.html', target[len(page):])):
            raise SelectionError('unsafe or unexpected announcement link')
        urls.add(target)
    if len(urls) != 1:
        raise SelectionError('missing or ambiguous exact release announcement')
    return next(iter(urls))


def _metadata(url: str):
    out = io.BytesIO()
    final, size, digest, _ = stream_https(url, out, limit=_METADATA_LIMIT, deadline=180)
    if urlsplit(final).netloc != urlsplit(url).netloc:
        raise SelectionError('unexpected metadata authority')
    return out.getvalue(), (url, final, size, digest)


def resolve_announcement(policy: VerificationPolicy, version: str):
    if not policy.release_history_url or not policy.monthly_index_template:
        raise SelectionError('missing announcement lookup configuration')
    data, history = _metadata(policy.release_history_url)
    month = release_month(data.decode('utf-8'), version)
    page = policy.monthly_index_template.replace('{year_month}', month)
    data, index = _metadata(page)
    target = announcement_link(data.decode('utf-8'), page, (policy.release_title or '').replace('{version}', version))
    return target, (history, index)


class _Announcement(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.heading, self.title, self.body = False, [], []
        self.pre = False

    def handle_starttag(self, tag, attrs):
        if tag in ('title', 'h1'):
            self.heading = True
        elif tag == 'pre':
            self.pre = True

    def handle_endtag(self, tag):
        if tag in ('title', 'h1'):
            self.heading = False
            self.title.append('\n')
        elif tag == 'pre':
            self.pre = False
            self.body.append('\n')

    def handle_data(self, data):
        if self.heading:
            self.title.append(data)
        if self.pre:
            self.body.append(data)


def announcement_checksum(text: str, title: str, filename: str) -> str:
    parser = _Announcement()
    parser.feed(text)
    parser.close()
    if title not in [' '.join(line.split()) for line in ''.join(parser.title).splitlines()]:
        raise SelectionError('announcement release title mismatch')
    matches = []
    for line in ''.join(parser.body).splitlines():
        m = re.fullmatch(r'\s*([A-Za-z0-9+/]{43}=?)[ \t]+\*?(.+?)\s*', line)
        if m and m[2] == filename:
            value = m[1]
            try:
                raw = base64.b64decode(value + '=' * (-len(value) % 4), validate=True)
            except ValueError as exc:
                raise SelectionError('invalid announcement checksum') from exc
            if len(raw) != 32 or base64.b64encode(raw).decode().rstrip('=') != value.rstrip('='):
                raise SelectionError('invalid announcement checksum')
            matches.append(raw.hex())
    if len(matches) != 1:
        raise SelectionError('missing or ambiguous announcement checksum')
    return matches[0]


@dataclass(frozen=True)
class Credential:
    fingerprint: str
    primary: str
    created: int
    expires: int | None
    validity: str
    capabilities: str


def credentials(colons: str) -> dict[str, Credential]:
    found = {}
    pending = None
    primary = None
    for line in colons.splitlines():
        fields = line.split(':')
        if fields[0] in ('pub', 'sub'):
            if pending is not None or len(fields) < 12:
                raise SelectionError('malformed OpenPGP key inventory')
            pending = fields
        elif fields[0] == 'fpr' and pending is not None:
            if len(fields) < 10 or not FINGERPRINT.fullmatch(fields[9]):
                raise SelectionError('invalid OpenPGP fingerprint')
            fp = fields[9]
            if pending[0] == 'pub':
                primary = fp
            if primary is None or fp in found:
                raise SelectionError('ambiguous OpenPGP key inventory')
            try:
                found[fp] = Credential(fp, primary, int(pending[5]), int(pending[6]) if pending[6] else None, pending[1], pending[11])
            except ValueError as exc:
                raise SelectionError('invalid OpenPGP validity dates') from exc
            pending = None
    if pending is not None or not found:
        raise SelectionError('incomplete OpenPGP key inventory')
    return found


@dataclass(frozen=True)
class SignatureEvidence:
    primary: str
    signer: str
    digest: str
    asserted_time: int
    signer_created: int
    signer_expires: int | None
    primary_created: int
    primary_expires: int | None
    exceptions: tuple[str, ...]
    key_sha256: str
    trust_basis: str


def evaluate_signature(status: str, exit_code: int, keys: dict[str, Credential], policy: VerificationPolicy, key_sha256: str, *, now: int) -> SignatureEvidence:
    records = [line[len('[GNUPG:] '):].split() for line in status.splitlines() if line.startswith('[GNUPG:] ')]
    records = [r for r in records if r]
    tags = [r[0] for r in records]
    forbidden = {'BADSIG', 'ERRSIG', 'REVKEYSIG', 'EXPSIG', 'SIGEXPIRED', 'NO_PUBKEY', 'KEYREVOKED', 'NODATA', 'FAILURE', 'ERROR', 'BADARMOR', 'UNEXPECTED'}
    if exit_code != 0 or forbidden.intersection(tags) or tags.count('NEWSIG') != 1 or tags.count('VALIDSIG') != 1 or tags.count('GOODSIG') + tags.count('EXPKEYSIG') != 1:
        raise SelectionError('OpenPGP signature verification failed')
    v = next(r[1:] for r in records if r[0] == 'VALIDSIG')
    if len(v) != 10 or v[9] != policy.primary_fingerprint or v[0] not in keys or v[9] not in keys or v[8] != '00':
        raise SelectionError('unauthorized or non-binary OpenPGP signature')
    signer, primary = keys[v[0]], keys[v[9]]
    if signer.primary != primary.fingerprint or primary.primary != primary.fingerprint or 's' not in signer.capabilities:
        raise SelectionError('invalid signing credential binding')
    digest = {'2': 'sha1', '8': 'sha256', '9': 'sha384', '10': 'sha512'}.get(v[7])
    if digest is None or digest == 'sha1' and not policy.allow_sha1:
        raise SelectionError('unapproved OpenPGP archive digest')
    try:
        signed, sig_expiry = int(v[2]), int(v[3])
    except ValueError as exc:
        raise SelectionError('invalid signature time') from exc
    if signed > now or sig_expiry and sig_expiry <= now:
        raise SelectionError('future or expired OpenPGP signature')
    expired = False
    for key in (primary, signer):
        if key.validity in ('r', 'i', 'd') or 'D' in key.capabilities or not key.created <= signed or key.expires is not None and signed >= key.expires:
            raise SelectionError('revoked, invalid or out-of-period signing credential')
        if key.validity == 'e' and (key.expires is None or key.expires > now):
            raise SelectionError('inconsistent expired credential status')
        expired |= key.expires is not None and key.expires <= now
    if 'EXPKEYSIG' in tags and not expired:
        raise SelectionError('inconsistent signature expiration status')
    if expired and not policy.allow_expired_credential:
        raise SelectionError('unapproved expired signing credential')
    exceptions = tuple(name for name, used in [('legacy-sha1', digest == 'sha1'), ('expired-credential-asserted-time', expired)] if used)
    return SignatureEvidence(primary.fingerprint, signer.fingerprint, digest, signed, signer.created, signer.expires, primary.created, primary.expires, exceptions, key_sha256, policy.trust_basis or '')


def _gpg(program: str, home: Path, *args: str):
    # No personal configuration, keyserver lookup or network-based trust.
    cmd = [f'/usr/bin/{program}', '--homedir', str(home)]
    if program == 'gpg':
        cmd += ['--no-options', '--batch', '--no-tty', '--no-auto-key-retrieve']
    try:
        result = subprocess.run(cmd + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'}, timeout=180, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise SelectionError('OpenPGP tool unavailable or failed') from exc
    if len(result.stdout) > _METADATA_LIMIT or len(result.stderr) > _METADATA_LIMIT:
        raise SelectionError('oversized OpenPGP diagnostic')
    return result


def verify_openpgp(policy: VerificationPolicy, signature: Path, data: Path, key_material: bytes, root: Path) -> SignatureEvidence:
    if policy.authorization_pending:
        raise SelectionError('signer authorization pending review')
    if not key_material or len(key_material) > _METADATA_LIMIT:
        raise SelectionError('missing or oversized reviewed public key material')
    home = root / 'gnupg'
    home.mkdir(mode=0o700)
    key_file = root / 'reviewed-key'
    key_file.write_bytes(key_material)
    imported = _gpg('gpg', home, '--import', str(key_file))
    if imported.returncode:
        raise SelectionError('unable to import reviewed public key')
    listing = _gpg('gpg', home, '--with-colons', '--with-fingerprint', '--with-subkey-fingerprint', '--list-keys', policy.primary_fingerprint or '')
    if listing.returncode:
        raise SelectionError('authorized primary key unavailable')
    keys = credentials(listing.stdout.decode('utf-8', errors='strict'))
    if any(key.primary != policy.primary_fingerprint for key in keys.values()):
        raise SelectionError('unexpected primary identity in key listing')
    exported = _gpg('gpg', home, '--export', policy.primary_fingerprint or '')
    if exported.returncode or not exported.stdout:
        raise SelectionError('unable to isolate authorized primary')
    ring = root / 'authorized.gpg'
    ring.write_bytes(exported.stdout)
    verified = _gpg('gpgv', home, '--keyring', str(ring), '--status-fd', '1', str(signature), str(data))
    return evaluate_signature(verified.stdout.decode('utf-8', errors='strict'), verified.returncode, keys, policy, hashlib.sha256(key_material).hexdigest(), now=int(time.time()))


def acquire_key_material(policy: VerificationPolicy, root: Path, *, retained: bytes | None = None):
    """Merge exact authorized primary from configured inputs, never replace retained revocations.

    Caller owns persistent reviewed/previous key material and must retain the merged certificate.
    Return public certificate and acquisition identities for catalog provenance.
    """
    if policy.method != 'openpgp' or policy.authorization_pending or not policy.primary_fingerprint or not policy.refresh_urls:
        raise SelectionError('missing enabled signer acquisition policy')
    fp = policy.primary_fingerprint
    merged = root / 'merged'
    merged.mkdir(mode=0o700)
    records = []
    def import_into(home, material, label):
        if not material or len(material) > _METADATA_LIMIT:
            raise SelectionError('missing or oversized key material')
        path = home / label
        path.write_bytes(material)
        if _gpg('gpg', home, '--import', str(path)).returncode:
            raise SelectionError('key material import failed')
    def export(home):
        listing = _gpg('gpg', home, '--with-colons', '--with-fingerprint', '--with-subkey-fingerprint', '--list-keys', fp)
        if listing.returncode:
            raise SelectionError('authorized primary absent from key material')
        keys = credentials(listing.stdout.decode('utf-8'))
        if fp not in keys or any(key.primary != fp for key in keys.values()):
            raise SelectionError('unexpected key material identity')
        result = _gpg('gpg', home, '--export', fp)
        if result.returncode or not result.stdout:
            raise SelectionError('authorized primary export failed')
        return result.stdout
    if retained is not None:
        import_into(merged, retained, 'retained')
        export(merged)
    urls = tuple(u for u in (policy.baseline_url, policy.project_key_url) if u) + policy.refresh_urls
    for i, url in enumerate(urls):
        # Keyring mirror redirects are allowed only for the configured baseline;
        # full primary identity is checked after isolated import, not inferred from URL.
        out = io.BytesIO()
        final, size, digest, _ = stream_https(url, out, limit=_METADATA_LIMIT, deadline=180)
        if url != policy.baseline_url and urlsplit(final).netloc != urlsplit(url).netloc:
            raise SelectionError('unexpected key metadata authority')
        material = out.getvalue()
        home = root / f'key-input-{i}'
        home.mkdir(mode=0o700)
        # Import into merged keyring after exact-primary inspection. Some refresh
        # services omit UIDs; inspect rather than requiring a standalone import.
        if i and url in policy.refresh_urls:
            path = home / 'inspect'
            path.write_bytes(material)
            inspected = _gpg('gpg', merged, '--with-colons', '--with-fingerprint', '--with-subkey-fingerprint', '--import-options', 'show-only', '--dry-run', '--import', str(path))
            if inspected.returncode:
                raise SelectionError('unable to inspect refreshed key material')
            keys = credentials(inspected.stdout.decode('utf-8'))
            if fp not in keys or any(k.primary != fp for k in keys.values()):
                raise SelectionError('refresh primary fingerprint mismatch')
            import_into(merged, material, f'refresh-{i}')
        else:
            import_into(home, material, 'source')
            import_into(merged, export(home), f'input-{i}')
        records.append((url, final, size, digest))
    return export(merged), tuple(records)


@dataclass(frozen=True)
class VerifiedSource:
    version: str
    archive_url: str
    archive_final_url: str
    archive_bytes: int
    sha256: str
    evidence_url: str
    evidence_final_url: str
    evidence_sha256: str
    method: str
    expected_digest: str | None
    signature: SignatureEvidence | None
    lookup_evidence: tuple = ()


def verify_upstream(archive_url: str, version: str, policy: VerificationPolicy, destination: Path, *, key_material: bytes | None = None, presenter=None, source_ref=None) -> VerifiedSource:
    """Acquire once in private staging; publish only after configured evidence succeeds."""
    p = Presenter.silent() if presenter is None else presenter
    with p.check("Upstream archive verification", f"{policy.method}; configured evidence and exact release identity"):
        https_url(archive_url)
        p.observed(f"source {archive_url}; release {version}")
        filename = urlsplit(archive_url).path.rsplit('/', 1)[-1]
        if policy.authorization_pending:
            raise SelectionError('signer authorization pending review')
        lookup = ()
        if policy.release_history_url:
            evidence_url, lookup = resolve_announcement(policy, version)
        else:
            if not policy.evidence_url:
                raise SelectionError('missing upstream evidence URL')
            evidence_url = render_url(policy.evidence_url, version, filename)
        p.observed(f"configured evidence {evidence_url}")
        destination = destination.absolute()
        if destination.is_symlink():
            raise SelectionError('unsafe source publication destination')
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.verified-source-', dir=destination.parent) as tmp:
            root = Path(tmp)
            archive, evidence = root / 'archive', root / 'evidence'
            with evidence.open('wb') as out:
                evidence_final, _, evidence_digest, _ = stream_https(evidence_url, out, limit=_METADATA_LIMIT, deadline=180)
            p.observed(f"evidence acquired: {evidence_final}; SHA-256 {evidence_digest}")
            # Unsigned checksums derive their authority from the configured HTTPS
            # publisher, not merely from transport encryption. Archive mirrors and
            # detached signature mirrors remain permissible because the downloaded
            # bytes are authenticated independently of their retrieval location.
            if (policy.method != 'openpgp'
                    and urlsplit(evidence_final).netloc != urlsplit(evidence_url).netloc):
                raise SelectionError('unexpected checksum evidence authority')
            expected = None
            if policy.method != 'openpgp':
                text = evidence.read_text(encoding='utf-8')
                if policy.method in ('sha256-list', 'sha512-list'):
                    expected = checksum_list(text, filename, policy.method.split('-')[0])
                elif policy.method == 'sha256-html-table':
                    expected = html_checksum(text, evidence_final, archive_url)
                elif policy.method == 'sha256-announcement':
                    expected = announcement_checksum(text, (policy.release_title or '').replace('{version}', version), filename)
                else:
                    raise SelectionError('unsupported verification method')
            if expected is not None:
                p.line(f"  Required digest: {expected}")
            with archive.open('wb') as out:
                archive_final, size, sha256, sha512 = stream_https(archive_url, out, limit=_ARCHIVE_LIMIT)
            p.observed(f"archive acquired: {archive_final}; {size} bytes; SHA-256 {sha256}")
            if policy.method == "sha512-list":
                p.observed(f"SHA-512 {sha512}")
            signature = None
            if policy.method == 'openpgp':
                signed = archive
                if policy.signature_target == 'xz-tar':
                    signed = root / 'uncompressed.tar'
                    # Do not let a permissive decompressor silently discard trailing
                    # bytes not represented in the signed stream. Accept one complete
                    # XZ stream, with no appended data or unverified padding.
                    count = 0
                    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=512 * 1024**2)
                    with archive.open('rb') as inp, signed.open('wb') as out:
                        while not decoder.eof:
                            piece = inp.read(1024 * 1024) if decoder.needs_input else b''
                            if decoder.needs_input and not piece:
                                raise SelectionError('truncated XZ signature target')
                            try:
                                chunk = decoder.decompress(piece, max_length=1024 * 1024)
                            except lzma.LZMAError as exc:
                                raise SelectionError('invalid XZ signature target') from exc
                            count += len(chunk)
                            if count > _TAR_LIMIT:
                                raise SelectionError('signature target exceeds decompression bound')
                            out.write(chunk)
                        if decoder.unused_data or inp.read(1):
                            raise SelectionError('unexpected trailing XZ archive data')
                elif policy.signature_target != 'archive':
                    raise SelectionError('unsupported signature target')
                p.line(f"  Required signer: {policy.primary_fingerprint}; signature target: {policy.signature_target}")
                signature = verify_openpgp(policy, evidence, signed, key_material or b'', root)
                p.observed(f"authorized primary {signature.primary}; signer {signature.signer}; "
                           f"digest {signature.digest}; certificate SHA-256 {signature.key_sha256}")
                for exception in signature.exceptions:
                    subject = f"{source_ref} {version}" if source_ref else archive_url
                    p.warning(f"authorized reduced assurance: {exception} — {subject}",
                              key=("reduced-assurance", subject, exception))
            elif expected != (sha512 if policy.method == 'sha512-list' else sha256):
                raise SelectionError('upstream checksum mismatch')
            result = VerifiedSource(version, archive_url, archive_final, size, sha256, evidence_url, evidence_final, evidence_digest, policy.method, expected, signature, lookup)
            archive.replace(destination)
            p.observed(f"verified archive staged at {destination}")
            return result
