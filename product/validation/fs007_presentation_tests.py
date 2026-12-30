"""Required focused tests for shared presentation and CLI responsiveness."""
from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import threading
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

PRODUCT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PRODUCT / "src"))
from presentation import Presenter, elapsed
from build import cli as build
from manage import cli as manage


class Stream(io.StringIO):
    def __init__(self, *, tty=False):
        super().__init__()
        self.tty = tty
        self.fail_write = False
        self.fail_flush = False
        self.attempts = 0

    def isatty(self):
        return self.tty

    def write(self, value):
        self.attempts += 1
        if self.fail_write:
            raise BrokenPipeError("injected write failure")
        return super().write(value)

    def flush(self):
        if self.fail_flush:
            raise OSError("injected flush failure")
        return super().flush()


class PresenterTests(unittest.TestCase):
    def make(self, *, tty=False, clock=time.monotonic):
        out, err = Stream(tty=tty), Stream()
        p = Presenter(output=out, diagnostic=err, clock=clock,
                      tty_interval=0.02, pipe_interval=0.04)
        return p, out, err

    def test_compact_checks_announce_criteria_and_retain_failure(self):
        p, out, err = self.make()
        self.assertTrue(p.start("Build", "checks"))
        with p.activity("qualify"):
            with p.check("outer check", "outer criterion"):
                p.observed("outer observation")
                with p.check("nested check", "nested criterion"):
                    p.observed("nested observation")
            with self.assertRaisesRegex(RuntimeError, "fixture failure"):
                with p.check("failed check", "failure criterion"):
                    raise RuntimeError("fixture failure")
        self.assertEqual(p.finish("FAIL"), 1)
        transcript = out.getvalue()
        separator = "#" + "-" * 67 + "#"
        for label, criterion in (("outer check", "outer criterion"),
                                 ("nested check", "nested criterion"),
                                 ("failed check", "failure criterion")):
            self.assertIn(f"  Check: {label} | Required: {criterion}\n",
                          transcript)
        self.assertEqual(transcript.count(separator), 0)
        self.assertIn("Observed: failed", transcript)
        self.assertIn("PASS nested check", transcript)
        self.assertIn("FAIL failed check", transcript)

    def test_opt_in_compact_check_and_failure(self):
        p, out, _ = self.make(clock=lambda: 0)
        p.start("Build", "compact")
        with p.check("quick", "minimum 1.0", compact=True):
            p.observed("long banner 2.0")
            p.compact_observations("2.0")
        with self.assertRaises(RuntimeError):
            with p.check("bad", "minimum 1.0", compact=True):
                p.observed("full bad banner")
                raise RuntimeError("below minimum")
        with p.activity("short", omit_zero=True):
            pass
        text = out.getvalue()
        self.assertIn("PASS quick | Observed: 2.0; Required: minimum 1.0", text)
        self.assertNotIn("Check: quick", text)
        self.assertIn("Check: bad | Required: minimum 1.0", text)
        self.assertIn("full bad banner", text)
        self.assertIn("PASS short\n", text)

    def test_summary_aggregates_success_and_preserves_failure_fallback(self):
        for outcome in ("PASS", "FAIL"):
            with self.subTest(outcome=outcome):
                p, out, err = self.make(clock=lambda: 0)
                p.start("Build", "fixture")
                p.report("Individual artifact: /fixture/one", summary=False)
                p.report("Collection: /fixture", key="collection")
                p.warning("authorized exception: source 1", key=("source", "exception"))
                p.warning("repeated verification: source 1", key=("source", "exception"))
                p.finish(outcome)
                body, summary = out.getvalue().split("===== SUMMARY =====")
                self.assertIn("Individual artifact", body)
                self.assertEqual("Individual artifact" in summary, outcome == "FAIL")
                self.assertIn("Collection: /fixture", summary)
                self.assertEqual(body.count("WARN authorized exception"), 1)
                self.assertEqual(summary.count("WARN authorized exception"), 1)
                self.assertNotIn("repeated verification", out.getvalue())

    def test_grouped_recheck_reports_failure_and_keeps_long_token(self):
        p, out, _ = self.make(clock=lambda: 0)
        p.start("Build", "fixture")
        self.assertTrue(p.first_detail("same collection"))
        self.assertFalse(p.first_detail("same collection"))
        with p.activity("Repeated verification"):
            with p.check("record one", "exact digest", detail=False):
                p.observed("accepted")
            with self.assertRaises(ValueError):
                with p.check("record two", "exact digest", detail=False):
                    p.observed("actual SHA-256 " + "a" * 64)
                    raise ValueError("digest mismatch")
        self.assertNotIn("PASS record one", out.getvalue())
        self.assertIn("FAIL record two", out.getvalue())
        self.assertIn("a" * 64, out.getvalue())
        self.assertIn("digest mismatch", out.getvalue())

    def test_functional_indentation_and_all_separator_boundaries(self):
        p, out, err = self.make(clock=lambda: 0)
        p.start("Build", "fixture")
        p.section(1, "CONSTRUCTION", total=1)
        with p.activity("outer"):
            with p.subordinate("[01/01] package"):
                with p.activity("construction"):
                    p.observed("package observation")
                    with p.activity("internal helper"):
                        p.report("Package artifact: /fixture/package")
                    with p.subordinate("Manage", "publish"):
                        p.section(1, "PUBLICATION")
                        with p.check("candidate", "exact identity"):
                            p.observed("candidate observation")
                        p.line("    additional observation")
                        # Forwarded child separators and whitespace use the
                        # same rule; no trailing spaces on an empty line.
                        p.line("    ")
                        p.line("    " + "#" * 69)
                        p.line("  Retained child result")
            p.observed("collection result")
        p.finish("PASS")
        lines = out.getvalue().splitlines()
        for i, line in enumerate(lines):
            if line.strip() in ("#" * 69, "#" + "-" * 67 + "#"):
                self.assertEqual(line, line.strip())
                self.assertEqual(lines[i-1], "")
                self.assertNotEqual(lines[i-2], "")
        for record in ("    Observed: package observation",
                       "    Package artifact: /fixture/package",
                       "    PASS internal helper (00:00:00)",
                       "      Check: candidate | Required: exact identity",
                       "      PASS candidate | Observed: candidate observation",
                       "        additional observation",
                       "  Observed: collection result"):
            self.assertIn(record, lines)

    def test_interactive_refresh_never_appends_run_record(self):
        out, err = Stream(tty=True), Stream()
        p = Presenter(output=out, diagnostic=err, tty_interval=60)
        p.start("Build", "fixture")
        with p.activity("outer"):
            worker = p._thread
            with p.subordinate("Manage", "publish"):
                with p.activity("inner", redraw=False):
                    self.assertIs(p._thread, worker)
                    p._refresh()
                    p.observed("verified")
                    p._refresh()
            p._refresh()
        p.finish("PASS")
        transcript = out.getvalue()
        self.assertIn("\r    RUN inner", transcript)
        self.assertIn("\r  RUN outer", transcript)
        for row in transcript.split("\n"):
            # The visible final state of each completed row is the content
            # after the last carriage return (erase-line is a TTY control).
            visible = row.split("\r")[-1].removeprefix("\x1b[2K")
            self.assertFalse(visible.lstrip().startswith("RUN "))
        self.assertIn("    PASS inner", transcript)
        self.assertFalse(worker.is_alive())

    def test_redirected_parent_does_not_repeat_immediately_on_child_exit(self):
        now = [0]
        out, err = Stream(), Stream()
        p = Presenter(output=out, diagnostic=err, clock=lambda: now[0],
                      tty_interval=60, pipe_interval=60)
        p.start("Build", "fixture")
        with p.activity("outer"):
            with p.activity("inner"):
                now[0] = 1
            self.assertEqual(out.getvalue().count("RUN outer"), 1)
            # A real periodic heartbeat can resume the parent later.
            p._refresh()
            self.assertEqual(out.getvalue().count("RUN outer"), 2)
        p.finish("PASS")
        self.assertNotIn("\r", out.getvalue())
        self.assertNotIn("\x1b", out.getvalue())

    def test_nested_elapsed_and_single_owner(self):
        now = [0]
        p, out, err = self.make(tty=True, clock=lambda: now[0])
        self.assertTrue(p.start("Build", "fixture", [("Workspace", "/fixture")]))
        p.section(1, "OUTER", total=None)
        with p.activity("outer"):
            worker = p._thread
            now[0] = 2
            p.subsection("Manage", "verification")
            with p.activity("inner"):
                self.assertIs(p._thread, worker)
                now[0] = 5
                p.line("Artifact: /fixture/a")
            now[0] = 6
        self.assertFalse(worker.is_alive())
        self.assertEqual(p.finish("PASS"), 0)
        transcript = out.getvalue()
        self.assertIn("[01] OUTER", transcript)
        self.assertIn("PASS inner (00:00:03)", transcript)
        self.assertIn("PASS outer (00:00:06)", transcript)
        self.assertIn("Elapsed: 00:00:06", transcript)
        self.assertIn("Artifact: /fixture/a\n", transcript)
        self.assertEqual(transcript.count("===== SUMMARY ====="), 1)
        self.assertTrue(transcript.endswith("DISTRO BUILD: fixture — PASS\n"))
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(elapsed(360005), "100:00:05")

    def test_silent_and_failure(self):
        out, err = Stream(), Stream()
        p = Presenter(output=out, diagnostic=err, enabled=False)
        p.start("Build", "silent")
        with self.assertRaisesRegex(RuntimeError, "domain"):
            with p.activity("work"):
                raise RuntimeError("domain")
        self.assertEqual(p.finish("FAIL"), 1)
        self.assertIsNone(p.failure)
        self.assertIsNone(p._thread)
        self.assertEqual(out.getvalue() + err.getvalue(), "")

    def test_interrupt_stops_worker(self):
        p, out, _ = self.make(tty=True)
        p.start("Build", "interrupt")
        with self.assertRaises(KeyboardInterrupt):
            with p.activity("work"):
                worker = p._thread
                raise KeyboardInterrupt
        self.assertFalse(worker.is_alive())
        p.finish("FAIL")
        self.assertIn("FAIL work", out.getvalue())
        self.assertTrue(out.getvalue().endswith("— FAIL\n"))

    def test_initial_write_and_flush_fail_before_domain(self):
        for failure in ("fail_write", "fail_flush"):
            with self.subTest(failure=failure):
                p, out, err = self.make()
                setattr(out, failure, True)
                with patch.object(build, "run_stage") as run:
                    status = build.main(["cross-toolchain", "--root", "/work"], presenter=p)
                self.assertEqual(status, 1)
                run.assert_not_called()
                self.assertEqual(out.attempts, 1)
                self.assertIn("before execution", err.getvalue())

    def test_terminal_loss_does_not_unwind_domain_or_change_facts(self):
        for failure in ("fail_write", "fail_flush"):
            with self.subTest(failure=failure):
                p, out, err = self.make()
                events = []
                def publish(*args, presenter=None):
                    events.append("promote")
                    setattr(out, failure, True)
                    p.line("after promotion")
                    attempts = out.attempts
                    p.line("no retry")
                    self.assertEqual(out.attempts, attempts)
                    events.append("cleanup")
                    presenter.report("Published: /published/a.tar.xz")
                    return Path("/published/a.tar.xz")
                with patch.object(manage, "publish", side_effect=publish):
                    status = manage.main(["publish", "--package", "a", "--repo", "/r",
                                          "--build", "/b"], presenter=p)
                self.assertEqual(status, 1)
                self.assertEqual(events, ["promote", "cleanup"])
                self.assertIn("operational outcome: PASS", err.getvalue())
                self.assertIn("Published: /published/a.tar.xz", err.getvalue())
                self.assertIsNone(p._thread)

    def test_renderer_failure_in_worker_does_not_unwind(self):
        p, out, err = self.make(tty=True)
        p.start("Manage", "fixture")
        with p.activity("work"):
            worker = p._thread
            with patch.object(p, "_refresh", side_effect=RuntimeError("renderer")):
                self.assertTrue(p._stop.wait(2))
            self.assertTrue(p.failure)
            # A real domain error remains the independent result.
        self.assertFalse(worker.is_alive())
        self.assertEqual(p.finish("FAIL", error="FAIL domain: integrity"), 1)
        self.assertIn("operational outcome: FAIL", err.getvalue())
        self.assertIn("FAIL domain: integrity", err.getvalue())
        self.assertIn("renderer", err.getvalue())

    def test_diagnostic_sink_failure_falls_back_to_stdout(self):
        p, out, err = self.make()
        p.start("Manage", "fixture")
        err.fail_write = True
        self.assertEqual(p.finish("FAIL", error="FAIL domain"), 1)
        self.assertIn("FAIL domain", out.getvalue())
        self.assertIn("terminal presentation failed", out.getvalue())


