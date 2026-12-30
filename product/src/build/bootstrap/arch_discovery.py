"""Read-only installed Arch package observations; never consult sync databases."""
from __future__ import annotations

from presentation import Presenter

from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from types import MappingProxyType
import re
import os
from pathlib import Path
import subprocess

from build.discovery import DiscoveryPolicy, host_name, MAX_VERSION_LENGTH
from build.selection import SelectionError

# Arch package release is numeric, optionally with dotted subrelease components.
_PKGREL = re.compile(r"[0-9]+(?:\.[0-9]+)*", re.ASCII)
_EPOCH = re.compile(r"[0-9]+", re.ASCII)
_MAX_OUTPUT = 16 * 1024 * 1024


@dataclass(frozen=True)
class InstalledPackage:
    name: str
    full_version: str
    epoch: str | None
    pkgver: str
    pkgrel: str


def parse_installed_version(name: str, full_version: str) -> InstalledPackage:
    if not host_name(name) or not isinstance(full_version, str) or not 1 <= len(full_version) <= 256:
        raise SelectionError("invalid installed package identity/version")
    if any(not 33 <= ord(char) <= 126 for char in full_version):
        raise SelectionError("invalid installed package version characters")
    version, sep, pkgrel = full_version.rpartition("-")
    if not sep or not _PKGREL.fullmatch(pkgrel):
        raise SelectionError(f"missing or invalid Arch package release: {name}")
    epoch, sep, pkgver = version.partition(":")
    if sep:
        if not _EPOCH.fullmatch(epoch):
            raise SelectionError(f"invalid Arch epoch: {name}")
    else:
        pkgver, epoch = epoch, None
    if not 1 <= len(pkgver) <= MAX_VERSION_LENGTH or any(c in pkgver for c in ":/-"):
        raise SelectionError(f"invalid Arch upstream version: {name}")
    return InstalledPackage(name, full_version, epoch, pkgver, pkgrel)


def parse_installed_inventory(output: str) -> Mapping[str, InstalledPackage]:
    if not isinstance(output, str) or len(output) > _MAX_OUTPUT:
        raise SelectionError("invalid or oversized installed package inventory")
    found = {}
    for line in output.splitlines():
        # pacman -Q emits exactly one package name and version per row.
        fields = line.split()
        if len(fields) != 2 or any(not field.isascii() for field in fields):
            raise SelectionError("malformed installed package observation")
        package = parse_installed_version(*fields)
        if package.name in found:
            raise SelectionError(f"duplicate installed package observation: {package.name}")
        found[package.name] = package
    if not found:
        raise SelectionError("empty installed package inventory")
    return MappingProxyType(found)


def qualify_discovery_tools(*, presenter=None) -> None:
    """Qualify controlled discovery tools independently of ordinary Build."""
    p = Presenter.silent() if presenter is None else presenter
    for command in ("pacman", "gpg", "gpgv"):
        program = Path("/usr/bin") / command
        with p.check(f"Discovery tool {command}", f"executable {program}; successful --version"):
            if not program.is_file() or not os.access(program, os.X_OK):
                raise SelectionError("missing dynamic Bootstrap host tool: " + command)
            p.observed(program)
            try:
                completed = subprocess.run([str(program), "--version"], check=True, capture_output=True,
                                           timeout=10, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
                                           stdin=subprocess.DEVNULL)
                if p.enabled:
                    banner = next((line.strip() for line in completed.stdout.decode("utf-8", errors="replace").splitlines() if line.strip()), None)
                    if command == "pacman":
                        banner = next((line.strip() for line in completed.stdout.decode("utf-8", errors="replace").splitlines() if "Pacman v" in line), banner)
                    p.observed(banner or "successful --version; no stdout banner")
            except (OSError, subprocess.SubprocessError) as exc:
                raise SelectionError("unable to qualify dynamic Bootstrap host tool: " + command) from exc


def read_installed_inventory(*, presenter=None) -> Mapping[str, InstalledPackage]:
    p = Presenter.silent() if presenter is None else presenter
    with p.check("Installed Arch inventory", "/usr/bin/pacman -Q; valid local installed package records"):
        try:
            completed = subprocess.run(
                ["/usr/bin/pacman", "-Q"],
                env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=30, check=True,
            )
            if len(completed.stdout) > _MAX_OUTPUT:
                raise SelectionError("oversized installed package inventory")
            inventory = parse_installed_inventory(completed.stdout.decode("ascii"))
            p.observed(f"{len(inventory)} installed package records")
            return inventory
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            raise SelectionError("unable to observe installed Arch package database") from exc


@dataclass(frozen=True)
class ReleaseObservation:
    installed: InstalledPackage
    upstream_version: str


def resolve_release(policy: DiscoveryPolicy, inventory: Mapping[str, InstalledPackage], *, presenter=None, within_check=False) -> ReleaseObservation:
    p = Presenter.silent() if presenter is None else presenter
    check = nullcontext() if within_check else p.check(
        f"Installed counterpart {policy.host_package}", f"exactly one of {len(policy.normalization)} configured release correspondences")
    with check:
        installed = inventory.get(policy.host_package)
        if installed is None or installed.name != policy.host_package:
            raise SelectionError(f"missing required installed counterpart: {policy.host_package}")
        p.observed(f"{installed.name} {installed.full_version}; pkgver {installed.pkgver}")
        try:
            release = policy.normalize(installed.pkgver)
        except SelectionError:
            for rule in policy.normalization:
                p.line(f"  Correspondence: {rule.pattern} -> {rule.release}")
            raise
        p.observed(f"upstream release {release}; one of {len(policy.normalization)} configured correspondences matched")
        return ReleaseObservation(installed, release)
