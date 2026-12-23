
"""Build command-line interface, with a bounded cross-toolchain entry point."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from build.native_closure import build_package
from build.host_requirements import qualify_host
from build.host_sandbox import probe_bubblewrap


def run_stage(root: Path, *, certificates: Path | None = None):
    from build.bootstrap.cross_toolchain import run_stage as execute
    return execute(root, certificates=certificates)


def preflight_bootstrap(capabilities):
    from build.bootstrap.selection import preflight_bootstrap
    return preflight_bootstrap(capabilities)


def prepare_stage(root: Path, archive: Path):
    from build.bootstrap.cross_chroot import prepare_stage as execute
    return execute(root, archive)


def run_package_production(root: Path, archive: Path, publication: Path):
    from build.native_production import run_package_production as execute
    return execute(root, archive, publication)


def main(argv: list[str] | None = None) -> int:
    # The ordinary production form has flags only; preserve existing
    # bootstrap subcommands without requiring a redundant "package" token.
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] == '--package':
        argv = ['package', *argv]
    parser = argparse.ArgumentParser(prog="build")
    commands = parser.add_subparsers(dest="operation", required=True)
    cross = commands.add_parser("cross-toolchain", help="construct the initial cross-toolchain")
    cross.add_argument("--root", type=Path, help="existing, empty cross-toolchain workspace")
    cross.add_argument("--check-host", action="store_true",
                       help="validate selections, host and sandbox without changing workspace")
    cross.add_argument("--certificates", type=Path, help="existing dedicated certificate store (default: ~/.local/state/distro/bootstrap-certificates)")
    chroot = commands.add_parser("cross-chroot", help="prepare verified cross-chroot input and selection")
    chroot.add_argument("--root", type=Path, required=True, help="existing, empty cross-chroot workspace")
    chroot.add_argument("--cross-toolchain", type=Path, required=True, help="verified cross-toolchain tar.xz handoff")
    native = commands.add_parser("distro-buildroot", help="construct and verify the native buildroot package collection")
    native.add_argument("--root", type=Path, required=True, help="existing empty native buildroot workspace")
    native.add_argument("--cross-chroot", type=Path, required=True, help="verified cross-chroot tar.xz handoff")
    native.add_argument("--publish", type=Path, required=True,
                        help="Manage repository for verified native package artifacts")
    package = commands.add_parser('package', help='produce one package in a fresh Manage-installed buildroot')
    package.add_argument('--package', required=True, help='selected native package name')
    package.add_argument('--root', required=True, type=Path, help='existing empty Build workspace')
    package.add_argument('--repo', required=True, type=Path, help='verified input Manage repository')
    package.add_argument('--publish', required=True, type=Path, help='output Manage repository')
    package.add_argument('--source-catalog', type=Path, help='explicit exact source selection document')
    package.add_argument('--operations', type=Path, help='explicit general native operations document')
    args = parser.parse_args(argv)
    if args.operation == 'package':
        try:
            if (args.source_catalog is None) != (args.operations is None):
                package.error('--source-catalog and --operations are required together')
            if args.source_catalog is None:
                build_package(args.package, args.root, args.repo, args.publish)
            else:
                build_package(args.package, args.root, args.repo, args.publish,
                              source_catalog=args.source_catalog, operations=args.operations)
            return 0
        except (OSError, RuntimeError, ValueError) as exc:
            print(f'FAIL build --package {args.package}: {exc}', file=sys.stderr)
            return 1
    if args.operation == "distro-buildroot":
        try:
            run_package_production(args.root, args.cross_chroot, args.publish)
            return 0
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"FAIL distro-buildroot: {exc}", file=sys.stderr)
            return 1
    if args.operation == "cross-chroot":
        print("[cross-chroot] Starting verified cross-chroot construction and handoff", flush=True)
        try:
            prepare_stage(args.root, args.cross_toolchain)
            return 0
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"FAIL cross-chroot: {exc}", file=sys.stderr)
            return 1
    if not args.check_host and args.root is None:
        cross.error("--root is required for construction")
    try:
        if args.check_host:
            if sys.platform != "linux":
                raise RuntimeError("Cross-toolchain construction requires a Linux host")
            qualified = qualify_host()
            preflight_bootstrap(qualified.capabilities)
            probe_bubblewrap(qualified)
            print("Cross-toolchain host preflight: PASS")
            return 0
        run_stage(args.root, certificates=args.certificates)
        return 0
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"FAIL cross-toolchain: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
