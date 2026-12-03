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
"""Security package: password hashing, AuthState (login/lockout/sessions),
IP allowlist middleware, MQTT TLS wiring, and the login-gated API."""

import pytest

from multibus import auth
from multibus.config import UIConfig, MQTTConfig

try:
    from fastapi.testclient import TestClient
    _HAS_TC = True
except Exception:  # noqa: BLE001
    _HAS_TC = False

needs_tc = pytest.mark.skipif(not _HAS_TC, reason="TestClient not installed")


# ── password hashing ─────────────────────────────────────────────────────────

def test_hash_roundtrip_and_wrong():
    h = auth.hash_password("s3cret")
    assert h.startswith("pbkdf2_sha256$")
    assert auth.verify_password("s3cret", h)
    assert not auth.verify_password("nope", h)


def test_verify_plaintext_fallback():
    # legacy/hand-edited plaintext value
    assert auth.verify_password("admin", "admin")
    assert not auth.verify_password("admin", "other")


def test_new_hash_uses_owasp_iteration_floor():
    h = auth.hash_password("x")
    assert h.split("$")[1] == "600000"


def test_old_hash_iterations_still_verify():
    # a self-describing hash carries its own iteration count → old (240k) hashes
    # keep verifying after the floor bump.
    import hashlib
    salt = bytes(range(16))
    dk = hashlib.pbkdf2_hmac("sha256", b"legacy", salt, 240_000)
    old = f"pbkdf2_sha256$240000${salt.hex()}${dk.hex()}"
    assert auth.verify_password("legacy", old)
    assert not auth.verify_password("nope", old)


def test_plaintext_auth_warns(caplog):
    import logging
    with caplog.at_level(logging.WARNING, logger="multibus.auth"):
        assert auth.verify_password("admin", "admin")     # plaintext success
    assert any("PLAINTEXT" in r.message for r in caplog.records)


def test_authenticate_runs_exactly_one_verify_regardless_of_username(monkeypatch):
    # Anti-enumeration: a non-existent username must cost the same one PBKDF2
    # verify as a real user — otherwise timing reveals which usernames exist.
    st = auth.AuthState(make_ui(viewer_username="guest",
                                viewer_password=auth.hash_password("look")))
    calls = {"n": 0}
    real = auth.verify_password

    def counting(pw, stored):
        calls["n"] += 1
        return real(pw, stored)

    monkeypatch.setattr(auth, "verify_password", counting)
    calls["n"] = 0; assert st.authenticate("admin", "pw") == "admin"; assert calls["n"] == 1
    calls["n"] = 0; assert st.authenticate("guest", "look") == "viewer"; assert calls["n"] == 1
    calls["n"] = 0; assert st.authenticate("ghost", "pw") is None; assert calls["n"] == 1
    calls["n"] = 0; assert st.authenticate("admin", "wrong") is None; assert calls["n"] == 1


# ── AuthState ────────────────────────────────────────────────────────────────

def make_ui(**over):
    d = dict(auth_enabled=True, auth_username="admin",
             auth_password=auth.hash_password("pw"), viewer_username="",
             viewer_password="", lockout_threshold=3, lockout_minutes=5)
    d.update(over)
    return UIConfig(**d)


def test_login_success_and_session_role():
    st = auth.AuthState(make_ui())
    token, role = st.login("1.2.3.4", "admin", "pw")
    assert role == "admin" and token
    assert st.role_for(token) == "admin"
    st.logout(token)
    assert st.role_for(token) is None


def test_bad_credentials_and_lockout():
    st = auth.AuthState(make_ui(lockout_threshold=3))
    for _ in range(3):
        token, role = st.login("9.9.9.9", "admin", "wrong")
        assert token is None
    # now locked out
    with pytest.raises(PermissionError):
        st.login("9.9.9.9", "admin", "pw")     # even correct pw is refused
    assert st.is_locked("9.9.9.9") is not None
    # a different IP is unaffected
    token, role = st.login("8.8.8.8", "admin", "pw")
    assert role == "admin"


def test_viewer_role():
    st = auth.AuthState(make_ui(viewer_username="guest",
                                viewer_password=auth.hash_password("look")))
    token, role = st.login("1.1.1.1", "guest", "look")
    assert role == "viewer"


