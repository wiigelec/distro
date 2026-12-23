"""Standalone B2 verification fixtures; no network or personal keyring."""
from dataclasses import replace
import base64
import errno
from http.client import IncompleteRead
import ssl
from urllib.error import HTTPError, URLError
import hashlib
import io
import lzma
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from build.selection import SelectionError, Source
from build.sources import fetch_verified, stream_https, _HTTPSOnly
from build.verification_policy import load_verification_policy, render_url
from build.upstream_verification import (checksum_list, html_checksum, announcement_checksum, credentials, evaluate_signature, verify_upstream, verify_openpgp)

ARCHIVE = 'https://example.org/demo-1.2.tar.xz'
NAME = 'demo-1.2.tar.xz'
DATA = b'fixture archive bytes'
SHA = hashlib.sha256(DATA).hexdigest()
SHA512 = hashlib.sha512(DATA).hexdigest()
FP, SUB = 'A'*40, 'B'*40


def policy(method='sha256-list', **kw):
    config = dict(method=method, evidence_url='https://example.org/evidence/{version}')
    if method == 'openpgp':
        config.update(primary_fingerprint=FP, trust_basis='reviewed test fixture')
    return load_verification_policy({**config, **kw})


class Response(io.BytesIO):
    def __init__(self, data, url):
        super().__init__(data)
        self.url = url
    def geturl(self):
        return self.url


def status(signer=SUB, primary=FP, digest='8', signed=150, extra='', good='GOODSIG'):
    return f'[GNUPG:] NEWSIG\n[GNUPG:] {good} {signer[-16:]} fixture\n[GNUPG:] VALIDSIG {signer} 1970-01-01 {signed} 0 4 0 1 {digest} 00 {primary}\n{extra}'


def key_lines(expiry=300, subvalid='-'):
    return (f'pub:-:2048:1:1234:100:400:::::scSC:\nfpr:::::::::{FP}:\n'
            f'sub:{subvalid}:2048:1:5678:120:{expiry}:::::s:\nfpr:::::::::{SUB}:\n')


