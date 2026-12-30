"""Domain-owned, exclusive binary diagnostic capture for sandbox recipes."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import shlex
import stat
import subprocess

from build.selection import _name, _version
from presentation import Presenter


@dataclass(frozen=True)
class RecipeLog:
    directory: Path
    ordinal: int
    operation_id: str
    package: str
    version: str

    def __post_init__(self):
        if (not isinstance(self.directory, Path) or not self.directory.is_absolute()
                or self.directory.name != 'logs' or '..' in self.directory.parts
                or type(self.ordinal) is not int or self.ordinal < 1
                or not _name(self.operation_id) or not _name(self.package)
                or not _version(self.version)):
            raise ValueError('invalid construction log identity or location')

    @property
    def path(self):
        return self.directory / f'{self.ordinal:03d}-{self.operation_id}.log'


class RecipeLogError(RuntimeError):
    """Required diagnostic capture failed; not a recipe exit-status assertion."""


def _open_log(log):
    # Walk from the filesystem root, never following symlinks, even in
    # ancestors. Directory descriptors also anchor exclusive creation.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(log.directory.anchor, flags)
    file_fd = None
    try:
        for part in log.directory.parts[1:-1]:
            next_fd = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        try:
            os.mkdir('logs', 0o700, dir_fd=fd)
        except FileExistsError:
            pass
        next_fd = os.open('logs', flags, dir_fd=fd)
        os.close(fd)
        fd = next_fd
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise OSError('log directory must be owned by the caller with mode 0700')
        file_fd = os.open(log.path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                          os.O_NOFOLLOW, 0o600, dir_fd=fd)
        info = os.fstat(file_fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600
                or log.path.resolve(strict=True) != log.path
                or not os.path.samestat(info, log.path.lstat())):
            raise OSError('log must be canonical, regular, caller-owned and mode 0600')
        stream = os.fdopen(file_fd, 'wb', buffering=0)
        file_fd = None
        return stream
    finally:
        if file_fd is not None:
            os.close(file_fd)
        os.close(fd)


def _copy(pipe, stream):
    while True:
        data = pipe.read(65536)
        if not data:
            break
        remaining = memoryview(data)
        while remaining:
            count = stream.write(remaining)
            if not count or count > len(remaining):
                raise OSError('invalid log write count')
            remaining = remaining[count:]
        stream.flush()


def run_logged_recipe(command, *, env, log: RecipeLog, presenter=None):
    """Capture merged stdout/stderr without altering the sandbox or its stdin."""
    if not isinstance(log, RecipeLog):
        raise RecipeLogError('required recipe log identity is missing')
    p = Presenter.silent() if presenter is None else presenter
    try:
        stream = _open_log(log)
    except (OSError, ValueError, RuntimeError, NotImplementedError) as exc:
        message = f'Recipe log open failed: {log.path}; recipe not started: {exc}'
        p.remember(message)
        p.line(message)
        raise RecipeLogError(message) from exc

    p.remember(f'Recipe log: {log.path}', summary=False)
    p.line(f'  Log: {log.path}')
    p.line(f'  Watch: tail -f -- {shlex.quote(str(log.path))}')
    child = None
    pending = None
    problems = []
    stopped = False
    with p.activity(f'Recipe {log.operation_id} ({log.package} {log.version})'):
        try:
            child = subprocess.Popen(command, env=env, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, bufsize=0)
            try:
                _copy(child.stdout, stream)
            except Exception as exc:
                problems.append(f'capture/write/flush: {exc}')
                raise
            child.wait()
        except BaseException as exc:
            pending = exc
        finally:
            try:
                if child is not None:
                    if child.poll() is None:
                        try:
                            child.kill()
                            stopped = True
                        except ProcessLookupError:
                            pass
                    try:
                        child.stdout.close()
                    except Exception as exc:
                        problems.append(f'capture pipe close: {exc}')
                    child.wait()
            finally:
                try:
                    stream.close()
                except Exception as exc:
                    problems.append(f'log close: {exc}')
        status = 'not started' if child is None else f'exit {child.returncode}'
        if stopped:
            status += ' (stopped during cleanup)'
        if problems:
            message = f'Recipe log failure: {log.path}; child {status}; ' + '; '.join(problems)
            p.remember(message)
            p.line(message)
            if isinstance(pending, KeyboardInterrupt):
                raise pending
            raise RecipeLogError(message) from pending
        p.remember(f'Recipe {log.operation_id}: child {status}', summary=False)
        if pending is not None:
            p.line(f'  Recipe interrupted or not completed; child {status}; log retained: {log.path}')
            raise pending
        if child.returncode:
            p.line(f'  Recipe failed: {status}; log retained: {log.path}')
            raise subprocess.CalledProcessError(child.returncode, command)
        p.line(f'  Recipe child {status}; log retained')
