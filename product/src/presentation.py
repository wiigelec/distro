"""Human CLI presentation only; execution and diagnostic logs remain domain-owned."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import os
import shutil
import sys
import threading
import time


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
    redraw: bool
    depth: int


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
        self._bad = set()
        self.failure = None
        self._width = 0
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
            width, self._width = self._width, 0
            self._write(self.output, "\r" + " " * width + "\r")

    def _line(self, value, *, diagnostic=False):
        self._clear()
        stream = self.diagnostic if diagnostic else self.output
        try:
            self._write(stream, _plain(value) + "\n")
        except Exception as exc:
            self._record_failure(stream, exc)

    def _diagnose(self, value):
        self._line(value, diagnostic=True)
        if id(self.diagnostic) in self._bad and self.diagnostic is not self.output:
            self._line(value)

    def line(self, value):
        """Durable, flushed human record, serialized with active refreshes."""
        if self.enabled:
            with self._lock:
                self._line(value)

    def remember(self, fact, *, key=None):
        """Retain a domain fact for the summary and terminal-failure fallback."""
        if self.enabled:
            with self._lock:
                identity = fact if key is None else key
                if identity in self._fact_positions:
                    self._facts[self._fact_positions[identity]] = fact
                else:
                    self._fact_positions[identity] = len(self._facts)
                    self._facts.append(fact)

    def report(self, fact, *, key=None):
        """Emit and retain an established operator-relevant domain fact."""
        self.remember(fact, key=key)
        self.line(f"  {fact}")

    @contextmanager
    def subordinate(self, owner, title):
        """Nested public component calls share the current timer and summary."""
        self.subsection(owner, title)
        self._section_depth += 1
        try:
            yield
        finally:
            self._section_depth -= 1

    def start(self, component, operation, context=()):
        if not self.enabled:
            return True
        with self._lock:
            self._started = self.clock()
            prefix = "" if self.nested else "DISTRO "
            self._heading = f"{prefix}{component.upper()}: {operation}"
            self._line(f"{self._heading} — START")
            self._line("")
            self._line("===== CONTEXT =====")
            for label, value in context:
                if value is not None:
                    self._line(f"{label}: {value}")
            if self.failure:
                self._diagnose(f"{self._heading} — FAIL: terminal presentation failed "
                               f"before execution: {self.failure}")
            return self.failure is None

    def section(self, index, title, *, total=None):
        ordinal = f"{index:02d}" if total is None else f"{index:02d}/{total:02d}"
        with self._lock:
            if self._section_depth or self.nested:
                self.subsection(f"[{ordinal}] {title}")
                return
            self._section_index, self._section_total = index, total
            self.line("")
            self.line(_SEPARATOR)
            self.line(f"[{ordinal}] {title}")

    def subsection(self, owner, title=None):
        with self._lock:
            self.line("  " + _SUBSEPARATOR)
            self.line(f"  {owner}" if title is None else f"  {owner}: {title}")

    def status(self, status, label, *, seconds=None):
        suffix = "" if seconds is None else f" ({elapsed(seconds)})"
        self.line(f"  {status} {label}{suffix}")

    @contextmanager
    def check(self, label, required):
        """Report an existing check, without interpreting its result as authority."""
        with self._lock:
            self.line("")
            self.line(_SUBSEPARATOR)
            self.line(f"  Check: {label}")
            self.line(f"  Required: {required}")
        with self.activity(label):
            try:
                yield
            except Exception as exc:
                self.line(f"  Observed: failed — {exc}")
                raise

    def observed(self, value):
        self.line(f"  Observed: {value}")

    def _refresh(self):
        if not self._activities or self.failure:
            return
        activity = self._activities[-1]
        value = ("  " * (activity.depth + 1) + "RUN " + activity.label
                 + "  " + elapsed(self.clock() - activity.started))
        if self._interactive and activity.redraw:
            self._clear()
            # Leave one column free to avoid terminal autowrap. Preserve time.
            width = max(1, shutil.get_terminal_size(fallback=(80, 24)).columns - 1)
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
        # Wake at interactive cadence so a nested redrawing activity can
        # take ownership immediately, but throttle legacy append-only records.
        try:
            last = self.clock()
        except Exception as exc:
            with self._lock:
                self._record_failure(self.output, exc)
            return
        while not self._stop.wait(self.tty_interval if self._interactive
                                  else self.pipe_interval):
            with self._lock:
                try:
                    now = self.clock()
                    if (not self._interactive or (self._activities and self._interactive and
                         self._activities[-1].redraw)
                            or now - last >= self.pipe_interval):
                        self._refresh_safely()
                        last = now
                except Exception as exc:
                    self._record_failure(self.output, exc)

    @contextmanager
    def activity(self, label, *, redraw=True):
        """Time actual work, not child output. One worker for the active stack.

        redraw=False is a migration boundary for legacy code still writing
        directly to the terminal. Its enclosing RUN records are append-only.
        """
        if not self.enabled:
            yield
            return
        with self._lock:
            activity = _Activity(label, self.clock(), redraw, len(self._activities))
            self._activities.append(activity)
            owner = len(self._activities) == 1
            self._refresh_safely()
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
                self._line("  " * (activity.depth + 1) + f"{outcome} {label} "
                           f"({elapsed(self.clock() - activity.started)})")
                if self._activities:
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
                self._line(_SEPARATOR)
                self._line("===== SUMMARY =====")
            self._line(f"Operational outcome: {outcome}")
            self._line(f"Elapsed: {duration}")
            facts = tuple(facts) + tuple(self._facts)
            if outcome == "FAIL" and self._section_total is not None and self._section_index < self._section_total:
                facts += (f"NOT RUN: {self._section_total - self._section_index} later functional section(s)",)
            for fact in facts:
                self._line(fact)
            if self.failure is None:
                self._line(f"Outcome: {outcome}")
                self._line(f"{self._heading} — {outcome}")
            if self.failure is not None:
                self._diagnose(f"{self._heading} — FAIL: terminal presentation failed: "
                               f"{self.failure}; operational outcome: {outcome}; "
                               f"elapsed: {duration}")
                for fact in facts:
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
