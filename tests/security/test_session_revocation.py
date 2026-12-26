# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Codex lot L08: an ended session is ended everywhere (CX-SEC-01/02/04, ADR-0066)."""
import asyncio
import io
import json
import os
import time
import zipfile
from types import SimpleNamespace

import pytest

from multibus import auth
from multibus.api.ws import WebSocketManager
from tests.devices.test_devices_api import needs_tc


def _state(path):
    ui = SimpleNamespace(auth_enabled=True, auth_username="admin", auth_password=auth.hash_password("x" * 12),
                         viewer_username="", viewer_password="", operator_username="", operator_password="",
                         lockout_threshold=5, lockout_minutes=5)
    return auth.AuthState(ui, store_path=str(path))


def _no_write(monkeypatch):
    real = os.replace
    monkeypatch.setattr(auth.os, "replace", lambda a, b: (_ for _ in ()).throw(OSError("disk full")))
    return lambda: monkeypatch.setattr(auth.os, "replace", real)


def test_a_session_ended_on_a_full_disk_does_not_come_back(tmp_path, monkeypatch):
    path = tmp_path / "sessions.json"
    st = _state(path)
    tok = st.mint_session("admin", "admin")
    _no_write(monkeypatch)
    assert st.logout(tok) is True                       # the file went: nothing to restore
    assert _state(path).role_for(tok) is None


def test_when_nothing_can_be_done_on_disk_it_is_said_and_tried_again(tmp_path, monkeypatch):
    path = tmp_path / "sessions.json"
    st = _state(path)
    tok, other = st.mint_session("admin", "admin"), st.mint_session("admin", "admin")
    heal = _no_write(monkeypatch)
    unlink = os.unlink
    monkeypatch.setattr(auth.os, "unlink", lambda p: (_ for _ in ()).throw(PermissionError("read-only")))
    assert st.logout(tok) is False and st.revocation_unsaved
    assert st.role_for(tok) is None                     # ended here all the same
    heal()
    monkeypatch.setattr(auth.os, "unlink", unlink)
    st._last_retry = 0.0
    assert st.role_for(other) == "admin"                # any request tries again
    assert not st.revocation_unsaved
    again = _state(path)
    assert again.role_for(tok) is None and again.role_for(other) == "admin"


def test_revoking_everyone_on_a_full_disk_leaves_nobody(tmp_path, monkeypatch):
    path = tmp_path / "sessions.json"
    st = _state(path)
    toks = [st.mint_session("admin", "admin") for _ in range(3)]
    _no_write(monkeypatch)
    assert st.revoke_all_sessions() == 3
    after = _state(path)
    assert [after.role_for(t) for t in toks] == [None] * 3


class _Socket:
    def __init__(self):
        self.got, self.closed = [], None

    async def accept(self):
        pass

    async def send_text(self, data):
        self.got.append(json.loads(data))

    async def close(self, code=1000):
        self.closed = code


def test_an_ended_session_gets_no_further_message(tmp_path):
    st = _state(tmp_path / "s.json")
    a, b = st.mint_session("admin", "admin"), st.mint_session("viewer", "v")

    async def run():
        m, sa, sb = WebSocketManager(), _Socket(), _Socket()
        await m.connect(sa, lambda: st.identity_for(a) is not None)
        await m.connect(sb, lambda: st.identity_for(b) is not None)
        await m.broadcast({"n": 1})
        st.logout(a)
        await m.broadcast({"n": 2})
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert (len(sa.got), sa.closed) == (1, 1008) and (len(sb.got), sb.closed) == (2, None)
        st.revoke_all_sessions()
        await m.broadcast({"n": 3})
        assert len(sb.got) == 2 and not m.active_connections and not m._allowed
    asyncio.run(run())


def test_an_open_socket_does_not_keep_its_session_alive(tmp_path):
    st = _state(tmp_path / "s.json")
    tok = st.mint_session("admin", "admin")
    key = auth._token_key(tok)
    role, _exp, user, created = st._sessions[key]
    st._sessions[key] = (role, time.time() + 0.05, user, created)
    assert st.identity_for(tok) and st.identity_for(tok)
    time.sleep(0.1)
    assert st.identity_for(tok) is None


@needs_tc
def test_the_stream_ends_when_the_session_does(tmp_path):
    from fastapi.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect
    from multibus.api import create_api
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path)
    cfg.ui.auth_enabled, cfg.ui.auth_password = True, auth.hash_password("a long password")
    fake = SimpleNamespace(publish_callback=None)
    app, _ = create_api(cfg, fake, None, None, devices=[(d, fake) for d in cfg.devices])
    st = app.state.ctx.auth_state
    c = TestClient(app)
    c.cookies.set(auth.COOKIE_NAME, st.mint_session("admin", "admin"))
    with c.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "init"
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"
        st.revoke_all_sessions()
        ws.send_json({"type": "ping"})
        with pytest.raises(WebSocketDisconnect):
            for _ in range(3):
                ws.receive_json()


def test_an_import_error_does_not_repeat_the_secrets_of_a_url():
    from multibus.lifecycle.snapshots import validate_bundle
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("config.yaml", "devices:\n- id: m\n  connection:\n    url: "
                                  "http://bob:hunter2@8.8.8.8/x?token=s3cret\n")
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as z:
        text = " ".join(validate_bundle(z))
    assert "8.8.8.8" in text and "hunter2" not in text and "s3cret" not in text and "bob" not in text