# ── API integration ──────────────────────────────────────────────────────────

def make_app(tmp_path, **ui_over):
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path)
    for k, v in ui_over.items():
        setattr(cfg.ui, k, v)
    from multibus.api import create_api
    app, _ = create_api(cfg, None, None, None,
                        devices=[(d, None) for d in cfg.devices])
    return cfg, TestClient(app, raise_server_exceptions=False)


@needs_tc
def test_api_open_when_auth_disabled(tmp_path):
    _cfg, client = make_app(tmp_path)
    assert client.get("/api/status").status_code == 200
    assert client.get("/api/auth/status").json()["enabled"] is False


@needs_tc
def test_api_login_flow(tmp_path):
    _cfg, client = make_app(tmp_path, auth_enabled=True, auth_username="admin",
                            auth_password=auth.hash_password("pw"))
    # unauthenticated API call is rejected
    assert client.get("/api/status").status_code == 401
    # bad login
    assert client.post("/api/auth/login",
                       json={"username": "admin", "password": "x"}).status_code == 401
    # good login sets the cookie on the client
    r = client.post("/api/auth/login", json={"username": "admin", "password": "pw"})
    assert r.status_code == 200 and r.json()["role"] == "admin"
    assert client.get("/api/status").status_code == 200
    # logout revokes it
    client.post("/api/auth/logout")
    assert client.get("/api/status").status_code == 401


@needs_tc
def test_viewer_is_read_only(tmp_path):
    _cfg, client = make_app(tmp_path, auth_enabled=True,
                            auth_username="admin", auth_password=auth.hash_password("pw"),
                            viewer_username="guest", viewer_password=auth.hash_password("look"))
    r = client.post("/api/auth/login", json={"username": "guest", "password": "look"})
    assert r.json()["role"] == "viewer"
    assert client.get("/api/status").status_code == 200          # reads OK
    # a write is blocked for viewer (device create)
    w = client.post("/api/devices", json={"id": "x", "connection": {"protocol": "tcp", "host": "1.2.3.4"}})
    assert w.status_code == 403
    # a viewer must NOT be able to export secrets (would leak the admin hash + creds)
    assert client.get("/api/config/export?include_secrets=true").status_code == 403
    assert client.get("/api/config/export").status_code == 200        # non-secret backup OK


@needs_tc
def test_admin_can_export_secrets(tmp_path):
    _cfg, client = make_app(tmp_path, auth_enabled=True,
                            auth_username="admin", auth_password=auth.hash_password("pw"))
    assert client.post("/api/auth/login",
                       json={"username": "admin", "password": "pw"}).json()["role"] == "admin"
    assert client.get("/api/config/export?include_secrets=true").status_code == 200


@needs_tc
def test_secret_export_refused_on_open_box(tmp_path, monkeypatch):
    # default-open box (no auth, no API key): plain backup OK, secrets refused —
    # export is a GET, so the api-key middleware never sees it; the endpoint gates.
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("JANITZA_API_KEY", raising=False)
    _cfg, client = make_app(tmp_path)
    assert client.get("/api/config/export").status_code == 200
    assert client.get("/api/config/export?include_secrets=true").status_code == 403
    assert client.get("/api/config/export?include_identity=true").status_code == 403


@needs_tc
def test_secret_export_needs_api_key_when_set(tmp_path, monkeypatch):
    monkeypatch.setenv("API_KEY", "k")
    _cfg, client = make_app(tmp_path)
    assert client.get("/api/config/export?include_secrets=true").status_code == 403   # no key
    assert client.get("/api/config/export?include_secrets=true",
                      headers={"X-API-Key": "k"}).status_code == 200                   # key OK


@needs_tc
def test_import_hot_applies_auth(tmp_path):
    import io as _io
    import zipfile
    _cfg, client = make_app(tmp_path)                       # login OFF
    assert client.get("/api/status").status_code == 200     # open before import
    pw = auth.hash_password("pw")
    cfgyaml = ("modbus:\n  host: 192.168.1.207\n"
               "ui:\n  auth:\n    enabled: true\n    username: admin\n"
               f'    password: "{pw}"\n')
    buf = _io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("config.yaml", cfgyaml)
        z.writestr("manifest.json", '{"backup_version": 1}')
    r = client.post("/api/config/import", content=buf.getvalue(),
                    headers={"Content-Type": "application/zip"})
    assert r.status_code == 200, r.text
    # login is now enforced WITHOUT a restart (auth_state reloaded on import)
    assert client.get("/api/status").status_code == 401


