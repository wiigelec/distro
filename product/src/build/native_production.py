"""FS-004 integrated package-production bootstrap, no collection promotion.

All package bytes go through the accepted Build-to-Manage exchange. This
first integrated slice builds the four authoritative prerequisite artifacts
in dependency order; it refuses to represent a partial result as the full
19-package collection. The remaining native execution provider is a separate
Build integration task, not an excuse to run later recipes against Stage 1B.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import time
from contextlib import contextmanager

from build.bootstrap.cross_toolchain import _host_jobs
from build.host_requirements import qualify_host
from build.native_collection_controller import (
    prepare_collection, produce_one_native_package,
    produce_glibc_with_prerequisites, produce_binutils_with_seed,
    produce_gcc_with_native_linker_seed,
)
from build.selection import SelectionError
from build.native_managed_provider import (
    authenticate_managed_native_compiler_seed,
    authenticate_managed_native_seven_provider,
)
from build.host_sandbox import _bwrap
import os
from manage.repository import verify_repository, INDEX, ARTIFACTS, LOCK
from manage.package import PackageError, _regular_directory

EXPECTED = ('filesystem', 'linux', 'glibc', 'binutils', 'gcc')


@contextmanager
def _phase(label: str):
    """Expose expensive I/O and construction phases without changing authority."""
    start = time.monotonic()
    print(f'[distro-buildroot] START {label}', flush=True)
    try:
        yield
    finally:
        print(f'[distro-buildroot] END {label}: {time.monotonic() - start:.1f}s',
              flush=True)


def _separate(workspace: Path, source: Path, publication: Path, archive: Path) -> None:
    for p in (source, publication, archive):
        if workspace == p or workspace.is_relative_to(p) or p.is_relative_to(workspace):
            raise SelectionError('workspace overlaps an input or publication destination')
    if source == publication or source.is_relative_to(publication) or publication.is_relative_to(source):
        raise SelectionError('publication must be separate from immutable source repository')
    if publication == archive or publication.is_relative_to(archive) or archive.is_relative_to(publication):
        raise SelectionError('publication overlaps Stage 1B handoff')


def _manage(manage: Path, *arguments: str) -> None:
    with _phase('Manage ' + arguments[0]):
        subprocess.run([sys.executable, str(manage), *arguments],
                       check=True, env={'PATH': '/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1'})


def _smoke_native_compiler_seed(root: Path, scratch: Path) -> None:
    """C and C++ compile, link, and execute using only Manage-owned runtime.

    Two processes share an *empty private* scratch bind. No host source, binary,
    interpreter, library, or shell is exposed in either Bubblewrap namespace.
    This is a compiler-seed gate, not evidence of a complete construction root.
    """
    from build.host_sandbox import _workspace_mounts

    scratch.mkdir(mode=0o700)
    _workspace_mounts(root, scratch)
    if any(scratch.iterdir()):
        raise SelectionError('native compiler smoke scratch must be empty')

    def isolated(command: list[str], *, input_bytes: bytes | None = None) -> bytes:
        cmd = [
            _bwrap(), '--die-with-parent', '--unshare-user', '--unshare-pid',
            '--unshare-net', '--new-session', '--clearenv',
            '--ro-bind', str(root), '/', '--dev', '/dev', '--proc', '/proc',
            '--bind', str(scratch), '/tmp', '--tmpfs', '/run',
            '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'LC_ALL', 'C',
            '--setenv', 'TMPDIR', '/tmp', '--', *command,
        ]
        try:
            result = subprocess.run(cmd, input=input_bytes, capture_output=True,
                                    env={'PATH': os.defpath}, timeout=180)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SelectionError(f'isolated native compiler smoke did not finish: {exc}') from exc
        if result.returncode:
            raise SelectionError('isolated native compiler/link/runtime smoke failed: '
                                 + result.stderr.decode('utf-8', 'replace')[-2000:])
        return result.stdout

    # A compiler that only produces .o files is not sufficient; prove that
    # selected startup objects, dynamic loader, libc and C++ runtime work.
    sources = (
        ('c', 'gcc', b'#include <stdio.h>\nint main(void){puts("FS004_C_OK");return 0;}\n', b'FS004_C_OK\n'),
        ('cpp', 'g++', b'#include <iostream>\nint main(){std::cout << "FS004_CPP_OK\\n";}\n', b'FS004_CPP_OK\n'),
    )
    try:
        for kind, compiler, code, expected in sources:
            output = '/tmp/fs004-' + kind
            isolated(['/usr/bin/' + compiler, '-x', 'c' if kind == 'c' else 'c++',
                      '-', '-o', output], input_bytes=code)
            binary = scratch / ('fs004-' + kind)
            if binary.is_symlink() or not binary.is_file():
                raise SelectionError('native compiler did not create expected executable')
            actual = isolated([output])
            if actual != expected:
                raise SelectionError(f'isolated {kind} runtime output mismatch: {actual!r}')
    finally:
        # Scratch is a disposable isolated test output; never enters a package.
        for name in ('fs004-c', 'fs004-cpp'):
            (scratch / name).unlink(missing_ok=True)
    print('[distro-buildroot] Native C/C++ compiler, linker and runtime smoke passed (isolated)',
          flush=True)



def _smoke_native_seven_provider(root: Path) -> None:
    """Execute Manage-owned native Bash and Make, with no host userspace."""
    for name in ('bash', 'make'):
        program = root / 'usr/bin' / name
        if program.is_symlink() or not program.is_file():
            raise SelectionError(f'seven-provider {name} executable is missing or unsafe')
    cases = (
        (('/usr/bin/bash', '-c', 'printf FS004_BASH_OK'), b'FS004_BASH_OK'),
        (('/usr/bin/make', '--version'), b'GNU Make'),
    )
    for command, expected in cases:
        args = [_bwrap(), '--die-with-parent', '--unshare-user', '--unshare-pid',
                '--unshare-net', '--new-session', '--clearenv',
                '--ro-bind', str(root), '/', '--dev', '/dev', '--proc', '/proc',
                '--tmpfs', '/tmp', '--tmpfs', '/run',
                '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'LC_ALL', 'C',
                '--', *command]
        try:
            result = subprocess.run(args, capture_output=True, timeout=120,
                                    env={'PATH': os.defpath})
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SelectionError(f'seven-provider runtime smoke unavailable: {exc}') from exc
        if result.returncode or expected not in result.stdout:
            raise SelectionError(f'seven-provider runtime smoke failed for {command[0]}: '
                                 + result.stderr.decode('utf-8', 'replace')[-1000:])


def run_package_production(workspace: Path, archive: Path, publication: Path) -> None:
    """Run authenticated production prefix and fail closed at unsupported handoff.

    Publication holds independently verified ordinary packages, *not* a
    completed-collection selector or an accepted Stage 1C buildroot.
    """
    if sys.platform != 'linux':
        raise SelectionError('FS-004 native package production requires Linux')
    qualify_host()
    workspace = Path(workspace).absolute()
    archive = Path(archive).absolute()
    publication = Path(publication).absolute()
    # Package selection and script provenance are tied to the actual
    # checked-out commit; users do not provide arbitrary source revisions.
    source = Path(__file__).resolve().parents[3]
    if source.is_symlink() or not source.is_dir() or source.resolve(strict=True) != source:
        raise SelectionError('invalid selected source repository')
    if archive.is_symlink() or not archive.is_file():
        raise SelectionError('Stage 1B handoff must be a real archive')
    if publication.is_symlink():
        raise SelectionError('publish destination must not be a symlink')
    if publication.exists():
        try:
            _regular_directory(publication)
        except PackageError as exc:
            raise SelectionError(f'unsafe existing publish repository: {exc}') from exc
    if not publication.parent.is_dir() or publication.parent.is_symlink():
        raise SelectionError('publish parent must be an existing real directory')
    _separate(workspace, source, publication, archive)
    manage = source / 'product/scripts/manage'
    if manage.is_symlink() or not manage.is_file():
        raise SelectionError('Manage CLI unavailable')
    revision = subprocess.check_output(
        ['git', '-C', str(source), 'rev-parse', '--verify', 'HEAD^{commit}'],
        text=True, timeout=30).strip()
    with _phase('Stage 1B verify and restore / native selection'):
        plan = prepare_collection(workspace, archive, source, revision)
    steps = {step.name: step for step in plan.steps}
    if len(steps) != 19 or set(EXPECTED) - set(steps):
        raise SelectionError('incomplete native package selection')
    jobs = _host_jobs()
    if not publication.exists():
        publication.mkdir()
    # Manage's index, not the presence of an artifact filename, is publication
    # authority. Verify the entire repository before selecting any reuse.
    if (publication / LOCK).exists() or (publication / LOCK).is_symlink():
        raise SelectionError('existing Manage publish lock; manual recovery required')
    if (publication / INDEX).exists() or (publication / INDEX).is_symlink():
        try:
            with _phase('Manage repository initial full verification'):
                records = verify_repository(publication)['packages']
        except (PackageError, OSError) as exc:
            raise SelectionError(f'existing Manage repository verification failed: {exc}') from exc
    elif any(publication.iterdir()):
        # An orphan archive, unindexed payload or interrupted first publish
        # is never eligible for automatic recovery or filename-based skipping.
        raise SelectionError('nonempty publish destination has no Manage index')
    else:
        records = []
    published = {}
    for record in records:
        ident = record['identity']
        name = ident['name']
        if name not in steps or name in published:
            raise SelectionError(f'unselected or duplicate published native package: {name}')
        expected = {'name': name, 'version': steps[name].version,
                    'architecture': 'x86_64', 'revision': 1}
        relationships = [{'name': n, 'version': v} for n, v in steps[name].relationships]
        if ident != expected or record['relationships'] != relationships:
            raise SelectionError(f'published {name} differs from selected identity/relationships; '
                                 'new packaging revision required')
        published[name] = record
    print(f'[distro-buildroot] Reusing {len(published)} verified published package(s)',
          flush=True)

    def skip(name: str) -> bool:
        if name not in published:
            return False
        # These exact records were fully verified above. Every subsequent
        # Manage install and publisher independently re-verifies repository
        # artifacts; rechecking ALL packages per skip just duplicates that I/O.
        # An indexed package is never trusted solely by its filename.
        print(f'[distro-buildroot] Skipping {name} {steps[name].version} '
              '(already Manage-verified in --publish)', flush=True)
        return True

    def build(name: str, provider: Path, **kwargs) -> None:
        if skip(name):
            return
        location = workspace / 'packages' / name
        location.mkdir(parents=True)
        print(f'[distro-buildroot] Producing {name} {steps[name].version}', flush=True)
        with _phase(f'produce {name} {steps[name].version}'):
            produce_one_native_package(
                steps[name], workspace=location, repository_root=publication,
                selected_provider=provider, source_repository=source,
                manage=manage, jobs=jobs, **kwargs)

    for name in ('filesystem', 'linux'):
        build(name, plan.bootstrap_root)
    prerequisites = workspace / 'installed-prerequisites'
    if not skip('glibc'):
        _manage(manage, 'install-prerequisites', '--repo', str(publication),
                '--root', str(prerequisites))
        glibc_workspace = workspace / 'packages/glibc'
        glibc_workspace.mkdir(parents=True)
        produce_glibc_with_prerequisites(
            steps['glibc'], workspace=glibc_workspace,
            repository_root=publication, installed_root=prerequisites,
            bootstrap_root=plan.bootstrap_root, source_repository=source,
            manage=manage, jobs=jobs)
    toolchain_seed = workspace / 'installed-toolchain-seed'
    if not skip('binutils'):
        _manage(manage, 'install-toolchain-seed', '--repo', str(publication),
                '--root', str(toolchain_seed))
        binutils_workspace = workspace / 'packages/binutils'
        binutils_workspace.mkdir(parents=True)
        produce_binutils_with_seed(
            steps['binutils'], workspace=binutils_workspace,
            repository_root=publication, installed_root=toolchain_seed,
            bootstrap_root=plan.bootstrap_root, source_repository=source,
            manage=manage, jobs=jobs)
    linker_seed = workspace / 'installed-linker-seed'
    if not skip('gcc'):
        _manage(manage, 'install-native-linker-seed', '--repo', str(publication),
                '--root', str(linker_seed))
        gcc_workspace = workspace / 'packages/gcc'
        gcc_workspace.mkdir(parents=True)
        produce_gcc_with_native_linker_seed(
            steps['gcc'], workspace=gcc_workspace,
            repository_root=publication, installed_root=linker_seed,
            bootstrap_root=plan.bootstrap_root, source_repository=source,
            manage=manage, jobs=jobs)

    # Restore the exact five individually Manage-published packages, including
    # native GCC. This is an authenticated compiler seed, NOT a runnable native
    # construction provider: Bash and Make are still bootstrap capabilities.
    compiler_seed = workspace / 'installed-compiler-seed'
    _manage(manage, 'install-native-compiler-seed', '--repo', str(publication),
            '--root', str(compiler_seed))
    with _phase('authenticate Manage compiler seed'):
        selected_compiler = authenticate_managed_native_compiler_seed(compiler_seed, publication)
    print('[distro-buildroot] Authenticated five-package Manage compiler seed: '
          + ', '.join(name for name, _version, _arch, _rev in selected_compiler.identities),
          flush=True)
    with _phase('isolated C/C++ compiler runtime smoke'):
        _smoke_native_compiler_seed(selected_compiler.root, workspace / 'compiler-smoke')
    # The smoke runs with the already authenticated root read-only and uses
    # a separate writable scratch. A second full authentication at this point
    # only repeats repository and installed-root hashing. Actual package
    # production still reauthenticates before publication (guard_transition).

    # Stage 1B construction utilities remain temporary and independently
    # authenticated. The compiler/runtime at / is entirely Manage-installed.
    # The Stage 1B mount is read-only and exposed only under /run/bootstrap.
    # prepare_collection already fully authenticated Stage 1B, including the
    # archive SHA-256 and tar member validation. The shared recipe executor
    # hashes and checks the restored Stage 1B tree before/after each recipe.
    # Do not decompress/revalidate the *unchanged input archive* seven more
    # times on the hot path. Manage seed authentication remains authoritative.
    def guard_transition() -> None:
        with _phase('reauthenticate Manage compiler seed before publication'):
            authenticate_managed_native_compiler_seed(compiler_seed, publication)

    for name in ('bash', 'make'):
        if skip(name):
            continue
        build(name, selected_compiler.root, bootstrap_tools=plan.bootstrap_root,
              before_publish=guard_transition)
        print(f'[distro-buildroot] Published verified native {name} {steps[name].version}', flush=True)

    # Manage, never Build, materializes the authenticated seven-package root.
    # Its Bash and Make are native published artifacts, not Stage 1B overlays.
    seven_root = workspace / 'installed-native-seven-provider'
    with _phase('Manage install-native-seven-provider'):
        _manage(manage, 'install-native-seven-provider', '--repo', str(publication),
                '--root', str(seven_root))
    with _phase('authenticate Manage seven-package provider'):
        selected_seven = authenticate_managed_native_seven_provider(seven_root, publication)
    with _phase('isolated native Bash/Make provider smoke'):
        _smoke_native_seven_provider(selected_seven.root)
    print('[distro-buildroot] Authenticated and smoke-tested seven-package native '
          'provider; this is NOT a complete distro-buildroot.', flush=True)

    # FS-004 first fully native construction attempt: Sed consumes only the
    # exact, authenticated seven-package Manage root. This deliberately does
    # NOT supply absent Coreutils/Grep/Gawk/Tar from Stage 1B or the host.
    # A failed configure/build is an explicit construction capability failure;
    # it must not create an artifact or imply collection acceptance.
    if steps['sed'].version != '4.10' or steps['sed'].relationships != (
            ('filesystem', '1'), ('glibc', '2.44')):
        raise SelectionError('selected Sed identity/relationships changed')

    def guard_native_sed() -> None:
        # Reauthenticate before *any* publication, not merely at recipe start.
        # Verification includes repository artifacts, installed ownership,
        # exact identities, and every installed payload checksum.
        with _phase('reauthenticate seven-package provider before Sed publication'):
            current = authenticate_managed_native_seven_provider(seven_root, publication)
        if current.root != selected_seven.root or current.identities != selected_seven.identities:
            raise SelectionError('seven-package native construction provider changed')
        # Execute the staged binary against only Manage-provided runtime.
        from build.native_sandbox import verify_staged_sed
        with _phase('isolated staged native Sed smoke'):
            verify_staged_sed(selected_seven.root,
                              workspace / 'packages/sed/exchange/sed/payload')

    if not skip('sed'):
        build('sed', selected_seven.root, before_publish=guard_native_sed)
        print('[distro-buildroot] Published verified native Sed '
              + steps['sed'].version, flush=True)

    # Final repository boundary: independently check all published artifacts
    # once after the resumed/produced prefix, not once per skipped package.
    with _phase('Manage repository final full verification'):
        verify_repository(publication)

    # There are 19 payload identities; the five above are the foundation.
    # Stage 1B cannot masquerade as a complete native Build provider for the
    # remaining fourteen. Subsequent integration must create and authenticate
    # a Manage-installed provider able to execute these recipes correctly.
    print('[distro-buildroot] Seven-package native provider established; '
          'native Sed construction integrated; remaining collection is incomplete; '
          'collection has NOT been completed or promoted.', flush=True)
    raise SelectionError('FS-004 package production incomplete: native Sed attempt integrated; collection not accepted')
