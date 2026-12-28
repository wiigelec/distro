
"""Build command-line interface, with a bounded cross-toolchain entry point."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import subprocess

from presentation import Presenter


def build_package(*args, **kwargs):
    from build.native_closure import build_package as execute
    return execute(*args, **kwargs)


def qualify_host():
    from build.host_requirements import qualify_host as execute
    return execute()


def probe_bubblewrap(qualified):
    from build.host_sandbox import probe_bubblewrap as execute
    return execute(qualified)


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


def main(argv: list[str] | None = None, *, presenter: Presenter | None = None) -> int:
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
    if args.operation == "package" and (args.source_catalog is None) != (args.operations is None):
        package.error('--source-catalog and --operations are required together')
    if args.operation == "cross-toolchain" and not args.check_host and args.root is None:
        cross.error("--root is required for construction")

    p = Presenter.silent() if presenter is None else presenter
    operation = args.operation
    if operation == "package":
        operation = f"package {args.package}"
    elif operation == "cross-toolchain" and args.check_host:
        operation = "cross-toolchain --check-host"
    labels = (
        ("root", "Workspace"), ("package", "Requested package"),
        ("repo", "Input repository"), ("publish", "Output repository"),
        ("cross_toolchain", "Input cross-toolchain archive"),
        ("cross_chroot", "Input cross-chroot archive"),
        ("certificates", "Certificate store"),
        ("source_catalog", "Source catalog"), ("operations", "Operations"),
    )
    if not p.start("Build", operation, ((label, getattr(args, key, None))
                                        for key, label in labels)):
        return 1
    facts = []
    error_label = f"build --package {args.package}" if args.operation == "package" else args.operation
    try:
        # Legacy domain output is still direct; only append-only enclosing
        # activity records until the corresponding boundaries are instrumented.
        if args.operation == "cross-toolchain" and args.check_host:
            p.section(1, "HOST PREFLIGHT", total=1)
            with p.activity("Host preflight", redraw=False):
                if sys.platform != "linux":
                    raise RuntimeError("Cross-toolchain construction requires a Linux host")
                qualified = qualify_host()
                preflight_bootstrap(qualified.capabilities)
                probe_bubblewrap(qualified)
        else:
            p.section(1, "CONSTRUCTION", total=1)
            with p.activity(operation, redraw=False):
                if args.operation == "package":
                    options = {} if presenter is None else {"presenter": p}
                    if args.source_catalog is not None:
                        options.update(source_catalog=args.source_catalog, operations=args.operations)
                    build_package(args.package, args.root, args.repo, args.publish, **options)
                elif args.operation == "distro-buildroot":
                    run_package_production(args.root, args.cross_chroot, args.publish)
                elif args.operation == "cross-chroot":
                    result = prepare_stage(args.root, args.cross_toolchain)
                    if isinstance(result, Path):
                        facts.append(f"Published handoff: {result}")
                else:
                    result = run_stage(args.root, certificates=args.certificates)
                    if isinstance(result, Path):
                        facts.append(f"Published handoff: {result}")
        return p.finish("PASS", facts=facts)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        return p.finish("FAIL", error=f"FAIL {error_label}: {exc}", facts=facts)
    except KeyboardInterrupt:
        p.finish("FAIL", error=f"FAIL {error_label}: interrupted", facts=facts)
        raise


if __name__ == "__main__":
    presenter = Presenter()
    raise SystemExit(presenter.cli_exit(main(presenter=presenter)))