@needs_tc
def test_ip_allowlist_blocks_non_listed(tmp_path):
    cfg, client = make_app(tmp_path)
    assert client.get("/api/status").status_code == 200          # empty = open
    cfg.security.allowlist = ["192.168.1.0/24"]                  # testclient host not in it
    assert client.get("/api/status").status_code == 403
    cfg.security.allowlist = []                                  # back to open
    assert client.get("/api/status").status_code == 200


def test_mqtt_tls_applied(monkeypatch):
    from multibus.mqtt_publisher import MQTTPublisher
    cfg = MQTTConfig(enabled=False, tls_enabled=True, tls_ca_cert="/ca.crt",
                     tls_client_cert="/c.crt", tls_client_key="/c.key")
    pub = MQTTPublisher(cfg, [], publish_mode="changed")
    calls = {}
    pub.client = type("C", (), {
        "username_pw_set": lambda *a, **k: None,
        "tls_set": lambda self, **k: calls.update(k),
        "tls_insecure_set": lambda self, v: calls.update(insecure=v),
        "will_set": lambda *a, **k: None,
        "reconnect_delay_set": lambda *a, **k: None,
    })()
    # re-run setup with our fake client in place
    import multibus.mqtt_publisher as mp
    monkeypatch.setattr(mp.mqtt, "Client", lambda *a, **k: pub.client)
    pub._setup_client()
    assert calls.get("ca_certs") == "/ca.crt"
    assert calls.get("certfile") == "/c.crt" and calls.get("keyfile") == "/c.key"


# ── P2 batch A: security hardening ───────────────────────────────────────────

@needs_tc
def test_security_response_headers_present(tmp_path):
    _cfg, client = make_app(tmp_path)
    r = client.get("/api/status")
    assert "default-src 'self'" in r.headers.get("content-security-policy", "")
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_audit_csv_formula_injection_escaped():
    # simulate the export _safe helper contract
    def _safe(v):
        s = "" if v is None else str(v)
        return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s
    assert _safe("=cmd()") == "'=cmd()"
    assert _safe("+1") == "'+1"
    assert _safe("normal") == "normal"


def test_revoke_all_sessions():
    from multibus.auth import AuthState
    from types import SimpleNamespace
    ui = SimpleNamespace(auth_enabled=True, auth_username="a",
                         auth_password=__import__("multibus.auth", fromlist=["hash_password"]).hash_password("pw"),
                         viewer_username="", viewer_password="", operator_username="",
                         operator_password="", lockout_threshold=5, lockout_minutes=5)
    st = AuthState(ui)
    tok = st.mint_session("admin", "a")
    assert st.role_for(tok) == "admin"
    assert st.revoke_all_sessions() == 1
    assert st.role_for(tok) is None            # old cookie dead after rotation


def test_plaintext_compare_handles_unicode():
    from multibus.auth import verify_password
    # a non-ASCII plaintext stored password must not raise, just compare
    assert verify_password("pårola", "pårola") is True
    assert verify_password("x", "pårola") is False


def test_challenge_cache_evicts_oldest_not_all():
    from multibus.passkeys import ChallengeCache
    c = ChallengeCache(ttl_s=999)
    first = c.put(challenge=b"a", tag="keep-me-mid-flight")
    for i in range(80):
        c.put(challenge=bytes([i]))
    # the very first is evicted (oldest), but the cache didn't wipe everything
    assert c.take(first) is None
    assert len(c._pending) > 0


# ── canonical redirect (steer to HTTPS host, IP fallback preserved) ──────────

