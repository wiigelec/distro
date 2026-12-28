"""Manage create, publish, and independent verification CLI.

Publish uses --build to locate the previously created artifact and the
fixed selection in the same explicit Build-to-Manage exchange. No implicit
repository-wide or ambient source selection is permitted.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from presentation import Presenter


def create(*args, **kwargs):
    from manage.package import create as execute
    return execute(*args, **kwargs)


def verify(*args, **kwargs):
    from manage.package import verify as execute
    return execute(*args, **kwargs)


def publish(*args, **kwargs):
    from manage.repository import publish as execute
    return execute(*args, **kwargs)


def verify_repository(*args, **kwargs):
    from manage.repository import verify_repository as execute
    return execute(*args, **kwargs)


def install_package(*args, **kwargs):
    from manage.install import install_package as execute
    return execute(*args, **kwargs)


def verify_installed_package(*args, **kwargs):
    from manage.installed_state import verify_installed_package as execute
    return execute(*args, **kwargs)


def main(argv: list[str] | None = None, *, presenter: Presenter | None = None) -> int:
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
                     help="source exchange holding created artifact and selection.json (required locator)")
    repo_check = commands.add_parser("verify-repo", help="independently verify a local repository")
    repo_check.add_argument("--repo", required=True, type=Path)
    install = commands.add_parser("install", help="install a package and its dependencies into an absent root")
    install.add_argument("--package", required=True)
    install.add_argument("--repo", required=True, type=Path)
    install.add_argument("--root", required=True, type=Path)
    installed_check = commands.add_parser("verify-installed", help="verify an installed package selection against repository bytes")
    installed_check.add_argument("--package", required=True)
    installed_check.add_argument("--repo", required=True, type=Path)
    installed_check.add_argument("--root", required=True, type=Path)
    args = parser.parse_args(argv)
    p = Presenter.silent() if presenter is None else presenter
    labels = (("package", "Requested package"), ("build", "Build exchange"),
              ("artifact", "Input artifact"), ("repo", "Repository"),
              ("root", "Installation root"))
    if not p.start("Manage", args.operation, ((label, getattr(args, key, None))
                                             for key, label in labels)):
        return 1
    facts = []
    try:
        p.section(1, {"create": "PACKAGE CREATION", "publish": "PUBLICATION",
                      "install": "INSTALLATION"}.get(args.operation, "VERIFICATION"), total=1)
        with p.activity(args.operation):
            if args.operation == "install":
                root = install_package(args.repo, args.root, args.package)
                facts.append(f"Installed {args.package} and dependencies into {root}")
            elif args.operation == "verify-installed":
                result = verify_installed_package(args.root, args.repo, args.package)
                facts.append(f"Verified {len(result.identities)} installed package(s)")
            elif args.operation == "create":
                artifact = create(args.package, args.build)
                facts.append(f"Created and verified: {artifact}")
            elif args.operation == "publish":
                artifact = publish(args.package, args.repo, args.build)
                facts.append(f"Published: {artifact}")
            elif args.operation == "verify-repo":
                index = verify_repository(args.repo)
                facts.append(f"Verified {len(index['packages'])} repository package(s)")
            else:
                metadata = verify(args.artifact)
                ident = metadata["identity"]
                facts.append(f"Verified {ident['name']} {ident['version']} {ident['architecture']} r{ident['revision']}")
        return p.finish("PASS", facts=facts)
    except (OSError, ValueError) as exc:
        return p.finish("FAIL", error=f"FAIL manage: {exc}", facts=facts)
    except KeyboardInterrupt:
        p.finish("FAIL", error="FAIL manage: interrupted", facts=facts)
        raise
