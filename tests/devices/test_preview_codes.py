# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""QA-S-22: what a check of a connection says has a code beside it, so that the page says it in its own
language; the words of a library stay as they are."""
import re
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from multibus.commissioning import preview as pv
from multibus.core import why

SOURCE = (Path(pv.__file__)).read_text(encoding="utf-8")


def test_no_sentence_of_the_preview_is_without_a_code():
    bare = re.findall(r"(?:warnings|out)\.append\(f?[\"'].*|stop\['why'\] = \(?f?[\"']\w.*|RuntimeError\(f?[\"'].*", SOURCE)
    assert bare == []


def test_the_codes_say_the_same_english():
    for code, text in why.TEXTS.items():
        if code.startswith(("pv_", "client_", "port_held", "seplos_")):
            params = {k: f"<{k}>" for k in re.findall(r"{(\w+)}", text)}
            assert why.reason(code, **params) == text.format(**params)


def test_a_sentence_inside_a_sentence_keeps_its_code():
    inner = why.reason("client_diag_off", bridge="b1")
    w = why.reason("scan_opened", where="192.0.2.1:502", said=inner)
    skip = why.reason("pv_skipped", "x", n=1, reasons=[why.reason("pv_skip_bits")])
    assert why.wires([w, "a library's words", skip]) == [
        {"code": "scan_opened", "where": "192.0.2.1:502",
         "said": {"text": str(inner), "code": "client_diag_off", "bridge": "b1"}},
        None,
        {"code": "pv_skipped", "n": 1, "reasons": [{"text": why.TEXTS["pv_skip_bits"], "code": "pv_skip_bits"}]}]
    assert why.wires([""]) == [None]


@pytest.mark.parametrize("error, said, code", [
    (RuntimeError(why.reason("pv_can_mode", where="can0")),
     "can0 is no longer in listen-only mode — closed before anything was read", "pv_can_mode"),
    (RuntimeError("a library's words"), "a library's words", None),
    (pv.GuardRefusal("no turn on the bus"), "refused by the preview's guard: no turn on the bus", "pv_guard"),
])
def test_why_a_check_failed_has_its_code(monkeypatch, error, said, code):
    def run(_job):
        raise error
    monkeypatch.setitem(pv._RUNNERS, "modbus", run)
    monkeypatch.setattr(pv, "wall_s", lambda _plan: 5.0)
    job = SimpleNamespace(plan=SimpleNamespace(kind="modbus", key="k", where="w"), id="j", cancel=threading.Event(),
                          error="", final="", finished=None, state="running", abandoned=False)
    pv._run(job, None)
    assert (job.state, job.error) == ("failed", said)
    assert (why.wires([job.error])[0] or {}).get("code") == code
