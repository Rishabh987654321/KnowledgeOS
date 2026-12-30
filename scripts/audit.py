"""Checks every locked package for known vulnerabilities and unwanted licences: make audit.

Fails on high and critical vulnerabilities, on ones nobody has rated yet, and on licences that
aren't allowed. Lower ones are only listed. Vulnerabilities come from https://osv.dev, which gets
nothing but public package names and versions.
"""

import importlib.metadata
import json
import re
import sys
import tomllib
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OSV = "https://api.osv.dev/v1"
FAILS_AT = {"HIGH", "CRITICAL", "UNKNOWN"}

# Advisory: why it doesn't put anyone at risk. Remove a line once a fixed version is out.
ACCEPTED: dict[str, str] = {}

ALLOWED = re.compile(
    r"MIT|MIT-0|MIT-CMU|0BSD|BSD.*|ISC|Apache.*|Unlicense|CC0-1\.0|CC-BY-4\.0|BlueOak-1\.0\.0"
    r"|PSF-2\.0|Python-2\.0|Python Software Foundation License|Zlib|OFL-1\.1",
    re.IGNORECASE,
)
# Share-alike licences, approved by the project owner on 30 December 2026: used unmodified.
APPROVED = {
    "certifi": "MPL-2.0",
    "pathspec": "MPL-2.0",
    "@img/sharp-*": "LGPL-3.0-or-later",
}
# The same kind of licence, found later and not decided yet. Listed on every run, never hidden.
WAITING = {"axe-core": "MPL-2.0", "lightningcss*": "MPL-2.0", "tqdm": "MPL-2.0"}


@dataclass(frozen=True)
class Package:
    ecosystem: str
    name: str
    version: str


@dataclass(frozen=True)
class Finding:
    package: Package
    advisory: str
    severity: str
    summary: str

    @property
    def fails(self) -> bool:
        return self.severity in FAILS_AT and self.advisory not in ACCEPTED


def python_packages(lock: str) -> set[Package]:
    return {
        Package("PyPI", p["name"], p["version"])
        for p in tomllib.loads(lock)["package"]
        if "registry" in p["source"]
    }


def npm_entries(lock: str) -> Iterable[tuple[str, dict[str, Any]]]:
    for path, entry in json.loads(lock)["packages"].items():
        if path and not entry.get("link"):
            yield entry.get("name") or path.rpartition("node_modules/")[2], entry


def npm_packages(lock: str) -> set[Package]:
    return {Package("npm", name, entry["version"]) for name, entry in npm_entries(lock)}


def ask_osv(path: str, body: Any = None) -> Any:
    request = urllib.request.Request(  # noqa: S310 -- a fixed https address
        f"{OSV}/{path}",
        data=None if body is None else json.dumps(body).encode(),
        headers={"content-type": "application/json", "user-agent": "dependency-audit"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        return json.load(response)


def find_vulnerabilities(
    packages: Iterable[Package], ask: Callable[..., Any] = ask_osv
) -> list[Finding]:
    ordered = sorted(packages, key=lambda p: (p.ecosystem, p.name, p.version))
    found = []
    for start in range(0, len(ordered), 500):
        batch = ordered[start : start + 500]
        queries = [
            {"package": {"ecosystem": p.ecosystem, "name": p.name}, "version": p.version}
            for p in batch
        ]
        results = ask("querybatch", {"queries": queries})["results"]
        assert len(results) == len(batch), "osv.dev gave an incomplete answer"  # noqa: S101
        for package, result in zip(batch, results, strict=True):
            assert "next_page_token" not in result, f"too many advisories: {package}"  # noqa: S101
            for item in result.get("vulns", []):
                advisory = ask(f"vulns/{item['id']}")
                found.append(Finding(package, item["id"], *_describe(advisory, ask)))
    return found


def _describe(advisory: dict[str, Any], ask: Callable[..., Any]) -> tuple[str, str]:
    """How bad it is, and a summary. Python's own advisories leave the rating to GitHub's copy."""
    summary = advisory.get("summary") or advisory.get("details", "")[:100].replace("\n", " ")
    severity = advisory.get("database_specific", {}).get("severity")
    if not severity:
        for alias in advisory.get("aliases", []):
            if alias.startswith("GHSA-"):
                severity = ask(f"vulns/{alias}").get("database_specific", {}).get("severity")
                break
    return (severity or "UNKNOWN").upper(), summary


def _listed(name: str, licences: dict[str, str]) -> str | None:
    for pattern, licence in licences.items():
        if name == pattern or (pattern[-1] == "*" and name.startswith(pattern[:-1])):
            return licence
    return None


def licence_allowed(name: str, licence: str, exceptions: dict[str, str] = APPROVED) -> bool:
    """ "MIT OR GPL-3.0" lets us choose. "MIT AND GPL-3.0" doesn't."""
    approved = _listed(name, exceptions)
    options = re.split(r"\s+OR\s+", licence.strip("() "))
    return any(
        all(
            ALLOWED.fullmatch(part.strip("() ")) or part.strip("() ") == approved
            for part in re.split(r"\s+AND\s+", option)
        )
        for option in options
    )


def python_licences() -> Iterable[tuple[str, str]]:
    for package in importlib.metadata.distributions():
        about = package.metadata
        if about["Name"].startswith("knowledgeos"):
            continue
        named = [
            c.rpartition(" :: ")[2]
            for c in about.get_all("Classifier") or []
            if c.startswith("License :: OSI Approved :: ")
        ]
        licence = about.get("License-Expression") or " AND ".join(named)
        if not licence:
            licence = (about.get("License") or "missing").splitlines()[0]
        licence = licence.replace("Mozilla Public License 2.0 (MPL 2.0)", "MPL-2.0")
        yield about["Name"], licence.replace("MIT License", "MIT")


def main() -> int:
    npm_lock = (ROOT / "apps/web/package-lock.json").read_text()
    packages = python_packages((ROOT / "uv.lock").read_text()) | npm_packages(npm_lock)
    failed = False
    for finding in find_vulnerabilities(packages):
        mark = "FAIL" if finding.fails else "note"
        failed |= finding.fails
        name = f"{finding.package.name} {finding.package.version}"
        print(f"{mark}  {finding.severity:<9} {name}  {finding.advisory}  {finding.summary}")
        if reason := ACCEPTED.get(finding.advisory):
            print(f"      accepted: {reason}")
    licences = {*python_licences()}
    licences |= {
        (name, str(entry.get("license", "missing"))) for name, entry in npm_entries(npm_lock)
    }
    for name, licence in sorted(licences):
        if licence_allowed(name, licence):
            continue
        waiting = licence_allowed(name, licence, WAITING)
        failed |= not waiting
        print(f"{'ask ' if waiting else 'FAIL'}  licence   {name}: {licence}")
    print(f"Checked {len(packages)} packages: {'problems found' if failed else 'nothing to fix'}")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