class VerificationTests(unittest.TestCase):
    def test_policy_closed(self):
        self.assertEqual(render_url('https://example.org/v{major}.x/{archive}', '7.3', NAME), 'https://example.org/v7.x/'+NAME)
        for raw in (dict(method='sha256-list', evidence_url='http://example.org'), dict(method='sha512-list', evidence_url='https://example.org', allow_sha1=True), dict(method='openpgp', evidence_url='https://example.org'), dict(method='openpgp', evidence_url='https://example.org', primary_fingerprint=FP, trust_basis='fixture', allow_sha1='yes')):
            with self.assertRaises(SelectionError):
                load_verification_policy(raw)

    def test_checksum_lists(self):
        for alg, digest in [('sha256',SHA),('sha512',SHA512)]:
            line = f'{digest}  {NAME}'
            self.assertEqual(checksum_list(line, NAME, alg), digest)
            for invalid in (line+'2', line+'\n'+line, f'abc  {NAME}'):
                with self.assertRaises(SelectionError): checksum_list(invalid, NAME, alg)

    def test_html_column(self):
        row = f'<tr><td><a href="{ARCHIVE}">archive</a></td><td>{SHA[:32]}\n{SHA[32:]}</td><td>{"a"*64}</td></tr>'
        head = '<tr><th>File</th><th>SHA-256 checksum</th><th>Other</th></tr>'
        self.assertEqual(html_checksum('<table>'+head+row+'</table>', ARCHIVE, ARCHIVE), SHA)
        for text in (row, '<table>'+head+row+row+'</table>', '<table>'+head+row.replace(ARCHIVE, ARCHIVE+'2')+'</table>'):
            with self.assertRaises(SelectionError): html_checksum(text, ARCHIVE, ARCHIVE)


    def test_signature_policy(self):
        keys = credentials(key_lines())
        p = policy('openpgp')
        def evaluate(s, k=keys, pol=p, now=200, rc=0):
            return evaluate_signature(s, rc, k, pol, SHA, now=now)
        self.assertEqual(evaluate(status(extra='[GNUPG:] KEYEXPIRED 99')).exceptions, ())
        self.assertEqual(evaluate(status(digest='2'), pol=replace(p, allow_sha1=True)).exceptions, ('legacy-sha1',))
        expired = credentials(key_lines(180,'e'))
        ep = replace(p, allow_expired_credential=True)
        self.assertEqual(evaluate(status(good='EXPKEYSIG'), expired, ep).exceptions, ('expired-credential-asserted-time',))
        for s, k, pol, rc in [(status(digest='2'), keys,p,0), (status(primary='C'*40),keys,p,0), (status(extra='[GNUPG:] REVKEYSIG 123'),keys,ep,0), (status(extra='[GNUPG:] EXPSIG 123'),keys,ep,0), (status(),keys,p,1), (status()+status(),keys,p,0), (status(good='EXPKEYSIG'),expired,p,0), (status(signed=180,good='EXPKEYSIG'),expired,ep,0), (status(signed=119),keys,p,0), (status(signed=201),keys,p,0), (status(),credentials(key_lines(300,'r')),ep,0), (status(),{**keys,SUB:replace(keys[SUB],primary='C'*40)},p,0)]:
            with self.subTest(s=s), self.assertRaises(SelectionError): evaluate(s,k,pol,rc=rc)

    def test_transport_and_transaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)/NAME
            p=policy('sha512-list')
            def open_url(url, timeout):
                return Response(DATA if url==ARCHIVE else f'{SHA512}  {NAME}\n'.encode(), url)
            with patch('build.sources.urlopen',side_effect=open_url):
                result=verify_upstream(ARCHIVE,'1.2',p,dest)
                self.assertEqual(result.sha256,SHA)
                self.assertEqual(result.expected_digest,SHA512)
                self.assertEqual(dest.read_bytes(),DATA)
                fetch_verified(Source(ARCHIVE,'sha256'),'1.2',dest,SHA)
                with self.assertRaises(SelectionError): stream_https(ARCHIVE,io.BytesIO(),limit=1)
            with patch('build.sources.urlopen', side_effect=lambda url,timeout: Response(b'wrong' if url==ARCHIVE else f'{SHA512}  {NAME}'.encode(),url)):
                with self.assertRaises(SelectionError): verify_upstream(ARCHIVE,'1.2',p,dest)
            self.assertEqual(dest.read_bytes(),DATA)
            self.assertEqual(list(Path(tmp).iterdir()),[dest])
            with patch('build.sources.urlopen',return_value=Response(DATA,'http://example.org/archive')):
                with self.assertRaises(SelectionError): stream_https(ARCHIVE,io.BytesIO())
            with self.assertRaises(SelectionError): _HTTPSOnly().redirect_request(None,None,302,'',{},'http://example.org')


    def test_transport_failure_is_bounded_and_transactional(self):
        class BrokenResponse(Response):
            def read(self, size):
                if self.tell():
                    raise IncompleteRead(b'fragment')
                return super().read(3)
        with patch('build.sources.urlopen', side_effect=lambda *a, **kw: BrokenResponse(DATA, ARCHIVE)), \
                patch('build.sources.time.sleep'):
            out = io.BytesIO()
            with self.assertRaises(SelectionError):
                stream_https(ARCHIVE, out)
            self.assertEqual(out.getvalue(), b'')
        for exc in (HTTPError(ARCHIVE, 403, 'Forbidden', {}, io.BytesIO()),
                    URLError(ssl.SSLCertVerificationError('bad certificate'))):
            with patch('build.sources.urlopen', side_effect=exc), patch('build.sources.time.sleep'):
                with self.assertRaises(type(exc)):
                    stream_https(ARCHIVE, io.BytesIO())
        with patch('build.sources.urlopen') as opening:
            with self.assertRaises(SelectionError):
                stream_https(ARCHIVE, io.BytesIO(), deadline=0)
            opening.assert_not_called()

    def test_unsigned_evidence_authority(self):
        # Matching bytes and valid HTTPS alone must not authenticate unsigned
        # evidence served by a different publisher.
        policies = [
            (policy('sha256-list'), f'{SHA}  {NAME}'),
            (policy('sha512-list'), f'{SHA512}  {NAME}'),
            (policy('sha256-html-table'),
             f'<table><tr><th>File</th><th>SHA-256 checksum</th></tr>'
             f'<tr><td><a href="{ARCHIVE}">archive</a></td><td>{SHA}</td></tr></table>'),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)/NAME
            for p, evidence in policies:
                with self.subTest(method=p.method):
                    def open_untrusted(url, timeout):
                        return Response(DATA, url) if url == ARCHIVE else Response(
                            evidence.encode(), 'https://unconfigured.example/checksum')
                    with patch('build.sources.urlopen', side_effect=open_untrusted):
                        with self.assertRaisesRegex(SelectionError, 'unexpected checksum evidence authority'):
                            verify_upstream(ARCHIVE, '1.2', p, dest)
                    self.assertFalse(dest.exists())

                    def open_mirror(url, timeout):
                        return Response(DATA, 'https://mirror.example/archive') if url == ARCHIVE else Response(
                            evidence.encode(), url)
                    with patch('build.sources.urlopen', side_effect=open_mirror):
                        result = verify_upstream(ARCHIVE, '1.2', p, dest)
                    self.assertEqual(result.sha256, SHA)
                    self.assertEqual(result.archive_final_url, 'https://mirror.example/archive')
                    self.assertEqual(dest.read_bytes(), DATA)
                    dest.unlink()

    @unittest.skipUnless(Path('/usr/bin/gpg').exists() and Path('/usr/bin/gpgv').exists(), 'real GnuPG fixture requires host tools')
    def test_real_signature(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); home=root/'keygen'; home.mkdir(mode=0o700)
            def run(*args):
                return subprocess.run(['/usr/bin/gpg','--homedir',str(home),'--no-options','--batch','--pinentry-mode','loopback','--passphrase','',*args],check=True,capture_output=True,timeout=30).stdout
            run('--quick-generate-key','Distro test <fixture@example.invalid>','ed25519','sign','1d')
            listing=run('--with-colons','--list-keys').decode()
            fp=next(line.split(':')[9] for line in listing.splitlines() if line.startswith('fpr:'))
            data=root/'data'; data.write_bytes(DATA)
            sig=root/'sig'; run('--local-user',fp,'--digest-algo','SHA256','--output',str(sig),'--detach-sign',str(data))
            material=run('--export',fp)
            p=policy('openpgp',primary_fingerprint=fp,signature_target='xz-tar')
            dest=root/'verified'; compressed=lzma.compress(DATA)
            with patch('build.sources.urlopen',side_effect=lambda url,timeout:Response(compressed if url==ARCHIVE else sig.read_bytes(),url)):
                result=verify_upstream(ARCHIVE,'1.2',p,dest,key_material=material)
                self.assertEqual(result.signature.primary,fp)
                self.assertEqual(result.signature.digest,'sha256')
                self.assertEqual(dest.read_bytes(),compressed)
            with patch('build.sources.urlopen',side_effect=lambda url,timeout:Response(compressed+b'extra' if url==ARCHIVE else sig.read_bytes(),url)):
                with self.assertRaises(SelectionError): verify_upstream(ARCHIVE,'1.2',p,dest,key_material=material)
                self.assertEqual(dest.read_bytes(),compressed)
            bad=root/'bad';bad.mkdir();data.write_bytes(b'tampered')
            with self.assertRaises(SelectionError):verify_openpgp(p,sig,data,material,bad)

