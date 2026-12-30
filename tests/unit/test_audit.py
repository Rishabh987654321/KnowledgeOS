"""The dependency check itself, without the network."""

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "audit.py"
spec = importlib.util.spec_from_file_location("audit", SCRIPT)
assert spec and spec.loader
audit = importlib.util.module_from_spec(spec)
import sys  # noqa: E402

sys.modules["audit"] = audit  # dataclasses look their module up
spec.loader.exec_module(audit)

ADVISORIES = {
    "GHSA-bad": {"summary": "Runs anything", "database_specific": {"severity": "CRITICAL"}},
    "GHSA-mild": {"summary": "Slow", "database_specific": {"severity": "MODERATE"}},
    "PYSEC-1": {"details": "Leaks", "aliases": ["CVE-1", "GHSA-bad"]},
    "PYSEC-2": {"details": "Nobody has rated this"},
}


def ask(path: str, body: Any = None) -> Any:
    if path != "querybatch":
        return ADVISORIES[path.removeprefix("vulns/")]
    return {
        "results": [
            {"vulns": [{"id": q["version"]}]} if q["version"] in ADVISORIES else {}
            for q in body["queries"]
        ]
    }


@pytest.mark.parametrize(
    ("advisory", "severity", "fails"),
    [
        ("GHSA-bad", "CRITICAL", True),
        ("GHSA-mild", "MODERATE", False),
        ("PYSEC-1", "CRITICAL", True),  # rated only in GitHub's copy
        ("PYSEC-2", "UNKNOWN", True),
    ],
)
def test_bad_packages_fail(advisory: str, severity: str, fails: bool) -> None:
    packages = {audit.Package("PyPI", "fine", "1.0"), audit.Package("npm", "bad", advisory)}
    [finding] = audit.find_vulnerabilities(packages, ask)
    assert (finding.package.name, finding.severity, finding.fails) == ("bad", severity, fails)


def test_both_lock_files_are_read() -> None:
    lock = {
        "packages": {
            "": {"name": "web"},
            "node_modules/a": {"version": "1"},
            "node_modules/a/node_modules/@x/b": {"version": "2"},
            "node_modules/alias": {"name": "real", "version": "3"},
        }
    }
    assert {(p.name, p.version) for p in audit.npm_packages(json.dumps(lock))} == {
        ("a", "1"),
        ("@x/b", "2"),
        ("real", "3"),
    }
    python = (
        '[[package]]\nname = "x"\nversion = "1"\nsource = { registry = "r" }\n'
        '[[package]]\nname = "ours"\nversion = "0"\nsource = { editable = "." }\n'
    )
    assert {p.name for p in audit.python_packages(python)} == {"x"}


@pytest.mark.parametrize(
    ("name", "licence", "allowed"),
    [
        ("x", "MIT", True),
        ("x", "(MIT OR GPL-3.0-only)", True),
        ("x", "MIT AND GPL-3.0-only", False),
        ("x", "AGPL-3.0", False),
        ("x", "CC-BY-NC-4.0", False),
        ("x", "missing", False),
        ("x", "MPL-2.0", False),
        ("certifi", "MPL-2.0", True),
        ("certifi", "AGPL-3.0", False),  # approved for the licence it had, not for any
        ("@img/sharp-libvips-linux-x64", "LGPL-3.0-or-later", True),
    ],
)
def test_licences(name: str, licence: str, allowed: bool) -> None:
    assert audit.licence_allowed(name, licence) is allowed
