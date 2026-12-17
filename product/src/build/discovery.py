"""Manifest-owned, bounded release correspondence (no host or network access)."""
from __future__ import annotations

from dataclasses import dataclass
import re

from build.selection import SelectionError
from build.verification_policy import VerificationPolicy, load_verification_policy

_HOST_NAME = re.compile(r"[A-Za-z0-9@_+][A-Za-z0-9@._+-]*", re.ASCII)
# Deliberately limited regex vocabulary: numeric captures, numeric/hex runs,
# escaped separators, and literal ASCII letters/digits. No alternation,
# nested repetition, lookarounds, or arbitrary replacement expressions.
_TOKEN = re.compile(r"\(\[0-9\]\+\)|\[0-9\]\+|\[0-9a-f\]\+|\\[.+_-]|[A-Za-z0-9]")
_CAPTURE = "([0-9]+)"
_RUNS = {_CAPTURE, "[0-9]+", "[0-9a-f]+"}
_RELEASE = re.compile(r"[0-9]+(?:\.[0-9]+)*", re.ASCII)
_TEMPLATE = re.compile(r"(?:[0-9]+|\{[1-9][0-9]*\})(?:\.(?:[0-9]+|\{[1-9][0-9]*\}))*", re.ASCII)
_REFERENCE = re.compile(r"\{([1-9][0-9]*)\}")
MAX_VERSION_LENGTH = 128


def host_name(value: object) -> bool:
    return isinstance(value, str) and len(value) <= 255 and bool(_HOST_NAME.fullmatch(value))


def _fields(raw: object, required: set[str]) -> dict:
    if not isinstance(raw, dict) or set(raw) != required:
        raise SelectionError("missing or unknown discovery configuration fields")
    return raw


@dataclass(frozen=True)
class NormalizationRule:
    pattern: str
    release: str

    def __post_init__(self):
        if not isinstance(self.pattern, str) or not 1 <= len(self.pattern) <= 256:
            raise SelectionError("invalid normalization pattern length")
        tokens = _TOKEN.findall(self.pattern)
        if "".join(tokens) != self.pattern or len(tokens) > 64:
            raise SelectionError("unsupported normalization pattern")
        # Separate variable-length runs with a literal outside their alphabet.
        # This prevents ambiguous split points and pathological backtracking.
        for index, token in enumerate(tokens[:-1]):
            if token in _RUNS:
                following = tokens[index + 1]
                alphabet = "0123456789abcdef" if token == "[0-9a-f]+" else "0123456789"
                if following in _RUNS or following in alphabet:
                    raise SelectionError("normalization runs require an unambiguous separator")
        captures = tokens.count(_CAPTURE)
        if not 1 <= captures <= 12:
            raise SelectionError("normalization must capture observed numeric release components")
        if not isinstance(self.release, str) or len(self.release) > 128 or not _TEMPLATE.fullmatch(self.release):
            raise SelectionError("invalid normalization release template")
        refs = _REFERENCE.findall(self.release)
        if not refs or any(int(ref) > captures for ref in refs):
            raise SelectionError("invalid normalization capture reference")
        # A template is data, not a Python format or replacement program.
        try:
            re.compile(self.pattern, re.ASCII)
        except re.error as exc:
            raise SelectionError("invalid normalization pattern") from exc

    def resolve(self, pkgver: str) -> str | None:
        match = re.fullmatch(self.pattern, pkgver, re.ASCII)
        if match is None:
            return None
        release = _REFERENCE.sub(lambda ref: match.group(int(ref[1])), self.release)
        if len(release) > MAX_VERSION_LENGTH or not _RELEASE.fullmatch(release):
            raise SelectionError("invalid normalized release")
        return release


@dataclass(frozen=True)
class DiscoveryPolicy:
    host_package: str
    normalization: tuple[NormalizationRule, ...]
    verification: VerificationPolicy | None = None

    def normalize(self, pkgver: str) -> str:
        if not isinstance(pkgver, str) or not 1 <= len(pkgver) <= MAX_VERSION_LENGTH or not pkgver.isascii():
            raise SelectionError("invalid observed package version")
        matches = [release for rule in self.normalization if (release := rule.resolve(pkgver)) is not None]
        if len(matches) != 1:
            raise SelectionError(f"missing or ambiguous release correspondence: {self.host_package}")
        return matches[0]


def load_discovery_policy(raw: object) -> DiscoveryPolicy:
    if not isinstance(raw, dict) or set(raw) - {"host_package", "normalization", "verification"}:
        raise SelectionError("unknown discovery configuration fields")
    data = _fields({k: v for k, v in raw.items() if k != "verification"}, {"host_package", "normalization"})
    if not host_name(data["host_package"]):
        raise SelectionError("invalid installed package counterpart")
    rules = data["normalization"]
    if not isinstance(rules, list) or not 1 <= len(rules) <= 16:
        raise SelectionError("normalization requires a bounded nonempty rule sequence")
    parsed = tuple(NormalizationRule(**_fields(rule, {"pattern", "release"})) for rule in rules)
    if len({rule.pattern for rule in parsed}) != len(parsed):
        raise SelectionError("duplicate normalization pattern")
    return DiscoveryPolicy(data["host_package"], parsed,
                           load_verification_policy(raw["verification"]) if "verification" in raw else None)
