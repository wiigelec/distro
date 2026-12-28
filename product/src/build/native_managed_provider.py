"""Build adapter to the public Manage installed-package verification interface."""
from __future__ import annotations
from pathlib import Path
from presentation import presentation_options
from build.selection import SelectionError
from manage.installed_state import VerifiedInstallation, verify_installed_package
from manage.package import PackageError


def authenticate_installed_buildroot(root: Path, repository: Path, *, presenter=None) -> VerifiedInstallation:
    """Authenticate the selected production provider using Manage authority."""
    try:
        return verify_installed_package(root, repository, 'distro-buildroot', **presentation_options(presenter))
    except PackageError as exc:
        raise SelectionError(f'Manage-installed provider authentication failed: {exc}') from exc
