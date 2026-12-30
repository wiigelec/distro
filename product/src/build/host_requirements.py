"""Qualification of observed host capabilities against explicit static policy."""
from __future__ import annotations

from presentation import Presenter, presentation_options

from dataclasses import dataclass
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile

from build.configuration import _read, _fields
from build.selection import SelectionError, _name
from build.host_resources import HOST_TOOL_PATH


class HostRequirementsError(RuntimeError):
    """A required host capability is unavailable or unqualified."""


POLICY = Path(__file__).resolve().parent / 'lists/host-policy.yaml'
_COMMAND = re.compile(r'[A-Za-z0-9][A-Za-z0-9+_.-]*')
_FLOOR = re.compile(r'[0-9]+(?:\.[0-9]+)+[a-z]?')


@dataclass(frozen=True)
class ToolRequirement:
    name: str
    command: str
    minimum: str
    uutils_minimum: str | None = None


@dataclass(frozen=True)
class HostPolicy:
    system: str
    machine: str
    kernel_minimum: str
    allowed_locations: tuple[str, ...]
    tools: tuple[ToolRequirement, ...]
    required_commands: tuple[str, ...]
    shell: tuple[str, str]
    awk: tuple[str, str]
    yacc: str


@dataclass(frozen=True)
class ToolObservation:
    capability: str
    executable: Path
    banner: str
    minimum: str


@dataclass(frozen=True)
class HostQualification:
    system: str
    machine: str
    kernel: str
    host_triplet: str
    tools: tuple[ToolObservation, ...]
    commands: tuple[tuple[str, Path], ...]

    search_path: str = HOST_TOOL_PATH

    def executable(self, command: str) -> Path:
        """Return an explicitly qualified command; never discover a substitute."""
        paths = {p for name, p in self.commands if name == command}
        if command == 'bash':
            paths.update(t.executable for t in self.tools if t.capability == 'bash')
        if len(paths) != 1:
            raise HostRequirementsError('missing or ambiguous qualified command: ' + command)
        return paths.pop()

    @property
    def capabilities(self) -> frozenset[str]:
        return frozenset(t.capability for t in self.tools)


def _command(value):
    return isinstance(value, str) and bool(_COMMAND.fullmatch(value))


def _floor(value):
    return isinstance(value, str) and bool(_FLOOR.fullmatch(value))


def load_host_policy(path: Path = POLICY) -> HostPolicy:
    """Parse maintained policy, not arbitrary probe commands or bypass switches."""
    try:
        d = _read(path, ('system', 'machine', 'kernel_minimum', 'allowed_locations',
                         'tools', 'required_commands', 'compatibility'))
        # This implementation supports the existing Linux/x86_64 sandbox only.
        if (d['system'], d['machine']) != ('Linux', 'x86_64') or not _floor(d['kernel_minimum']):
            raise SelectionError('unsupported host platform policy')
        locations = d['allowed_locations']
        if (not isinstance(locations, list) or not locations or
                any(p not in ('/usr', '/bin') for p in locations) or len(set(locations)) != len(locations)):
            raise SelectionError('host locations must be exposed read-only tool roots')
        raw = d['tools']
        if not isinstance(raw, dict) or not raw:
            raise SelectionError('host tool requirements must be nonempty')
        tools = []
        for name, item in raw.items():
            _fields(item, ('command', 'minimum'), ('uutils_minimum',) if name == 'coreutils' else ())
            if not _name(name) or not _command(item['command']) or not _floor(item['minimum']):
                raise SelectionError('invalid host tool requirement')
            alternative = item.get('uutils_minimum')
            if name == 'coreutils' and not _floor(alternative):
                raise SelectionError('explicit uutils compatibility floor required')
            tools.append(ToolRequirement(name, item['command'], item['minimum'], alternative))
        # Fixed probe semantics require these identities, not aliases to other tools.
        by_name = {t.name: t.command for t in tools}
        for name, command in (('gcc','gcc'), ('gxx','g++'), ('bash','bash'),
                              ('gawk','gawk'), ('bison','bison'), ('perl','perl'),
                              ('coreutils','sort'), ('binutils','ld')):
            if by_name.get(name) != command:
                raise SelectionError('missing or incompatible maintained probe identity: ' + name)
        commands = d['required_commands']
        if (not isinstance(commands, list) or not all(_command(c) for c in commands) or
                len(set(commands)) != len(commands) or
                not {'readelf','as','ld','gcc','g++','bwrap'}.issubset(commands)):
            raise SelectionError('missing or invalid required host command')
        compat = _fields(d['compatibility'], ('shell','awk','yacc'))
        # These compatibility conditions are fixed by the current supported recipe
        # environment; configuration names the paths, not a new probe language.
        if (compat['shell'] != ['/bin/sh','/bin/bash'] or
                compat['awk'] != ['/usr/bin/awk','/usr/bin/gawk'] or
                compat['yacc'] != '/usr/bin/yacc'):
            raise SelectionError('unsupported shell/awk/yacc compatibility policy')
        return HostPolicy(d['system'], d['machine'], d['kernel_minimum'], tuple(locations),
                          tuple(tools), tuple(commands), tuple(compat['shell']),
                          tuple(compat['awk']), compat['yacc'])
    except SelectionError as exc:
        raise HostRequirementsError(f'invalid host policy: {exc}') from exc


