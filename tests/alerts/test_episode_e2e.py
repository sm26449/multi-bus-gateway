# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0053 end to end: AlertManager → a real HTTP server that implements Klopot's episode
table (opened / repeat / resolved / not_found), and across a restart."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from multibus.outputs.alerting.alerts import AlertManager
from multibus.outputs.alerting.episode_reconcile import EpisodeReconciler



class Klopot:
    """Klopot's /v1/fire episode semantics (docs/API.md § Episodes), in memory."""

    def __init__(self):
        self.open = {}               # key -> resolved_type
        self.sent = []               # (kind, type) notices it would send
        self.log = []
        self.lock = threading.Lock()

    def fire(self, body):
        with self.lock:
            self.log.append(body)
            key = body.get("idempotency_key")
            if not key:
                self.sent.append(("plain", body["type"]))
                return {"id": "n", "status": "sent"}
            if body.get("status") == "resolved":
                rt = self.open.pop(key, "missing")
                if rt == "missing":
                    return {"id": "", "status": "not_found", "episode": "not_found"}
                if rt:
                    self.sent.append(("resolved", rt))
                return {"id": "n", "status": "sent", "episode": "resolved"}
            if key in self.open:
                return {"id": "n", "status": "sent", "episode": "repeat"}
            self.open[key] = body.get("resolved_type")
            self.sent.append(("opened", body["type"]))
            return {"id": "n", "status": "sent", "episode": "opened"}


@pytest.fixture
def klopot():
    k = Klopot()

    class H(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            n = int(self.headers.get("Content-Length") or 0)
            out = json.dumps(k.fire(json.loads(self.rfile.read(n)))).encode()
            self.send_response(202)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    k.url = f"http://127.0.0.1:{srv.server_address[1]}/v1/fire"
    yield k
    srv.shutdown()
    srv.server_close()


def _am(k, d):
    return AlertManager({"enabled": True, "mqtt": False, "alertd": {"enabled": True, "url": k.url}},
                        None, None, state_dir=d, scope=lambda: "gw")


def test_an_outage_and_its_recovery_are_one_klopot_episode(klopot, tmp_path):
    am = _am(klopot, tmp_path)
    am.fire("error", "dev:a:down", "A", "down — not responding", episode="dev:a")
    assert am.flush(5)
    am.fire("error", "dev:a:down", "A", "down — not responding", episode="dev:a")   # re-fire
    am.fire("info", "dev:a:up", "A", "recovered — connected", episode="dev:a", resolves=True)
    assert am.flush(5)
    assert klopot.sent == [("opened", "mbg_device"), ("resolved", "mbg_device_ok")]
    assert klopot.open == {}
    am.stop()


def test_a_restart_carries_the_episode_and_evidence_closes_it(klopot, tmp_path):
    am = _am(klopot, tmp_path)
    am.fire("error", "dev:a:down", "A", "down — not responding", episode="dev:a")
    assert am.flush(5)
    am.stop()
    am2 = _am(klopot, tmp_path)                       # the gateway restarted; device came back
    EpisodeReconciler(am2, lambda e: ("good", "recovered — connected")).run_once()
    assert am2.flush(5)
    assert klopot.open == {} and klopot.sent[-1] == ("resolved", "mbg_device_ok")
    am2.stop()


def test_klopot_down_then_back_delivers_in_order(klopot, tmp_path):
    am = AlertManager({"enabled": True, "mqtt": False,
                       "alertd": {"enabled": True, "url": "http://127.0.0.1:9/v1/fire",
                                  "timeout_s": 1}},
                      None, None, state_dir=tmp_path, scope=lambda: "gw")
    am.fire("error", "dev:a:down", "A", "down", episode="dev:a")
    am.fire("info", "dev:a:up", "A", "up", episode="dev:a", resolves=True)
    am.fire("error", "dev:b:down", "B", "down", episode="dev:b")
    am.configure({"enabled": True, "mqtt": False, "alertd": {"enabled": True, "url": klopot.url}})
    am.sender.retry_now()
    assert am.flush(10)
    assert klopot.open == {"mbg:gw:dev:b": "mbg_device_ok"}
    am.stop()
