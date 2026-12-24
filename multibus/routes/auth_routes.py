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
"""Login/logout/status — session cookie auth (enabled with a generated
password on first run; off only for pre-existing configs without ui.auth).

Moved verbatim from create_api(). The enforcement middleware stays in api.py
(middlewares are app-level, not router-level); these are just the endpoints.
"""
from __future__ import annotations

import hmac
from typing import Dict

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from .. import auth as _auth


_FORWARD_ROLES = ("viewer", "operator", "admin")
_PK_LOGIN = "login (passkey)"


def _login_failed(audit, *, user: str, ip: str, action: str, status: str) -> None:
    """A refused login, coalesced per client IP (AUD-LOGIN-1): the first of a
    streak is its own entry, repeats of the same refusal from that IP are
    counted into a summary (every 10 min / when it changes / on a success),
    with the distinct usernames tried as ``notes`` — a locked-out client
    hammering the endpoint must not roll the audit away."""
    lf = getattr(audit, "login_failures", None)
    if lf is None:
        audit.append(user=user, ip=ip, action=action, status=status)
        return
    lf.repeat(("login", ip), (action, status), user=user or "-", ip=ip,
              action=action, status=status, note=user if user and user != "-" else "")


def _locked_out(audit, *, user: str, ip: str, action: str, seconds) -> HTTPException:
    """The refusal every login flow gives a locked-out IP (password, passkey
    begin and finish alike): 429 ``locked_out`` + ``retry_after_s``, audited
    through the same per-IP coalescing as the other refused logins."""
    _login_failed(audit, user=user, ip=ip, action=action, status="locked out")
    return HTTPException(status_code=429, detail={
        "error": "locked_out", "retry_after_s": int(str(seconds))})