class NestedSubprocessTests(unittest.TestCase):
    def test_real_child_drains_after_parent_terminal_failure(self):
        from build.native_closure import _run_manage
        with TemporaryDirectory() as tmp:
            script = Path(tmp) / "child.py"
            marker = Path(tmp) / "completed"
            script.write_text(
                "import os, pathlib, sys\n"
                "assert os.environ['DISTRO_NESTED_PRESENTATION'] == '1'\n"
                "print('fixture-begin', flush=True)\n"
                "for _ in range(2000): print('x' * 512)\n"
                "pathlib.Path(sys.argv[1]).write_text('completed')\n"
                "sys.exit(int(sys.argv[2]))\n")
            out, err = Stream(), Stream()
            p = Presenter(output=out, diagnostic=err, tty_interval=.02, pipe_interval=.04)
            p.start("Build", "nested fixture")
            original_line = p.line
            def lose_terminal(record):
                if "fixture-begin" in record:
                    out.fail_write = True
                original_line(record)
            with patch.object(p, "line", side_effect=lose_terminal):
                with p.activity("outer"):
                    _run_manage(script, str(marker), "0", presenter=p)
            self.assertEqual(marker.read_text(), "completed")
            self.assertEqual(p.finish("PASS"), 1)
            self.assertIn("operational outcome: PASS", err.getvalue())
            self.assertIsNone(p._thread)
            p = Presenter.silent()
            with self.assertRaises(subprocess.CalledProcessError) as failure:
                _run_manage(script, str(marker), "7", presenter=p)
            self.assertEqual(failure.exception.returncode, 7)

    def test_nested_cli_context_has_no_independent_refresh(self):
        out, err = Stream(tty=True), Stream()
        p = Presenter(output=out, diagnostic=err, nested=True)
        p.start("Manage", "install")
        with p.activity("installation"):
            self.assertIsNone(p._thread)
        self.assertEqual(p.finish("PASS"), 0)
        self.assertIn("MANAGE: install — START", out.getvalue())
        self.assertNotIn("===== SUMMARY =====", out.getvalue())
        self.assertNotIn("\r", out.getvalue())
        self.assertIn("Activity: installation", out.getvalue())
        self.assertNotIn("RUN installation", out.getvalue())


