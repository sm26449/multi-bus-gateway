# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""S0 check (P0.2), table form since ADR-0049: a moved module's old import path
must be the SAME object as the new one, not a copy.

The old paths used to be ``sys.modules`` shim files (structure audit §5.1). They
are now one table, ``multibus/_moved.py`` ``MOVED``, answered by a meta-path
finder — so the 213 ``monkeypatch`` / ``patch.object`` sites, the conftest global
resets and the development scripts keep hitting the real module. A ``from new
import *`` alias would silently break all of them while the tests still passed.
"""
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

from multibus._moved import MOVED as _TABLE

MOVED: list[tuple[str, str]] = sorted(_TABLE.items())
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("old,new", MOVED)
def test_old_path_is_the_same_object_as_new(old, new):
    old_mod = importlib.import_module(old)
    new_mod = importlib.import_module(new)
    assert old_mod is new_mod, (
        f"{old} is not the same module object as {new}; a sys.modules alias is "
        f"required (not 'from {new} import *'), or monkeypatching breaks silently")
    # package code must not depend on the shim: it imports the new path
    assert new in sys.modules
    # binding the old name must not re-label the real module (importlib stamps
    # the alias spec on it; __package__ != __spec__.parent breaks relative imports)
    assert new_mod.__spec__.name == new


def _load_check_imports():
    import importlib.util
    from pathlib import Path
    p = Path(__file__).resolve().parents[2] / "tools" / "check_imports.py"
    spec = importlib.util.spec_from_file_location("mbg_check_imports_probe", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_no_package_module_imports_a_moved_old_path():
    """A shim serves tests/tools only — no module inside multibus may still
    import a moved (shimmed) old path, or it would break when the shim is
    removed (ADR-0034 / structure audit §6.4). Reuses check_imports' resolver."""
    if not MOVED:
        pytest.skip("no moves recorded yet")
    import ast
    from pathlib import Path

    import multibus
    ci = _load_check_imports()
    pkg = Path(multibus.__file__).resolve().parent
    mods = ci._collect(pkg)  # modname -> (is_pkg, path, names, knows)
    old_paths = {old for old, _ in MOVED}
    offenders = []
    for modname, (is_pkg, path, _n, _k) in mods.items():
        if modname in old_paths:
            continue  # the shim module itself
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        for node in ast.walk(tree):
            targets = []
            if isinstance(node, ast.Import):
                targets = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                t = ci._resolve_from(modname, is_pkg, node)
                if t:
                    targets = [t] + [f"{t}.{a.name}" for a in node.names if a.name != "*"]
            for tg in targets:
                if any(tg == o or tg.startswith(o + ".") for o in old_paths):
                    offenders.append(f"{modname} ({path.name}:{node.lineno}) -> {tg}")
    assert not offenders, (
        "package code imports a moved (shimmed) old path:\n  " + "\n  ".join(offenders))


def test_alias_technique_gives_object_identity():
    """Validate the shim technique on a throwaway alias (no real move yet)."""
    real = importlib.import_module("json")
    old_name = "mbg_alias_selftest_old"
    sys.modules.pop(old_name, None)
    try:
        sys.modules[old_name] = importlib.import_module("json")
        aliased = importlib.import_module(old_name)
        assert aliased is real
        sentinel = object()
        setattr(aliased, "_mbg_probe", sentinel)
        assert getattr(real, "_mbg_probe", None) is sentinel  # setattr hits the real module
    finally:
        sys.modules.pop(old_name, None)
        if hasattr(real, "_mbg_probe"):
            delattr(real, "_mbg_probe")


def test_no_moved_old_path_exists_as_a_file_again():
    """ADR-0049: the table replaces the shim files. The finder runs first, so a
    file at an old path would be dead code that looks live — the clutter back."""
    back = [old for old, _ in MOVED
            if (ROOT / (old.replace(".", "/") + ".py")).exists()
            or (ROOT / old.replace(".", "/") / "__init__.py").exists()]
    assert not back, f"shim file(s) re-created; add to multibus/_moved.py instead: {back}"