def _login_ok(audit, ip: str) -> None:
    """A login succeeded from ``ip``: its failure streak is summarised first."""
    lf = getattr(audit, "login_failures", None)
    if lf is not None:
        lf.end(lambda g: g == ("login", ip))


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["auth"])
    config, auth_state = ctx.config, ctx.auth_state
    audit = ctx.audit_log

    def _modules_listed():
        """modules:, plus the ESP nodes service when it is only set the old way
        (ui.nodes_url) — it moved from the Devices page to the modules."""
        mods = [dict(m) for m in config.modules]
        nu = (config.ui.nodes_url or "").strip()
        if nu and not any(m['url'] == nu for m in mods):
            mods.append({'id': 'nodes', 'name': 'ESP nodes', 'icon': 'usb-plug', 'url': nu})
        return mods

    @r.get("/api/auth/status")
    async def auth_status(request: Request):
        """Whether auth is on, and the caller's current role (if any)."""
        role = None
        if auth_state.enabled:
            role = auth_state.role_for(request.cookies.get(_auth.COOKIE_NAME, ""))
        pk = getattr(ctx, "passkey_store", None)
        return {"enabled": auth_state.enabled, "role": role,
                "has_viewer": bool(auth_state.viewer_user),
                "has_operator": bool(auth_state.operator_user),
                "has_passkeys": bool(pk and pk.count),
                # a link the UI shows once signed in (never before)
                "nodes_url": (config.ui.nodes_url or "") if (role or not auth_state.enabled) else "",
                # the modules (Settings → Modules), same rule
                "modules": _modules_listed() if (role or not auth_state.enabled) else []}

    @r.post("/api/auth/login")
    def auth_login(request: Request, payload: Dict = Body(...)):
        """Log in; sets an HttpOnly session cookie. Rate-limited per IP.
        A plain ``def``: FastAPI runs it on the threadpool, so the ~0.5 s
        PBKDF2 no longer freezes every other request and the WebSocket
        broadcast (3.80.0)."""
        if not auth_state.enabled:
            return {"status": "ok", "role": "admin", "note": "auth disabled"}
        ip = request.client.host if request.client else "?"
        try:
            token, role = auth_state.login(ip, str(payload.get("username", "")),
                                           str(payload.get("password", "")))
        except PermissionError as locked:
            raise _locked_out(audit, user=str(payload.get("username", ""))[:40], ip=ip,
                              action="login", seconds=locked)
        if not token:
            _login_failed(audit, user=str(payload.get("username", ""))[:40], ip=ip,
                          action="login", status="invalid credentials")
            raise HTTPException(status_code=401, detail={"error": "invalid_credentials"})
        _login_ok(audit, ip)
        audit.append(user=str(payload.get("username", ""))[:40], ip=ip,
                     action="login", status="ok", detail={"role": role})
        # Secure flag when the UI is served over HTTPS — either by uvicorn
        # itself (tls_enabled) or by a trusted proxy (scheme rewritten from
        # X-Forwarded-Proto only when ui.trusted_proxies matches the peer)
        secure = bool(config.ui.tls_enabled) or request.url.scheme == "https"
        resp = JSONResponse({"status": "ok", "role": role})
        resp.set_cookie(_auth.COOKIE_NAME, token, httponly=True, samesite="lax",
                        secure=secure, max_age=_auth.SESSION_TTL_S, path="/")
        return resp

    @r.get("/api/auth/forward")
    async def auth_forward(request: Request):
        """Traefik forwardAuth: the gateway's login in front of a companion
        service on the same host (the nodes service under /nodes). 200 with
        the user and role in X-Mbg-User / X-Mbg-Role for a live session (the
        proxy copies them onto the forwarded request, replacing whatever the
        client sent); for a browser without one, a redirect to the gateway's
        login page; 401 for an API call. Auth-open: it checks the session
        itself.

        ``?need=<role>`` (viewer | operator | admin) refuses a lower role with
        403 — for a service that cannot read roles itself (ESPHome Device
        Builder: whoever reaches it may change every node's firmware)."""
        need = request.query_params.get("need", "viewer")
        if need not in _FORWARD_ROLES:
            return JSONResponse({"detail": f"need must be one of {', '.join(_FORWARD_ROLES)}"}, status_code=400)
        if not auth_state.enabled:
            return Response(status_code=200, headers={"X-Mbg-User": "admin", "X-Mbg-Role": "admin"})
        tok = request.cookies.get(_auth.COOKIE_NAME, "")
        role = auth_state.role_for(tok)
        ident = auth_state.identity_for(tok) if role else None
        if role and _FORWARD_ROLES.index(role) < _FORWARD_ROLES.index(need):
            return JSONResponse({"detail": f"this needs the {need} role"}, status_code=403)
        if role:
            return Response(status_code=200, headers={
                "X-Mbg-User": (ident[1] if ident else role) or role, "X-Mbg-Role": role,
                "Cache-Control": "no-store"})
        uri = request.headers.get("x-forwarded-uri", "")
        if "/api/" in uri.split("?", 1)[0] or "text/html" not in request.headers.get("accept", ""):
            return JSONResponse({"detail": "login required"}, status_code=401)
        # absolute: the proxy resolves a relative Location against ITS view of
        # this endpoint (http://multi-bus-gateway:8080/), not the browser's
        proto = request.headers.get("x-forwarded-proto", "") or request.url.scheme
        host = request.headers.get("x-forwarded-host", "") or request.headers.get("host", "")
        return RedirectResponse(f"{proto}://{host}/" if host else "/", status_code=302)

    # ── service tokens (programs) — an admin, signed in as a person ─────────
    tokens = ctx.service_tokens

    def _token_admin(request: Request) -> str:
        if getattr(request.state, "service_token", None):
            raise HTTPException(status_code=403, detail="a token cannot manage tokens")
        if not auth_state.enabled:
            return config.ui.auth_username or "admin"
        if getattr(request.state, "role", None) != "admin":
            raise HTTPException(status_code=403, detail="admin only")
        return getattr(request.state, "user", None) or "admin"

    @r.get("/api/auth/service-tokens")
    async def list_service_tokens(request: Request):
        _token_admin(request)
        return {"tokens": tokens.list(), "auth_enabled": auth_state.enabled}

    @r.post("/api/auth/service-tokens")
    def create_service_token(request: Request, payload: Dict = Body(...)):
        """Make a named token. The token is in this answer and nowhere else:
        only its hash is kept."""
        user = _token_admin(request)
        try:
            token = tokens.create(str(payload.get("name", "")), str(payload.get("role", "")))
        except ValueError as e:
            raise HTTPException(status_code=422, detail={"errors": [str(e)]})
        name = str(payload.get("name", "")).strip().lower()
        audit.append(user=user, ip=request.client.host if request.client else "-",
                     action="service token created", target=name, status="ok",
                     detail={"role": payload.get("role")})
        return {"status": "created", "name": name, "token": token}

    @r.delete("/api/auth/service-tokens/{name}")
    async def revoke_service_token(request: Request, name: str):
        user = _token_admin(request)
        if not tokens.revoke(name):
            raise HTTPException(status_code=404, detail="unknown token")
        audit.append(user=user, ip=request.client.host if request.client else "-",
                     action="service token revoked", target=name, status="ok")
        return {"status": "revoked"}

    @r.post("/api/auth/logout")
    async def auth_logout(request: Request):
        tok = request.cookies.get(_auth.COOKIE_NAME, "")
        ident = auth_state.identity_for(tok)
        if ident:
            audit.append(user=ident[1], ip=request.client.host if request.client else "-",
                         action="logout", status="ok")
        body = {"status": "ok"}
        if not auth_state.logout(tok):
            body["warning"] = _auth.REVOKE_UNSAVED
        resp = JSONResponse(body)
        resp.delete_cookie(_auth.COOKIE_NAME, path="/")
        return resp

    return r


