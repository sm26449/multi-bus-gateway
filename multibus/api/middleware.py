# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""HTTP middleware + security guards, extracted whole from create_api (P0.8b squeeze).

``Middleware.__init__`` registers, on the ``app`` passed to it, the same guards in the same
order ``create_api`` did: the ``ConfigSaveBlocked`` exception handler, then the allowlist /
write / standby / auth / snapshot-trigger / audit guards, and finally the security-headers
wrapper (registered last → outermost). Bodies are verbatim closures; the per-request policy
constants moved with them to module scope. Collaborators are an explicit keyword constructor;
``req_user`` / ``req_ip`` / ``ip_allowed`` are exposed for ApiCtx and the websocket. Build it
late, after every collaborator binds; CORS + GZip stay in create_api (added earlier, so the
middleware stack order is preserved).
"""
from __future__ import annotations

import hmac
import json
import logging
import re as _re

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

from multibus import auth as _auth
from multibus.api.ui_assets import _render_index_html
from multibus.core import api_contract as contract, storage, why
from multibus.core.config import ConfigSaveBlocked
from multibus.core.cut_short import CutShortMiddleware
from multibus.core.ip_allow import metrics_peer_allowed, parse_networks, peer_in_networks
from multibus.service_tokens import bearer as _bearer

logger = logging.getLogger("multibus.api")  # preserve caplog logger name

# --- per-request policy constants (moved verbatim from create_api) -----------
_CSP = ("default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "font-src 'self' data:; "
        "img-src 'self' data:; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")

_open_writes = {"/api/query/register", "/api/query/batch",
                # the credential-establishing POSTs: an API key gate in front
                # of them made API_KEY + login unusable together (3.80.0)
                "/api/auth/login", "/api/auth/passkey/login/begin",
                "/api/auth/passkey/login/finish",
                "/api/auth/logout"}  # POST but read-only (any role ends its own session)

_OPERATOR_WRITE_PREFIXES = ("/api/bus-trace", "/api/diagnostics", 
                            "/api/discover", "/api/query",
                            "/api/previews",          # the read preview (ADR-0031 §5)
                            "/api/bus-scan",          # the bus scan / Listen for addresses (L3.7)
                            "/api/auth/logout", "/api/alerts/test", "/api/alarms/ack",
                            "/api/drm/reset",         # ending a stop is a live action (ADR-0099)
                            "/api/config/reload-registers",
                            # self-service passkey enrollment/removal
                            "/api/auth/passkey", "/api/auth/passkeys")

_HA_WRITES = {"/api/role", "/api/alerts/fire", "/api/state/mirror", "/api/state/config"}

_auth_open = {"/api/languages",            # the words of the sign-in page itself
              "/api/auth/login", "/api/auth/status", "/health", "/metrics", "/favicon.ico",
              "/api/auth/forward",     # checks the session itself (Traefik forwardAuth)
              # passkey assertion happens BEFORE a session exists
              "/api/auth/passkey/login/begin", "/api/auth/passkey/login/finish"}

_auth_open_prefixes = ("/static/", "/api/languages/")

_STANDBY_REFUSED = _re.compile(
    r"^/api/(discover/(modbus|sunspec)(/|$)|query/|diagnostics/probe$|meters(/|$)"
    r"|devices/test$|devices/[^/]+/test$|endpoints/[^/]+/test$|devices/[^/]+/rest-push/test$"
    r"|previews$|devices/[^/]+/preview$|bus-scan$"
    r"|bridges/[^/]+/(scan|probe|ports/[^/]+/scan)$|device-templates/identify-test$)")

# ADR-0056 (A5-02/A5-03): audit and snapshots are decided from the MATCHED ROUTE
# TEMPLATE and the method, never from words in the path — an id may itself be
# `test` or `preview` (`DELETE /api/devices/test` used to escape both). Every
# successful non-GET write under /api/ is a configuration change and leaves a
# restore point, unless its route is an ACTION below: a request that changes no
# file of the snapshot bundle (a test, probe, scan or preview; a command run;
# runtime state kept outside the bundle; identity; the bundle operations, which
# snapshot themselves). tests/security/test_security_a5.py holds every mutating
# route in a config/action table — a new route fails there until it is classified.
ACTION_ROUTES = frozenset({
    # reads, probes, tests, previews, scans, discovery
    "POST /api/query/batch", "POST /api/query/register", "POST /api/diagnostics/probe",
    "POST /api/discover/esphome", "POST /api/discover/modbus/scan", "POST /api/discover/modbus/units",
    "POST /api/discover/mqtt/browse", "POST /api/discover/sunspec",
    "POST /api/previews", "DELETE /api/previews/{job}", "POST /api/bus-scan", "DELETE /api/bus-scan/{job}",
    "POST /api/bus-trace/config", "POST /api/bridges/discover", "POST /api/bridges/{bridge_id}/probe",
    "POST /api/bridges/{bridge_id}/ports/{port}/scan", "POST /api/canonical-fields/guess",
    "POST /api/devices/components/discover", "POST /api/devices/{device_id}/components/discover",
    "POST /api/device-templates/check", "POST /api/device-templates/check-expression",
    "POST /api/device-templates/identify-test", "POST /api/rules/validate", "POST /api/quick-actions/check",
    "POST /api/rules/yaml/dump", "POST /api/rules/yaml/load",
    "POST /api/devices/test", "POST /api/devices/{device_id}/test", "POST /api/endpoints/{endpoint_id}/test",
    "POST /api/devices/{device_id}/rest-push/test", "POST /api/devices/{device_id}/calculated/test",
    "POST /api/devices/{device_id}/payload-sample", "POST /api/devices/{device_id}/preview",
    "POST /api/alerts/test", "POST /api/alerts/fire", "POST /api/alarms/ack",
    # a device or installation DOES something (SNAP-CMD-1)
    "POST /api/devices/{device_id}/write", "POST /api/devices/{device_id}/commands/{name}",
    "POST /api/devices/{device_id}/commands/{name}/dry-run", "POST /api/devices/{device_id}/actions/power_limit",
    "POST /api/endpoints/{endpoint_id}/groups/{group_id}/commands/{name}",
    "POST /api/endpoints/{endpoint_id}/groups/{group_id}/actions/power_limit",
    # runtime state, kept outside the bundle (rules_state.json, the VBMS state, the host, the bridge)
    "POST /api/rules/{rule_id}/force", "DELETE /api/rules/{rule_id}/force",
    "POST /api/rules/{rule_id}/override",
    "POST /api/rules/{rule_id}/clamp", "DELETE /api/rules/{rule_id}/clamp",
    "POST /api/sequences/{sid}/run", "POST /api/sequences/{sid}/cancel",
    "POST /api/quick-actions/{aid}/run", "POST /api/quick-actions/{aid}/stop", "POST /api/quick-actions/{aid}/dry-run",
    "POST /api/drm/reset",
    "POST /api/vbms/{instance_id}/arm", "POST /api/vbms/{instance_id}/disarm",
    "POST /api/vbms/{instance_id}/packs/{pack}/clear", "POST /api/can-interfaces/{name}",
    "POST /api/bridges/{bridge_id}/ports/{key}/serial", "POST /api/bridges/{bridge_id}/ports/{key}/enable",
    # identity and the HA partner (auth routes audit themselves; SNAP-PASSKEY-1)
    "POST /api/auth/login", "POST /api/auth/logout", "POST /api/auth/passkey/login/begin",
    "POST /api/auth/passkey/login/finish", "POST /api/auth/passkey/register/begin",
    "POST /api/auth/passkey/register/finish", "POST /api/auth/service-tokens",
    "DELETE /api/auth/service-tokens/{name}", "DELETE /api/auth/passkeys/{cred_id}",
    "PUT /api/role", "POST /api/state/config", "POST /api/state/mirror",
    # a retention in InfluxDB, not in config.yaml
    "POST /api/history/storage/{bucket}/keep",
    # which new version is not to be said again: kept outside the bundle
    "POST /api/updates/hide",
    # the bundle operations (each takes its own pre-op snapshot, or is one)
    "POST /api/config/import", "POST /api/config/snapshots", "POST /api/config/snapshots/{sid}/restore",
    "DELETE /api/config/snapshots/{sid}", "POST /api/config/reload-registers", "POST /api/config/apply",
})

# writes that leave no audit line: the read-only helpers and live tests as before
# (exact routes now), and /api/auth/*, which audits itself with its own detail
AUDIT_SKIP_ROUTES = frozenset({
    "POST /api/query/batch", "POST /api/query/register", "POST /api/diagnostics/probe",
    "POST /api/discover/esphome", "POST /api/discover/modbus/scan", "POST /api/discover/modbus/units",
    "POST /api/discover/mqtt/browse", "POST /api/discover/sunspec",
    "POST /api/device-templates/check", "POST /api/device-templates/check-expression",
    "POST /api/quick-actions/check",             # asked at every change of the window
    "POST /api/device-templates/identify-test", "POST /api/alerts/test", "POST /api/bus-trace/config",
    "POST /api/devices/test", "POST /api/devices/{device_id}/test", "POST /api/endpoints/{endpoint_id}/test",
    "POST /api/devices/{device_id}/rest-push/test", "POST /api/devices/{device_id}/calculated/test",
    "POST /api/devices/{device_id}/payload-sample",
    # the rule editor's state-free YAML helpers (ADR-0051)
    "POST /api/rules/yaml/load", "POST /api/rules/yaml/dump",
})

_WRITES = ("POST", "PUT", "PATCH", "DELETE")

# a route that only says what a change would do (with no ``dry_run`` in its request)
CHECK_ROUTES = frozenset({"POST /api/rules/validate"})


def _yes(v) -> bool:
    return v is True or str(v or "").lower() in ("1", "true", "yes", "on")


def only_checks(method: str, route, query=None, body=None) -> bool:
    """Whether a write request asked only for the verdict: nothing is stored or sent (F17)."""
    return (f"{method} {route}" in CHECK_ROUTES or str(route or "").endswith("/dry-run")
            or _yes((query or {}).get("dry_run"))
            or (isinstance(body, dict) and _yes(body.get("dry_run"))))


def takes_snapshot(method: str, route, dry_run: bool = False) -> bool:
    """Whether a successful request changed the configuration, so that it is
    snapshotted (coalesced, and skipped when nothing changed, by
    ``SnapshotStore.schedule``). ``route``: the matched route template
    (``request.scope["route"].path``), None when nothing matched."""
    if method not in _WRITES or dry_run or not route or not route.startswith("/api/"):
        return False
    return f"{method} {route}" not in ACTION_ROUTES


def is_audited(method: str, route, path: str = "") -> bool:
    """Whether a write leaves an audit line. An unmatched write (404/405, or
    refused by a guard before routing) is audited — except under /api/auth/,
    which audits itself (a refused login body is no audit material)."""
    if method not in _WRITES:
        return False
    if route is None:
        return not path.startswith("/api/auth/")
    if route.startswith("/api/auth/"):
        return False
    return f"{method} {route}" not in AUDIT_SKIP_ROUTES


def _route_of(request):
    rt = request.scope.get("route")
    return getattr(rt, "path", None)


_BODY_CAP = 8 * 1024 * 1024                 # every JSON route

_BODY_CAP_IMPORT = 25 * 1024 * 1024         # matches the import handler's own cap

_BODY_CAP_LARGE_PATHS = ('/api/config/import',)

class Middleware:
    """The HTTP middleware / security-guard stack (ADR-0038)."""

    def __init__(self, *, app, config, auth_state, gw_role, snapshot_store, audit_log, service_tokens, _api_key):
        @app.exception_handler(ConfigSaveBlocked)
        async def _save_blocked(_request, exc):
            return JSONResponse(status_code=409, content={"detail": {"errors": [str(exc)], "config_blocked": True}})

        @app.exception_handler(OSError)
        async def _disk_said(_request, exc):
            said = storage.note(exc, config.config_path.parent)
            if said is None:
                raise exc                        # not the disk: an internal error, as any other
            logger.error("%s", said)
            return JSONResponse(status_code=507, content={"detail": {"errors": [str(said)], "why": why.wire(said)}})

        def _allow_networks():
            sec = getattr(config, 'security', None)
            return parse_networks(sec.allowlist if sec else [], "security.allowlist")

        def _ip_allowed(peer: str) -> bool:
            nets = _allow_networks()
            if not nets:
                return True                       # allowlist empty => open
            return peer_in_networks(peer, nets)

        def _apply_security_headers(resp, scheme: str = "http"):
            """Shared with the auth-guard's short-circuit shell return (external
            audit): a response produced by an OUTER middleware never flows through
            an inner one, so the LOGIN page — the one handling credentials — was
            served with no CSP, no frame protection and no nosniff."""
            resp.headers.setdefault("Content-Security-Policy", _CSP)
            resp.headers.setdefault("X-Content-Type-Options", "nosniff")
            resp.headers.setdefault("X-Frame-Options", "DENY")
            resp.headers.setdefault("Referrer-Policy", "same-origin")
            if scheme == "https":
                resp.headers.setdefault("Strict-Transport-Security",
                                        "max-age=31536000; includeSubDomains")
            return resp

        async def _security_headers(request, call_next):
            # registered LAST (see the end of the middleware section) so it wraps
            # every other middleware: a 401/403 produced by the allowlist, write
            # or auth guard carries CSP/nosniff/frame headers too (3.80.0)
            resp = await call_next(request)
            _apply_security_headers(resp, request.url.scheme)
            return resp

        @app.middleware("http")
        async def _api_number(request, call_next):
            # innermost: a request that pins a number not kept here is refused before its handler does
            # anything, and still passes every guard and the audit (ADR-0096)
            if not request.scope["path"].startswith("/api/"):
                return await call_next(request)
            no = contract.refuse(request.headers.get(contract.HEADER))
            resp = JSONResponse(no[1], status_code=no[0]) if no else await call_next(request)
            resp.headers[contract.HEADER] = str(contract.API)
            return resp

        @app.middleware("http")
        async def _allowlist_guard(request, call_next):
            nets = _allow_networks()
            if nets:
                peer = request.client.host if request.client else ""
                # docker gateway (172.16/12) reaches the container for healthchecks;
                # loopback is handled in _ip_allowed. Everything else must be listed.
                # /metrics also admits security.metrics_allowlist (OBS-PROM-1): a
                # scraper listed there reaches /metrics and nothing else
                if not _ip_allowed(peer) and not (
                        request.scope["path"] == "/metrics" and metrics_peer_allowed(config, peer)):
                    return JSONResponse({"detail": "forbidden (IP not in allowlist)"},
                                        status_code=403)
            return await call_next(request)

        def _operator_may_write(path: str, method: str = "POST") -> bool:
            # Segment-anchored, not raw prefix/suffix: a prefix must end at a path
            # boundary (so /api/bus-trace never matches /api/bus-trace-anything), and
            # a device live-action must be exactly /api/devices/<id>/<action> (so a
            # config sub-route or a device id literally named "write" can't slip
            # through an endswith check).
            for pfx in _OPERATOR_WRITE_PREFIXES:
                if path == pfx or path.startswith(pfx + "/"):
                    return True
            # ad-hoc probe of a NOT-YET-SAVED device — commissioning, the
            # operator's job (the saved-device sibling below always was); the
            # docs promised it and the matcher missed the 4-segment shape
            if path == "/api/devices/test":
                return method == "POST"          # a device may bear that id: its edit is the admin's
            parts = path.split("/")   # ['', 'api', 'devices', '<id>', '<action>']
            # an installation's Test: the same read-only probe as a device's, over
            # each of its units (commissioning, the operator's job)
            if (len(parts) == 5 and parts[1] == "api" and parts[2] == "endpoints"
                    and parts[3] and parts[4] == "test"):
                return True
            if (len(parts) == 5 and parts[1] == "api" and parts[2] == "devices"
                    and parts[3] and parts[3] != "restorable"      # not the admin forget sub-tree
                    and parts[4] in ("write", "test", "payload-sample", "preview")):
                return True
            # live TEST actions one level deeper — fire-once, change nothing:
            # /api/devices/<id>/rest-push/test and /api/devices/<id>/calculated/test
            if (len(parts) == 6 and parts[1] == "api" and parts[2] == "devices"
                    and parts[3] and parts[3] != "restorable"
                    and parts[4] in ("rest-push", "calculated") and parts[5] == "test"):
                return True
            # template-declared COMMANDS — the bounded form of a live write, and on
            # a command-fronted register (Fronius WMaxLimPct) the ONLY form: /write
            # 422s there and points at the command, which used to 403 the operator,
            # so the role's headline job (curtail the inverter) needed admin.
            # normalize_params enforces the template's min/max/allowed per
            # parameter, so this is as bounded as the /write envelope. The GROUP
            # fan-out route stays admin-only (blast radius).
            # /api/devices/<id>/commands/<name> and .../commands/<name>/dry-run,
            # plus the 3.72.0 aliases /api/devices/<id>/actions/power_limit
            # (POST only: PUT …/commands/<name> configures the binding — admin's)
            if (len(parts) == 6 and parts[1] == "api" and parts[2] == "devices"
                    and parts[3] and parts[3] != "restorable" and method == "POST"
                    and ((parts[4] == "commands" and parts[5])
                         or (parts[4] == "actions" and parts[5] == "power_limit"))):
                return True
            if (len(parts) == 7 and parts[1] == "api" and parts[2] == "devices"
                    and parts[3] and parts[3] != "restorable"
                    and parts[4] == "commands" and parts[5] and parts[6] == "dry-run"):
                return True
            # running / cancelling a DEFINED sequence is a live action (each of
            # its commands meets every gate); defining one is configuration
            if (len(parts) == 5 and parts[1] == "api" and parts[2] == "sequences"
                    and parts[3] and parts[4] in ("run", "cancel")):
                return True
            # pressing or stopping a quick action an administrator defined (ADR-0080): its values are
            # fixed there, so one on a group is as bounded as the group the administrator chose
            if (len(parts) == 5 and parts[1] == "api" and parts[2] == "quick-actions" and method == "POST"
                    and parts[3] and parts[4] in ("run", "stop", "dry-run")):
                return True
            return False

        @app.middleware("http")
        async def _write_guard(request, call_next):
            if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                # CSRF: reject a browser cross-site state-change (drive-by from any
                # page the operator visits). A non-browser client (curl/scripts)
                # sends neither header → allowed; the same-origin UI is 'same-origin'.
                sfs = request.headers.get("sec-fetch-site")
                if sfs in ("cross-site", "cross-origin"):
                    return JSONResponse({"detail": "cross-site request blocked"}, status_code=403)
                origin = request.headers.get("origin")
                if origin:
                    from urllib.parse import urlparse
                    # Compare host:PORT, not just host — a different port is a different
                    # origin (a co-hosted service on another port must not be trusted).
                    o = urlparse(origin).netloc.lower()
                    if o and o not in (request.headers.get("host", "").lower(),
                                       request.url.netloc.lower()):
                        return JSONResponse({"detail": "cross-origin request blocked"}, status_code=403)
                # Optional X-API-Key (opt-in), skipping the read-only query POSTs.
                # A valid service token is a credential of its own and needs no key.
                if (_api_key and request.scope["path"] not in _open_writes
                        and not hmac.compare_digest(request.headers.get("X-API-Key", ""), _api_key)
                        and not service_tokens.check(_bearer(request.headers))):
                    return JSONResponse({"detail": "missing or invalid API key"}, status_code=401)
            return await call_next(request)

        @app.middleware("http")
        async def _standby_guard(request, call_next):
            if not gw_role.active and _STANDBY_REFUSED.match(request.scope["path"]):
                return JSONResponse({"detail": gw_role.status_text(), "role": gw_role.status()}, status_code=503)
            return await call_next(request)

        @app.middleware("http")
        async def _auth_guard(request, call_next):
            if not auth_state.enabled:
                return await call_next(request)
            path = request.scope["path"]
            if path in _auth_open or path.startswith(_auth_open_prefixes):
                return await call_next(request)
            if path == "/api/role" and request.method in ("GET", "HEAD"):
                return await call_next(request)            # what a load balancer asks: no login
            token = request.cookies.get(_auth.COOKIE_NAME, "")
            role = auth_state.role_for(token)
            _svc = service_tokens.check(_bearer(request.headers)) if role is None else None
            if _svc:
                # a program with its own token: its role, its name in the audit
                # log, and never a cookie (it holds no session)
                request.state.role = _svc[1]
                request.state.user = f"token:{_svc[0]}"
                request.state.service_token = _svc[0]
                if _svc[1] != "admin" and request.method not in ("GET", "HEAD", "OPTIONS"):
                    if not (_svc[1] == "operator" and _operator_may_write(path, request.method)) \
                            and not (_svc[1] == "ha" and path in _HA_WRITES) \
                            and path not in _open_writes:
                        return JSONResponse({"detail": f"the token's role ({_svc[1]}) cannot do this"},
                                            status_code=403)
                return await call_next(request)
            if role is None:
                # unauthenticated: serve the SPA shell for navigations, 401 for API
                if path.startswith("/api/") or path == "/ws":
                    return JSONResponse({"detail": "login required"}, status_code=401)
                # honor the IP allowlist here too — a non-allowlisted client must not
                # even get the UI shell (the allowlist middleware runs inside this
                # one, so without this check the shell would leak past it)
                _peer = request.client.host if request.client else ""
                if _allow_networks() and not _ip_allowed(_peer):
                    return JSONResponse({"detail": "forbidden (IP not in allowlist)"},
                                        status_code=403)
                # this short-circuit bypasses the header middleware — apply the
                # security headers directly (this IS the login page)
                return _apply_security_headers(
                    HTMLResponse(_render_index_html(canonical_url=config.ui.canonical_url),
                                 headers={"Cache-Control": "no-cache"}),
                    request.url.scheme)
            # identity lands on request.state BEFORE any deny, so the audit trail
            # records WHO was refused, not an anonymous dash
            request.state.role = role
            ident = auth_state.identity_for(token)
            request.state.user = ident[1] if ident else role
            if role == "viewer" and request.method not in ("GET", "HEAD", "OPTIONS"):
                if request.scope["path"] not in _open_writes:
                    return JSONResponse({"detail": "read-only account"}, status_code=403)
            if role == "operator" and request.method not in ("GET", "HEAD", "OPTIONS"):
                if not _operator_may_write(path, request.method):
                    return JSONResponse(
                        {"detail": "the operator account cannot change configuration"},
                        status_code=403)
            resp = await call_next(request)
            # the browser's cookie carried a fixed 7-day expiry from login while
            # the server slid the session: re-issue it (at most hourly) with the
            # time left until the absolute 30-day cap (3.80.0)
            max_age = auth_state.cookie_refresh(token)
            if max_age:
                secure = bool(config.ui.tls_enabled) or request.url.scheme == "https"
                resp.set_cookie(_auth.COOKIE_NAME, token, httponly=True, samesite="lax",
                                secure=secure, max_age=max_age, path="/")
            return resp

        @app.middleware("http")
        async def _snapshot_trigger(request: Request, call_next):
            response = await call_next(request)
            try:
                if response.status_code < 400:
                    p = request.scope["path"]
                    # a dry run stores nothing: there is nothing to snapshot
                    _dry = _yes(request.query_params.get('dry_run'))
                    if takes_snapshot(request.method, _route_of(request), _dry):
                        snapshot_store.schedule(f"{request.method} {p}",
                                                user=getattr(request.state, "user", "") or "")
            except Exception:  # noqa: BLE001 — never fail the request over a snapshot
                logger.exception("snapshot trigger failed")
            return response

        def _req_user(request) -> str:
            """Who asked, for an audit line (a call from inside the gateway: '-')."""
            if request is None:
                return '-'
            return getattr(request.state, "user", None) or ("api-key" if _api_key else "anon")

        def _req_ip(request) -> str:
            return (request.client.host if request is not None and request.client else '-')

        @app.middleware("http")
        async def _audit_mw(request: Request, call_next):
            body_summary = None
            p = request.scope["path"]
            # F-19 (3.83.0): one body cap for every /api/ write. Handlers read
            # the body through Starlette, which buffers it whole — without a cap
            # any authenticated peer (or, on an auth-off box, any LAN peer) could
            # OOM the process with one oversized POST. Import has its own 25 MB
            # cap inside the handler; everything else is JSON and fits 8 MB.
            if request.method in ("POST", "PUT", "PATCH") and p.startswith("/api/"):
                _cap = _BODY_CAP_IMPORT if p in _BODY_CAP_LARGE_PATHS else _BODY_CAP
                _cl0 = request.headers.get("content-length", "")
                if _cl0.isdigit() and int(_cl0) > _cap:
                    return JSONResponse({"detail": f"request body too large (max {_cap // 1048576} MB)"},
                                        status_code=413)
                if not _cl0 and "chunked" in request.headers.get("transfer-encoding", "").lower():
                    return JSONResponse({"detail": "Content-Length required"}, status_code=411)
            # the decision is taken after the call, from the matched route (ADR-0056);
            # a small JSON body is captured for every /api/ write in case it is audited
            auditable = request.method in _WRITES and p.startswith("/api/")
            if auditable:
                # Content-Length gate BEFORE reading: this middleware is outermost
                # (runs before the IP-allowlist/auth guards), so buffering the body
                # unconditionally would let an unauthenticated, non-allowlisted peer
                # OOM the process with a multi-GB chunked/oversized POST. Only small,
                # length-declared bodies are captured for the audit payload preview;
                # everything else is audited without the body (handlers that need it
                # read it themselves, with their own caps).
                _cl = request.headers.get("content-length", "")
                if _cl.isdigit() and int(_cl) <= 65536:
                    try:
                        raw = await request.body()  # cached by Starlette; handlers reread freely
                        if raw and raw.lstrip()[:1] in (b"{", b"["):
                            body_summary = json.loads(raw)
                    except Exception:  # noqa: BLE001
                        body_summary = None
            response = await call_next(request)
            if auditable and is_audited(request.method, _route_of(request), p):
                audit_log.append(
                    user=getattr(request.state, "user", "") or "-",
                    ip=request.client.host if request.client else "-",
                    action=f"{request.method} {p}",
                    status=("ok" if response.status_code < 400
                            else f"denied ({response.status_code})" if response.status_code in (401, 403)
                            else f"failed ({response.status_code})"),
                    checked=only_checks(request.method, _route_of(request), request.query_params, body_summary),
                    detail=body_summary)
            return response

        # register the security-headers wrapper LAST (outermost), as create_api did
        app.middleware("http")(_security_headers)
        # outside them all: a stream that breaks off must not end as a whole one
        app.add_middleware(CutShortMiddleware)
        # --- public surface (ApiCtx + the websocket) ------------------------
        self.req_user = _req_user
        self.req_ip = _req_ip
        self.ip_allowed = _ip_allowed