def _version(value: str) -> tuple[int, ...]:
    """Compare numeric components, including historic suffixes such as 2.5.1a."""
    match = re.search(r"(?<![A-Za-z0-9])([0-9]+(?:\.[0-9]+)+)([a-z]?)(?![A-Za-z0-9])", value, re.I)
    if match is None:
        raise HostRequirementsError(f"cannot determine tool version: {value[:120]!r}")
    parts = tuple(int(v) for v in match.group(1).split("."))
    return parts + ((ord(match.group(2).lower()) - ord('a') + 1,) if match.group(2) else (0,))


def _at_least(observed: str, minimum: str) -> bool:
    a, b = _version(observed), _version(minimum)
    size = max(len(a), len(b))
    return a + (0,) * (size - len(a)) >= b + (0,) * (size - len(b))


def _capture(args: list[str]) -> str:
    try:
        cp = subprocess.run(args, capture_output=True, text=True, timeout=20, check=True,
                            env={"PATH": HOST_TOOL_PATH, "LC_ALL": "C"})
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise HostRequirementsError(f"host command failed: {args[0]}: {exc}") from exc
    return (cp.stdout + "\n" + cp.stderr).strip()


def _executable(command: str, policy: HostPolicy, *, presenter=None) -> Path:
    p = Presenter.silent() if presenter is None else presenter
    exe = shutil.which(command, path=HOST_TOOL_PATH)
    if not exe:
        raise HostRequirementsError(f'missing required host command: {command}')
    try:
        resolved = Path(exe).resolve(strict=True)
    except OSError as exc:
        p.observed(f"located {exe}; resolution failed")
        raise HostRequirementsError(f'cannot resolve host command: {command}') from exc
    p.observed(f"executable {exe}" if Path(exe) == resolved else f"executable {exe} -> {resolved}")
    if not resolved.is_file() or not any(resolved.is_relative_to(Path(prefix))
                                         for prefix in policy.allowed_locations):
        raise HostRequirementsError(f'host command outside sandbox mounts: {command}: {resolved}')
    return Path(exe)


