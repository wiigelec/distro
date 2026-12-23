"""Standalone B1 regression fixtures; canonical bindings follow coordinated activation."""
from pathlib import Path
import math
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import ANY, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from build.discovery import load_discovery_policy, NormalizationRule
from build.bootstrap.arch_discovery import (parse_installed_inventory, read_installed_inventory,
                                            resolve_release, qualify_discovery_tools)
from build.selection import SelectionError, load_manifests


def policy(host, *rules):
    return load_discovery_policy({"host_package": host, "normalization": [
        {"pattern": pattern, "release": release} for pattern, release in rules]})


PAIR = r"([0-9]+)\.([0-9]+)"
TRIPLE = PAIR + r"\.([0-9]+)"
SNAPSHOT = r"\+r[0-9]+\+g[0-9a-f]+"


class DiscoveryTests(unittest.TestCase):
    def test_installed_inventory(self):
        inventory = parse_installed_inventory("bash 2:5.3.20-1.2\ngcc 16.2.1+r23+gd564253eb6c8-1\n")
        bash = inventory["bash"]
        self.assertEqual((bash.full_version, bash.epoch, bash.pkgver, bash.pkgrel),
                         ("2:5.3.20-1.2", "2", "5.3.20", "1.2"))
        self.assertIsNone(inventory["gcc"].epoch)
        with self.assertRaises(TypeError):
            inventory["new"] = bash

    def test_configured_correspondence(self):
        cases = [
            ("bash", "5.3.20-1", "5.3", [(PAIR, "{1}.{2}"), (TRIPLE, "{1}.{2}")]),
            ("bash", "6.1.9-2", "6.1", [(PAIR, "{1}.{2}"), (TRIPLE, "{1}.{2}")]),
            ("gcc", "16.2.1+r23+gd564253eb6c8-1", "16.2.0", [(TRIPLE, "{1}.{2}.{3}"), (TRIPLE + SNAPSHOT, "{1}.{2}.0")]),
            ("gcc", "17.1.3-2", "17.1.3", [(TRIPLE, "{1}.{2}.{3}"), (TRIPLE + SNAPSHOT, "{1}.{2}.0")]),
            ("glibc", "2.44+r95+ga19add984c22-1", "2.44", [(PAIR, "{1}.{2}"), (PAIR + SNAPSHOT, "{1}.{2}")]),
            ("linux-api-headers", "7.3-1", "7.3", [(PAIR, "{1}.{2}")]),
            ("libmpc", "1.4.1-1", "1.4.1", [(TRIPLE, "{1}.{2}.{3}")]),
        ]
        for name, full, release, rules in cases:
            with self.subTest(name=name, full=full):
                observation = resolve_release(policy(name, *rules), parse_installed_inventory(f"{name} {full}\n"))
                self.assertEqual(observation.upstream_version, release)
                self.assertEqual(observation.installed.full_version, full)

    def test_bad_inventory(self):
        for value in ("", "bash 5.3", "bash 5.3-1 extra", "bash 5.3-1\nbash 5.4-1", "bash x:5.3-1", "bash 2:3:5.3-1", "bash 5.3-beta-1", "bash 5.3-x", "bash 5.3-1\n\n"):
            with self.subTest(value=value), self.assertRaises(SelectionError):
                parse_installed_inventory(value)

    def test_missing_unsupported_ambiguous(self):
        p = policy("bash", (PAIR, "{1}.{2}"))
        with self.assertRaises(SelectionError):
            resolve_release(p, parse_installed_inventory("gcc 16.2-1\n"))
        with self.assertRaises(SelectionError):
            p.normalize("5.3rc1")
        p = policy("bash", (PAIR, "{1}.{2}"), (r"([0-9]+)\.2", "{1}.2"))
        with self.assertRaises(SelectionError):
            p.normalize("5.2")

    def test_closed_policy(self):
        for pattern, release in ((r"(.*)", "{1}"), (PAIR, "{3}"), (PAIR, "5.3"),
                                 (PAIR, "{1.__class__}"), (r"([0-9]+)[0-9]+", "{1}"),
                                 (r"([0-9]+)+", "{1}")):
            with self.subTest(pattern=pattern, release=release), self.assertRaises(SelectionError):
                NormalizationRule(pattern, release)
        for raw in ({"host_package": "bash", "normalization": [], "extra": True},
                    {"host_package": "bash", "normalization": []}):
            with self.assertRaises(SelectionError):
                load_discovery_policy(raw)
        with self.assertRaises(SelectionError):
            policy("bash", (PAIR, "{1}.{2}"), (PAIR, "{1}.{2}"))

    def test_controlled_pacman(self):
        with patch("build.bootstrap.arch_discovery.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, b"bash 5.3-1\n", b"")
            self.assertEqual(read_installed_inventory()["bash"].pkgver, "5.3")
            run.assert_called_once_with(["/usr/bin/pacman", "-Q"],
                env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=ANY, check=True)
            self.assertTrue(math.isfinite(run.call_args.kwargs["timeout"]))
            self.assertGreater(run.call_args.kwargs["timeout"], 0)
        for error in (FileNotFoundError(), subprocess.TimeoutExpired("pacman", 30), subprocess.CalledProcessError(1, "pacman")):
            with patch("build.bootstrap.arch_discovery.subprocess.run", side_effect=error), self.assertRaises(SelectionError):
                read_installed_inventory()

    def test_controlled_discovery_tool_qualification(self):
        with patch('build.bootstrap.arch_discovery.Path.is_file', return_value=True), \
                patch('build.bootstrap.arch_discovery.os.access', return_value=True), \
                patch('build.bootstrap.arch_discovery.subprocess.run') as run:
            qualify_discovery_tools()
            self.assertEqual([c.args[0] for c in run.call_args_list],
                             [[f'/usr/bin/{name}', '--version'] for name in ('pacman', 'gpg', 'gpgv')])
            for call in run.call_args_list:
                self.assertEqual(call.kwargs['env'], {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})
                self.assertEqual(call.kwargs['stdin'], subprocess.DEVNULL)
                self.assertTrue(math.isfinite(call.kwargs['timeout']))
                self.assertGreater(call.kwargs['timeout'], 0)
            run.side_effect = subprocess.TimeoutExpired('pacman', 10)
            with self.assertRaisesRegex(SelectionError, 'unable to qualify'):
                qualify_discovery_tools()
        with patch('build.bootstrap.arch_discovery.Path.is_file', return_value=False):
            with self.assertRaisesRegex(SelectionError, 'missing dynamic Bootstrap host tool'):
                qualify_discovery_tools()

    def test_manifest_primary_supplement_and_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "gcc.yaml"
            import yaml
            discovery = {"host_package": "gcc", "normalization": [{"pattern": TRIPLE, "release": "{1}.{2}.{3}"}]}
            source = {"url": "https://example.org/gcc-{version}.tar.xz", "verification": "sha256"}
            manifest = {"name": "gcc", "source": source}
            path.write_text(yaml.safe_dump(manifest))
            self.assertIsNone(load_manifests(root)["gcc"].source.discovery)
            source["discovery"] = discovery
            manifest["supplements"] = {"mpc": {"url": "https://example.org/mpc-{version}.tar.xz", "verification": "sha256", "discovery": {**discovery, "host_package": "libmpc"}}}
            path.write_text(yaml.safe_dump(manifest))
            loaded = load_manifests(root)["gcc"]
            self.assertEqual(loaded.source.discovery.normalize("16.2.0"), "16.2.0")
            self.assertEqual(loaded.supplements["mpc"].discovery.host_package, "libmpc")
            path.write_text(yaml.safe_dump(manifest) + "name: gcc\n")
            with self.assertRaises(SelectionError):
                load_manifests(root)
            manifest = {"name": "gcc", "source": {"kind": "local", "paths": ["local/file"], "discovery": discovery}}
            path.write_text(yaml.safe_dump(manifest))
            with self.assertRaises(SelectionError):
                load_manifests(root)


if __name__ == "__main__":
    unittest.main()
