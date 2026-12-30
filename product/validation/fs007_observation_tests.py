"""Increment 3 fixtures: actual observations without host acquisition/construction."""
from contextlib import ExitStack
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from presentation import Presenter
from build import cli, host_requirements as host, host_sandbox as sandbox
from build.bootstrap import arch_discovery as arch, selection as bootstrap
from build.bootstrap.frozen_selection import freeze_bootstrap_selection, restore_bootstrap_selection
from build.bootstrap.handoff_selection import validate_stage_selection, source_records
from build.resolution import resolve_selection, PrerequisiteProvider
from build.selection import SelectionError, Source
from build.source_preparation import _archive
from build.upstream_verification import verify_upstream, evaluate_signature, credentials
import fs006_bootstrap_selection_tests as selection_fixture
import fs006_verification_tests as verification_fixture


def transcript():
    out, err = io.StringIO(), io.StringIO()
    p = Presenter(output=out, diagnostic=err)
    p.start("Build", "observation fixture")
    return p, out, err


class HostTests(unittest.TestCase):
    def setUp(self):
        self.policy = host.load_host_policy()
        self.p, self.out, self.err = transcript()

    def host_environment(self, *, system="Linux", machine="x86_64", kernel="99.1.0", uid=1234):
        stack = ExitStack()
        self.addCleanup(stack.close)
        for name, value in [("system", system), ("machine", machine), ("release", kernel)]:
            stack.enter_context(patch.object(host.platform, name, return_value=value))
        stack.enter_context(patch.object(host.os, "geteuid", return_value=uid, create=True))
        stack.enter_context(patch.object(host, "load_host_policy", return_value=self.policy))
        return stack

    def test_discovery_version_banner_skips_blank_lines(self):
        def version(args, **kwargs):
            banner = b"\n  \n .--.\nPacman v7.0.0\n" if args[0].endswith("/pacman") else b"\n"
            return subprocess.CompletedProcess(args, 0, stdout=banner, stderr=b"")
        with patch.object(Path, "is_file", return_value=True), \
                patch.object(arch.os, "access", return_value=True), \
                patch.object(arch.subprocess, "run", side_effect=version) as probe:
            arch.qualify_discovery_tools(presenter=self.p)
            self.assertEqual(probe.call_count, 3)
        self.assertIn("Pacman v7.0.0", self.out.getvalue())
        self.assertNotIn(".--.", self.out.getvalue())
        self.assertIn("no stdout banner", self.out.getvalue())
        self.assertNotIn("Observed: \n", self.out.getvalue())

    def test_actual_host_tools_and_compiler_observations(self):
        # The configured policy is real; process outcomes and host identity are controlled.
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            shell, awk, yacc = (directory / name for name in ("bash", "gawk", "yacc"))
            for path in (shell, awk, yacc):
                path.write_text("fixture")
            sh, awk_link = directory/"sh", directory/"awk"
            sh.symlink_to(shell)
            awk_link.symlink_to(awk)
            self.policy = replace(self.policy, shell=(str(sh), str(shell)),
                                  awk=(str(awk_link), str(awk)), yacc=str(yacc))
            stack = self.host_environment()
            stack.enter_context(patch.object(host, "_executable",
                                            side_effect=lambda command, policy, **kw: Path("/usr/bin") / command))
            calls = []
            def capture(args):
                calls.append(tuple(args))
                self.assertIn("Required:", self.out.getvalue())
                if args[-1] == "-dumpmachine":
                    return "x86_64-fixture-linux"
                if len(args) == 1:
                    return ("host-cxx-ok" if previous[-3].endswith(".cpp") else "host-c-ok")
                if "-o" in args:
                    previous[:] = args
                    return ""
                if Path(args[0]).name == "sort":
                    return "sort (uutils) 99.1.0"
                return "fixture 99.1.0"
            previous = []
            stack.enter_context(patch.object(host, "_capture", side_effect=capture))
            qualified = host.qualify_host(presenter=self.p)
            self.assertEqual(qualified.host_triplet, "x86_64-fixture-linux")
            self.assertEqual(len(qualified.tools), len(self.policy.tools))
            self.assertEqual(len(calls), len(self.policy.tools) + 1 + 1 + 4)
            text = self.out.getvalue()
            for value in ("effective UID 1234", "kernel 99.1.0", "99.1.0 uutils",
                          "uutils minimum", str(sh), str(awk_link), str(yacc),
                          "x86_64-fixture-linux", "host-c-ok", "host-cxx-ok"):
                self.assertIn(value, text)
            self.assertNotIn("FAIL", text)

    def test_platform_kernel_privilege_fail_fast(self):
        for system, machine, kernel, uid, observed in [
            ("Other", "x86_64", "99.1.0", 1234, "x86_64 Other"),
            ("Linux", "x86_64", "0.1.0", 1234, "0.1.0"),
            ("Linux", "x86_64", "99.1.0", 0, "effective UID 0"),
        ]:
            with self.subTest(observed=observed):
                p, out, _ = transcript()
                with patch.object(host.platform, "system", return_value=system), \
                        patch.object(host.platform, "machine", return_value=machine), \
                        patch.object(host.platform, "release", return_value=kernel), \
                        patch.object(host.os, "geteuid", return_value=uid, create=True), \
                        patch.object(host, "_check_tools") as tools:
                    with self.assertRaises(host.HostRequirementsError):
                        host.qualify_host(presenter=p)
                    tools.assert_not_called()
                self.assertIn(observed, out.getvalue())
                self.assertIn("FAIL", out.getvalue())

    def test_missing_incompatible_malformed_tool(self):
        first = self.policy.tools[0]
        for banner in ("", "unknown", "version 0.0.0"):
            p, out, _ = transcript()
            with patch.object(host, "_executable", return_value=Path("/usr/bin")/first.command) as locate, \
                    patch.object(host, "_capture", return_value=banner) as capture:
                with self.assertRaises(host.HostRequirementsError):
                    host._check_tools(self.policy, presenter=p)
                self.assertEqual(locate.call_count, 1)
                self.assertEqual(capture.call_count, 1)
            self.assertIn(first.name, out.getvalue())
            self.assertIn("FAIL", out.getvalue())
            self.assertIn(banner or "empty version output", out.getvalue())
        p, out, _ = transcript()
        with patch.object(host.shutil, "which", return_value=None), patch.object(host, "_capture") as capture:
            with self.assertRaisesRegex(host.HostRequirementsError, "missing required host command"):
                host._check_tools(self.policy, presenter=p)
            capture.assert_not_called()
        self.assertIn("missing required host command", out.getvalue())

    def test_isolation_actual_command_and_failed_probe(self):
        qualified = host.HostQualification("Linux", "x86_64", "99.1.0", "x86_64-fixture",
                                           (), (("bash", Path("/bin/bash")), ("bwrap", Path("/usr/bin/bwrap"))))
        with patch.object(sandbox.Path, "is_file", return_value=True), \
                patch.object(sandbox, "_host_mounts", return_value=[]), patch.object(sandbox.subprocess, "run") as run:
            sandbox.probe_bubblewrap(qualified, presenter=self.p)
            run.assert_called_once()
            self.assertIn("--unshare-net", run.call_args.args[0])
            self.assertIn("namespace/mount/environment probe exited successfully", self.out.getvalue())
            run.side_effect = subprocess.CalledProcessError(2, "bwrap", stderr=b"namespace fixture rejected")
            p, out, _ = transcript()
            with self.assertRaises(sandbox.SandboxError):
                sandbox.probe_bubblewrap(qualified, presenter=p)
            self.assertIn("probe exit 2", out.getvalue())
            self.assertIn("namespace fixture rejected", out.getvalue())
            self.assertIn("FAIL Bubblewrap isolation", out.getvalue())

    def test_discovery_actual_version_inventory_and_failures(self):
        with patch.object(arch.Path, "is_file", return_value=True), patch.object(arch.os, "access", return_value=True), \
                patch.object(arch.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"fixture 9.1\n", b"")) as run:
            arch.qualify_discovery_tools(presenter=self.p)
            self.assertEqual(run.call_count, 3)
        self.assertIn("fixture 9.1", self.out.getvalue())
        p, out, _ = transcript()
        with patch.object(arch.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"bash 5.3-1\n", b"")) as run:
            inventory = arch.read_installed_inventory(presenter=p)
            run.assert_called_once()
            self.assertEqual(inventory["bash"].pkgver, "5.3")
        self.assertIn("1 installed package records", out.getvalue())
        for value in (b"bad row extra\n", b"bad \xff\n"):
            p, out, _ = transcript()
            with patch.object(arch.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, value, b"")):
                with self.assertRaises(SelectionError):
                    arch.read_installed_inventory(presenter=p)
            self.assertIn("FAIL Installed Arch inventory", out.getvalue())

    def test_terminal_failure_keeps_actual_policy_checks(self):
        class Broken(io.StringIO):
            def write(self, value):
                if "99.1.0" in value:
                    raise BrokenPipeError("fixture sink failure")
                return super().write(value)
        p = Presenter(output=Broken(), diagnostic=self.err)
        self.assertTrue(p.start("Build", "qualify"))
        with patch.object(host, "_executable", side_effect=lambda command, policy, **kw: Path("/usr/bin")/command) as locate, \
                patch.object(host, "_capture", return_value="fixture 99.1.0") as capture:
            observations, commands = host._check_tools(self.policy, presenter=p)
            self.assertEqual(len(observations), len(self.policy.tools))
            self.assertEqual(len(commands), len(self.policy.required_commands))
            self.assertEqual(capture.call_count, len(self.policy.tools))
            self.assertEqual(locate.call_count, len(self.policy.tools)+len(self.policy.required_commands))
        self.assertEqual(p.finish("PASS"), 1)
        self.assertIn("operational outcome: PASS", self.err.getvalue())


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.fixture = selection_fixture.BootstrapSelectionTests("test_union_and_rebind_without_observation")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.inventory = arch.parse_installed_inventory("host-demo 1.2-1\nhost-extra 3.4-1\n")
        self.p, self.out, self.err = transcript()

    def resolve(self, presenter):
        f = self.fixture
        with patch.object(bootstrap, "read_installed_inventory", return_value=self.inventory) as read, \
                patch("build.sources.urlopen", side_effect=f.fetch):
            result = bootstrap.resolve_bootstrap_inputs(f.repository, f.revision, cache=f.cache,
                                                        certificates=f.store, presenter=presenter)
            read.assert_called_once_with(presenter=presenter)
            return result

    def test_read_only_cli_preflight_order_no_acquisition(self):
        f = self.fixture
        events = []
        def qualified(**kwargs):
            events.append("host")
            return type("Qualification", (), {"capabilities": frozenset()})()
        def discovery(**kwargs):
            events.append("discovery")
        def isolation(qualification, **kwargs):
            events.append("isolation")
        with patch.object(cli.sys, "platform", "linux"), patch.object(cli, "qualify_host", side_effect=qualified), \
                patch.object(cli, "probe_bubblewrap", side_effect=isolation), \
                patch.object(bootstrap, "__file__", str(f.root/"bootstrap/selection.py")), \
                patch("build.bootstrap.cross_toolchain_metadata.repository_revision",
                      return_value={"revision": f.revision, "working_tree_clean": True}), \
                patch.object(arch, "qualify_discovery_tools", side_effect=discovery), \
                patch.object(bootstrap, "read_installed_inventory", return_value=self.inventory), \
                patch("build.sources.urlopen", side_effect=AssertionError("unexpected acquisition")), \
                patch("build.construction.construct", side_effect=AssertionError("unexpected construction")), \
                patch.object(cli, "run_stage") as construction:
            out, err = io.StringIO(), io.StringIO()
            p = Presenter(output=out, diagnostic=err)
            self.assertEqual(cli.main(["cross-toolchain", "--check-host"], presenter=p), 0)
            construction.assert_not_called()
        self.assertEqual(events, ["host", "discovery", "isolation"])
        text = out.getvalue()
        for expected in ("host-demo 1.2-1", "host-extra 3.4-1", "upstream release 3.4",
                         "Distro-owned version 7", "sha256-list", "(not acquired)",
                         "Scope: read-only host check; acquisition, upstream archive verification and construction excluded"):
            self.assertIn(expected, " ".join(text.split()))
        self.assertEqual(list(f.cache.iterdir()), [])
        self.assertEqual(list(f.store.iterdir()), [])

    def test_fail_fast_source_policy_and_cli_later_isolation_not_run(self):
        self.inventory = arch.parse_installed_inventory("host-demo 1.2-1\n")
        with patch("build.sources.urlopen", side_effect=AssertionError("acquisition before complete correspondence")):
            with self.assertRaisesRegex(SelectionError, "missing required installed counterpart"):
                self.resolve(self.p)
        self.assertIn("host-extra", self.out.getvalue())
        self.assertIn("FAIL Source policy demo.extra", self.out.getvalue())
        self.assertEqual(list(self.fixture.cache.iterdir()), [])
        out, err = io.StringIO(), io.StringIO()
        with patch.object(cli.sys, "platform", "linux"), patch.object(cli, "qualify_host"), \
                patch.object(cli, "preflight_bootstrap", side_effect=SelectionError("preflight failed")), \
                patch.object(cli, "probe_bubblewrap") as probe:
            self.assertEqual(cli.main(["cross-toolchain", "--check-host"], presenter=Presenter(output=out, diagnostic=err)), 1)
            probe.assert_not_called()
        self.assertIn("NOT RUN: Isolation preflight", out.getvalue())

    def test_verified_catalog_exact_selection_and_frozen_recovery(self):
        f = self.fixture
        result = self.resolve(self.p)
        self.assertEqual(len(f.calls), 4)
        text = self.out.getvalue()
        for expected in ("demo.extra 3.4", "newly verified cache bytes", "Distro-owned version 7",
                         result.resolved.catalog.sources["demo"].checksum):
            self.assertIn(expected, text)
        selected = resolve_selection(result.operations["1A"], result.configuration.manifests,
                                     ordering="prescribed", presenter=self.p)
        self.assertEqual(len(selected.operations), 1)
        self.assertIn("Selected: cross-toolchain", self.out.getvalue())
        record = freeze_bootstrap_selection(result, f.repository)
        p, out, _ = transcript()
        with patch.object(bootstrap, "read_installed_inventory", side_effect=AssertionError("rediscovery")), \
                patch("build.sources.urlopen", side_effect=AssertionError("reacquisition")):
            recovered = restore_bootstrap_selection(record, f.repository, f.revision, presenter=p)
            metadata = {"schema_version": 2, "build": {"revision": f.revision, "working_tree_clean": True},
                        "selection": record, "sources": source_records(recovered.operations["1A"])}
            verified = validate_stage_selection(metadata, "1A", repository=f.repository, presenter=p)
            self.assertEqual(verified.sha256, recovered.sha256)
            invalid = json.loads(json.dumps(record))
            invalid["sha256"] = "0" * 64
            with self.assertRaisesRegex(SelectionError, "digest mismatch"):
                restore_bootstrap_selection(invalid, f.repository, f.revision, presenter=p)
        self.assertEqual(len(f.calls), 4)
        self.assertIn("no fresh discovery or upstream verification", out.getvalue())
        self.assertIn("recorded host-demo", out.getvalue())
        self.assertEqual(out.getvalue().count("Check: Frozen source demo 1.2"), 1)
        self.assertIn("declared " + "0"*64, " ".join(out.getvalue().split()))
        self.assertIn("FAIL Frozen selection recovery", out.getvalue())

    def test_selection_reports_actual_provider_without_rechecking(self):
        result = self.resolve(self.p)
        op = result.operations["1A"][0]
        manifests = dict(result.configuration.manifests)
        manifests["demo"] = replace(manifests["demo"], dependencies=("provider",))
        manifests["provider"] = replace(manifests["demo"], name="provider", dependencies=())
        provider = PrerequisiteProvider("provider", "2.3", "imported", "fixture-digest")
        p, out, _ = transcript()
        selected = resolve_selection((op,), manifests, ordering="prescribed",
                                     providers=(provider,), presenter=p)
        binding, = selected.operations[0].prerequisites
        self.assertEqual((binding.name, binding.origin, binding.reference, binding.version),
                         ("provider", "imported", "fixture-digest", "2.3"))
        self.assertIn("Required provider; provider imported: fixture-digest (2.3)", out.getvalue())
        with self.assertRaisesRegex(SelectionError, "missing or ambiguous construction prerequisite"):
            resolve_selection((op,), manifests, ordering="prescribed", presenter=p)
        self.assertIn("FAIL Exact operation selection", out.getvalue())

    def test_exact_cache_hit_and_bad_digest_acquisition(self):
        f = self.fixture
        data = b"archive fixture"
        digest = hashlib.sha256(data).hexdigest()
        source = Source("https://example.org/demo-{version}.tar.xz", "sha256")
        def open_url(url, timeout):
            return verification_fixture.Response(data, url)
        with patch("build.sources.urlopen", side_effect=open_url) as acquire:
            archive = _archive(source, "1.2", digest, f.cache, presenter=self.p)
            self.assertEqual(archive.read_bytes(), data)
            self.assertEqual(_archive(source, "1.2", digest, f.cache, presenter=self.p), archive)
            self.assertEqual(acquire.call_count, 1)
            archive.write_bytes(b"damaged")
            _archive(source, "1.2", digest, f.cache, presenter=self.p)
            self.assertEqual(acquire.call_count, 2)
        self.assertIn("REUSED verified exact cache bytes", self.out.getvalue())
        self.assertIn("cache digest mismatch", self.out.getvalue())
        self.assertIn("newly verified archive", self.out.getvalue())


