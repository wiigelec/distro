"""Authentication of cross-chroot bootstrap construction capabilities.

The already-validated cross-chroot handoff is the authority, not caller-declared
package versions. This is a bootstrap provider gate, never installed closure.
"""
from __future__ import annotations

from presentation import Presenter, presentation_options
from dataclasses import dataclass
from pathlib import Path
import stat

from build.bootstrap.cross_chroot_handoff import validate_cross_chroot_handoff
from build.selection import SelectionError
from build.resolution import PrerequisiteProvider
from build.native_request import resolve_native_request, validate_native_request
from build.bootstrap.handoff_selection import read_handoff_json, validate_stage_selection, source_records
from build.bootstrap.frozen_selection import FrozenBootstrapSelection

BUILD = Path(__file__).resolve().parent

# Selected tool names, not an invented package version catalog. These tools
# are present in the cross-chroot handoff and are necessary to break bootstrap
# construction cycles without inserting edges into the installed graph.
_REQUIRED_TOOLS = {
    'gcc': ('gcc', 'g++'),
    'make': ('make',),
    'bash': ('bash',),
    'binutils': ('as', 'ld'),
}

# Maintained executable checks, independent of selected release pins.
_ADDITIONAL_TOOLS = {
    'findutils': ('find', 'xargs'), 'rsync': ('rsync',), 'gzip': ('gzip',),
    'm4': ('m4',), 'bison': ('bison',), 'python': ('python3',),
}


@dataclass(frozen=True)
class VerifiedCrossChrootProvider:
    archive_sha256: str
    capabilities: tuple[tuple[str, str], ...]
    root: Path
    frozen: FrozenBootstrapSelection


def _executable_in_root(root: Path, program: str) -> None:
    """Never trust executable paths which resolve to the host outside root."""
    location = root / 'usr/bin' / program
    try:
        resolved = location.resolve(strict=True)
        mode = resolved.stat().st_mode
    except OSError as exc:
        raise SelectionError(f'cross-chroot executable absent: {program}') from exc
    if not resolved.is_relative_to(root) or not stat.S_ISREG(mode) or not mode & 0o111:
        raise SelectionError(f'cross-chroot executable unsafe or not executable: {program}')


def authenticate_cross_chroot_provider(archive: Path, restored_root: Path, *, presenter=None) -> VerifiedCrossChrootProvider:
    """Revalidate archive and provenance, then gate on restored tool binaries.

    The caller must first restore the handoff through restore_cross_chroot;
    authenticated capabilities never authorize writing to the imported root.
    """
    p = Presenter.silent() if presenter is None else presenter
    options = presentation_options(presenter)
    archive = Path(archive).absolute()
    root = Path(restored_root).absolute()
    if (root.is_symlink() or not root.is_dir() or root.resolve(strict=True) != root
            or archive.is_relative_to(root)):
        raise SelectionError('invalid cross-chroot imported root or archive location')
    from build.bootstrap.cross_chroot_handoff import METADATA_NAME, ARCHIVE_NAME
    if archive.name != ARCHIVE_NAME or archive.is_symlink() or not archive.is_file():
        raise SelectionError('cross-chroot archive identity mismatch')
    marker = archive.parent / METADATA_NAME
    if marker.is_symlink() or not marker.is_file():
        raise SelectionError('cross-chroot completion metadata missing')
    import json
    try:
        metadata = read_handoff_json(marker)
    except (OSError,ValueError) as exc:
        raise SelectionError('cross-chroot metadata invalid') from exc
    validate_cross_chroot_handoff(archive, metadata, **options)
    frozen = validate_stage_selection(metadata, '1B', **options)
    expected = source_records(frozen.operations['1B'])
    if metadata['sources'] != expected:
        raise SelectionError('cross-chroot handoff differs from selected source pins/order')
    declared = {item['package']: item['version'] for item in expected}
    if len(declared) != len(expected):
        raise SelectionError('ambiguous cross-chroot source identity')
    for name, programs in {**_REQUIRED_TOOLS, **_ADDITIONAL_TOOLS}.items():
        if name not in declared:
            raise SelectionError('missing selected cross-chroot tool capability: ' + name)
        for program in programs:
            with p.check(f"Imported capability {name} {declared[name]}", f"regular executable under authenticated root: usr/bin/{program}"):
                _executable_in_root(root, program)
                p.observed(root / "usr/bin" / program)
    # Python's versioned executable is derived from the selected release.
    parts = declared['python'].split('.')
    if len(parts) != 3 or not all(p.isdecimal() for p in parts):
        raise SelectionError('invalid selected Python release')
    _executable_in_root(root, 'python' + '.'.join(parts[:2]))
    # The existing handoff verifier already checks archive bytes, size and ELF
    # evidence. This digest is a traceable identity, not an installed relation.
    return VerifiedCrossChrootProvider(metadata['artifact']['sha256'],
                                  tuple(sorted((n, declared[n]) for n in _REQUIRED_TOOLS)),root, frozen)


def plan_native_packages_from_handoff(repository: Path, revision: str, *,
                                      archive: Path, restored_root: Path, presenter=None):
    """Tie the existing planner to an authenticated bootstrap provider."""
    repository = Path(repository).absolute()
    # The selection used to authenticate this handoff must itself be committed.
    if repository / 'product/src/build' != BUILD:
        raise SelectionError('handoff selection must belong to selected Build repository')
    evidence = authenticate_cross_chroot_provider(archive, restored_root, **presentation_options(presenter))
    providers = tuple(PrerequisiteProvider(n, v, 'imported', evidence.archive_sha256)
                      for n, v in evidence.capabilities)
    frozen = evidence.frozen
    if frozen.configuration.revision != revision:
        raise SelectionError('native frozen selection revision mismatch')
    request = validate_native_request(repository, revision, frozen.operations['1C'],
                                      frozen.configuration.manifests, **presentation_options(presenter))
    resolved = resolve_native_request(request, providers=providers, **presentation_options(presenter))
    return evidence, resolved