class B3Tests(unittest.TestCase):

    def test_colspan_and_ambiguity(self):
        header = '<tr><th>File</th><th colspan="2">Other</th><th>SHA-256 checksum</th></tr>'
        row = f'<tr><td><a href="{ARCHIVE}">file</a></td><td colspan="2">x</td><td>{SHA}</td></tr>'
        self.assertEqual(html_checksum('<table>'+header+row+'</table>', ARCHIVE, ARCHIVE), SHA)
        for bad in (row+row, row.replace('colspan="2"','rowspan="2"'), row.replace('colspan="2"','colspan="3"'), row.replace(SHA,'bad'), row.replace('href=', 'href="x" data-href=')):
            with self.assertRaises(SelectionError): html_checksum('<table>'+header+bad+'</table>', ARCHIVE, ARCHIVE)

    def test_pending_gate(self):
        from build.upstream_verification import acquire_key_material
        pending=policy('openpgp', authorization_pending=True)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(SelectionError,'authorization pending'):
                verify_upstream(ARCHIVE,'1.2',pending,Path(tmp)/'out')
            with self.assertRaises(SelectionError): acquire_key_material(pending,Path(tmp))

class DevelopmentVerificationTests(unittest.TestCase):
    """Historical matrix and extra transport/unused-method diagnostics."""
    def test_transport_retry_partial_output(self):
        class BrokenResponse(Response):
            def read(self, size):
                if self.tell():
                    raise IncompleteRead(b'fragment')
                return super().read(3)
        out = io.BytesIO(b'prefix')
        out.seek(0, io.SEEK_END)
        with patch('build.sources.urlopen', side_effect=[
                BrokenResponse(DATA, ARCHIVE), Response(DATA, ARCHIVE)]), \
                patch('build.sources.time.sleep'):
            self.assertEqual(stream_https(ARCHIVE, out), (ARCHIVE, len(DATA), SHA, SHA512))
        self.assertEqual(out.getvalue(), b'prefix'+DATA)
        out = io.BytesIO()
        with patch('build.sources.urlopen', side_effect=[
                BrokenResponse(DATA, ARCHIVE) for _ in range(3)]) as opening, \
                patch('build.sources.time.sleep'):
            with self.assertRaisesRegex(SelectionError, 'transport failed after 3 attempt'):
                stream_https(ARCHIVE, out)
        self.assertEqual(opening.call_count, 3)
        self.assertEqual(out.getvalue(), b'')

    def test_transport_no_retry_policy_or_deadline(self):
        for exc in (HTTPError(ARCHIVE, 403, 'Forbidden', {}, io.BytesIO()),
                    URLError(ssl.SSLCertVerificationError('bad certificate'))):
            with self.subTest(exc=exc), patch('build.sources.urlopen', side_effect=exc) as opening, \
                    patch('build.sources.time.sleep') as sleep:
                with self.assertRaises(type(exc)):
                    stream_https(ARCHIVE, io.BytesIO())
                self.assertEqual(opening.call_count, 1)
                sleep.assert_not_called()
        for response, limit in ((Response(DATA, ARCHIVE), 1),
                                (Response(DATA, 'http://example.org/archive'), None)):
            with patch('build.sources.urlopen', return_value=response) as opening, \
                    patch('build.sources.time.sleep') as sleep:
                with self.assertRaises(SelectionError):
                    stream_https(ARCHIVE, io.BytesIO(), limit=limit)
                self.assertEqual(opening.call_count, 1)
                sleep.assert_not_called()
        with patch('build.sources.urlopen') as opening:
            with self.assertRaises(SelectionError):
                stream_https(ARCHIVE, io.BytesIO(), deadline=0)
            opening.assert_not_called()
        with patch('build.sources.urlopen', side_effect=TimeoutError('timeout')) as opening, \
                patch('build.sources.time.monotonic', return_value=100), \
                patch('build.sources.time.sleep') as sleep:
            with self.assertRaisesRegex(SelectionError, 'transport failed after 1 attempt'):
                stream_https(ARCHIVE, io.BytesIO(), deadline=1)
            opening.assert_called_once_with(ARCHIVE, timeout=1)
            sleep.assert_not_called()

    def test_announcement(self):
        encoded = base64.b64encode(bytes.fromhex(SHA)).decode()
        for digest in (encoded, encoded.rstrip('=')):
            text = f'<h1>demo 1.2 released</h1><pre>{digest}  {NAME}</pre>'
            self.assertEqual(announcement_checksum(text, 'demo 1.2 released', NAME), SHA)
            with self.assertRaises(SelectionError): announcement_checksum(text, 'demo 1.3 released', NAME)
            with self.assertRaises(SelectionError): announcement_checksum(text+text, 'demo 1.2 released', NAME)


    def test_transport_retry_connection(self):
        failures = [URLError(OSError(errno.ENETUNREACH, 'unreachable')),
                    URLError(TimeoutError('timed out'))]
        out = io.BytesIO()
        with patch('build.sources.urlopen', side_effect=[
                *failures, Response(DATA, ARCHIVE)]) as opening, \
                patch('build.sources.time.sleep') as sleep:
            self.assertEqual(stream_https(ARCHIVE, out), (ARCHIVE, len(DATA), SHA, SHA512))
        self.assertEqual(out.getvalue(), DATA)
        self.assertEqual([call.args[0] for call in opening.call_args_list], [ARCHIVE]*3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 2])


    def test_manifest_matrix(self):
        from build.selection import load_manifests
        from build.bootstrap.arch_discovery import parse_installed_inventory, resolve_release
        manifests = load_manifests(Path(__file__).resolve().parents[1] / 'src/build/packages')
        matrix = {'bash': ('bash', '5.3.20-1', '5.3', 'https://ftpmirror.gnu.org/bash/bash-5.3.tar.gz'), 'binutils': ('binutils', '2.47-4', '2.47', 'https://sourceware.org/pub/binutils/releases/binutils-2.47.tar.xz'), 'bison': ('bison', '3.8.2-8', '3.8.2', 'https://ftpmirror.gnu.org/bison/bison-3.8.2.tar.xz'), 'coreutils': ('coreutils', '9.12-3', '9.12', 'https://ftpmirror.gnu.org/coreutils/coreutils-9.12.tar.xz'), 'diffutils': ('diffutils', '3.12-2', '3.12', 'https://ftpmirror.gnu.org/diffutils/diffutils-3.12.tar.xz'), 'findutils': ('findutils', '4.11.0-1', '4.11.0', 'https://ftpmirror.gnu.org/findutils/findutils-4.11.0.tar.xz'), 'gawk': ('gawk', '5.4.1-1', '5.4.1', 'https://ftpmirror.gnu.org/gawk/gawk-5.4.1.tar.xz'), 'gcc': ('gcc', '16.2.1+r23+gd564253eb6c8-1', '16.2.0', 'https://gcc.gnu.org/pub/gcc/releases/gcc-16.2.0/gcc-16.2.0.tar.xz'), 'gcc/gmp': ('gmp', '6.3.0-3', '6.3.0', 'https://ftpmirror.gnu.org/gmp/gmp-6.3.0.tar.xz'), 'gcc/mpc': ('libmpc', '1.4.1-1', '1.4.1', 'https://ftpmirror.gnu.org/mpc/mpc-1.4.1.tar.xz'), 'gcc/mpfr': ('mpfr', '4.2.2-1', '4.2.2', 'https://ftpmirror.gnu.org/mpfr/mpfr-4.2.2.tar.xz'), 'glibc': ('glibc', '2.44+r95+ga19add984c22-1', '2.44', 'https://ftpmirror.gnu.org/glibc/glibc-2.44.tar.xz'), 'grep': ('grep', '3.12-2', '3.12', 'https://ftpmirror.gnu.org/grep/grep-3.12.tar.xz'), 'gzip': ('gzip', '1.15-1', '1.15', 'https://ftpmirror.gnu.org/gzip/gzip-1.15.tar.xz'), 'linux-headers': ('linux-api-headers', '7.3-1', '7.3', 'https://www.kernel.org/pub/linux/kernel/v7.x/linux-7.3.tar.xz'), 'm4': ('m4', '1.4.21-2', '1.4.21', 'https://ftpmirror.gnu.org/m4/m4-1.4.21.tar.xz'), 'make': ('make', '4.4.1-3', '4.4.1', 'https://ftpmirror.gnu.org/make/make-4.4.1.tar.gz'), 'python': ('python', '3.14.10-1', '3.14.10', 'https://www.python.org/ftp/python/3.14.10/Python-3.14.10.tar.xz'), 'rsync': ('rsync', '3.5.2-3', '3.5.2', 'https://download.samba.org/pub/rsync/src/rsync-3.5.2.tar.gz'), 'sed': ('sed', '4.10-2', '4.10', 'https://ftpmirror.gnu.org/sed/sed-4.10.tar.xz'), 'tar': ('tar', '1.35-5', '1.35', 'https://ftp.gnu.org/gnu/tar/tar-1.35.tar.xz')}
        inventory = parse_installed_inventory(''.join(f'{host} {full}\n' for host,full,_,_ in matrix.values()))
        count = 0
        for name, manifest in manifests.items():
            if manifest.source.kind == 'local':
                self.assertIsNone(manifest.source.discovery)
                continue
            for identity, source in [(name, manifest.source)] + [(name+'/'+k,v) for k,v in manifest.supplements.items()]:
                host, full, release, url = matrix[identity]
                self.assertEqual(resolve_release(source.discovery, inventory).upstream_version, release)
                self.assertEqual(source.archive_url(release), url)
                self.assertEqual(source.verification, 'sha256')
                self.assertFalse(source.discovery.verification.authorization_pending)
                verification = source.discovery.verification
                self.assertEqual(verification.allow_sha1, identity in {'bash', 'bison', 'tar'})
                if identity in {'bison', 'tar'}:
                    self.assertIsNone(verification.project_key_url)
                if identity == 'tar':
                    fingerprint = '325F650C4C2B6AD58807327A3602B07F55D0C732'
                    self.assertEqual(verification.method, 'openpgp')
                    self.assertEqual(verification.primary_fingerprint, fingerprint)
                    self.assertEqual(verification.signature_target, 'archive')
                    self.assertFalse(verification.allow_expired_credential)
                    self.assertEqual(render_url(verification.evidence_url, release, 'tar-1.35.tar.xz'), url+'.sig')
                    self.assertEqual(verification.baseline_url, 'https://ftpmirror.gnu.org/gnu-keyring.gpg')
                    self.assertEqual(verification.refresh_urls, (
                        'https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x'+fingerprint,))
                    self.assertIsNone(verification.release_history_url)
                    self.assertIsNone(verification.monthly_index_template)
                count += 1
        self.assertEqual(count, 21)


    def test_announcement_lookup(self):
        from build.upstream_verification import resolve_announcement, acquire_key_material
        p = load_verification_policy(dict(method='sha256-announcement', release_title='demo-{version} released', release_history_url='https://example.org/history', monthly_index_template='https://example.org/{year_month}/'))
        page='https://example.org/2025-01/'
        history=b'<table><tr><td>1.2</td><td>2025-01-02</td></tr></table>'
        index=b'<a href="msg00001.html">demo-1.2 released</a>'
        with patch('build.upstream_verification._metadata', side_effect=[(history,('history',)),(index,('index',))]):
            self.assertEqual(resolve_announcement(p,'1.2'),(page+'msg00001.html',(('history',),('index',))))


if __name__=='__main__': unittest.main()
