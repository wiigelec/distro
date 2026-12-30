
"""Build command-line interface, with a bounded cross-toolchain entry point."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import subprocess

from presentation import Presenter, presentation_options


def build_package(*args, **kwargs):
    from build.native_closure import build_package as execute
    return execute(*args, **kwargs)


def qualify_host(**options):
    from build.host_requirements import qualify_host as execute
    return execute(**options)


def probe_bubblewrap(qualified, **options):
    from build.host_sandbox import probe_bubblewrap as execute
    return execute(qualified, **options)


def run_stage(root: Path, *, certificates: Path | None = None, **options):
    from build.bootstrap.cross_toolchain import run_stage as execute
    return execute(root, certificates=certificates, **options)


def preflight_bootstrap(capabilities, **options):
    from build.bootstrap.selection import preflight_bootstrap
    return preflight_bootstrap(capabilities, **options)


def prepare_stage(root: Path, archive: Path, **options):
    from build.bootstrap.cross_chroot import prepare_stage as execute
    return execute(root, archive, **options)


def run_package_production(root: Path, archive: Path, publication: Path, **options):
    from build.native_production import run_package_production as execute
    return execute(root, archive, publication, **options)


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
    context = [(label, value.absolute() if isinstance(value, Path) else value)
               for key, label in labels for value in (getattr(args, key, None),)]
    if args.operation == "cross-toolchain" and args.check_host:
        context.append(("Mode", "Read-only host qualification and Bootstrap preflight"))
    if not p.start("Build", operation, context):
        return 1
    facts = []
    pending_preflight = []
    options = presentation_options(presenter)
    error_label = f"build --package {args.package}" if args.operation == "package" else args.operation
    try:
        if args.operation == "cross-toolchain" and args.check_host:
            pending_preflight.extend(("Bootstrap discovery preflight", "Isolation preflight"))
            facts.append("Scope: read-only host check; acquisition, upstream archive verification and construction excluded")
            p.section(1, "HOST QUALIFICATION", total=3)
            with p.activity("Host qualification", omit_zero=True):
                with p.check("Execution platform", "Linux"):
                    p.observed(sys.platform)
                    if sys.platform != "linux":
                        raise RuntimeError("Cross-toolchain construction requires a Linux host")
                qualified = qualify_host(**options)
            p.remember("Host qualification: PASS")
            pending_preflight.pop(0)
            p.section(2, "BOOTSTRAP PREFLIGHT", total=3)
            with p.activity("Read-only discovery preflight", omit_zero=True):
                preflight_bootstrap(qualified.capabilities, **options)
            p.remember("Bootstrap preflight: PASS")
            pending_preflight.pop(0)
            p.section(3, "ISOLATION VERIFICATION", total=3)
            with p.activity("Isolation preflight", omit_zero=True):
                probe_bubblewrap(qualified, **options)
            p.remember("Isolation verification: PASS")
        else:
            with p.activity(operation):
                if args.operation == "package":
                    if args.source_catalog is not None:
                        options.update(source_catalog=args.source_catalog, operations=args.operations)
                    build_package(args.package, args.root, args.repo, args.publish, **options)
                elif args.operation == "distro-buildroot":
                    run_package_production(args.root, args.cross_chroot, args.publish, **options)
                elif args.operation == "cross-chroot":
                    prepare_stage(args.root, args.cross_toolchain, **options)
                else:
                    run_stage(args.root, certificates=args.certificates, **options)
        return p.finish("PASS", facts=facts)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        facts.extend(f"NOT RUN: {item}" for item in pending_preflight)
        return p.finish("FAIL", error=f"FAIL {error_label}: {exc}", facts=facts)
    except KeyboardInterrupt:
        facts.extend(f"NOT RUN: {item}" for item in pending_preflight)
        p.finish("FAIL", error=f"FAIL {error_label}: interrupted", facts=facts)
        raise


if __name__ == "__main__":
    presenter = Presenter()
    raise SystemExit(presenter.cli_exit(main(presenter=presenter)))
