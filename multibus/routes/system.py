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
"""Event log + alerting — recent events, alert status/test-fire, alert config.

Moved verbatim from create_api().
"""
from __future__ import annotations

import json
import time
from typing import Dict, Optional

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import Response
from ..payload import flag, number
from multibus.transports.serial.bridge_diag import DEFAULT_THRESHOLDS as DEFAULT_BRIDGE_THRESHOLDS
from multibus.outputs.alerting.vmeter_alerts import DEFAULT_VMETER_THRESHOLDS

from ._shared import (blind_edit as _blind_edit, feeds_status, saved_or_undone as _saved_or_undone,
                      secrets_visible as _secrets_visible)

_TEST_FIRE_COOLDOWN_S = 10.0
_HDR_MASK = "••••••"      # ●●●●●● — masked header value


def _masked_body(v):
    """The webhook body with its shape kept and its texts hidden."""
    if isinstance(v, dict):
        return {k: _masked_body(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_masked_body(x) for x in v]
    return _HDR_MASK if isinstance(v, str) and v else v


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["system"])
    config, event_log, alert_mgr = ctx.config, ctx.event_log, ctx.alert_mgr
    auth_state, api_key = ctx.auth_state, ctx.api_key
    _test_fire_gate = {"ts": 0.0}

    def _stream(s: str) -> str:
        from multibus.core.audit import STREAMS
        if s not in STREAMS:
            raise HTTPException(status_code=422, detail={"errors": [f"stream: one of {', '.join(STREAMS)}"]})
        return s

    def _result(s: str) -> str:
        from multibus.core.audit import RESULTS
        if s and s not in RESULTS:
            raise HTTPException(status_code=422, detail={"errors": [f"result: one of {', '.join(RESULTS)}"]})
        return s

    @r.get("/api/audit")
    async def get_audit(request: Request, limit: int = 100, q: str = "", user: str = "",
                        stream: str = "people", result: str = ""):
        """The audit trail (who changed what, when). With auth on this is
        ADMIN-only — it contains usernames, IPs and redacted change payloads,
        none of a viewer's business. ``stream``: ``people`` (default: configuration,
        identity, everything a person does), ``machine`` (command runs, raw writes,
        companion alerts) or ``all`` (ADR-0057, A5-07). ``result``: only ``ok``,
        ``checked`` (a preview: nothing was changed), ``failed`` or ``denied``."""
        if auth_state.enabled and getattr(request.state, "role", None) != "admin":
            raise HTTPException(status_code=403,
                                detail="the audit trail requires the admin role")
        return {"entries": ctx.audit_log.recent(min(max(1, limit), 500),
                                                q=q[:100], user=user[:40], stream=_stream(stream), result=_result(result))}

    @r.get("/api/audit/export.csv")
    async def export_audit_csv(request: Request, stream: str = "people", q: str = "", user: str = "", result: str = ""):
        """The audit as CSV (same admin gate and filters as the JSON view).
        The times are the gateway's own zone (Settings → General), with the
        offset said: the container's clock is UTC, the page's is not."""
        if auth_state.enabled and getattr(request.state, "role", None) != "admin":
            raise HTTPException(status_code=403,
                                detail="the audit trail requires the admin role")
        import csv
        import io as _io

        from multibus.core import clock
        from multibus.core.csv_cells import text

        def _safe(v):
            return "" if v is None else text(v)      # what people typed must not run as a formula

        buf = _io.StringIO()
        w = csv.writer(buf)
        w.writerow(["time", "user", "ip", "action", "target", "status", "result", "detail"])
        for e in reversed(ctx.audit_log.recent(10000, q=q[:100], user=user[:40], stream=_stream(stream), result=_result(result))):
            w.writerow([clock.local(e.get("ts", 0)).isoformat(sep=" ", timespec="seconds"),
                        _safe(e.get("user", "")), _safe(e.get("ip", "")), _safe(e.get("action", "")),
                        _safe(e.get("target", "")), _safe(e.get("status", "")), _safe(e.get("result", "")), _safe(e.get("detail", ""))])
        from fastapi.responses import Response as _Resp
        return _Resp(content=buf.getvalue(), media_type="text/csv",
                     headers={"Content-Disposition": 'attachment; filename="audit.csv"'})

    @r.get("/api/events")
    def get_events(limit: int = 100, before: Optional[float] = None):
        """Recent events (newest first, at most 300), persisted across restarts.
        ``before``: those said at that time (epoch seconds) or earlier. The ``ts`` of the
        last one received asks for the page before it, which starts with that one again."""
        return {"events": event_log.recent(min(max(1, limit), 300), before=before)}

    @r.get("/api/alerts")
    async def get_alerts(limit: int = 50):
        """Alerting config/status + recently fired alerts."""
        return {"status": alert_mgr.status(),
                "alerts": alert_mgr.recent(min(max(1, limit), 100))}
    feeds_status(ctx, "alerts", lambda: {"status": alert_mgr.status()})

    @r.get("/api/alarms")
    async def get_alarms(history: int = 100):
        """The alarm list (ADR-0073): what is wrong or not yet acknowledged, and what
        was (newest first, up to ``history``)."""
        return alert_mgr.alarms.view(min(max(0, history), 500))
    feeds_status(ctx, "alarmList", lambda: alert_mgr.alarms.view(0))

    @r.post("/api/alarms/ack")
    def acknowledge_alarms(request: Request, payload: Dict = Body(...)):
        """Say that alarms were seen: ``{ids: […], note?, rev?}``. One that is over goes
        to the history; one still true stays, acknowledged. ``rev`` is that of the list it
        was seen in: what got worse or was raised again since stays unacknowledged."""
        ids, note = payload.get("ids"), payload.get("note") or ""
        if not isinstance(ids, list) or not 1 <= len(ids) <= 500 or not all(isinstance(i, str) for i in ids):
            raise HTTPException(status_code=422, detail={"errors": ["ids: a list of 1..500 alarm ids"]})
        if not isinstance(note, str) or len(note) > 300:
            raise HTTPException(status_code=422, detail={"errors": ["note: a text of at most 300 characters"]})
        rev = payload.get("rev")
        if rev is not None and (isinstance(rev, bool) or not isinstance(rev, int)):
            raise HTTPException(status_code=422, detail={"errors": ["rev: the number the list came with"]})
        by = getattr(request.state, "user", None) or "operator"
        done = alert_mgr.alarms.acknowledge(ids, by, note.strip(), rev)
        alert_mgr.alarms.flush()
        return {"acknowledged": done, "counts": alert_mgr.alarms.counts()}

    @r.post("/api/alerts/test")
    async def test_alert(payload: Dict = Body(default={})):
        """Fire a synthetic alert over the configured channels (MQTT + webhook)
        to verify delivery. Bypasses the enabled/rate-limit gates so you can test
        the wiring before going live; webhook delivery is synchronous so the
        result (sent / failed) is reported back.

        A test-fire drives real outbound traffic (webhook → SMS/MQTT), so it is
        credentialed exactly like a Modbus write and throttled with a short
        cooldown — it is not an open, spammable endpoint on a trusted LAN."""
        if not (auth_state.enabled or api_key):
            raise HTTPException(status_code=403, detail={"errors": [
                "test-fire requires authentication — enable login (ui.auth) or set an API_KEY"]})
        now = time.monotonic()
        wait = _TEST_FIRE_COOLDOWN_S - (now - _test_fire_gate["ts"])
        if wait > 0:
            raise HTTPException(status_code=429, detail={"errors": [
                f"test-fire is throttled — retry in {wait:.0f}s"]})
        _test_fire_gate["ts"] = now
        msg = str(payload.get("message") or "Test alert from the Modbus gateway")
        return alert_mgr.test(msg)

    @r.get("/api/config/alerts")
    async def get_alerts_config(request: Request):
        """Alert/webhook config for the Settings panel. Header VALUES are masked
        (they may hold an API key). The webhook URL can carry a token in its
        query/userinfo, so it is redacted for non-admin roles (the admin sees
        the real URL to edit it)."""
        a = config.alerts or {}
        _webhook = a.get("webhook_url", "") or ""
        if _webhook and not _secrets_visible(request, auth_state, api_key):
            from ..core.redact import redact_url
            _webhook = redact_url(_webhook)
        # an SMS or push body often holds a credential, and so may the service's address (AUD-SEC-2)
        _body, _ad_url = a.get("webhook_body", None), (a.get("alertd") or {}).get("url", "") or ""
        if not _secrets_visible(request, auth_state, api_key):
            from ..core.redact import redact_url
            _body, _ad_url = _masked_body(_body), redact_url(_ad_url) if _ad_url else ""
        return {
            "enabled": bool(a.get("enabled", False)),
            "mqtt": bool(a.get("mqtt", True)),
            "webhook_url": _webhook,
            "webhook_headers": {k: _HDR_MASK for k in (a.get("webhook_headers") or {})},
            "webhook_body": _body,
            "alertd": {
                "enabled": bool((a.get("alertd") or {}).get("enabled", False)),
                "url": _ad_url,
                "api_key": (_HDR_MASK if (a.get("alertd") or {}).get("api_key") else ""),
                "source": (a.get("alertd") or {}).get("source", "") or "",
                "timeout_s": (a.get("alertd") or {}).get("timeout_s", 8),
            },
            "min_interval_s": a.get("min_interval_s", 300),
            "latency_ms": a.get("latency_ms", 1000),
            "buffer_points": a.get("buffer_points", 1000),
            "signals": {"device": True, "sink": True, "latency": True, "buffer": True,
                        "threshold": False, "alarm": True, "bridge": False, "vmeter": True,
                        **(a.get("signals") or {})},
            # virtual-meter alert limits, seconds (0 = that condition off)
            "vmeter": {**DEFAULT_VMETER_THRESHOLDS, **(a.get("vmeter") or {})},
            # bus diagnostics thresholds (bridge_diag.py); each bridge and bus
            # may carry its own `alerts:` over these
            "bridge": {**DEFAULT_BRIDGE_THRESHOLDS, **(a.get("bridge") or {})},
            "threshold_deadband_pct": a.get("threshold_deadband_pct", 2.0),
            "threshold_alert_on_start": bool(a.get("threshold_alert_on_start", True)),
        }

    @r.post("/api/config/alerts")
    async def update_alerts_config(request: Request, payload: Dict = Body(...)):
        """Persist alert/webhook config and apply it live (no restart). Masked
        header values are preserved; a blank webhook_url disables that channel."""
        old = config.alerts
        a = dict(old or {})
        errors = []
        url = str(payload.get("webhook_url", a.get("webhook_url", "")) or "").strip()
        # a URL that round-trips the GET's redacted form unchanged keeps the
        # stored value (same convention as the masked headers below) — else a
        # save made from a redacted view would wipe the real token
        _cur = str(a.get("webhook_url", "") or "")
        if url and _cur:
            from ..core.redact import redact_url
            if url == redact_url(_cur) != _cur:
                url = _cur
        if url and not (url.startswith("http://") or url.startswith("https://")):
            errors.append("webhook_url must start with http:// or https://")
        why = _blind_edit(request, auth_state, api_key, url, _cur)
        if why:
            errors.append(f"webhook_url: {why}")
        body = payload.get("webhook_body", a.get("webhook_body"))
        if body not in (None, "") and not isinstance(body, dict):
            errors.append("webhook_body must be a JSON object or empty")
        elif body and body != a.get("webhook_body"):
            if body == _masked_body(a.get("webhook_body")):
                body = a.get("webhook_body")            # the hidden form, sent back as it was shown
            elif _HDR_MASK in json.dumps(body, ensure_ascii=False):
                errors.append("webhook_body: it still holds the mask in place of its texts — enter the whole body")
        # a number is stored as sent or refused, never replaced by a default
        # (ADR-0064); null or absent keeps the stored one
        for key, whole, low, said in (("min_interval_s", False, 1, "seconds, 1 or more"),
                                      ("latency_ms", False, 1, "milliseconds, 1 or more — the signal has its own switch"),
                                      ("buffer_points", True, 0, "a whole number of points, 0 or more")):
            v = payload.get(key)
            if v is None:
                continue
            if (isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v < float("inf")
                    or (whole and v != int(v))):
                errors.append(f"{key}: {said}")
            else:
                a[key] = int(v) if whole else float(v)
        heads = payload.get("webhook_headers")
        if heads is not None:
            kept = (old or {}).get("webhook_headers") or {}
            if not isinstance(heads, dict):
                errors.append("webhook_headers must be a JSON object ({} removes them)")
            else:
                errors += [f"webhook_headers: enter the value of {k} — no value is stored under this name"
                           for k, v in heads.items() if v == _HDR_MASK and k not in kept]
                a["webhook_headers"] = {k: (kept.get(k) if v == _HDR_MASK else v) for k, v in heads.items()}
        if errors:
            raise HTTPException(status_code=422, detail={"errors": errors})
        a["enabled"] = flag(payload, "enabled", a.get("enabled", False))
        a["mqtt"] = flag(payload, "mqtt", a.get("mqtt", True))
        a["webhook_url"] = url
        a["webhook_body"] = (body or None)
        if isinstance(payload.get("signals"), dict):
            # merge: a form that does not show a signal must not switch it off
            a["signals"] = {**(a.get("signals") or {}),
                            **{k: flag(payload["signals"], k) for k in payload["signals"]}}
        if "threshold_deadband_pct" in payload:
            a["threshold_deadband_pct"] = number(payload, "threshold_deadband_pct",
                                                 a.get("threshold_deadband_pct", 2.0), low=0, high=100)
        if "bridge" in payload:
            from multibus.transports.serial.bridge_diag import validate_thresholds
            bt = payload.get("bridge")
            errs = validate_thresholds(bt, "bridge")
            if isinstance(bt, dict) and "enabled" in bt:
                errs.append("bridge.enabled: switch the bridge signal instead")
            if errs:
                errors.extend(errs)
            else:
                a["bridge"] = {k: float(v) for k, v in (bt or {}).items()}
        if "vmeter" in payload:
            from multibus.outputs.alerting.vmeter_alerts import validate_thresholds as _vm_validate
            vt = payload.get("vmeter")
            errs = _vm_validate(vt, "vmeter")
            if errs:
                errors.extend(errs)
            else:
                a["vmeter"] = {**(a.get("vmeter") or {}),
                               **{k: float(v) for k, v in (vt or {}).items()}}
        if "threshold_alert_on_start" in payload:
            a["threshold_alert_on_start"] = flag(payload, "threshold_alert_on_start")
        if "alertd" in payload:
            # the alertd producer (ADR-0043): a masked api_key round-trips the stored
            # value unchanged (same convention as webhook_headers), so a save from the
            # masked view never wipes the key.
            ad_in = payload.get("alertd") or {}
            if not isinstance(ad_in, dict):
                raise HTTPException(status_code=422, detail={"errors": [*errors, "alertd must be a JSON object"]})
            ad_old = (config.alerts or {}).get("alertd") or {}
            _ad_cur = str(ad_old.get("url", "") or "")
            url = str(ad_in.get("url", _ad_cur) or "").strip()
            if url and _ad_cur:
                from ..core.redact import redact_url
                if url == redact_url(_ad_cur) != _ad_cur:
                    url = _ad_cur
            why = _blind_edit(request, auth_state, api_key, url, _ad_cur)
            if why:
                errors.append(f"alertd.url: {why}")
            if url and not (url.startswith("http://") or url.startswith("https://")):
                errors.append("alertd.url must start with http:// or https://")
            # merge over the stored block: a key the form does not show
            # (timeout_s, ALERTS-TO-1) survives a save, and so does the key when
            # a payload leaves api_key out ("" still clears it)
            ad = {**ad_old,
                  "enabled": flag(ad_in, "enabled", ad_old.get("enabled", False)),
                  "url": url,
                  "source": str(ad_in.get("source", ad_old.get("source", "")) or "").strip()}
            if "api_key" in ad_in:
                key_in = str(ad_in.get("api_key") or "")
                ad["api_key"] = ad_old.get("api_key", "") if key_in == _HDR_MASK else key_in
            if "timeout_s" in ad_in:
                try:
                    t = float(ad_in["timeout_s"])
                except (TypeError, ValueError):
                    t = None
                if t is None or not 0 < t <= 120:
                    errors.append("alertd.timeout_s must be a number of seconds, more than 0 and at most 120")
                else:
                    ad["timeout_s"] = t
            a["alertd"] = ad
        if errors:
            raise HTTPException(status_code=422, detail={"errors": errors})
        with _saved_or_undone(config, config, "alerts"):
            config.alerts = a
        alert_mgr.configure(a)                     # apply live — no restart
        return {"status": "ok", "channels": alert_mgr.status()["channels"]}

    @r.get("/api/alerts/alertd-pack")
    async def alertd_pack(channels: str = "ui_default,banner_default"):
        """The MBG→alertd notification pack (ADR-0043 D6) as a YAML download. Carries no
        secrets — just this gateway's alert templates + routes, for the operator to import
        into alertd (POST /v1/config/import?apply=true)."""
        from multibus.outputs.alerting.alertd_catalog import to_yaml
        chans = [c.strip() for c in str(channels or "").split(",") if c.strip()]
        src = ((config.alerts or {}).get("alertd") or {}).get("source") or "multi-bus-gateway"
        text = to_yaml(channels=chans or None, source=src)
        return Response(content=text, media_type="application/yaml", headers={
            "Content-Disposition": 'attachment; filename="mbg-alertd-pack.yaml"'})

    return r
