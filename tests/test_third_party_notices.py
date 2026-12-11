# SPDX-License-Identifier: Apache-2.0
"""THIRD_PARTY_NOTICES.md lists every runtime package in uv.lock, and every source file
carries its license header. Both read files only: nothing here imports a dependency."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTICES = ROOT / "THIRD_PARTY_NOTICES.md"
SPDX = "# SPDX-License-Identifier: Apache-2.0"


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def runtime_packages() -> set[str]:
    """The project's runtime dependencies in uv.lock, followed transitively (dev group left
    out), with the extras each dependency asks for."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    packages = {_normalize(p["name"]): p for p in lock["package"]}
    project = packages.pop("bsharp-transcribe")
    seen: set[str] = set()
    pending = list(project.get("dependencies", []))
    while pending:
        dep = pending.pop()
        name = _normalize(dep["name"])
        package = packages[name]
        if name not in seen:
            seen.add(name)
            pending.extend(package.get("dependencies", []))
        for extra in dep.get("extra", []):
            pending.extend(package.get("optional-dependencies", {}).get(extra, []))
    return seen


def listed_packages() -> set[str]:
    """The first cell of each row in the notices' library tables."""
    names = set()
    for line in NOTICES.read_text().splitlines():
        match = re.match(r"\| \[?([A-Za-z0-9][\w.-]*)\]?", line)
        if match and match.group(1) != "Package":
            names.add(_normalize(match.group(1)))
    return names


def test_every_runtime_package_is_listed():
    missing = runtime_packages() - listed_packages()
    assert not missing, f"add to THIRD_PARTY_NOTICES.md: {sorted(missing)}"


def test_no_listed_package_has_left_the_lock():
    stale = listed_packages() - runtime_packages()
    assert not stale, f"remove from THIRD_PARTY_NOTICES.md: {sorted(stale)}"


def test_every_source_file_has_the_license_header():
    sources = [
        path
        for folder in ("src", "tests", "scripts")
        for path in (ROOT / folder).rglob("*")
        if path.suffix in (".py", ".sh")
    ]
    missing = [
        str(path.relative_to(ROOT))
        for path in sources
        if SPDX not in path.read_text().splitlines()[:2]
    ]
    assert not missing, f"start these with {SPDX!r}: {missing}"