def _check_tools(policy: HostPolicy, *, presenter=None) -> tuple[tuple[ToolObservation, ...], tuple[tuple[str, Path], ...]]:
    p = Presenter.silent() if presenter is None else presenter
    observed = []
    locations = ", ".join(policy.allowed_locations)
    p.subsection("Versioned host tools")
    p.line(f"  Required executable locations: {locations}")
    for tool in policy.tools:
        floors = f"minimum {tool.minimum}"
        if tool.uutils_minimum is not None:
            floors = f"GNU minimum {tool.minimum}; uutils minimum {tool.uutils_minimum}"
        with p.check(f"{tool.name} ({tool.command})", floors, compact=True):
            exe = _executable(tool.command, policy, **presentation_options(presenter))
            output = (_capture([str(exe), '-e', 'printf "%vd\n", $^V']) if tool.name == 'perl'
                      else _capture([str(exe), '--version']))
            banner = output.splitlines()[0] if output else ''
            p.observed(banner or "(empty version output)")
            if not banner:
                raise HostRequirementsError(f'empty version output: {tool.name}')
            minimum = (tool.uutils_minimum if tool.name == 'coreutils' and 'uutils' in banner.lower()
                       else tool.minimum)
            if tool.uutils_minimum is not None:
                p.observed(f"evaluated minimum {minimum}")
            if not _at_least(banner, minimum):
                raise HostRequirementsError(f'{tool.name} below required {minimum}: {banner}')
            observed.append(ToolObservation(tool.name, exe, banner, minimum))
            version = re.search(r"(?<![A-Za-z0-9])([0-9]+(?:\.[0-9]+)+[a-z]?)(?![A-Za-z0-9])", banner, re.I).group(1)
            family = ("uutils" if "uutils" in banner.lower() else "GNU") if tool.uutils_minimum else ""
            p.compact_observations(f"{version} {family}".strip(), f"{exe}",
                                   *([f"evaluated minimum {minimum}"] if tool.uutils_minimum else []))
    commands = []
    p.subsection("Required host commands")
    p.line(f"  Required commands: {len(policy.required_commands)}; executable under {locations}")
    with p.activity("Qualify required commands", omit_zero=True):
        for command in policy.required_commands:
            with p.check(f"Required command {command}", f"executable under {locations}", grouped=True):
                exe = _executable(command, policy, **presentation_options(presenter))
                commands.append((command, exe))
        p.observed(f"{len(commands)}/{len(policy.required_commands)} required commands available")
    return tuple(observed), tuple(commands)


def _check_shell_tools(policy: HostPolicy, *, presenter=None) -> None:
    p = Presenter.silent() if presenter is None else presenter
    shell, bash = map(Path, policy.shell)
    with p.check("Shell compatibility", f"{shell} resolves to {bash}"):
        if not bash.is_file():
            p.observed(f"{bash} missing or not a file")
            raise HostRequirementsError('/bin/sh must resolve to /bin/bash for this baseline')
        if not shell.exists():
            p.observed(f"{shell} missing or dangling")
            raise HostRequirementsError('/bin/sh must resolve to /bin/bash for this baseline')
        actual, expected = shell.resolve(), bash.resolve()
        p.observed(f"{shell} -> {actual}; {bash} -> {expected}")
        if actual != expected:
            raise HostRequirementsError('/bin/sh must resolve to /bin/bash for this baseline')
    awk, gawk = map(Path, policy.awk)
    with p.check("Awk compatibility", f"{awk} resolves to {gawk}"):
        if not awk.exists():
            p.observed(f"{awk} missing or dangling")
            raise HostRequirementsError('/usr/bin/awk must resolve to gawk')
        if not gawk.is_file():
            p.observed(f"{gawk} missing or not a file")
            raise HostRequirementsError('/usr/bin/awk must resolve to gawk')
        actual, expected = awk.resolve(), gawk.resolve()
        p.observed(f"{awk} -> {actual}; {gawk} -> {expected}")
        if actual != expected:
            raise HostRequirementsError('/usr/bin/awk must resolve to gawk')
    yacc = Path(policy.yacc)
    with p.check("Yacc compatibility", f"{yacc} available and --version succeeds"):
        if not yacc.is_file():
            raise HostRequirementsError('/usr/bin/yacc must be available')
        output = _capture([str(yacc), '--version'])
        p.observed(f"{yacc}: {output.splitlines()[0] if output else '(empty version output)'}")


