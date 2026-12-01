"""Manage create, publish, and independent verification CLI.

FS-003 publish uses --build to locate the previously created artifact and the
fixed selection in the same explicit Build-to-Manage exchange. No implicit
repository-wide or ambient source selection is permitted.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from manage.package import PackageError, create, verify
from manage.repository import (publish, verify_repository,
                               promote_completed_collection, verify_completed_collection)
from manage.install import (install_candidate, install_prerequisites,
                            install_toolchain_seed, install_native_linker_seed,
                            install_native_compiler_seed, install_native_seven_provider)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="manage")
    commands = parser.add_subparsers(dest="operation", required=True)
    make = commands.add_parser("create", help="create a package from Build staging")
    make.add_argument("--package", required=True)
    make.add_argument("--build", required=True, type=Path)
    check = commands.add_parser("verify", help="independently verify a package archive")
    check.add_argument("--artifact", required=True, type=Path)
    pub = commands.add_parser("publish", help="publish a created package to a local repository")
    pub.add_argument("--package", required=True)
    pub.add_argument("--repo", required=True, type=Path)
    pub.add_argument("--build", required=True, type=Path,
                     help="source exchange holding created artifact and selection.json (FS-003 required locator)")
    repo_check = commands.add_parser("verify-repo", help="independently verify a local repository")
    repo_check.add_argument("--repo", required=True, type=Path)
    completion = commands.add_parser('promote-collection',
        help='promote completed collection after a fresh, successful Build proof')
    completion.add_argument('--repo', required=True, type=Path)
    completion.add_argument('--verification-repo', required=True, type=Path)
    complete_check = commands.add_parser('verify-completed',
        help='verify authoritative complete-collection pointer and package bytes')
    complete_check.add_argument('--repo', required=True, type=Path)
    candidate = commands.add_parser("install-candidate", help="install unaccepted FS-004 candidate into an absent root")
    candidate.add_argument("--repo", required=True, type=Path)
    candidate.add_argument("--root", required=True, type=Path)
    prerequisite = commands.add_parser('install-prerequisites',
                                      help='install unaccepted FS-004 filesystem and Linux headers')
    prerequisite.add_argument('--repo', required=True, type=Path)
    prerequisite.add_argument('--root', required=True, type=Path)
    seed = commands.add_parser('install-toolchain-seed',
                               help='install unaccepted filesystem/Linux/Glibc native seed')
    seed.add_argument('--repo', required=True, type=Path)
    seed.add_argument('--root', required=True, type=Path)
    linker = commands.add_parser('install-native-linker-seed',
                                 help='install unaccepted filesystem/Linux/Glibc/Binutils closure')
    linker.add_argument('--repo', required=True, type=Path)
    linker.add_argument('--root', required=True, type=Path)
    compiler = commands.add_parser('install-native-compiler-seed',
                                   help='install unaccepted five-package native compiler seed')
    compiler.add_argument('--repo', required=True, type=Path)
    compiler.add_argument('--root', required=True, type=Path)
    seven = commands.add_parser('install-native-seven-provider',
                                help='install unaccepted seven-package native provider')
    seven.add_argument('--repo', required=True, type=Path)
    seven.add_argument('--root', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.operation == 'promote-collection':
            pointer = promote_completed_collection(args.repo, args.verification_repo)
            print(f'[manage] Promoted completed collection {pointer}', flush=True)
        elif args.operation == 'verify-completed':
            selection = verify_completed_collection(args.repo)
            print(f"[manage] Verified completed {selection['collection']} ({len(selection['packages'])} packages)", flush=True)
        elif args.operation == 'install-native-seven-provider':
            root = install_native_seven_provider(args.repo, args.root)
            print(f'[manage] Installed unaccepted seven-package native provider {root}', flush=True)
        elif args.operation == 'install-native-compiler-seed':
            root = install_native_compiler_seed(args.repo, args.root)
            print(f'[manage] Installed unaccepted native compiler seed {root}', flush=True)
        elif args.operation == 'install-native-linker-seed':
            root = install_native_linker_seed(args.repo, args.root)
            print(f'[manage] Installed unaccepted native linker seed {root}', flush=True)
        elif args.operation == 'install-toolchain-seed':
            root = install_toolchain_seed(args.repo, args.root)
            print(f'[manage] Installed unaccepted native toolchain seed {root}', flush=True)
        elif args.operation == 'install-prerequisites':
            root = install_prerequisites(args.repo, args.root)
            print(f'[manage] Installed unaccepted prerequisite root {root}', flush=True)
        elif args.operation == "install-candidate":
            root = install_candidate(args.repo, args.root)
            print(f"[manage] Installed unaccepted candidate {root}", flush=True)
        elif args.operation == "create":
            artifact = create(args.package, args.build)
            print(f"[manage] Created and verified {artifact}", flush=True)
        elif args.operation == "publish":
            artifact = publish(args.package, args.repo, args.build)
            print(f"[manage] Published {artifact}", flush=True)
        elif args.operation == "verify-repo":
            index = verify_repository(args.repo)
            print(f"[manage] Verified {len(index['packages'])} repository package(s)", flush=True)
        else:
            metadata = verify(args.artifact)
            ident = metadata["identity"]
            print(f"[manage] Verified {ident['name']} {ident['version']} {ident['architecture']} r{ident['revision']}", flush=True)
        return 0
    except (PackageError, OSError, ValueError) as exc:
        print(f"FAIL manage: {exc}", file=sys.stderr)
        return 1
