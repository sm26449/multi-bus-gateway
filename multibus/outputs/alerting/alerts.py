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
"""Alerting hooks off the Status signals.

An ``AlertManager`` turns notable conditions (device down/recovered, sink
disconnect/reconnect, sustained high read latency, InfluxDB buffer backlog) into
alerts and delivers them over the configured channels:

* **MQTT** — publish a JSON alert to ``<topic_prefix>/alert`` on the same broker,
  so alertd / Home Assistant / Node-RED can subscribe and route to SMS/Telegram.
* **Webhook** — POST the JSON alert to a configurable URL (SMS gateway, ntfy,
  Telegram bridge, alertd HTTP ingest).

Off unless ``alerts.enabled`` is set. Every alert is rate-limited per key so a
flapping signal can't spam, and mirrored into the persisted event log.
"""

import json
import logging
import socket
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path
from typing import Callable, List, Optional

from multibus.core.http_safe import NO_REDIRECT_OPENER
from multibus.core.redact import redact_url
from multibus.outputs.alerting.alarms import FILE_NAME as ALARMS_FILE
from multibus.outputs.alerting.alarms import AlarmList
from multibus.outputs.alerting.alertd_catalog import PAIRS
from multibus.outputs.alerting.alertd_client import AlertdClient, type_for
from multibus.outputs.alerting.episodes import FILE_NAME, EpisodeLedger, EpisodeSender, episode_key

logger = logging.getLogger(__name__)


# The SSRF-safe opener now lives in multibus.core.http_safe (shared with the alertd
# producer). Kept under the old name so existing patch points keep working.
_NO_REDIRECT_OPENER = NO_REDIRECT_OPENER