class DispatchTests(unittest.TestCase):
    def test_all_maintained_forms(self):
        P = Path
        cases = [
            (build, ["cross-toolchain", "--root", "/w"], "run_stage", (P("/w"),), {"certificates": None}, P("/archive")),
            (build, ["cross-chroot", "--root", "/w", "--cross-toolchain", "/in"], "prepare_stage", (P("/w"), P("/in")), {}, P("/archive")),
            (build, ["distro-buildroot", "--root", "/w", "--cross-chroot", "/in", "--publish", "/out"], "run_package_production", (P("/w"), P("/in"), P("/out")), {}, None),
            (build, ["--package", "a", "--root", "/w", "--repo", "/r", "--publish", "/out"], "build_package", ("a", P("/w"), P("/r"), P("/out")), {}, None),
            (manage, ["create", "--package", "a", "--build", "/w"], "create", ("a", P("/w")), {}, P("/a")),
            (manage, ["publish", "--package", "a", "--build", "/w", "--repo", "/r"], "publish", ("a", P("/r"), P("/w")), {}, P("/a")),
            (manage, ["verify", "--artifact", "/a"], "verify", (P("/a"),), {}, {"identity": {"name":"a","version":"1","architecture":"x","revision":1}}),
            (manage, ["verify-repo", "--repo", "/r"], "verify_repository", (P("/r"),), {}, {"packages":[]}),
            (manage, ["install", "--root", "/w", "--repo", "/r", "--package", "a"], "install_package", (P("/r"), P("/w"), "a"), {}, P("/w")),
            (manage, ["verify-installed", "--root", "/w", "--repo", "/r", "--package", "a"], "verify_installed_package", (P("/w"), P("/r"), "a"), {}, type("Result", (), {"identities":[]})()),
        ]
        for cli, argv, method, args, kwargs, result in cases:
            with self.subTest(argv=argv):
                out, err = Stream(), Stream()
                presenter = Presenter(output=out, diagnostic=err)
                def invoke(*args, **options):
                    # Observe the identifying record at the actual dispatch
                    # boundary, not just in the completed transcript.
                    heading = "BUILD" if cli is build else "MANAGE"
                    self.assertTrue(out.getvalue().startswith(f"DISTRO {heading}: "))
                    self.assertIn(" — START\n", out.getvalue())
                    return result
                with patch.object(cli, method, side_effect=invoke) as call:
                    status = cli.main(argv, presenter=presenter)
                self.assertEqual(status, 0)
                if cli is build or method != "verify":
                    kwargs["presenter"] = presenter
                call.assert_called_once_with(*args, **kwargs)
                self.assertIn(" — START\n", out.getvalue())
                self.assertIn("Outcome: PASS", out.getvalue())
                self.assertEqual(err.getvalue(), "")
        out, err = Stream(), Stream()
        with patch.object(build.sys, "platform", "linux"), patch.object(build, "qualify_host") as qualify, \
                patch.object(build, "preflight_bootstrap") as preflight, patch.object(build, "probe_bubblewrap") as probe, \
                patch.object(build, "run_stage") as run:
            presenter = Presenter(output=out, diagnostic=err)
            self.assertEqual(build.main(["cross-toolchain", "--check-host"], presenter=presenter), 0)
            qualify.assert_called_once_with(presenter=presenter)
            preflight.assert_called_once_with(qualify.return_value.capabilities, presenter=presenter)
            probe.assert_called_once_with(qualify.return_value, presenter=presenter)
            run.assert_not_called()
        self.assertIn("HOST QUALIFICATION", out.getvalue())

    def test_explicit_selections_and_argument_errors(self):
        argv = ["--package", "a", "--root", "/w", "--repo", "/r", "--publish", "/out",
                "--source-catalog", "/s"]
        out, err = Stream(), Stream()
        p = Presenter(output=out, diagnostic=err)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as failure:
            build.main(argv, presenter=p)
        self.assertEqual(failure.exception.code, 2)
        self.assertEqual(out.getvalue(), "")
        with patch.object(build, "build_package") as run:
            self.assertEqual(build.main(argv + ["--operations", "/o"], presenter=p), 0)
            run.assert_called_once_with("a", Path("/w"), Path("/r"), Path("/out"),
                                        source_catalog=Path("/s"), operations=Path("/o"), presenter=p)

    def test_direct_entries_leave_no_bytecode(self):
        # Do not use -B or inherit a suppression setting here. A disposable
        # copy protects the canonical read-only validation run if this fails.
        with TemporaryDirectory(prefix="fs007-entry-") as tmp:
            isolated = Path(tmp) / "product"
            shutil.copytree(PRODUCT / "src", isolated / "src",
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
            (isolated / "scripts").mkdir()
            env = os.environ.copy()
            for key in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX",
                        "PYTHONPATH", "DISTRO_NESTED_PRESENTATION"):
                env.pop(key, None)
            for script, args in (
                ("build", ["cross-chroot", "--root", str(isolated / "missing"),
                           "--cross-toolchain", str(isolated / "missing.tar.xz")]),
                ("manage", ["verify", "--artifact", str(isolated / "missing.tar.xz")]),
            ):
                entry = isolated / "scripts" / script
                shutil.copy2(PRODUCT / "scripts" / script, entry)
                for argv, expected in ((["--help"], 0), (args, 1)):
                    with self.subTest(script=script, args=argv):
                        result = subprocess.run([sys.executable, str(entry), *argv],
                                                cwd=isolated, env=env,
                                                capture_output=True, timeout=10)
                        self.assertEqual(result.returncode, expected, result.stderr)
                        self.assertFalse(list(isolated.rglob("__pycache__")))
                        self.assertFalse(list(isolated.rglob("*.pyc")))
                        self.assertFalse(list(isolated.rglob("*.pyo")))

    def test_real_entry_help_invalid_and_closed_pipe(self):
        for script in ("build", "manage"):
            for args, expected in [(["--help"], 0), (["--unknown"], 2)]:
                result = subprocess.run([sys.executable, "-B", str(PRODUCT / "scripts" / script), *args],
                                        capture_output=True, timeout=10)
                self.assertEqual(result.returncode, expected)
                self.assertNotIn(b"===== SUMMARY =====", result.stdout)
                self.assertIn(b"usage:", result.stdout if expected == 0 else result.stderr)
        # Close the reader before launching a valid invocation. No domain import
        # or write should be needed, and CPython must preserve exit status 1.
        read, write = os.pipe()
        os.close(read)
        try:
            proc = subprocess.Popen([sys.executable, "-B", str(PRODUCT / "scripts" / "manage"),
                                     "verify", "--artifact", "/unused"],
                                    stdout=write, stderr=subprocess.PIPE)
        finally:
            os.close(write)
        _, errors = proc.communicate(timeout=10)
        self.assertEqual(proc.returncode, 1)
        self.assertIn(b"before execution", errors)


