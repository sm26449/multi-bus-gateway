# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""GATE-FLAKE-1: the suite ended green and the process died with exit 139
(``_enter_buffered_busy`` on stderr at interpreter shutdown). ~110 gateway threads that tests
leave running (pollers in the middle of a connect, reconnect loops) log their failures; once
pytest has removed its log handlers those land on ``logging.lastResort`` — stderr — and one
caught while CPython finalizes kills the process. At the very end the suite now silences every
stderr writer a thread has: logging and the thread excepthook."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

PROBE = r"""
import logging, sys, threading
sys.path.insert(0, %r)
from tests.conftest import quiet_exit
quiet_exit()
logging.getLogger("multibus.transports.modbus").warning("connect failed: refused")
def boom():
    raise OSError("bad file descriptor")
t = threading.Thread(target=boom, daemon=True)
t.start(); t.join()
print("done", flush=True)
"""


def test_after_quiet_exit_no_thread_writes_to_stderr():
    r = subprocess.run([sys.executable, "-c", PROBE % str(ROOT)], capture_output=True, text=True,
                       timeout=60, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "done"
    assert r.stderr == ""                  # no lastResort warning, no thread traceback


def test_the_last_hook_of_the_session_calls_it():
    src = (ROOT / "tests" / "conftest.py").read_text()
    assert "def pytest_unconfigure" in src and "quiet_exit()" in src
    assert "@pytest.hookimpl(trylast=True)\ndef pytest_unconfigure" in src