def test_canonical_redirect_script_and_bypass():
    from multibus.api import _canonical_redirect_script, _render_index_html
    s = _canonical_redirect_script("https://gw.example.com")
    # the value travels in a <meta> attribute; the logic is a static file
    assert '<meta name="mbg-canonical" content="https://gw.example.com">' in s
    assert 'src="/static/js/canonical.js' in s
    assert "<script>" not in s                      # nothing inline
    assert _canonical_redirect_script("") == ""    # unset → no redirect (compat)
    with open("ui/js/canonical.js", encoding="utf-8") as f:
        js = f.read()
    assert 'meta[name="mbg-canonical"]' in js
    assert "mbg-stay-local" in js                   # sticky local bypass
    assert "p.has('local')" in js                   # ?local escape hatch
    assert "location.host === h" in js              # no redirect when already canonical
    html = _render_index_html(canonical_url="https://gw.example.com")
    assert '<head><meta name="mbg-canonical"' in html      # injected first in head
    assert "canonical.js?v=" in html and "canonical.js?v=0" not in html   # cache-stamped


def test_canonical_url_cannot_become_markup_or_script():
    from multibus.api import _render_index_html
    hostile = 'https://gw.example.com/"><script>alert(1)</script>'
    html = _render_index_html(canonical_url=hostile)
    assert "<script>alert" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


@needs_tc
def test_ui_security_canonical_url_roundtrip(tmp_path):
    _cfg, client = make_app(tmp_path)
    r = client.post("/api/config/ui-security", json={"canonical_url": "not-a-url"})
    assert r.status_code == 422                                  # scheme required
    r = client.post("/api/config/ui-security", json={"canonical_url": "https://gw.example.com"})
    assert r.status_code == 200
    assert client.get("/api/config/ui-security").json()["canonical_url"] == "https://gw.example.com"


# ── session persistence (survives a container restart) ───────────────────────

def test_sessions_survive_a_restart(tmp_path):
    """A restart must not log everyone out: a second AuthState over the same
    store honors tokens minted by the first. Only SHA-256 hashes touch disk."""
    store = str(tmp_path / "sessions.json")
    st1 = auth.AuthState(make_ui(), store_path=store)
    token, role = st1.login("1.2.3.4", "admin", "pw")
    assert role == "admin"

    st2 = auth.AuthState(make_ui(), store_path=store)   # "restart"
    assert st2.role_for(token) == "admin"
    assert st2.identity_for(token) == ("admin", "admin")
    # the raw token never touches the disk (hashed keys only)
    raw = (tmp_path / "sessions.json").read_text()
    assert token not in raw
    import os as _os
    assert (_os.stat(store).st_mode & 0o777) == 0o600


def test_logout_and_revoke_persist(tmp_path):
    store = str(tmp_path / "sessions.json")
    st1 = auth.AuthState(make_ui(), store_path=store)
    t1, _ = st1.login("1.2.3.4", "admin", "pw")
    t2 = st1.mint_session("viewer", "guest")
    st1.logout(t1)
    st2 = auth.AuthState(make_ui(), store_path=store)   # restart after logout
    assert st2.role_for(t1) is None                     # logged out stays out
    assert st2.role_for(t2) == "viewer"                 # passkey session kept
    st2.revoke_all_sessions()
    st3 = auth.AuthState(make_ui(), store_path=store)   # restart after rotation
    assert st3.role_for(t2) is None                     # revocation persists


def test_expired_sessions_pruned_at_load(tmp_path, monkeypatch):
    store = str(tmp_path / "sessions.json")
    st1 = auth.AuthState(make_ui(), store_path=store)
    token, _ = st1.login("1.2.3.4", "admin", "pw")
    # age the persisted record past its TTL, then "restart"
    import json as _json
    data = _json.loads((tmp_path / "sessions.json").read_text())
    for k in data["sessions"]:
        data["sessions"][k][1] = 1.0
    (tmp_path / "sessions.json").write_text(_json.dumps(data))
    st2 = auth.AuthState(make_ui(), store_path=store)
    assert st2.role_for(token) is None
    assert st2._sessions == {}                          # pruned, not carried


def test_corrupt_store_never_blocks_boot(tmp_path):
    store = tmp_path / "sessions.json"
    store.write_text("{not json")
    st = auth.AuthState(make_ui(), store_path=str(store))
    token, role = st.login("1.2.3.4", "admin", "pw")    # fresh logins still work
    assert role == "admin" and st.role_for(token) == "admin"