def _check_native_compilers(policy: HostPolicy, *, presenter=None) -> str:
    p = Presenter.silent() if presenter is None else presenter
    with p.check("Native compiler triplet", f"C/C++ executables; GCC triplet begins {policy.machine}-"):
        gcc = str(_executable('gcc', policy, **presentation_options(presenter)))
        gxx = str(_executable('g++', policy, **presentation_options(presenter)))
        p.observed(f"GCC {gcc}; G++ {gxx}")
        if not gcc or not gxx:
            raise HostRequirementsError('native C and C++ compilers required')
        output = _capture([gcc, '-dumpmachine']).splitlines()
        machine = output[0] if output else ''
        p.observed(machine or "(empty triplet)")
        if not machine.startswith(policy.machine + '-'):
            raise HostRequirementsError(f'unsupported native GCC host triplet: {machine}')
    for compiler, suffix, source in (
        ('gcc', '.c', '#include <stdio.h>\nint main(void){puts("host-c-ok");return 0;}\n'),
        ('g++', '.cpp', '#include <iostream>\nint main(){std::cout << "host-cxx-ok";return 0;}\n'),
    ):
        expected = 'host-c-ok' if compiler == 'gcc' else 'host-cxx-ok'
        with p.check(f"{compiler} compile/run probe", f"compile native executable and emit {expected}"):
            with tempfile.TemporaryDirectory(prefix='distro-host-probe-') as tmp:
                src = Path(tmp) / ('probe' + suffix)
                out = Path(tmp) / 'probe'
                src.write_text(source)
                _capture([gcc if compiler == 'gcc' else gxx, str(src), '-o', str(out)])
                p.observed("compiler exited successfully")
                result = _capture([str(out)])
                p.observed(result or "(empty probe output)")
                if result != expected:
                    raise HostRequirementsError(f'{compiler} compiled host executable failed')
    return machine


def qualify_host(*, presenter=None) -> HostQualification:
    """Fail before workspace mutation; return actual observed capability evidence."""
    p = Presenter.silent() if presenter is None else presenter
    options = presentation_options(presenter)
    with p.check("Host policy", f"valid maintained policy: {POLICY}"):
        policy = load_host_policy()
        p.observed(f"{len(policy.tools)} versioned capabilities; {len(policy.required_commands)} required commands")
    with p.check("Platform", f"{policy.machine} {policy.system}"):
        system, machine, kernel = platform.system(), platform.machine(), platform.release()
        p.observed(f"{machine} {system}; kernel {kernel}")
        if (system, machine) != (policy.system, policy.machine):
            raise HostRequirementsError(f'construction requires {policy.machine} {policy.system} host')
    with p.check("Kernel", f"{policy.kernel_minimum} or later"):
        p.observed(kernel)
        if not _at_least(kernel, policy.kernel_minimum):
            raise HostRequirementsError(f'Linux kernel {policy.kernel_minimum} or later required')
    with p.check("Privilege", "unprivileged effective UID"):
        uid = os.geteuid()
        p.observed(f"effective UID {uid}")
        if uid == 0:
            raise HostRequirementsError('host construction must run unprivileged')
    tools, commands = _check_tools(policy, **options)
    p.subsection("Shell and tool compatibility")
    _check_shell_tools(policy, **options)
    p.subsection("Native compiler verification")
    triplet = _check_native_compilers(policy, **options)
    p.remember(f"Versioned tools: {len(tools)}/{len(policy.tools)} PASS")
    p.remember(f"Required commands: {len(commands)}/{len(policy.required_commands)} PASS")
    p.remember("Native compiler probes: 2/2 PASS")
    return HostQualification(system, machine, kernel, triplet, tools, commands)
