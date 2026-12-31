# Multi-Bus Gateway
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A serial bridge older than the last change of its code is said (user, 2026-12-26)."""
import hashlib
import http.server
import json
import threading
import time
from pathlib import Path

import pytest

from multibus.transports.serial import bridges
from tests.devices.test_devices_api import make_app, needs_tc

ROOT = Path(__file__).resolve().parents[2]
SINCE = bridges.TYPES["mbg_serial_bridge"]["current_since"]

# What the image runs. A change here fails the test below on purpose: when the
# bridge BEHAVES differently, set ``current_since`` in
# multibus/bridge_types/mbg_serial_bridge.json to the version being released;
# after a comment only, just write the new sum here.
CODE = {
    "supervisor.py": "2409f379a8c7db73108c8b1ffe6fe72184e624c5fc45399bf3184ee595fbf6a6",
    "serial_ports.py": "1afbd1331bd3e5804186e9cefac47f1023f7f2bd4aea94f220625acd39319f0f",
    "entrypoint.sh": "010b9e89c1467c551413b9afbae7633f45e669054236e9c2af222a4433f5317d",
}


def test_a_change_of_the_bridge_asks_for_a_decision_on_current_since():
    got = {n: hashlib.sha256((ROOT / "serial-bridge" / n).read_bytes()).hexdigest() for n in CODE}
    assert got == CODE, "the bridge changed: does current_since move? (see the comment above CODE)"


@pytest.mark.parametrize("version,old", [
    ("3.91.0", True), ("v3.97.9", True), (SINCE, False), ("3.105.1", False), ("3.100.0", False),
    ("dev", False), ("", False), (None, False)])
def test_only_a_release_older_than_the_last_change_is_old(version, old):
    got = bridges.update_for("mbg_serial_bridge", version)
    assert got == ({"running": version, "needed": SINCE} if old else None)


def test_a_converter_has_no_version_of_ours():
    assert bridges.update_for("rtu_transparent", "1.0.0") is None
    assert bridges.update_for("no-such-type", "1.0.0") is None


@needs_tc
@pytest.mark.parametrize("version,old", [("3.91.0", True), ("3.105.1", False)])
def test_the_list_and_the_setup_say_it(tmp_path, version, old):
    class Bridge(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = json.dumps({"status": "ok", "adapters": 0, "version": version}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    hs = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Bridge)
    threading.Thread(target=hs.serve_forever, daemon=True).start()
    try:
        _cfg, client = make_app(tmp_path)
        r = client.post("/api/bridges", json={"id": "pi", "type": "mbg_serial_bridge", "host": "127.0.0.1",
                                              "control_port": hs.server_address[1]})
        assert r.status_code == 200, r.text
        end = time.monotonic() + 10
        while True:
            state = client.get("/api/bridges").json()["bridges"][0]["state"]
            if state["status"] != "checking" or time.monotonic() > end:
                break
            time.sleep(0.05)
        assert state["status"] == "online"          # old is not a fault
        assert bool(state["update"]) is old
        setup = client.get("/api/bridges/pi/setup").json()
        assert ("update" in setup) is old
        if old:
            assert setup["update"]["running"] == version and "pull" in setup["update"]["compose"]
    finally:
        hs.shutdown()
        hs.server_close()