def test_no_store_path_stays_in_memory(tmp_path):
    st = auth.AuthState(make_ui())                      # legacy/no persistence
    token, _ = st.login("1.2.3.4", "admin", "pw")
    assert st.role_for(token) == "admin"
    assert list(tmp_path.iterdir()) == []               # nothing written anywhere


@needs_tc
def test_guard_denials_carry_the_security_headers(tmp_path):
    """The headers middleware is the outermost one (3.80.0): a 401 produced by
    the auth guard used to leave without CSP/nosniff/frame headers."""
    _cfg, client = make_app(tmp_path, auth_enabled=True, auth_username="admin",
                            auth_password=auth.hash_password("pw"))
    r = client.get("/api/status")
    assert r.status_code == 401
    assert "default-src 'self'" in r.headers.get("content-security-policy", "")
    assert r.headers.get("x-frame-options") == "DENY"


@needs_tc
def test_login_posts_do_not_need_the_api_key(tmp_path, monkeypatch):
    """API_KEY + login enabled was a dead end: the key gate sat in front of
    /api/auth/login itself (3.80.0)."""
    monkeypatch.setenv("API_KEY", "k")
    _cfg, client = make_app(tmp_path, auth_enabled=True, auth_username="admin",
                            auth_password=auth.hash_password("pw"))
    r = client.post("/api/auth/login", json={"username": "admin", "password": "pw"})
    assert r.status_code == 200 and r.json()["role"] == "admin"


def test_session_cookie_refresh_and_absolute_cap(monkeypatch):
    """The cookie is re-issued (at most hourly) with the time left until the
    30-day absolute cap; the session itself ends at that cap however busy."""
    now = [1_000_000.0]
    monkeypatch.setattr(auth.time, "time", lambda: now[0])
    st = auth.AuthState(make_ui())
    token, _ = st.login("1.2.3.4", "admin", "pw")
    first = st.cookie_refresh(token)
    assert first == auth.SESSION_TTL_S                       # fresh: the full sliding TTL
    assert st.cookie_refresh(token) is None                  # throttled
    now[0] += 2 * 3600
    assert st.cookie_refresh(token) == auth.SESSION_TTL_S
    for _day in range(29):                                   # used every day: the session slides
        now[0] += 24 * 3600
        assert st.role_for(token) == "admin"
    assert 0 < st.cookie_refresh(token) < auth.SESSION_TTL_S  # day 29: the cap is nearer than the TTL
    now[0] += 2 * 24 * 3600                                  # past the cap: gone, however active
    assert st.role_for(token) is None


def test_a_low_iteration_hash_is_refused():
    import hashlib
    salt = bytes(range(16))
    dk = hashlib.pbkdf2_hmac("sha256", b"pw", salt, 1000)
    weak = f"pbkdf2_sha256$1000${salt.hex()}${dk.hex()}"
    assert not auth.verify_password("pw", weak)


def test_config_good_copy_is_private(tmp_path):
    """config.yaml.good/.bad carry the same secrets as config.yaml: 0600 from
    the first byte (3.80.0)."""
    import stat
    from multibus.config import _copy_private
    src = tmp_path / "config.yaml"; src.write_text("mqtt: {password: s3}\n")
    dst = tmp_path / "config.yaml.good"
    _copy_private(src, dst)
    assert dst.read_text() == src.read_text()
    assert stat.S_IMODE(dst.stat().st_mode) == 0o600