def build_passkeys(ctx) -> APIRouter:
    """WebAuthn endpoints. Login begin/finish are auth-OPEN (a passkey holder
    is not logged in yet) and share the password path's per-IP lockout
    (AUD-LOGIN-1): a locked IP is refused at both, every finish that does not
    authenticate counts as a failure, a success clears the streak."""
    import json as _json
    from urllib.parse import urlsplit

    import webauthn
    from webauthn.helpers.structs import (AuthenticatorSelectionCriteria,
                                          PublicKeyCredentialDescriptor,
                                          ResidentKeyRequirement,
                                          UserVerificationRequirement)

    from ..passkeys import (ChallengeCache, PasskeyStore, _from_b64u,
                            rp_id_for_host)

    r = APIRouter(tags=["auth"])
    config, auth_state, audit = ctx.config, ctx.auth_state, ctx.audit_log
    store = PasskeyStore(str(ctx.config.config_path.parent / "passkeys.json"))
    ctx.passkey_store = store
    challenges = ChallengeCache()

    def _rp(request: Request) -> str:
        rp_id = rp_id_for_host(request.url.hostname)
        if rp_id is None:
            raise HTTPException(status_code=422, detail={"errors": [
                "passkeys need a hostname, not an IP — open the UI via "
                "localhost (on the box) or a LAN name like gateway.lan"]})
        return rp_id

    def _origin(request: Request, rp_id: str) -> str:
        """The browser's Origin, validated against the RP ID before it is
        trusted as the expected_origin of the ceremony."""
        origin = request.headers.get("origin", "")
        # An opaque origin ("null" — sandboxed iframe, file://, some privacy
        # modes) must never satisfy the RP check.
        if origin == "null":
            raise HTTPException(status_code=422, detail={"errors": ["opaque origin rejected"]})
        host = urlsplit(origin).hostname or ""
        if not origin or not (host == rp_id or host.endswith("." + rp_id)):
            raise HTTPException(status_code=422,
                                detail={"errors": ["origin/RP mismatch"]})
        return origin

    def _identity(request: Request):
        """(user, role) allowed to manage passkeys: the logged-in account, or
        the implicit admin while auth is still off (enroll first, enable later)."""
        if not auth_state.enabled:
            return (config.ui.auth_username or "admin"), "admin"
        role = getattr(request.state, "role", None)
        user = getattr(request.state, "user", None)
        if not role:
            raise HTTPException(status_code=401, detail="login required")
        return user or role, role

    # ── enrollment (logged-in / implicit admin) ──────────────────────────────

    @r.post("/api/auth/passkey/register/begin")
    async def register_begin(request: Request, payload: Dict = Body(default={})):
        user, role = _identity(request)
        rp_id = _rp(request)
        opts = webauthn.generate_registration_options(
            rp_id=rp_id, rp_name="Multi-Bus Gateway",
            user_name=user, user_display_name=f"{user} ({role})",
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.PREFERRED),
            exclude_credentials=[
                PublicKeyCredentialDescriptor(id=_from_b64u(c["id"]))
                for c in store.for_rp(rp_id) if c["user"] == user])
        state = challenges.put(challenge=opts.challenge, user=user, role=role,
                               rp_id=rp_id, label=str(payload.get("label", ""))[:60])
        return {"state": state, "options": _json.loads(webauthn.options_to_json(opts))}

    @r.post("/api/auth/passkey/register/finish")
    async def register_finish(request: Request, payload: Dict = Body(...)):
        user, role = _identity(request)
        meta = challenges.take(str(payload.get("state", "")))
        if not meta or meta["user"] != user:
            raise HTTPException(status_code=422, detail={"errors": ["stale or unknown ceremony — retry"]})
        rp_id = meta["rp_id"]
        try:
            ver = webauthn.verify_registration_response(
                credential=payload.get("credential"),
                expected_challenge=meta["challenge"],
                expected_rp_id=rp_id,
                expected_origin=_origin(request, rp_id))
        except Exception as e:  # noqa: BLE001 — library raises many subtypes
            raise HTTPException(status_code=422, detail={"errors": [f"registration failed: {e}"]})
        try:
            entry = store.add(cred_id=ver.credential_id, public_key=ver.credential_public_key,
                              sign_count=ver.sign_count, user=user, role=meta["role"],
                              rp_id=rp_id, label=meta["label"])
        except ValueError as e:
            raise HTTPException(status_code=409, detail={"errors": [str(e)]})
        ip = request.client.host if request.client else "-"
        audit.append(user=user, ip=ip, action="passkey registered",
                     target=entry["label"], status="ok", detail={"rp_id": rp_id})
        return {"status": "ok", "passkey": entry}

    @r.get("/api/auth/passkeys")
    async def list_passkeys(request: Request):
        user, role = _identity(request)
        return {"passkeys": store.list(user=None if role == "admin" else user),
                "user": user}

    @r.delete("/api/auth/passkeys/{cred_id}")
    async def delete_passkey(request: Request, cred_id: str):
        user, role = _identity(request)
        ok = store.delete(cred_id, user=None if role == "admin" else user)
        if not ok:
            raise HTTPException(status_code=404, detail="unknown passkey")
        audit.append(user=user, ip=request.client.host if request.client else "-",
                     action="passkey deleted", target=cred_id[:16], status="ok")
        return {"status": "deleted"}

    # ── login (auth-open) ────────────────────────────────────────────────────

    @r.post("/api/auth/passkey/login/begin")
    async def login_begin(request: Request):
        if not auth_state.enabled:
            return {"status": "ok", "note": "auth disabled"}
        ip = request.client.host if request.client else "?"
        try:
            auth_state.ensure_not_locked(ip)
        except PermissionError as locked:
            raise _locked_out(audit, user="-", ip=ip, action=_PK_LOGIN, seconds=locked)
        rp_id = _rp(request)
        creds = store.for_rp(rp_id)
        if not creds:
            raise HTTPException(status_code=404, detail={"errors": [
                f"no passkey is registered for {rp_id!r}"]})
        opts = webauthn.generate_authentication_options(
            rp_id=rp_id,
            allow_credentials=[PublicKeyCredentialDescriptor(id=_from_b64u(c["id"]))
                               for c in creds],
            user_verification=UserVerificationRequirement.PREFERRED)
        state = challenges.put(challenge=opts.challenge, rp_id=rp_id,
                               user="", role="")
        return {"state": state, "options": _json.loads(webauthn.options_to_json(opts))}

    @r.post("/api/auth/passkey/login/finish")
    async def login_finish(request: Request, payload: Dict = Body(...)):
        if not auth_state.enabled:
            return {"status": "ok", "role": "admin", "note": "auth disabled"}
        ip = request.client.host if request.client else "?"

        def _refused(user: str, status: str) -> HTTPException:
            auth_state.record_failure(ip)
            _login_failed(audit, user=user, ip=ip, action=_PK_LOGIN, status=status)
            return HTTPException(status_code=401, detail={"error": "invalid_passkey"})

        # Locked first: while locked even a valid assertion is not evaluated
        # (the password path refuses a correct password the same way).
        try:
            auth_state.ensure_not_locked(ip)
        except PermissionError as locked:
            raise _locked_out(audit, user="-", ip=ip, action=_PK_LOGIN, seconds=locked)
        meta = challenges.take(str(payload.get("state", "")))
        cred = payload.get("credential")
        if not isinstance(cred, dict):
            raise _refused("-", "malformed credential")
        entry = store.find(str(cred.get("id", "")))
        if not meta or entry is None or entry["rp_id"] != meta["rp_id"]:
            raise _refused("-", "unknown credential")
        try:
            ver = webauthn.verify_authentication_response(
                credential=cred,
                expected_challenge=meta["challenge"],
                expected_rp_id=meta["rp_id"],
                expected_origin=_origin(request, meta["rp_id"]),
                credential_public_key=_from_b64u(entry["public_key"]),
                credential_current_sign_count=int(entry["sign_count"]))
        except Exception:  # noqa: BLE001
            raise _refused(entry["user"], "verification failed")
        # The (user, role) frozen in the credential blob at ENROLLMENT time is
        # a claim, not an authorization: the account may have been renamed,
        # removed or re-roled since — config import and snapshot restore
        # rewrite identity without passing through the ui-security pruning.
        # Resolve the LIVE account and mint its CURRENT role; a passkey whose
        # username no longer exists is a dead credential. Matching mirrors
        # authenticate(): constant-time, last (least-privileged) match wins.
        live_role = None
        for _u, _rl in ((auth_state.admin_user, "admin"),
                        (auth_state.operator_user, "operator"),
                        (auth_state.viewer_user, "viewer")):
            if _u and hmac.compare_digest(
                    str(entry["user"]).encode("utf-8"), _u.encode("utf-8")):
                live_role = _rl
        if live_role is None:
            raise _refused(entry["user"], "account gone")
        auth_state.clear_failures(ip)
        store.update_sign_count(entry["id"], ver.new_sign_count)
        token = auth_state.mint_session(live_role, entry["user"])
        _login_ok(audit, ip)
        audit.append(user=entry["user"], ip=ip, action=_PK_LOGIN,
                     status="ok", detail={"role": live_role, "label": entry["label"]})
        secure = bool(config.ui.tls_enabled) or request.url.scheme == "https"
        resp = JSONResponse({"status": "ok", "role": live_role})
        resp.set_cookie(_auth.COOKIE_NAME, token, httponly=True, samesite="lax",
                        secure=secure, max_age=_auth.SESSION_TTL_S, path="/")
        return resp

    return r
