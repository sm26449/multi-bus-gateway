# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The virtual meter templates of the image are there with an empty ./config.

The compose file mounts ./config over the image's config directory, so the three
templates baked there were never seen by an install made from the published image,
while the manual names them as shipped."""
import re
from pathlib import Path

import pytest

from multibus.outputs.virtual_meter_manager import VirtualMeterManager

ROOT = Path(__file__).resolve().parents[2]
SHIPPED = ROOT / "config" / "templates"
IDS = {"em24_av53", "fronius_sunspec_meter", "fronius_ts_native"}


@pytest.fixture
def mgr(tmp_path):
    return VirtualMeterManager({}, config_path=str(tmp_path / "virtual_meters.yaml"),
                               templates_dir=str(tmp_path / "templates"), shipped_dir=str(SHIPPED))


def test_an_empty_config_still_offers_the_shipped_templates(mgr):
    assert {t["id"] for t in mgr.list_templates()} == IDS
    assert mgr.get_template("em24_av53")["registers"]
    assert "template:" in mgr.export_template("em24_av53")["yaml"]
    assert "error" not in mgr.add_instance("em24_av53", port=1502)
    assert mgr.overview()[0]["name"] != "em24_av53"        # its own name was read


def test_the_users_file_of_the_same_id_wins(mgr, tmp_path):
    text = (SHIPPED / "em24_av53.yaml").read_text()
    assert mgr.import_template(text)["exists"] is True           # never replaced unasked
    mine = re.sub(r"(?m)^(  name:).*$", r'\1 "Mine"', text, count=1)
    assert mgr.import_template(mine, overwrite=True)["imported"]
    assert [t["name"] for t in mgr.list_templates() if t["id"] == "em24_av53"] == ["Mine"]
    assert mgr.delete_template("em24_av53")["deleted"]           # back to the shipped one
    assert mgr.get_template("em24_av53")["name"] != "Mine"


def test_a_shipped_template_is_not_deleted_and_an_unknown_one_is_unknown(mgr):
    assert "ships with the gateway" in mgr.delete_template("em24_av53")["error"]
    assert (SHIPPED / "em24_av53.yaml").exists()
    assert "unknown" in mgr.delete_template("nope")["error"]
    assert mgr.template_file("../x") is None


def test_the_image_and_the_program_name_the_same_directory():
    assert "COPY config/templates/ ./multibus/vmeter_templates/" in (ROOT / "Dockerfile").read_text()
    assert "'vmeter_templates'" in (ROOT / "main.py").read_text()
