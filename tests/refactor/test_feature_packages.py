# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0052: the Virtual BMS is the package ``multibus/vbms/``, the alert pipeline the
sub-package ``multibus/outputs/alerting/``; their ``__init__`` re-export nothing; import-linter
keeps the Virtual BMS apart from rules/commands, publishers and devices."""
import ast
import configparser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "multibus"
VBMS = ["vbms", "vbms_admission", "vbms_bank", "vbms_control", "vbms_manager", "vbms_registry",
        "vbms_wiring"]
ALERTING = ["alerts", "alertd_client", "alertd_catalog", "alarm_alerts", "alert_harvest",
            "vmeter_alerts", "threshold_engine"]


@pytest.mark.parametrize("folder,names", [("vbms", VBMS), ("outputs/alerting", ALERTING)])
def test_the_feature_modules_live_in_their_package(folder, names):
    missing = [n for n in names if not (PKG / folder / f"{n}.py").is_file()]
    left = [n for n in names if (PKG / "outputs" / f"{n}.py").exists()]
    assert not missing and not left, f"missing in {folder}: {missing}; still in outputs/: {left}"


def test_the_reserved_bms_package_is_gone():
    # it held nothing; multibus/vbms/ is the Virtual BMS (a leftover empty dir is no package)
    assert not list((PKG / "bms").rglob("*.py"))


@pytest.mark.parametrize("folder", ["vbms", "outputs/alerting"])
def test_the_package_init_is_a_docstring_only(folder):
    """No re-exports: importing the package must not import its modules (import order and
    weight in multibus/api/__init__.py stay as they are)."""
    tree = ast.parse((PKG / folder / "__init__.py").read_text(encoding="utf-8"))
    body = [n for n in tree.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    assert not body, f"{folder}/__init__.py has statements besides its docstring"
    doc = ast.get_docstring(tree) or ""
    names = VBMS if folder == "vbms" else ALERTING
    # the double-backticked name: ``alerts.py`` is not found inside ``vmeter_alerts.py``
    missing = [n for n in names if f"``{n}.py``" not in doc]
    assert not missing, f"the docstring maps every module; missing: {missing}"


def _contracts():
    cp = configparser.ConfigParser()
    cp.read(ROOT / ".importlinter")
    return cp


def test_vbms_is_an_independent_sibling_of_control_outputs_devices():
    layers = [ln.strip() for ln in _contracts()["importlinter:contract:layers"]["layers"].splitlines() if ln.strip()]
    tier = next((ln for ln in layers if "multibus.outputs" in ln), "")
    assert {p.strip() for p in tier.split("|")} == {"multibus.control", "multibus.outputs",
                                                     "multibus.devices", "multibus.vbms"}, tier
    assert not any("multibus.bms" in ln for ln in layers)


def test_vbms_isolated_forbids_the_layers_above_it():
    c = _contracts()["importlinter:contract:vbms-isolated"]
    assert c["type"].strip() == "forbidden"
    assert c["source_modules"].split() == ["multibus.vbms"]
    # not control/devices: a forbidden contract checks indirect imports and VBMS reaches them
    # through the core-port bootstraps (ADR-0052 §4) — direct independence is the layers' job
    assert sorted(c["forbidden_modules"].split()) == sorted(
        ["multibus.api", "multibus.routes", "multibus.lifecycle", "multibus.commissioning"])