def test_every_new_path_is_a_real_file():
    missing = [new for _, new in MOVED
               if not (ROOT / (new.replace(".", "/") + ".py")).exists()
               and not (ROOT / new.replace(".", "/") / "__init__.py").exists()]
    assert not missing, missing


def test_sub_path_of_a_moved_package_is_the_real_submodule():
    """``multibus.opcua.x`` must map by prefix, never load a second copy off the
    real package's __path__ under the old name."""
    old = importlib.import_module("multibus.opcua.server")
    assert old is importlib.import_module("multibus.outputs.opcua.server")
    from multibus.opcua.server import __name__ as name  # dotted from-import form
    assert name == "multibus.outputs.opcua.server"


def test_string_patch_on_an_old_path_hits_the_real_module():
    from unittest import mock

    import multibus.transports.modbus.rtu_tap as real
    with mock.patch("multibus.rtu_tap._MBG_PATCH_PROBE", "x", create=True):
        assert real._MBG_PATCH_PROBE == "x"
    assert not hasattr(real, "_MBG_PATCH_PROBE")


def test_import_multibus_imports_no_moved_module():
    """Installing the finder must not import any moved module (light import)."""
    code = ("import sys, multibus\n"
            f"news = {[n for _, n in MOVED]!r}\n"
            "loaded = [n for n in news if n in sys.modules]\n"
            "assert not loaded, loaded\n")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


def test_main_py_imports_no_moved_old_path():
    """main.py is the image entry point (ADR-0052): it imports the real paths, lazy imports
    included, so removing an alias can never stop the gateway from starting."""
    import ast
    old_paths = {old for old, _ in MOVED}
    tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
    offenders = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            targets = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            targets = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
        else:
            continue
        for tg in targets:
            if any(tg == o or tg.startswith(o + ".") for o in old_paths):
                offenders.append(f"main.py:{node.lineno} -> {tg}")
    assert not offenders, "main.py imports a moved old path:\n  " + "\n  ".join(offenders)


# ADR-0052: an old path that is a SUBMODULE of a package that still exists (multibus.outputs)
_SUB_ALIASES = [("multibus.outputs.vbms_manager", "multibus.vbms.vbms_manager", "outputs", "vbms_manager"),
                ("multibus.outputs.alerts", "multibus.outputs.alerting.alerts", "outputs", "alerts"),
                ("multibus.alerts", "multibus.outputs.alerting.alerts", None, None)]


@pytest.mark.parametrize("first", ["old", "new"])
@pytest.mark.parametrize("old,new,parent_attr,attr", _SUB_ALIASES)
def test_an_alias_under_a_surviving_package_is_one_module_in_a_fresh_process(old, new, parent_attr, attr, first):
    code = f"""
import importlib, sys
from unittest import mock
order = [{old!r}, {new!r}] if {first!r} == "old" else [{new!r}, {old!r}]
mods = {{n: importlib.import_module(n) for n in order}}
o, n = mods[{old!r}], mods[{new!r}]
assert o is n, (o, n)
assert n.__name__ == {new!r} and n.__spec__.name == {new!r}, (n.__name__, n.__spec__.name)
assert sys.modules[{old!r}] is n and sys.modules[{new!r}] is n
if {parent_attr!r}:
    import multibus.outputs
    from multibus.outputs import {attr or 'opcua'} as via_from
    assert via_from is n and getattr(multibus.outputs, {attr!r}) is n
with mock.patch({old!r} + "._MBG_ALIAS_PROBE", "x", create=True):
    assert n._MBG_ALIAS_PROBE == "x"
assert not hasattr(n, "_MBG_ALIAS_PROBE")
with mock.patch.object(o, "_MBG_ALIAS_PROBE", "y", create=True):
    assert n._MBG_ALIAS_PROBE == "y"
print("ok")
"""
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.strip() == "ok", r.stderr[-2000:]