class UpstreamTests(unittest.TestCase):
    def test_checksum_actual_digest_success_and_failure_no_promotion(self):
        f = verification_fixture
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)/"archive"
            p, out, _ = transcript()
            def fetch(url, timeout):
                return f.Response(f.DATA if url == f.ARCHIVE else f"{f.SHA512}  {f.NAME}\n".encode(), url)
            with patch("build.sources.urlopen", side_effect=fetch) as acquire:
                result = verify_upstream(f.ARCHIVE, "1.2", f.policy("sha512-list"), dest, presenter=p)
                self.assertEqual(acquire.call_count, 2)
                self.assertEqual(result.sha256, f.SHA)
                self.assertEqual(dest.read_bytes(), f.DATA)
            self.assertIn(f.SHA512, out.getvalue())
            self.assertIn(f.SHA, out.getvalue())
            p, out, _ = transcript()
            def bad(url, timeout):
                return f.Response(b"wrong" if url == f.ARCHIVE else f"{f.SHA512}  {f.NAME}\n".encode(), url)
            with patch("build.sources.urlopen", side_effect=bad):
                with self.assertRaisesRegex(SelectionError, "upstream checksum mismatch"):
                    verify_upstream(f.ARCHIVE, "1.2", f.policy("sha512-list"), dest, presenter=p)
            self.assertEqual(dest.read_bytes(), f.DATA)
            self.assertIn(hashlib.sha512(b"wrong").hexdigest(), out.getvalue())
            self.assertIn("FAIL Upstream archive verification", out.getvalue())

    def test_authorized_reduced_assurance_actual_signature_result(self):
        f = verification_fixture
        policy = f.policy("openpgp", allow_sha1=True)
        proof = evaluate_signature(f.status(digest="2"), 0, credentials(f.key_lines()), policy, f.SHA, now=200)
        self.assertEqual(proof.exceptions, ("legacy-sha1",))
        with TemporaryDirectory() as tmp:
            p, out, _ = transcript()
            with patch("build.sources.urlopen", side_effect=lambda url,timeout: f.Response(f.DATA, url)), \
                    patch("build.upstream_verification.verify_openpgp", return_value=proof) as signature:
                result = verify_upstream(f.ARCHIVE, "1.2", policy, Path(tmp)/"archive", presenter=p, source_ref="fixture")
                signature.assert_called_once()
            self.assertIs(result.signature, proof)
            self.assertIn("WARN authorized reduced assurance: legacy-sha1", out.getvalue())
            self.assertIn(proof.primary, out.getvalue())
            self.assertIn("PASS Upstream archive verification", out.getvalue())
            p.finish("PASS")
            self.assertIn("WARN authorized reduced assurance: legacy-sha1 — fixture 1.2",
                          out.getvalue().split("===== SUMMARY =====")[1])


if __name__ == "__main__":
    unittest.main()
