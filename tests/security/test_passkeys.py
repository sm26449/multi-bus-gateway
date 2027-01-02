# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
"""Passkeys: store CRUD, RP-ID rules, challenge cache, endpoint guards."""
import time

import pytest

from multibus.passkeys import ChallengeCache, PasskeyStore, rp_id_for_host
from tests.devices.test_devices import write_config
from tests.devices.test_devices_api import needs_tc


def test_rp_id_rules():
    assert rp_id_for_host("localhost") == "localhost"
    assert rp_id_for_host("gateway.lan") == "gateway.lan"
    assert rp_id_for_host("Gateway.LAN") == "gateway.lan"
    assert rp_id_for_host("192.168.1.207") is None      # an IP → no passkeys possible
    assert rp_id_for_host("127.0.0.1") is None
    assert rp_id_for_host("") is None


def test_store_crud_and_ownership(tmp_path):
    s = PasskeyStore(str(tmp_path / "pk.json"))
    s.add(cred_id=b"cred-1", public_key=b"pub", sign_count=0,
          user="boss", role="admin", rp_id="localhost", label="laptop")
    s.add(cred_id=b"cred-2", public_key=b"pub", sign_count=3,
          user="ops", role="operator", rp_id="gateway.lan")
    assert s.count == 2
    assert [c["user"] for c in s.for_rp("localhost")] == ["boss"]
    # list() does not leak the key material
    assert all("public_key" not in c for c in s.list())
    assert [c["label"] for c in s.list(user="boss")] == ["laptop"]
    # a delete respects the owner
    cid = s.list(user="ops")[0]["id"]
    assert s.delete(cid, user="boss") is False
    assert s.delete(cid, user="ops") is True
    assert s.count == 1
    # the sign count survives a reload
    cid = s.list()[0]["id"]
    s.update_sign_count(cid, 42)
    s2 = PasskeyStore(str(tmp_path / "pk.json"))
    assert s2.find(cid)["sign_count"] == 42


def test_challenge_cache_single_use_and_ttl():
    c = ChallengeCache(ttl_s=1)
    st = c.put(challenge=b"x", user="u")
    assert c.take(st)["user"] == "u"
    assert c.take(st) is None                            # single use
    st2 = c.put(challenge=b"y", user="u")
    time.sleep(1.1)
    assert c.take(st2) is None                           # expired


@pytest.fixture
def api(tmp_path):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    cfg = write_config(tmp_path)
    fake = SimpleNamespace(publish_callback=None)
    app, _ = create_api(cfg, fake, None, None, devices=[(d, fake) for d in cfg.devices])
    return TestClient(app, raise_server_exceptions=False)


@needs_tc
def test_register_begin_shapes_and_ip_refusal(api):
    # auth OFF → enrolment allowed as the implicit admin; the TestClient host is
    # "testserver" (a valid hostname) → correct options
    r = api.post("/api/auth/passkey/register/begin", json={"label": "laptop"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["state"] and d["options"]["rp"]["id"] == "testserver"
    assert d["options"]["user"]["name"] == "admin"
    # login/begin without passkeys → 404 only when auth is ON; with auth OFF → a note
    r = api.post("/api/auth/passkey/login/begin")
    assert r.status_code == 200 and r.json().get("note") == "auth disabled"


@needs_tc
def test_register_finish_stale_state(api):
    r = api.post("/api/auth/passkey/register/finish",
                 json={"state": "nope", "credential": {}})
    assert r.status_code == 422


@needs_tc
def test_login_guards_with_auth_on(tmp_path):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    from multibus import auth as _a
    from multibus.api import create_api
    cfg = write_config(tmp_path, extra_yaml=f"""
ui:
  auth:
    enabled: true
    username: boss
    password: "{_a.hash_password('pw')}"
""")
    fake = SimpleNamespace(publish_callback=None)
    app, _ = create_api(cfg, fake, None, None, devices=[(d, fake) for d in cfg.devices])
    c = TestClient(app, raise_server_exceptions=False)
    # no passkeys registered → 404 (an open endpoint, not 401)
    assert c.post("/api/auth/passkey/login/begin").status_code == 404
    # finish with an unknown credential → 401, and it counts for the lockout
    r = c.post("/api/auth/passkey/login/finish",
               json={"state": "x", "credential": {"id": "unknown"}})
    assert r.status_code == 401
    # enrolment needs a login when auth is ON
    assert c.post("/api/auth/passkey/register/begin", json={}).status_code == 401
    # the status has has_passkeys
    assert c.get("/api/auth/status").json()["has_passkeys"] is False


def test_a_credential_id_belongs_to_one_account(tmp_path):
    """F-17 (3.83.0): re-registering an existing credential id under another
    account used to replace (destroy) the owner's passkey."""
    import pytest
    s = PasskeyStore(str(tmp_path / "pk.json"))
    s.add(cred_id=b"cred-1", public_key=b"pub", sign_count=0, user="boss", role="admin", rp_id="gw.lan")
    with pytest.raises(ValueError):
        s.add(cred_id=b"cred-1", public_key=b"other", sign_count=0, user="ops", role="operator", rp_id="gw.lan")
    assert s.count == 1 and s.list()[0]["user"] == "boss"
    # the owner may re-register (a re-enrolment of the same authenticator)
    s.add(cred_id=b"cred-1", public_key=b"pub2", sign_count=5, user="boss", role="admin", rp_id="gw.lan")
    assert s.count == 1
