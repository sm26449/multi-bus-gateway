# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Tests live in the folder of the subsystem they guard, so `ls tests/<subsystem>` finds them.

A new test goes into one of FOLDERS (the feature it guards; cross-cutting dated audits in
`review/`, tests of the repo itself in `meta/`), never directly under `tests/`. Basenames stay
unique across folders: pytest imports a test by its basename, and an old path `tests/test_x.py`
in an older document is found with `find tests -name test_x.py`.

`tests/` is on sys.path (pytest puts the root conftest's folder there), so a folder is also an
importable namespace: a folder named like a library (`can`, `serial`) would turn a missing
library into an empty package instead of an ImportError.
"""
import importlib.util
import re
import sys
from collections import Counter
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parents[1]
ROOT = TESTS.parent

FOLDERS = {
    "alerts", "bus", "canbus", "commands", "config", "core", "devices", "endpoints", "meta",
    "outputs", "rules", "security", "templates", "ui", "vbms", "vmeters",
    # older special-purpose folders
    "characterization", "refactor", "review",
}
# data and helper folders: no tests in them
NOT_TESTS = {"fixtures", "_baseline", "__pycache__"}
# import names of libraries the gateway uses or plans to (a namespace folder would shadow them)
LIBRARY_NAMES = {"can", "serial", "yaml", "asyncua", "paho", "pymodbus", "fastapi", "uvicorn",
                 "pydantic", "httpx", "requests", "influxdb_client", "pytest", "multibus", "tests"}


def _test_files(base, recursive=True):
    """Both names pytest collects by default (`test_*.py`, `*_test.py`)."""
    find = base.rglob if recursive else base.glob
    return [p for pat in ("test_*.py", "*_test.py") for p in find(pat)]


def _folders():
    return sorted(p for p in TESTS.iterdir() if p.is_dir() and p.name not in NOT_TESTS)


def test_no_test_file_sits_directly_under_tests():
    stray = sorted(p.name for p in _test_files(TESTS, recursive=False))
    assert not stray, (
        "move these into the folder of the subsystem they guard (tests/<folder>/, see FOLDERS):\n  "
        + "\n  ".join(stray))


def test_every_folder_holding_tests_is_a_known_subsystem():
    found = {p.relative_to(TESTS).parts[0] for p in _test_files(TESTS)}
    unknown = sorted(found - FOLDERS - NOT_TESTS)
    assert not unknown, f"tests in folders not listed in FOLDERS (add it, or use an existing one): {unknown}"


def test_test_basenames_are_unique_across_folders():
    names = Counter(p.name for p in _test_files(TESTS) if "fixtures" not in p.parts)
    dup = sorted(n for n, c in names.items() if c > 1)
    assert not dup, f"two test files share a basename (pytest imports by basename): {dup}"


def test_no_folder_is_named_like_a_library():
    bad = []
    for d in _folders():
        if d.name in LIBRARY_NAMES:
            bad.append(d.name)
            continue
        spec = importlib.util.find_spec(d.name)
        # an installed module/package of that name (not our own namespace folders) is a clash
        if spec and spec.origin and not Path(spec.origin).resolve().is_relative_to(ROOT):
            bad.append(d.name)
    assert not bad, f"test folders named like an importable library: {bad}"


def test_no_conftest_in_a_folder_without_init():
    # two conftest.py in namespace folders are both imported as `conftest`: the second one loses
    bad = sorted(str(p.relative_to(TESTS)) for p in TESTS.rglob("conftest.py")
                 if p.parent != TESTS and not (p.parent / "__init__.py").exists())
    assert not bad, f"conftest.py in a folder without __init__.py: {bad}"


def _exporter():
    rules = ROOT / "tools" / "release" / "public-paths.txt"
    exporter = ROOT / "tools" / "release" / "export_public.py"
    if not (rules.exists() and exporter.exists()):
        pytest.skip("the export rules are a development-tree file")
    spec = importlib.util.spec_from_file_location("export_public_for_layout", exporter)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # @dataclass looks its module up
    spec.loader.exec_module(mod)
    return mod, rules


def test_every_page_the_readme_links_is_exported():
    """A page no rule allows is frozen in the public repo as first published."""
    mod, path = _exporter()
    rules = mod.Rules.load(path)
    links = {m for name in ("README.md", "README.ro.md")
             for m in re.findall(r"\]\(((?!https?:)[^)#\s]+)", (ROOT / name).read_text(encoding="utf-8"))}
    files = {p for p in links if (ROOT / p).is_file()}
    assert "docs/architecture.md" in files
    kept = sorted(p for p in files if not rules.allowed(p, {}) and p not in rules.maps.values())
    assert not kept, f"linked from the README, not in tools/release/public-paths.txt: {kept}"


def test_every_export_rule_for_a_test_matches_a_file():
    mod, rules = _exporter()
    files = [p.relative_to(ROOT).as_posix() for p in TESTS.rglob("*") if p.is_file()]
    dead = []
    for line in rules.read_text().splitlines():
        m = re.match(r"(allow|deny|existing)\s+(tests/\S+)", line)
        if m and not any(mod.glob_re(m.group(2)).match(f) for f in files):
            dead.append(line)
    assert not dead, f"export rules for tests that match no file (a moved test would leak or vanish): {dead}"