class LiveTests(unittest.TestCase):
    def test_pipe_flush_before_blocked_cli_and_live_heartbeat(self):
        code = f"""
import sys
sys.path.insert(0, {str(PRODUCT / 'src')!r})
from build import cli
from presentation import Presenter
def blocked(*args, **kwargs):
    sys.stdin.read(1)
cli.run_stage = blocked
raise SystemExit(cli.main(['cross-toolchain','--root','/work'], presenter=Presenter()))
"""
        start = time.monotonic()
        with subprocess.Popen([sys.executable, "-B", "-c", code],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as proc:
            records = queue.Queue()
            def reader():
                for line in proc.stdout:
                    records.put((time.monotonic(), line))
            worker = threading.Thread(target=reader, daemon=True)
            worker.start()
            try:
                when, first = records.get(timeout=1)
                self.assertLessEqual(when - start, 1)
                self.assertIn(b"DISTRO BUILD: cross-toolchain", first)
                self.assertIn(b"START", first)
                self.assertIsNone(proc.poll())
                runs = []
                while len(runs) < 2:
                    when, line = records.get(timeout=5)
                    self.assertNotIn(b"\r", line)
                    if b"RUN cross-toolchain" in line:
                        runs.append(when)
                self.assertLessEqual(runs[1] - runs[0], 5)
                self.assertIsNone(proc.poll())
                proc.stdin.write(b"x")
                proc.stdin.flush()
                self.assertEqual(proc.wait(timeout=5), 0)
                worker.join(2)
                self.assertFalse(worker.is_alive())
                residual = b"".join(line for _, line in list(records.queue))
                self.assertIn(b"Outcome: PASS", residual)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                worker.join(2)

    @unittest.skipUnless(os.name == "posix", "PTY requires POSIX")
    def test_real_pty_refresh_and_completed_line(self):
        try:
            import pty
            import select
            master, slave = pty.openpty()
        except (ImportError, OSError) as exc:
            self.skipTest(f"PTY unavailable: {exc}")
        code = f"""
import sys, time
sys.path.insert(0, {str(PRODUCT / 'src')!r})
from presentation import Presenter
from manage import cli
def blocked(*args, **kwargs):
    sys.stdin.read(1)
    return '/artifact'
cli.create = blocked
raise SystemExit(cli.main(['create','--package','fixture','--build','/work'], presenter=Presenter()))
"""
        try:
            with subprocess.Popen([sys.executable, "-B", "-c", code],
                                  stdin=subprocess.PIPE, stdout=slave, stderr=slave) as proc:
                os.close(slave)
                slave = None
                data = b""
                deadline = time.monotonic() + 3
                try:
                    arrivals = []
                    timers = []
                    pattern = rb"\r  RUN create  (\d+:\d{2}:\d{2})"
                    while len(arrivals) < 3:
                        remaining = deadline - time.monotonic()
                        self.assertGreater(remaining, 0)
                        ready, _, _ = select.select([master], [], [], remaining)
                        self.assertTrue(ready)
                        data += os.read(master, 4096)
                        when = time.monotonic()
                        matches = list(re.finditer(pattern, data))
                        for match in matches[len(arrivals):]:
                            arrivals.append(when)
                            timers.append(match.group(1))
                    self.assertIsNone(proc.poll())
                    # Verify individual redraw intervals at the real PTY,
                    # not merely the presence of two RUN strings at exit.
                    for previous, following in zip(arrivals, arrivals[1:]):
                        self.assertLessEqual(following - previous, 1)
                    self.assertGreater(timers[-1], timers[0])
                    self.assertIn(b"\r  RUN create", data)
                    proc.stdin.write(b"x")
                    proc.stdin.flush()
                    self.assertEqual(proc.wait(timeout=5), 0)
                    while select.select([master], [], [], 0)[0]:
                        try:
                            block = os.read(master, 4096)
                        except OSError:
                            break
                        if not block:
                            break
                        data += block
                    self.assertIn(b"PASS create", data)
                    self.assertIn(b"Outcome: PASS", data)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
        finally:
            os.close(master)
            if slave is not None:
                os.close(slave)


if __name__ == "__main__":
    unittest.main()
