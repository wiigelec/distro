"""Human CLI presentation only; execution and diagnostic logs remain domain-owned."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import os
import shutil
import sys
import threading
import time
import textwrap


_SEPARATOR = "#" * 69
_SUBSEPARATOR = "#" + "-" * 67 + "#"


def elapsed(seconds: float) -> str:
    hours, rest = divmod(max(0, int(seconds)), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def _plain(value: object) -> str:
    # Paths and diagnostics remain durable, with control characters visible.
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in str(value))


@dataclass
class _Activity:
    label: str
    started: float
    indent: str
    observations: list[str] | None = None


class Presenter:
    """One explicit context per invocation; nested activities share its timer.

    The caller owns the domain operation and selects its outcome. Terminal
    failure is latched separately; no observer failure unwinds domain work.
    """

    def __init__(self, *, output=None, diagnostic=None, enabled=True,
                 clock=time.monotonic, tty_interval=0.5, pipe_interval=4.0,
                 nested=False):
        self.output = sys.stdout if output is None else output
        self.diagnostic = sys.stderr if diagnostic is None else diagnostic
        self.enabled = enabled
        self.nested = nested
        self.clock = clock
        self.tty_interval = tty_interval
        self.pipe_interval = pipe_interval
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self._activities = []
        self._section_depth = 0
        self._section_index = 0
        self._section_total = None
        self._facts = []
        self._fact_positions = {}
        self._summary_keys = set()
        self._warnings = {}
        self._expanded = set()
        self._bad = set()
        self.failure = None
        self._width = 0
        self._last_blank = False
        self._last_refresh = None
        self._started = None
        self._heading = None
        self._finished = False
        self._interactive = False
        if enabled:
            try:
                self._interactive = not nested and self.output.isatty()
            except Exception as exc:
                self._record_failure(self.output, exc)

    @classmethod
    def silent(cls):
        return cls(enabled=False)

    def _record_failure(self, stream, exc):
        self._bad.add(id(stream))
        if self.failure is None:
            self.failure = f"{type(exc).__name__}: {exc}"
        self._stop.set()
        self._width = 0

    def _write(self, stream, value):
        if not self.enabled or id(stream) in self._bad:
            return
        try:
            count = stream.write(value)
            if count is not None and count != len(value):
                raise OSError("short terminal write")
            stream.flush()
        except Exception as exc:
            self._record_failure(stream, exc)

    def _clear(self):
        if self._width:
            self._width = 0
            self._write(self.output, "\r\x1b[2K")

    def _line(self, value, *, diagnostic=False):
        self._clear()
        stream = self.diagnostic if diagnostic else self.output
        try:
            rendered = _plain(value)
            self._write(stream, rendered + "\n")
            if stream is self.output:
                self._last_blank = not rendered.strip()
        except Exception as exc:
            self._record_failure(stream, exc)

    def _diagnose(self, value):
        self._line(value, diagnostic=True)
        if id(self.diagnostic) in self._bad and self.diagnostic is not self.output:
            self._line(value)

    def _indent(self):
        return "  " * (self._section_depth + 1)

    def _rule(self, rule):
        # All separators have identical spacing and begin in column one.
        if not self._last_blank:
            self._line("")
        self._line(rule)

    def line(self, value):
        """Durable record; supplied indentation is relative to functional scope."""
        if self.enabled:
            with self._lock:
                try:
                    self._flush_observations()
                    value = str(value)
                    stripped = value.strip()
                    if stripped in (_SEPARATOR, _SUBSEPARATOR):
                        self._rule(stripped)
                    elif not stripped:
                        if not self._last_blank:
                            self._line("")
                    else:
                        relative = len(value) - len(value.lstrip(" "))
                        self._line(self._indent() + " " * max(0, relative - 2)
                                   + value.lstrip(" "))
                except Exception as exc:
                    self._record_failure(self.output, exc)

    def remember(self, fact, *, key=None, summary=True):
        """Retain a domain fact for the summary and terminal-failure fallback."""
        if self.enabled:
            with self._lock:
                identity = fact if key is None else key
                if summary:
                    self._summary_keys.add(identity)
                else:
                    self._summary_keys.discard(identity)
                if identity in self._fact_positions:
                    self._facts[self._fact_positions[identity]] = fact
                else:
                    self._fact_positions[identity] = len(self._facts)
                    self._facts.append(fact)

    def report(self, fact, *, key=None, summary=True):
        """Emit and retain an established operator-relevant domain fact."""
        self.remember(fact, key=key, summary=summary)
        self.line(f"  {fact}")

    def warning(self, label, *, key):
        """A domain-identified warning, once live and once in the summary."""
        if self.enabled:
            with self._lock:
                if key not in self._warnings:
                    self._warnings[key] = label
                    self.status("WARN", label)

    def first_detail(self, key):
        """Choose whether to repeat an already displayed collection of facts."""
        if not self.enabled:
            return False
        with self._lock:
            first = key not in self._expanded
            self._expanded.add(key)
            return first

    @property
    def in_subordinate(self):
        return self.nested or bool(self._section_depth)

    def is_top_level(self, component, operation):
        return (not self.nested and not self._section_depth
                and self._heading == f"DISTRO {component.upper()}: {operation}")

    @contextmanager
    def subordinate(self, owner, title=None):
        """A functional operation or nested component, not a call-stack level."""
        with self._lock:
            self.subsection(owner, title)
            self._section_depth += 1
        try:
            yield
        finally:
            with self._lock:
                self._section_depth -= 1

    def start(self, component, operation, context=()):
        if not self.enabled:
            return True
        with self._lock:
            self._started = self.clock()
            prefix = "" if self.nested else "DISTRO "
            self._heading = f"{prefix}{component.upper()}: {operation}"
            self._line(f"{self._heading} — START")
            supplied = [(label, value) for label, value in context if value is not None]
            if supplied:
                self._line("")
                self._line("===== CONTEXT =====")
                for label, value in supplied:
                    self._line(f"{label}: {value}")
            if self.failure:
                self._diagnose(f"{self._heading} — FAIL: terminal presentation failed "
                               f"before execution: {self.failure}")
            return self.failure is None

    def section(self, index, title, *, total=None):
        ordinal = f"{index:02d}" if total is None else f"{index:02d}/{total:02d}"
        with self._lock:
            if self._section_depth or self.nested:
                self.line(f"[{ordinal}] {title}")
                return
            self._section_index, self._section_total = index, total
            self._rule(_SEPARATOR)
            self._line(f"[{ordinal}] {title}")

    def subsection(self, owner, title=None):
        with self._lock:
            if self._section_depth == 0 and not self.nested:
                self._rule(_SUBSEPARATOR)
            elif not self._last_blank:
                self._line("")
            self._line(self._indent() + (str(owner) if title is None else f"{owner}: {title}"))

    def status(self, status, label, *, seconds=None):
        suffix = "" if seconds is None else f" ({elapsed(seconds)})"
        self.line(f"  {status} {label}{suffix}")

    def _flush_observations(self):
        if self._activities and self._activities[-1].observations:
            parent = self._activities[-1]
            self._detail("Observed: ", "; ".join(parent.observations), indent=parent.indent)
            parent.observations.clear()

    def _detail(self, prefix, value, *, indent=None):
        """Wrap between words only; paths and digests remain copyable."""
        indent = self._indent() if indent is None else indent
        try:
            value = _plain(value)
            width = 100
            if self._interactive:
                try:
                    columns = os.get_terminal_size(self.output.fileno()).columns
                except (AttributeError, OSError, ValueError):
                    columns = 0
                if columns > 0:
                    width = max(40, min(width, columns - 1))
            for line in textwrap.wrap(value, width=width, initial_indent=indent + _plain(prefix),
                                      subsequent_indent=indent + "  ",
                                      break_long_words=False, break_on_hyphens=False,
                                      replace_whitespace=False, drop_whitespace=True) or [indent + prefix]:
                self._line(line)
        except Exception as exc:
            self._record_failure(self.output, exc)

    @contextmanager
    def check(self, label, required, *, detail=True, grouped=False, compact=False):
        """Announce criteria before evaluation; group observations at completion."""
        if self.enabled and detail and not grouped and not compact:
            with self._lock:
                self._flush_observations()
                self._detail(f"Check: {label} | Required: ", required)
        with self.activity(label, announced=True, check=True, progress_only=not detail):
            try:
                yield
                if compact and detail:
                    self.observed(f"Required: {required}")
            except (Exception, KeyboardInterrupt) as exc:
                if (not detail or grouped or compact) and self.enabled:
                    with self._lock:
                        self._detail(f"Check: {label} | Required: ", required)
                self.observed(f"failed — {exc}")
                raise

    def compact_observations(self, *values):
        """Replace successful check display, never domain evidence."""
        if self.enabled:
            with self._lock:
                if self._activities and self._activities[-1].observations is not None:
                    self._activities[-1].observations[:] = [str(v) for v in values]

    def observed(self, value):
        if self.enabled:
            with self._lock:
                try:
                    if self._activities and self._activities[-1].observations is not None:
                        self._activities[-1].observations.append(str(value))
                    else:
                        self._detail("Observed: ", value)
                except Exception as exc:
                    self._record_failure(self.output, exc)

    def _refresh(self):
        if not self._activities or self.failure:
            return
        activity = self._activities[-1]
        now = self.clock()
        value = (activity.indent + "RUN " + activity.label
                 + "  " + elapsed(now - activity.started))
        self._last_refresh = now
        if self._interactive:
            self._clear()
            # Leave one column free to avoid terminal autowrap. Preserve time.
            try:
                columns = os.get_terminal_size(self.output.fileno()).columns
            except (AttributeError, OSError, ValueError):
                columns = 0
            if columns <= 0:
                columns = shutil.get_terminal_size(fallback=(80, 24)).columns
            width = max(1, columns - 1)
            value = _plain(value)
            if len(value) > width:
                timer = elapsed(self.clock() - activity.started)
                value = (value[:max(0, width - len(timer) - 3)] + "... " + timer)[-width:]
            self._write(self.output, "\r" + value)
            if not self.failure:
                self._width = len(value)
        else:
            self._line(value)

    def _refresh_safely(self):
        try:
            self._refresh()
        except Exception as exc:
            # A renderer failure need not imply that the physical sink broke.
            # Disable the human output renderer but preserve diagnostic routing.
            self._clear()
            self._record_failure(self.output, exc)

    def _tick(self):
        # Interactive refreshes never append lines. Redirected heartbeats
        # are spaced from the last actual RUN, including a new child activity.
        interval = self.tty_interval if self._interactive else min(self.tty_interval, self.pipe_interval)
        while not self._stop.wait(interval):
            with self._lock:
                try:
                    now = self.clock()
                    if (self._interactive or self._last_refresh is None
                            or now - self._last_refresh >= self.pipe_interval):
                        self._refresh_safely()
                except Exception as exc:
                    self._record_failure(self.output, exc)

    @contextmanager
    def activity(self, label, *, redraw=True, announced=False, check=False, progress_only=False, omit_zero=False):
        """Time actual work, not child output. One worker for the active stack.

        Display indentation follows functional scope, not activity nesting.
        The legacy redraw argument is retained for callers; interactive mode
        always redraws the one active line.
        """
        if not self.enabled:
            yield
            return
        with self._lock:
            self._flush_observations()
            activity = _Activity(label, self.clock(), self._indent(), [] if check else None)
            self._activities.append(activity)
            owner = len(self._activities) == 1
            if self.nested:
                if not announced and not progress_only:
                    self._line(activity.indent + "Activity: " + label)
            elif self._interactive or not (announced or progress_only):
                self._refresh_safely()
            elif self._last_refresh is None:
                self._last_refresh = activity.started
            if owner and not self.failure and not self.nested:
                try:
                    self._stop.clear()
                    self._thread = threading.Thread(target=self._tick, daemon=True,
                                                    name="distro-presentation")
                    self._thread.start()
                except Exception as exc:
                    self._thread = None
                    self._record_failure(self.output, exc)
        outcome = "FAIL"
        try:
            yield
            outcome = "PASS"
        finally:
            # Stop and join outside the lock; the worker may be acquiring it.
            if owner:
                self._stop.set()
                if self._thread is not None:
                    self._thread.join()
                    self._thread = None
            with self._lock:
                self._activities.pop()
                seconds = self.clock() - activity.started
                if not progress_only or outcome != "PASS":
                    duration = f" ({elapsed(seconds)})" if seconds >= 1 or not (check or omit_zero) else ""
                    if activity.observations:
                        self._detail(f"{outcome} {label}{duration} | Observed: ",
                                     "; ".join(activity.observations), indent=activity.indent)
                    else:
                        self._line(activity.indent + f"{outcome} {label}{duration}")
                if self._activities and self._interactive:
                    self._refresh_safely()

    def finish(self, outcome, *, error=None, facts=()):
        """Close at CLI boundary; return existing operator success/failure code."""
        if not self.enabled:
            return 0 if outcome == "PASS" else 1
        with self._lock:
            if self._finished:
                return 0 if outcome == "PASS" and not self.failure else 1
            self._finished = True
            if error is not None:
                self._diagnose(error)
            duration = elapsed(self.clock() - self._started)
            if not self.nested:
                self._rule(_SEPARATOR)
                self._line("===== SUMMARY =====")
            if not self.nested:
                self._line(f"Elapsed: {duration}")
            supplied = tuple(facts)
            # Full retained facts remain available on domain/terminal failure;
            # normal summaries include only caller-selected material results.
            summary_facts = tuple(self._facts[position] for key, position in self._fact_positions.items()
                                  if key in self._summary_keys)
            facts = supplied + (tuple(self._facts) if outcome != "PASS" else summary_facts)
            warnings = tuple(f"WARN {value}" for value in self._warnings.values())
            facts = warnings + facts
            if outcome == "FAIL" and self._section_total is not None and self._section_index < self._section_total:
                facts += (f"NOT RUN: {self._section_total - self._section_index} later functional section(s)",)
            for fact in facts:
                self._line(fact)
            if self.failure is None:
                if self.nested:
                    self._line(f"{self._heading} — {outcome} ({duration})")
                else:
                    self._line(f"Outcome: {outcome}")
                    self._line(f"{self._heading} — {outcome}")
            if self.failure is not None:
                self._diagnose(f"{self._heading} — FAIL: terminal presentation failed: "
                               f"{self.failure}; operational outcome: {outcome}; "
                               f"elapsed: {duration}")
                for fact in dict.fromkeys((*supplied, *self._facts, *warnings, *facts)):
                    self._diagnose(fact)
                return 1
            return 0 if outcome == "PASS" else 1

    def cli_exit(self, code):
        """Only the real process entry point may seal failed standard sinks.

        CPython otherwise retries a failed buffered flush at shutdown and may
        replace the chosen exit status with 120. Domain work is already over.
        """
        for stream in (self.output, self.diagnostic):
            if id(stream) not in self._bad or stream not in (sys.stdout, sys.stderr):
                continue
            try:
                with open(os.devnull, "wb") as discard:
                    os.dup2(discard.fileno(), stream.fileno())
            except (OSError, ValueError, AttributeError):
                pass
        return code


def presentation_options(presenter):
    """Pass explicit contexts only; preserve legacy non-CLI call shape."""
    return {} if presenter is None else {"presenter": presenter}