class AlertManager:
    def __init__(self, cfg: Optional[dict] = None, mqtt_publisher=None, event_log=None,
                 state_dir=None, scope: Optional[Callable[[], str]] = None):
        self.mqtt = mqtt_publisher
        self.event_log = event_log
        self._last_fire = {}                 # key -> ts (rate-limit)
        self._recent: deque = deque(maxlen=100)
        self._lock = threading.Lock()
        # alertd producer (ADR-0043) — fires EVENT-class alerts to /v1/fire; its
        # last outcomes are kept for the Status page. Off unless alerts.alertd.enabled.
        self.alertd = AlertdClient()
        self._alertd_recent: deque = deque(maxlen=50)
        # paired alerts as Klopot episodes (ADR-0053): the ledger is the outbox of every keyed
        # post; ``state_dir`` None (tests) keeps it in memory. ``scope`` gives the gateway id.
        self._scope = scope or (lambda: "")
        self.episodes = EpisodeLedger(path=Path(state_dir) / FILE_NAME if state_dir else None,
                                      on_warn=self._ledger_warn)
        self.sender = EpisodeSender(self.episodes, self._post_episode_op,
                                    active=lambda: self.alertd.active(),
                                    on_result=self._episode_result,
                                    may_open=lambda: self.enabled)
        # what is wrong now and who has seen it, whether or not a channel sends it (ADR-0073)
        self.alarms = AlarmList(Path(state_dir) / ALARMS_FILE if state_dir else None)
        self.configure(cfg)
        # ops left by an earlier run, or an opening nobody was told of: go on with them
        if self.episodes.heads() or self.episodes.muted():
            self.sender.start()

    def configure(self, cfg: Optional[dict]) -> None:
        cfg = cfg or {}
        self.enabled = bool(cfg.get("enabled", False))
        self.use_mqtt = bool(cfg.get("mqtt", True))
        self.webhook_url = str(cfg.get("webhook_url", "") or "").strip()
        # Optional extra headers (e.g. X-API-Key) and a body template. When
        # webhook_body is a dict, each string value is rendered with the alert
        # fields ({severity} {source} {message} {key} {host} {ts}) and the dict
        # is sent as JSON — this is how a webhook maps onto an SMS gateway's
        # {"message": ...} contract. Without it, the raw alert JSON is posted.
        self.webhook_headers = dict(cfg.get("webhook_headers", {}) or {})
        self.webhook_body = cfg.get("webhook_body", None)
        self.min_interval_s = float(cfg.get("min_interval_s", 300))
        self.latency_ms = float(cfg.get("latency_ms", 1000))
        self.buffer_points = int(cfg.get("buffer_points", 1000))
        sig = cfg.get("signals", {}) or {}
        self.sig_device = bool(sig.get("device", True))
        self.sig_sink = bool(sig.get("sink", True))
        self.sig_latency = bool(sig.get("latency", True))
        self.sig_buffer = bool(sig.get("buffer", True))
        # value-based alerting off the dashboard's per-register thresholds
        # (off by default — a separate ThresholdEngine does the evaluation)
        self.sig_threshold = bool(sig.get("threshold", False))
        # what a DEVICE says is wrong: the alarm fields its template declares
        # (display.alarms — a fault word, an error code) going active / clear
        self.sig_alarm = bool(sig.get("alarm", True))
        # line and transport health of the buses behind our serial bridge
        # (bridge_diag.py, ADR-0017): off by default; thresholds in
        # ``alerts.bridge``, overridable per bridge and per bus
        self.sig_bridge = bool(sig.get("bridge", False))
        self.bridge_thresholds = dict(cfg.get("bridge") or {})
        # a virtual meter not serving / serving held values / losing its
        # consumer (VM-ALERT-1): on by default; limits in ``alerts.vmeter``
        self.sig_vmeter = bool(sig.get("vmeter", True))
        from multibus.outputs.alerting.vmeter_alerts import thresholds_from
        self.vmeter_thresholds = thresholds_from(cfg.get("vmeter"))
        self.threshold_deadband_pct = float(cfg.get("threshold_deadband_pct", 2.0))
        self.threshold_alert_on_start = bool(cfg.get("threshold_alert_on_start", True))
        # alertd producer destination (ADR-0043). Applied live like the rest; a changed
        # destination retries the pending Klopot episode ops at once (ADR-0053)
        before = (self.alertd.enabled, self.alertd.url, self.alertd.api_key)
        self.alertd.configure(cfg.get("alertd"))
        sender = getattr(self, "sender", None)
        if sender is not None and before != (self.alertd.enabled, self.alertd.url, self.alertd.api_key):
            sender.retry_now()

    # ── introspection (Status page) ───────────────────────────────────────
    def status(self) -> dict:
        channels = []
        if self.use_mqtt:
            channels.append("mqtt")
        if self.webhook_url:
            channels.append("webhook")
        if self.alertd.active():
            channels.append("alertd")
        return {
            "enabled": self.enabled,
            "channels": channels,
            "min_interval_s": self.min_interval_s,
            "thresholds": {"latency_ms": self.latency_ms, "buffer_points": self.buffer_points},
            "signals": {"device": self.sig_device, "sink": self.sig_sink,
                        "latency": self.sig_latency, "buffer": self.sig_buffer,
                        "threshold": self.sig_threshold, "alarm": self.sig_alarm,
                        "bridge": self.sig_bridge, "vmeter": self.sig_vmeter},
            "bridge": self.bridge_thresholds,
            "vmeter": dict(self.vmeter_thresholds),
            "threshold_deadband_pct": self.threshold_deadband_pct,
            "alertd": self.alertd_status(),
        }

    def recent(self, n: int = 50) -> List[dict]:
        with self._lock:
            items = list(self._recent)
        items.sort(key=lambda a: a.get("ts", 0), reverse=True)
        return items[:n]

    # ── firing ────────────────────────────────────────────────────────────
    def fire(self, severity: str, key: str, source: str, message: str,
             transition: bool = False, context: Optional[dict] = None,
             episode: Optional[str] = None, resolves: bool = False,
             episode_only: bool = False) -> None:
        """Emit an alert, unless disabled or rate-limited for this key.

        ``context`` carries optional STRUCTURED fields (device_id, field, label,
        value, unit, band, code) an emitter knows — merged into the alert so the
        alertd producer can pass them on for per-device routing/rules (ADR-0043 C).
        It never overwrites the core fields (ts/severity/source/message/key/host).

        ``transition=True`` marks an EDGE-TRIGGERED event (a threshold band
        change): it bypasses the per-key rate limit, because alarm and its
        "back to normal" share the key — within min_interval_s the clear was
        swallowed, and alarm→normal→alarm delivered only the first alarm
        (audit 2026-10-01). The emitter already fires only on change, so the
        flap rate is bounded by its own hysteresis, not by this limit.

        ``episode`` names a PAIRED signal (ADR-0053): to Klopot it opens that episode, or with
        ``resolves=True`` closes it — through the episode ledger, with its own gates (an opening
        bypasses the rate limit, a recovery goes only for an open episode, whatever ``enabled``
        says). MQTT and the webhook keep exactly the gates and bodies below. ``episode_only``:
        the call only closes or opens the Klopot episode (an alarm's code change)."""
        now = time.time()
        try:
            self.alarms.note(severity, key, source, message, transition=transition, context=context,
                             episode=episode, resolves=resolves)
        except Exception:  # noqa: BLE001 — the list must never stop a delivery
            logger.warning("alarm list: %s was not noted", key, exc_info=True)
        if episode and type_for(key)[0] not in PAIRS:
            episode = None                       # not a paired type: an ordinary alert
        if episode:
            self._note_episode(severity, key, source, message, context, episode, resolves, now)
        if episode_only or not self.enabled:
            return
        with self._lock:
            # elapsed time, not the wall clock: one set back would hold it silent for hours (CX-RES-03)
            tick, last = time.monotonic(), self._last_fire.get(key)
            if not transition and last is not None and (tick - last) < self.min_interval_s:
                return
            self._last_fire[key] = tick
            # one entry per key ever fired — bound it (churny keys leak)
            if len(self._last_fire) > 1024:
                for k in sorted(self._last_fire, key=self._last_fire.get)[:256]:
                    del self._last_fire[k]
        alert = {"ts": round(now, 1), "severity": severity, "source": source,
                 "message": message, "key": key, "host": socket.gethostname()}
        for ck, cv in (context or {}).items():        # structured extras, never clobbering core
            if cv is not None and ck not in alert:
                alert[ck] = cv
        with self._lock:
            self._recent.append(alert)
        if self.event_log:
            try:
                self.event_log.add(severity, "ALERT " + source, message, "alert", now)
            except Exception:  # noqa: BLE001
                pass
        if self.use_mqtt and self.mqtt is not None:
            self._publish_mqtt(alert)
        if self.webhook_url:
            threading.Thread(target=self._post_webhook, args=(alert,), daemon=True).start()
        # alertd producer (ADR-0043): fire EVENT-class alerts to /v1/fire. CONDITION-class
        # keys (latency/buffer/threshold) are left to alertd rules over MBG's MQTT state.
        if self.alertd.active() and self.alertd.should_fire(key) and not episode:
            threading.Thread(target=self._post_alertd, args=(alert,), daemon=True).start()
        logger.info("ALERT [%s] %s: %s", severity, source, message)

    def _publish_mqtt(self, alert: dict) -> None:
        try:
            prefix = getattr(getattr(self.mqtt, "config", None), "topic_prefix", "") or "janitza"
            topic = prefix.rstrip("/") + "/alert"
            self.mqtt._publish(topic, json.dumps(alert), retain=False)
        except Exception as e:  # noqa: BLE001
            logger.warning("alert MQTT publish failed: %s", e)

    def _render_body(self, alert: dict) -> dict:
        """The webhook body with {severity}/{source}/{message}/{key}/{ts}/{host}
        filled in — at any depth, so a receiver that wants the alert nested
        (alertd's /v1/fire: {type, context: {...}}) gets it."""
        def fill(v):
            if isinstance(v, str):
                try:
                    return v.format(**alert)
                except (KeyError, IndexError, ValueError):
                    return v
            if isinstance(v, dict):
                return {k: fill(x) for k, x in v.items()}
            if isinstance(v, list):
                return [fill(x) for x in v]
            return v
        if isinstance(self.webhook_body, dict):
            return fill(self.webhook_body)
        return alert

    def _post_webhook_sync(self, alert: dict):
        """POST the (templated) alert; return (ok, error). Synchronous."""
        try:
            data = json.dumps(self._render_body(alert)).encode("utf-8")
            headers = {"Content-Type": "application/json", **self.webhook_headers}
            req = urllib.request.Request(self.webhook_url, data=data, headers=headers)
            with _NO_REDIRECT_OPENER.open(req, timeout=8) as r:  # noqa: S310 (user-configured)
                return True, f"HTTP {getattr(r, 'status', 200)}"
        except Exception as e:  # noqa: BLE001
            logger.warning("alert webhook POST failed (%s): %s", redact_url(self.webhook_url), e)
            return False, str(e)

    def _post_webhook(self, alert: dict) -> None:
        self._post_webhook_sync(alert)               # fire-and-forget wrapper

    # ── alertd producer (ADR-0043) ────────────────────────────────────────
    def _post_alertd(self, alert: dict, test: bool = False) -> dict:
        """Fire one alert to alertd and remember the outcome (for the Status page).
        No retry — alertd's outbox owns that; ``pending``/2xx is success."""
        res = self.alertd.send(alert, test=test)
        rec = {"ts": alert.get("ts"), "key": alert.get("key"),
               "type": self.alertd.build_payload(alert, test=test)["type"],
               "ok": res["ok"], "status": res.get("status"),
               "code": res.get("status_code"), "id": res.get("id"), "error": res.get("error")}
        with self._lock:
            self._alertd_recent.append(rec)
        if not res["ok"] and self.event_log:
            try:
                self.event_log.add("warn", "ALERT Klopot",
                                   f"delivery to Klopot failed: {res.get('error')}", "alert")
            except Exception:  # noqa: BLE001
                pass
        return res

    # ── Klopot episodes (ADR-0053) ────────────────────────────────────────
    def _ledger_warn(self, msg: str) -> None:
        if self.event_log:
            try:
                self.event_log.add("warn", "ALERT Klopot", msg, "alert")
            except Exception:  # noqa: BLE001
                pass

    def _note_episode(self, severity, key, source, message, context, episode, resolves, now) -> None:
        alert = {"ts": round(now, 1), "severity": severity, "source": source,
                 "message": message, "key": key, "host": socket.gethostname()}
        for ck, cv in (context or {}).items():
            if cv is not None and ck not in alert:
                alert[ck] = cv
        k = self.episodes.key_for(episode)
        if resolves:
            if k is not None and self.episodes.note_resolve(k, alert):
                self.sender.wake()
            return
        if not self.enabled or not self.alertd.active():
            return                               # nothing to open: no Klopot (closes still go)
        typ = type_for(key)[0]
        if k is None or not self.episodes.is_open(k):
            k = episode_key(self._scope() or self.episodes.instance_id, episode)
        if self.episodes.note_open(k, episode=episode, type=typ, resolved_type=PAIRS[typ],
                                   context=alert) == "new":
            self.sender.wake()

    def _post_episode_op(self, entry: dict, op: dict) -> dict:
        """The sender's post: one keyed op to Klopot, remembered for the Status page."""
        resolve = op["kind"] == "resolve"
        res = self.alertd.send(op["context"], idempotency_key=entry["key"], type_override=entry["type"],
                               status="resolved" if resolve else None,
                               resolved_type=None if resolve else entry.get("resolved_type"))
        rec = {"ts": op["context"].get("ts"), "key": op["context"].get("key"), "type": entry["type"],
               "ok": res["ok"], "status": res.get("status"), "code": res.get("status_code"),
               "id": res.get("id"), "error": res.get("error"),
               "episode": entry.get("episode"), "op": op["kind"], "outcome": res.get("episode")}
        with self._lock:
            self._alertd_recent.append(rec)
        return res

    def _episode_result(self, entry: dict, op: dict, res: dict) -> None:
        if not res.get("ok") and res.get("status_code") in (400, 403, 404, 422):
            self._ledger_warn(f"Klopot refused to {op['kind']} episode {entry.get('episode')} "
                              f"({res.get('error')}): given up")

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait until no Klopot episode op is due (tests, shutdown)."""
        return self.sender.flush(timeout)

    def stop(self, timeout: float = 5.0) -> None:
        self.sender.stop(timeout)

    def alertd_status(self) -> dict:
        """What the Status page shows for the alertd destination: whether it is armed,
        where it points (redacted), and the last delivery outcome."""
        with self._lock:
            last = self._alertd_recent[-1] if self._alertd_recent else None
        return {"enabled": self.alertd.enabled, "active": self.alertd.active(),
                "url": redact_url(self.alertd.url) if self.alertd.url else "",
                "last": last, "episodes": self.episodes.counts()}

    def test(self, message: str = "Test alert from the Modbus gateway") -> dict:
        """Deliver a synthetic alert over the configured channels to verify wiring.
        Ignores ``enabled`` and rate-limiting so config can be checked before
        going live. Webhook delivery is synchronous so the result is reported."""
        alert = {"ts": round(time.time(), 1), "severity": "info", "source": "test",
                 "message": message, "key": "test", "host": socket.gethostname()}
        channels: dict = {}
        if self.use_mqtt and self.mqtt is not None:
            try:
                self._publish_mqtt(alert)
                channels["mqtt"] = "sent"
            except Exception as e:  # noqa: BLE001
                channels["mqtt"] = f"failed: {e}"
        if self.webhook_url:
            ok, info = self._post_webhook_sync(alert)
            channels["webhook"] = (f"sent ({info})" if ok else f"failed: {info}")
        if self.alertd.active():
            res = self.alertd.send(alert, test=True)   # type mbg_test, test:true
            channels["alertd"] = (
                f"sent (HTTP {res['status_code']}, status={res.get('status')})"
                if res["ok"] else f"failed: {res.get('error')}")
        with self._lock:
            self._recent.append(alert)
        return {"delivered": bool(channels), "channels": channels,
                "sent_body": self._render_body(alert)}
