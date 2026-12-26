# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Configuration read + persist-only writes.

The config sections that only READ or PERSIST settings (Modbus/MQTT/InfluxDB
connection params, UI/login security, IP allowlist) — `save_yaml_config()` and
return; the live services reconnect on a SEPARATE `/api/config/apply`. The
data-path-coupled endpoints (`apply`, `reload-registers`, `import`, snapshots)
stay in ``create_api`` because they rebind the publishers / restart clients.

``config``/``auth_state``/``audit_log``/``app`` are stable singletons (never
rebound), so binding them once here is safe — unlike the publishers.
"""
from __future__ import annotations

import asyncio
import logging
from multibus.core import storage, why
from multibus.core.config import ConfigSaveBlocked
from multibus.core.ip_allow import parse_networks, peer_in_networks
from multibus.devices import history_buckets
from multibus.outputs import history_store
from typing import Dict

from fastapi import APIRouter, Body, HTTPException, Request
from ..payload import flag
from fastapi.responses import JSONResponse

from ._models import InfluxDBConfigUpdate, ModbusConfigUpdate, MQTTConfigUpdate, PreviewBudgetUpdate
from ._shared import blind_edit as _blind_edit, influx_failed, secrets_visible as _secrets_visible

logger = logging.getLogger(__name__)


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["config"])
    config = ctx.config
    auth_state = ctx.auth_state
    audit_log = ctx.audit_log
    app = ctx.app

    def _pattern_check(field: str, pat, *, topic: bool) -> None:
        """422 for a default pattern that cannot name a new device."""
        if pat is None or not str(pat).strip():
            return                          # empty: the identity scope's default
        from ..core.identity import fill, pattern_error
        msg = pattern_error(pat, config.gateway_id)
        if not msg:
            filled = fill(str(pat).strip(), "device", config.gateway_id or "gw")
            if topic:
                from ..devices.topic_prefix import shape_error
                msg = shape_error(filled)
            elif any(c in filled for c in "/\\ "):
                msg = f"'{filled}' is not a bucket name"
        if msg:
            raise HTTPException(status_code=422, detail={"errors": [f"{field}: {msg}"], "fields": {field: msg}})

    @r.get("/api/config")
    async def get_config(request: Request):
        """Get current configuration. URL-embedded secrets are redacted unless
        the caller is a proven admin (login on) or presents the API key (login
        off) — same gate as the with-secrets export."""
        data = config.to_dict()
        if not _secrets_visible(request, auth_state, ctx.api_key):
            from ..core.redact import redact_url
            _inf = data.get("influxdb")
            if isinstance(_inf, dict) and _inf.get("url"):
                _inf["url"] = redact_url(str(_inf["url"]))
            for _dev in (data.get("devices") or []):
                if isinstance(_dev, dict) and _dev.get("http_url"):
                    _dev["http_url"] = redact_url(str(_dev["http_url"]))
        return data

    @r.get("/api/config/env-overrides")
    async def get_env_overrides():
        """Get environment variable overrides currently in effect."""
        return config.get_env_overrides()

    @r.get("/api/config/modbus")
    async def get_modbus_config():
        """Get Modbus configuration."""
        return {
            "host": config.modbus.host,
            "port": config.modbus.port,
            "unit_id": config.modbus.unit_id,
            "timeout": config.modbus.timeout,
            "retry_attempts": config.modbus.retry_attempts,
            "retry_delay": config.modbus.retry_delay,
        }

    @r.post("/api/config/modbus")
    def update_modbus_config(update: ModbusConfigUpdate):
        """Update Modbus configuration — the primary meter's connection:
        judged and written as PUT / PATCH /api/devices/{primary} judge and
        write it (one validator, its entry lock, the devices rebuilt; L3.11a
        review #7). A refusal is a 422 with `fields`; nothing reconnects
        until Apply."""
        try:
            ctx.write_primary_modbus({k: v for k, v in update.model_dump().items() if v is not None})
            return {"status": "ok", "message": "Modbus config updated. Apply to reconnect."}
        except HTTPException:
            raise
        except ConfigSaveBlocked:
            raise                             # 409: a restore/import runs (A5-08)
        except Exception as e:
            if storage.note(e, config.config_path.parent):
                raise                         # a full disk, a directory that cannot be written: said in words
            logger.exception("modbus config update failed")
            raise HTTPException(status_code=500, detail=f"internal error ({type(e).__name__}) — see the server log")

    @r.get("/api/config/preview")
    async def get_preview_budget():
        """The read preview's budget (ADR-0031 §5): {max_requests, listen_s}."""
        return config.preview_budget()

    @r.post("/api/config/preview")
    async def update_preview_budget(update: PreviewBudgetUpdate):
        """Set the read preview's budget: max_requests 1..20, listen_s 1..60
        (whole numbers; anything else 422). Applies to the next preview."""
        config.update_preview(**update.model_dump())
        config.save_yaml_config()
        return config.preview_budget()

    @r.get("/api/config/mqtt")
    async def get_mqtt_config():
        """Get MQTT configuration."""
        return {
            "enabled": config.mqtt.enabled,
            "broker": config.mqtt.broker,
            "port": config.mqtt.port,
            "username": config.mqtt.username,
            "password_set": bool(config.mqtt.password),      # said, never returned
            "topic_prefix": config.mqtt.topic_prefix,
            "retain": config.mqtt.retain,
            "qos": config.mqtt.qos,
            "publish_mode": config.mqtt.publish_mode,
            "heartbeat_interval": config.mqtt.heartbeat_interval,
            "allow_write_entities": config.mqtt.allow_write_entities,
            "ha_discovery_enabled": config.mqtt.ha_discovery_enabled,
            "ha_discovery_prefix": config.mqtt.ha_discovery_prefix,
            "ha_device_name": config.mqtt.ha_device_name,
            "tls_enabled": config.mqtt.tls_enabled,
            "tls_ca_cert": config.mqtt.tls_ca_cert,
            "tls_client_cert": config.mqtt.tls_client_cert,
            "tls_client_key": config.mqtt.tls_client_key,
            "tls_insecure": config.mqtt.tls_insecure,
            "default_topic_pattern": config.mqtt.default_topic_pattern,
        }

    @r.post("/api/config/mqtt")
    async def update_mqtt_config(update: MQTTConfigUpdate):
        """Update MQTT configuration. A default topic pattern is checked: the
        prefix it gives a device must be a topic prefix, and {gateway} needs
        a gateway id (ADR-0026)."""
        _pattern_check("default_topic_pattern", update.default_topic_pattern, topic=True)
        try:
            config.update_mqtt(**update.model_dump())
            config.save_yaml_config()
            return {"status": "ok", "message": "MQTT config updated. Apply to reconnect."}
        except ConfigSaveBlocked:
            raise                             # 409: a restore/import runs (A5-08)
        except Exception as e:
            if storage.note(e, config.config_path.parent):
                raise                         # a full disk, a directory that cannot be written: said in words
            logger.exception("mqtt config update failed")
            raise HTTPException(status_code=500, detail=f"internal error ({type(e).__name__}) — see the server log")

    @r.get("/api/config/ui-security")
    async def get_ui_security():
        """HTTPS + login config for the Security card (no passwords returned)."""
        return {
            "tls_enabled": config.ui.tls_enabled,
            "tls_cert": config.ui.tls_cert,
            "tls_key": config.ui.tls_key,
            "auth_enabled": config.ui.auth_enabled,
            "auth_username": config.ui.auth_username,
            "viewer_username": config.ui.viewer_username,
            "operator_username": config.ui.operator_username,
            "canonical_url": config.ui.canonical_url,
            "nodes_url": config.ui.nodes_url,
            "lockout_threshold": config.ui.lockout_threshold,
            "lockout_minutes": config.ui.lockout_minutes,
            "has_viewer": bool(config.ui.viewer_username),
            "has_operator": bool(config.ui.operator_username),
        }

    @r.post("/api/config/ui-security")
    def update_ui_security(request: Request, payload: Dict = Body(...)):
        """Update HTTPS + login config. Passwords are hashed on write; a blank
        password keeps the current one. HTTPS changes need a restart.
        A plain ``def`` (threadpool): up to three PBKDF2 hashes run here."""
        from .. import auth as _auth
        u = config.ui
        # VALIDATE-THEN-COMMIT: build the change set + run every check BEFORE
        # touching the live config, so a rejected request leaves config.ui (and
        # therefore auth_state) exactly as it was — no half-applied auth state
        # persisted by a later unrelated save.
        changes: Dict = {}
        restart_needed = False
        try:
            if "tls_enabled" in payload:
                changes["tls_enabled"] = flag(payload, "tls_enabled")
                restart_needed = restart_needed or (changes["tls_enabled"] != u.tls_enabled)
            if "tls_cert" in payload:
                changes["tls_cert"] = str(payload["tls_cert"]).strip()
            if "tls_key" in payload:
                changes["tls_key"] = str(payload["tls_key"]).strip()
            if "auth_enabled" in payload:
                changes["auth_enabled"] = flag(payload, "auth_enabled")
            if payload.get("auth_username"):
                changes["auth_username"] = str(payload["auth_username"]).strip()
            if payload.get("auth_password"):
                changes["auth_password"] = _auth.hash_password(str(payload["auth_password"]))
            if "viewer_username" in payload:
                changes["viewer_username"] = str(payload["viewer_username"]).strip()
            if payload.get("viewer_password"):
                changes["viewer_password"] = _auth.hash_password(str(payload["viewer_password"]))
            if "operator_username" in payload:
                changes["operator_username"] = str(payload["operator_username"]).strip()
            if "canonical_url" in payload:
                _cu = str(payload["canonical_url"]).strip()
                if _cu and not (_cu.startswith("http://") or _cu.startswith("https://")):
                    raise ValueError("canonical_url must start with http:// or https://")
                changes["canonical_url"] = _cu
            if "nodes_url" in payload:
                _nu = str(payload["nodes_url"] or "").strip()
                if _nu and not (_nu.startswith("/") or _nu.startswith("http://")
                                or _nu.startswith("https://")) or _nu.startswith("//"):
                    raise ValueError("nodes_url must be a path (/nodes/) or start with http:// or https://")
                changes["nodes_url"] = _nu
            if payload.get("operator_password"):
                changes["operator_password"] = _auth.hash_password(str(payload["operator_password"]))
            if payload.get("lockout_threshold"):
                changes["lockout_threshold"] = int(payload["lockout_threshold"])
            if payload.get("lockout_minutes"):
                changes["lockout_minutes"] = int(payload["lockout_minutes"])
        except (TypeError, ValueError) as e:
            raise HTTPException(status_code=422, detail={"errors": [f"invalid value: {e}"]})
        # one name, one role: the resolver takes the last match, so a duplicate
        # would silently turn the admin into a viewer (F-68, 3.83.0)
        _names = {
            "admin": (changes.get("auth_username", u.auth_username) or "").strip().lower(),
            "viewer": (changes.get("viewer_username", u.viewer_username) or "").strip().lower(),
            "operator": (changes.get("operator_username", u.operator_username) or "").strip().lower(),
        }
        _seen = {}
        for _role, _n in _names.items():
            if _n and _n in _seen:
                raise HTTPException(status_code=422, detail={"errors": [
                    f"username {_n!r} is used by both the {_seen[_n]} and the {_role} account"]})
            if _n:
                _seen[_n] = _role
        if changes.get("tls_cert") is not None:
            restart_needed = restart_needed or changes.get("tls_enabled", u.tls_enabled)
        # guard: enabling auth requires a real hashed admin password (the default
        # plaintext "admin" is accepted by verify_password, so enabling login
        # without a NEW password would leave admin/admin usable). Evaluate against
        # the RESULTING state, not the live object.
        _res_enabled = changes.get("auth_enabled", u.auth_enabled)
        _res_pw = changes.get("auth_password", u.auth_password)
        if _res_enabled and not _auth.is_hashed(_res_pw):
            raise HTTPException(status_code=422, detail={"errors": [
                "set a new admin password before enabling login "
                "(the default password cannot be used)"]})
        # Enabling login for the first time: surface any passkeys enrolled while
        # auth was off (the implicit-admin window) so the operator reviews them
        # before they become live admin credentials — an unexpected one is an
        # attacker who enrolled on the open LAN.
        enabling = changes.get("auth_enabled") and not u.auth_enabled
        # all valid → commit atomically
        _pw_rotated = any(k in changes for k in
                          ("auth_password", "viewer_password", "operator_password"))
        # an account renamed or removed: its old name must not keep a live
        # session or a passkey (F-16, 3.83.0)
        _gone_users = [getattr(u, k) for k in ("auth_username", "viewer_username", "operator_username")
                       if k in changes and getattr(u, k) and changes[k] != getattr(u, k)]
        for k, v in changes.items():
            setattr(u, k, v)
        config.save_yaml_config()
        _reissue = False
        if _gone_users:
            _pk = getattr(getattr(app.state, "ctx", None), "passkey_store", None)
            for _old in _gone_users:
                for _c in (_pk.list(user=_old) if _pk else []):
                    _pk.delete(_c["id"], user=_old)
                audit_log.append(user=getattr(request.state, "user", "") or "-",
                                 ip=request.client.host if request.client else "-",
                                 action="account removed or renamed", target=_old, status="ok",
                                 detail={"passkeys_deleted": len(_pk.list(user=_old)) if _pk else 0})
        if auth_state is not None:
            auth_state.reload(config.ui)
            # a password change invalidates every existing session, so an old
            # cookie can't outlive the rotation; so does a renamed or removed
            # account
            if _pw_rotated or _gone_users:
                auth_state.revoke_all_sessions()
            # ...but the CALLER must not be logged out by their own save (the
            # old behavior 401'd their next request, which the UI misread as
            # "API key required" — a dead end when no key exists). Re-issue a
            # fresh admin session: with auth previously ON only an admin
            # reaches this route; with auth previously OFF the caller just SET
            # the admin password, i.e. they ARE the admin.
            _reissue = auth_state.enabled and (_pw_rotated or enabling or bool(_gone_users))
        resp = {"status": "ok", "restart_needed": restart_needed}
        if auth_state is not None and auth_state.revocation_unsaved:
            resp["warning"] = _auth.REVOKE_UNSAVED
        if enabling:
            _pk = getattr(getattr(app.state, "ctx", None), "passkey_store", None)
            _enrolled = _pk.list() if _pk else []
            if _enrolled:
                resp["passkeys_to_review"] = _enrolled
                audit_log.append(user=getattr(request.state, "user", "") or "-",
                                 ip=request.client.host if request.client else "-",
                                 action="login enabled",
                                 status="ok", detail={"passkeys_present": len(_enrolled)})
        if _reissue:
            token = auth_state.mint_session("admin", auth_state.admin_user)
            secure = bool(config.ui.tls_enabled) or request.url.scheme == "https"
            out = JSONResponse(resp)
            out.set_cookie(_auth.COOKIE_NAME, token, httponly=True,
                           samesite="lax", secure=secure,
                           max_age=_auth.SESSION_TTL_S, path="/")
            return out
        return resp

    @r.get("/api/config/security")
    async def get_security_config(request: Request):
        """Get security config (IP allowlist) + the caller's own IP so the UI
        can warn before you lock yourself out."""
        return {
            "allowlist": config.security.allowlist,
            "metrics_allowlist": config.security.metrics_allowlist,
            "allow_writes": config.security.allow_writes,
            "allow_nonlan_http_devices": config.security.allow_nonlan_http_devices,
            "your_ip": request.client.host if request.client else "",
        }

    @r.post("/api/config/security")
    async def update_security_config(request: Request, payload: Dict = Body(...)):
        """Update the IP allowlist + the Modbus-write / non-LAN-HTTP gates."""
        import ipaddress as _ip

        def _cidr_list(key):
            raw = payload.get(key, [])
            if not isinstance(raw, list):
                raise HTTPException(status_code=422, detail={"errors": [f"{key} must be a list"]})
            cleaned, errors = [], []
            for entry in raw:
                entry = str(entry).strip()
                if not entry:
                    continue
                try:
                    _ip.ip_network(entry, strict=False)
                    cleaned.append(entry)
                except ValueError:
                    errors.append(f"invalid IP/CIDR: {entry}")
            if errors:
                raise HTTPException(status_code=422, detail={"errors": errors})
            return cleaned
        # validate both before applying either (a 422 leaves the config untouched)
        lists = {k: _cidr_list(k) for k in ("allowlist", "metrics_allowlist") if k in payload}
        if "dry_run" in payload and flag(payload, "dry_run"):
            # what the page asks before a save: would this list still admit the one who saves it?
            peer = request.client.host if request.client else ""
            nets = parse_networks(lists.get("allowlist", config.security.allowlist), "security.allowlist")
            return {"status": "dry_run", "your_ip": peer, "covers_you": not nets or peer_in_networks(peer, nets)}
        if "allowlist" in lists:
            config.security.allowlist = lists["allowlist"]
        if "metrics_allowlist" in lists:
            config.security.metrics_allowlist = lists["metrics_allowlist"]
        if "allow_writes" in payload:
            if flag(payload, "allow_writes") and config.lock_pending_path().exists():
                # an import/restore asked for every write path to be locked and that lock
                # could not be applied yet (the gateway came up with writes OFF instead):
                # turning the master switch on would undo the only protection in place
                raise HTTPException(status_code=409, detail={"errors": [
                    "a forced write-lock from an import/restore is still pending — it could not "
                    "be saved. Fix the config directory (disk space, permissions) and restart, "
                    "or restore a snapshot, before enabling writes"]})
            config.security.allow_writes = flag(payload, "allow_writes")
            if not config.security.allow_writes:
                # the master switch going off silences an armed Virtual BMS at once (WK7-SAFE-1)
                _vbm = getattr(request.app.state, "vbms_manager", None)
                if _vbm is not None:
                    _vbm.revoke("the master write switch was turned off")
        if "allow_nonlan_http_devices" in payload:
            config.security.allow_nonlan_http_devices = flag(payload, "allow_nonlan_http_devices")
        config.save_yaml_config()
        return {"status": "ok", "allowlist": config.security.allowlist,
                "active": bool(config.security.allowlist),
                "metrics_allowlist": config.security.metrics_allowlist,
                "allow_writes": config.security.allow_writes,
                "allow_nonlan_http_devices": config.security.allow_nonlan_http_devices}

    @r.get("/api/config/influxdb")
    async def get_influxdb_config(request: Request):
        """Get InfluxDB configuration (URL redacted unless the caller proves
        admin or presents the API key — it can carry credentials)."""
        _url = config.influxdb.url
        if _url and not _secrets_visible(request, auth_state, ctx.api_key):
            from ..core.redact import redact_url
            _url = redact_url(str(_url))
        return {
            "enabled": config.influxdb.enabled,
            "url": _url,
            "org": config.influxdb.org,
            "token_set": bool(config.influxdb.token),        # said, never returned
            "bucket": config.influxdb.bucket,
            "write_interval": config.influxdb.write_interval,
            "publish_mode": config.influxdb.publish_mode,
            "heartbeat_interval": config.influxdb.heartbeat_interval,
            "default_bucket_pattern": config.influxdb.default_bucket_pattern,
            "raw_days": config.influxdb.raw_days,
            "archive": config.influxdb.archive,
        }

    def _said(e: Exception) -> Dict:
        logger.warning("history storage: %s", str(e)[:300])
        told = why.said_db(e, "InfluxDB")
        return {"error": str(told), "why": why.wire(told)}

    @r.get("/api/history/storage")
    async def history_storage():
        """Each bucket: how long it keeps its points, how far its 5-minute archive got, and whether its
        retention can be made the one of the settings (ADR-0078)."""
        if not config.influxdb.enabled:
            return {"buckets": [], "raw_days": config.influxdb.raw_days, "archive": config.influxdb.archive}
        try:
            rows = await asyncio.to_thread(history_store.overview, config, history_buckets.names(config))
        except Exception as e:  # noqa: BLE001 — a database that does not answer
            raise influx_failed(_said(e))
        worker = getattr(app.state, "history_archive", None)
        report = worker.report if worker else {}
        for row in rows:
            row["last"] = report.get(row["bucket"])
        return {"buckets": rows, "raw_days": config.influxdb.raw_days, "archive": config.influxdb.archive,
                "last_run": worker.last_run if worker else None, "error": worker.error if worker else None}

    @r.post("/api/history/storage/{bucket}/keep")
    async def history_keep(bucket: str, payload: Dict = Body(...)):
        """Give a bucket the retention of the settings; ``keep_s`` = the one the person was shown (409 when the
        setting is another one by now). Refused (409) when points that would go are not in the archive yet."""
        shown = payload.get("keep_s")
        if not isinstance(shown, int) or isinstance(shown, bool):
            raise HTTPException(status_code=422, detail="keep_s: the retention shown, in seconds (0 = for ever)")
        if not config.influxdb.enabled:
            raise HTTPException(status_code=503, detail="InfluxDB not enabled")
        try:
            return await asyncio.to_thread(history_store.keep_raw, config, bucket, shown, history_buckets.names(config))
        except KeyError:
            raise HTTPException(status_code=404, detail=f"unknown bucket: {bucket!r}")
        except history_store.Changed:
            raise HTTPException(status_code=409, detail="the setting has changed since this list was read: read it again")
        except history_store.NotArchived:
            raise HTTPException(status_code=409, detail="the 5-minute archive does not hold everything that would be deleted yet")
        except Exception as e:  # noqa: BLE001
            raise influx_failed(_said(e))

    @r.post("/api/config/influxdb")
    async def update_influxdb_config(request: Request, update: InfluxDBConfigUpdate):
        """Update InfluxDB configuration. A URL that round-trips the GET's
        redacted form unchanged keeps the stored value — otherwise a settings
        save made from a redacted view would overwrite the real credentials.
        A default bucket pattern is checked as the MQTT one is."""
        _pattern_check("default_bucket_pattern", update.default_bucket_pattern, topic=False)
        try:
            _payload = update.model_dump()
            _cur = config.influxdb.url or ""
            if _cur and _payload.get("url"):
                from ..core.redact import redact_url
                if _payload["url"] == redact_url(str(_cur)) != _cur:
                    _payload["url"] = _cur
            _why = _blind_edit(request, auth_state, ctx.api_key, _payload.get("url") or "", str(_cur))
            if _why:
                raise HTTPException(status_code=422, detail={"errors": [f"url: {_why}"]})
            config.update_influxdb(**_payload)
            config.save_yaml_config()
            return {"status": "ok", "message": "InfluxDB config updated. Apply to reconnect."}
        except (ConfigSaveBlocked, HTTPException):
            raise                             # 409: a restore/import runs (A5-08); 422: refused above
        except Exception as e:
            if storage.note(e, config.config_path.parent):
                raise                         # a full disk, a directory that cannot be written: said in words
            logger.exception("influxdb config update failed")
            raise HTTPException(status_code=500, detail=f"internal error ({type(e).__name__}) — see the server log")

    return r