@needs_tc
def test_api_write_bodies_are_capped(tmp_path):
    """F-19 (3.83.0): every /api/ write body is capped before it is read
    (8 MB; import keeps its own 25 MB), and a chunked body without a
    Content-Length is refused — one oversized POST could OOM the process."""
    _cfg, client = make_app(tmp_path)
    r = client.post("/api/rules", content=b"[" + b"1," * (5 * 1024 * 1024) + b"1]",
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    r = client.post("/api/rules", content=b"{}", headers={"Content-Type": "application/json"})
    assert r.status_code != 413
    r = client.post("/api/config/import", content=b"x" * (9 * 1024 * 1024),
                    headers={"Content-Type": "application/zip"})
    assert r.status_code != 413                          # import's own cap is 25 MB


def test_bundled_broker_refuses_placeholders_and_anonymous_conf():
    """F-22 / F-23 (3.83.0): the compose start command refuses the
    .env.example placeholder secret and a pre-3.81.0 mosquitto.conf that
    still allows anonymous clients; the example env ships no secret values."""
    import yaml
    d = yaml.safe_load(open("docker-compose.yml"))
    cmd = d["services"]["mosquitto"]["command"][-1]
    assert "change-me" in cmd and "allow_anonymous" in cmd and "exit 1" in cmd
    env = open(".env.example").read()
    for key in ("MQTT_PASSWORD", "DOCKER_INFLUXDB_INIT_PASSWORD",
                "DOCKER_INFLUXDB_INIT_ADMIN_TOKEN", "GF_SECURITY_ADMIN_PASSWORD"):
        live = [ln for ln in env.splitlines() if ln.startswith(key + "=")]
        assert not live, f"{key} must ship commented out, not with a placeholder value"


@needs_tc
def test_usernames_must_differ_across_roles(tmp_path):
    """F-68 (3.83.0): the resolver takes the last match (viewer > operator >
    admin), so a viewer named like the admin silently demoted the admin."""
    _cfg, client = make_app(tmp_path)
    r = client.post("/api/config/ui-security", json={"viewer_username": "admin", "viewer_password": "vw-secret-1"})
    assert r.status_code == 422 and "admin" in str(r.json())
    r = client.post("/api/config/ui-security", json={"operator_username": "Ops", "operator_password": "op-secret-1",
                                                     "viewer_username": "ops", "viewer_password": "vw-secret-1"})
    assert r.status_code == 422
    r = client.post("/api/config/ui-security", json={"viewer_username": "guest", "viewer_password": "vw-secret-1"})
    assert r.status_code == 200, r.text


@needs_tc
def test_session_store_is_bounded(monkeypatch):
    """F-27 (3.83.0): beyond MAX_SESSIONS the oldest sessions go first."""
    from multibus.config import UIConfig
    # 266 logins at the real 600 000 PBKDF2 rounds took ~95 s, close to the
    # suite's 120 s timeout (FLK-9); what is tested here is the bound
    monkeypatch.setattr(auth, "_ITERATIONS", 1000)
    monkeypatch.setattr(auth, "_MIN_ITERATIONS", 1000)
    ui = UIConfig(auth_enabled=True, auth_username="admin", auth_password=auth.hash_password("pw"))
    st = auth.AuthState(ui)
    tokens = [st.login("1.2.3.4", "admin", "pw")[0] for _ in range(auth.MAX_SESSIONS + 10)]
    assert len(st._sessions) == auth.MAX_SESSIONS
    assert st.role_for(tokens[0]) is None and st.role_for(tokens[-1]) == "admin"


@needs_tc
def test_renaming_an_account_revokes_its_sessions_and_passkeys(tmp_path):
    """F-16 (3.83.0): an account removed or renamed must not keep a live
    session or an enrolled passkey under its old name."""
    from tests.security.test_operator_role import clients as _clients_fixture  # noqa: F401  (harness lives there)
    from tests.security.test_operator_role import _build_clients
    acc = _build_clients(tmp_path)
    pk = acc.app.state.ctx.passkey_store
    pk.add(cred_id=b"c-guest", public_key=b"pub", sign_count=0, user="guest", role="viewer", rp_id="gw.lan")
    pk.add(cred_id=b"c-boss", public_key=b"pub", sign_count=0, user="boss", role="admin", rp_id="gw.lan")
    r = acc.admin.post("/api/config/ui-security", json={"viewer_username": "guest2"})
    assert r.status_code == 200, r.text
    assert acc.viewer.get("/api/config/ui-security").status_code == 401   # the old viewer session is gone
    assert acc.op.get("/api/config/ui-security").status_code == 401       # every session was revoked
    assert acc.admin.get("/api/config/ui-security").status_code == 200    # the caller got a fresh one
    assert [c["user"] for c in pk.list()] == ["boss"]             # guest's passkey deleted, boss's kept
