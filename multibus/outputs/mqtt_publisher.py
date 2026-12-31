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
"""MQTT Publisher for Janitza UMG 512-PRO with change detection and custom topics."""

import copy
import functools
import os
import weakref
import math
import time
import json
import queue
import threading
from typing import Any, Callable, Dict, List, Optional

import paho.mqtt.client as mqtt

from multibus import __version__
from multibus.catalog.canonical_fields import is_cumulative_field
from multibus.codec.value_decode import format_of, is_textual
from multibus.core import role as gateway_role
from multibus.core.config import LEGACY_HA_DEVICE_NAME, MQTTConfig, SelectedRegister, store_key

import logging

# the legacy primary's HA device identifier (device #1, the Janitza UMG
# 512-PRO) — what an install that has it keeps (ADR-0024)
PRIMARY_HA_ID = "janitza_umg512"
logger = logging.getLogger(__name__)

# Retry configuration
RETRY_MAX_ATTEMPTS = 10
RETRY_INITIAL_DELAY = 2
RETRY_MAX_DELAY = 60
RETRY_BACKOFF_FACTOR = 2
RECONNECT_CHECK_INTERVAL = 30
# HA write commands waiting for the command worker. Far above any human rate
# through the HA UI — only a broker flood hits it, and flooding must drop
# commands, not grow an unbounded backlog of stale writes.
COMMAND_QUEUE_MAX = 32

# Home Assistant device classes
HA_DEVICE_CLASSES = {
    'V': 'voltage',
    'A': 'current',
    'W': 'power',
    'VA': 'apparent_power',
    'var': 'reactive_power',
    'Wh': 'energy',
    'kWh': 'energy',
    'Hz': 'frequency',
    '%': None,
    '°C': 'temperature',
}

HA_STATE_CLASSES = {
    'Wh': 'total_increasing',
    'kWh': 'total_increasing',
    'MWh': 'total_increasing',
    'varh': 'total_increasing',
    'kvarh': 'total_increasing',
    'VAh': 'total_increasing',
    'kVAh': 'total_increasing',
}


def apply_ha_typing(config: Dict, register) -> None:
    """Fill a discovery config's entity-typing keys for one register.

    Explicit per-register fields (device_class/state_class/entity_category/
    enabled_by_default/icon/suggested_display_precision) win; where a field is
    unset the unit heuristic fills device_class + state_class as before. The
    literal ``"none"`` explicitly SUPPRESSES an inferred device_class/state_class
    (e.g. a text/diagnostic sensor that must carry neither). Mutates ``config``.
    """
    # an enum/bitfield register decodes to TEXT — a unit, device_class or
    # state_class on it is invalid (HA rejects a measurement without a number),
    # so the numeric inference is suppressed unless the template is explicit.
    textual = is_textual(register)

    if register.unit and not textual:
        config["unit_of_measurement"] = register.unit

    # device_class: explicit override → inference; "none" suppresses
    dc = (getattr(register, "device_class", "") or "").strip()
    if dc.lower() == "none":
        pass
    elif dc:
        config["device_class"] = dc
    elif not textual:
        inferred = HA_DEVICE_CLASSES.get(register.unit)
        if inferred:
            config["device_class"] = inferred

    # state_class: explicit override → inference; "none" suppresses. The
    # heuristic default of "measurement" is unchanged (a unit-less real
    # measurement such as power factor must keep it to stay in HA statistics);
    # a text/diagnostic register opts out with an explicit state_class "none".
    sc = (getattr(register, "state_class", "") or "").strip()
    if sc.lower() == "none":
        pass
    elif sc:
        config["state_class"] = sc
    elif not textual:
        config["state_class"] = HA_STATE_CLASSES.get(register.unit, "measurement")

    ec = (getattr(register, "entity_category", "") or "").strip()
    if ec:
        config["entity_category"] = ec
    ebd = getattr(register, "enabled_by_default", None)
    if ebd is not None:
        config["enabled_by_default"] = bool(ebd)
    icon = (getattr(register, "icon", "") or "").strip()
    if icon:
        config["icon"] = icon
    sdp = getattr(register, "suggested_display_precision", None)
    if sdp is not None:
        config["suggested_display_precision"] = int(sdp)


# the Home Assistant entities of a virtual meter: (key, component)
VMETER_ENTITIES = (("serving", "binary_sensor"), *((k, "sensor") for k in (
    "state", "req_rate", "requests", "errors", "connections", "freshness", "uptime", "last_error")))
OWED_CLEARS_FILE = "mqtt_clears_owed.json"      # beside config.yaml; per broker


def _one_discovery(fn):
    """Discovery is announced by the connect hooks, the routes and the state loop, and taken back by a settings change."""
    @functools.wraps(fn)
    def held(self, *args, **kw):
        with self._disc_lock:
            return fn(self, *args, **kw)
    return held


class MQTTPublisher:
    """
    MQTT Publisher for Janitza data.

    Features:
    - Custom topic per register from configuration
    - Two-phase cache: check before publish, confirm after success
    - NaN guard to prevent phantom republishes
    - Cache clear on reconnect to force re-publish current state
    - Home Assistant MQTT autodiscovery
    - Automatic reconnection
    """

    # every one made, so a test can stop the threads of the ones it left running
    # (TEST-THREADS-1)
    _instances: "weakref.WeakSet[MQTTPublisher]" = weakref.WeakSet()

    def __init__(self, config: MQTTConfig, registers: List[SelectedRegister],
                 publish_mode: str = 'changed', heartbeat_interval: int = 0,
                 has_primary: bool = True):
        MQTTPublisher._instances.add(self)
        # its own copy: what is saved reaches the publisher with Apply (update_config), not
        # halfway — new prefix, old broker (MQTT-INPLACE-1)
        self.config = copy.copy(config)
        # Is there a device #1 (the legacy Janitza primary)? Its HA device is
        # what the other devices and the virtual meters hang under; a gateway
        # without one (a fresh install, ADR-0024) names no Janitza anywhere.
        self.has_primary = bool(has_primary)
        self.registers = registers
        self.publish_mode = publish_mode
        # force a republish of an unchanged value after this many seconds (0=off)
        self.heartbeat_interval = int(heartbeat_interval or 0)

        self.client: Optional[mqtt.Client] = None
        self.connected = False
        self.last_values: Dict[str, Any] = {}
        self.last_publish_at: Dict[str, float] = {}   # topic → last publish time (heartbeat)
        self.lock = threading.Lock()
        # HA discovery configs we've published, so a later republish can clear the
        # ones for registers that were removed/disabled (else HA keeps a ghost
        # sensor forever on the retained config topic). Primary = a flat set;
        # non-primary = per-device sets.
        self._ha_discovery_topics: set = set()
        self._device_discovery_topics: Dict[str, set] = {}
        self._vmeter_discovery_topics: set = set()
        # devices whose discovery was taken back this run (MQTT or discovery
        # off): cleared once, not at every rebuild of the hooks
        self._device_discovery_cleared: set = set()

        # Build register lookup by address
        self._register_map: Dict[int, SelectedRegister] = {
            r.address: r for r in registers if r.mqtt_enabled
        }

        # Stats
        self.messages_published = 0
        self.last_publish_ts = None
        self.messages_skipped = 0
        self.messages_failed = 0
        self.connection_count = 0
        self.last_disconnect_ts: Optional[float] = None

        # Extra HA-discovery hooks re-run on every (re)connect — used to publish
        # autodiscovery for non-primary devices and virtual meters, which the
        # publisher itself doesn't know about. Each hook is a no-arg callable.
        self.discovery_hooks: List = []

        # HA write-entities (number/select): command_topic → (device_id, register)
        # built while publishing discovery, plus the gated executor the on_message
        # callback hands a command to. Empty + no-op unless allow_write_entities.
        self._command_map: Dict[str, tuple] = {}
        # plain command topics (a controller's `…/cmd/power_limit`): topic → fn(payload)
        self._topic_handlers: Dict[str, Callable] = {}
        self._write_handler = None
        # Commands execute on a dedicated worker, NOT on paho's network thread:
        # the handler does blocking Modbus I/O under the connection lock shared
        # with the pollers, and one slow RTU device would stall every publish
        # in the meantime (audit 2026-08-14 M4). Bounded queue: a flood drops.
        self._command_queue: queue.Queue = queue.Queue(maxsize=COMMAND_QUEUE_MAX)
        self._stop_commands = threading.Event()
        self._command_worker = None
        # Compatibility aliases (topic migrations): normalized once here so the
        # hot path does prefix math only. Every publish under `from` is ALSO
        # sent under `to` (leaf renames applied) — old consumers keep receiving
        # byte-identical topics while they migrate. See MQTTConfig.compat_aliases.
        self._compat_aliases: List[tuple] = self._build_compat_aliases(config)
        self.messages_aliased = 0
        self.aliases_failed = 0
        self.publish_drops = 0        # values not even attempted (broker down)
        self.commands_dropped = 0     # HA commands lost to a full queue
        # per-device availability (drives the HA connectivity binary_sensor);
        # publish only on change so a steady device doesn't churn the topic
        self._availability_last: Dict[str, str] = {}
        # per-device runtime heartbeat (runtime/status + runtime/last_seen);
        # same change-only discipline as availability
        self._runtime_last: Dict[str, str] = {}
        # MQTT-RATE-1 throttle: topic → the latest value held back by
        # min_interval_s, sent once the interval has elapsed (by the next
        # publish_register_data or the flusher thread, whichever comes first)
        self._throttle_pending: Dict[str, Any] = {}
        self._throttle_flusher = None
        self.messages_throttled = 0

        # retained topics to delete, per broker, that could not be sent (CX-MQTT-01)
        self._owed: Dict[str, set] = {}
        self._owed_lock = threading.Lock()
        self._owed_dirty = False
        self._owed_tried = self._owed_saved = 0.0
        self._wire_lock = threading.RLock()        # one publish and its bookkeeping at a time
        self._disc_lock = threading.RLock()        # announcing and taking back never cross
        self._owed_path: Optional[str] = None
        self._status_topic = ""                    # the armed client's own
        self._client_broker = ""

        # Reconnection thread
        self._stop_reconnect = threading.Event()
        self._reconnect_thread = None

        if config.enabled:
            self._setup_client()

    @staticmethod
    def _build_compat_aliases(config) -> List[tuple]:
        """Normalize mqtt.compat_aliases once — rebuilt on update_config too
        (audit DP-22: alias edits used to require a process restart)."""
        out: List[tuple] = []
        for al in (getattr(config, 'compat_aliases', None) or []):
            src = str(al.get('from', '')).rstrip('/')
            dst = str(al.get('to', '')).rstrip('/')
            if src and dst and src != dst:
                out.append((src + '/', dst, dict(al.get('leaves') or {})))
        return out

    def _setup_client(self):
        """Setup MQTT client with callbacks."""
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

        if self.config.username:
            self.client.username_pw_set(self.config.username, self.config.password)

        # TLS: encrypt the broker link. ca_cert verifies the broker;
        # client_cert+key add mutual TLS. Applied before connect().
        if getattr(self.config, 'tls_enabled', False):
            try:
                import ssl
                ca = self.config.tls_ca_cert or None
                cert = self.config.tls_client_cert or None
                key = self.config.tls_client_key or None
                self.client.tls_set(
                    ca_certs=ca,
                    certfile=cert if (cert and key) else None,
                    keyfile=key if (cert and key) else None,
                    cert_reqs=ssl.CERT_NONE if self.config.tls_insecure else ssl.CERT_REQUIRED,
                )
                if self.config.tls_insecure:
                    self.client.tls_insecure_set(True)
                logger.info("MQTT TLS enabled (mutual=%s, insecure=%s)",
                            bool(cert and key), self.config.tls_insecure)
                self._tls_broken = False
            except Exception as e:  # noqa: BLE001
                # FAIL CLOSED: TLS was requested but could not be configured —
                # connecting anyway would ship credentials + telemetry in the
                # clear while the operator believes the link is encrypted.
                logger.error("MQTT TLS setup FAILED (%s) — refusing to connect "
                             "in cleartext; fix the CA/cert config", e)
                self._tls_broken = True

        # Last Will Testament. The topic and the broker belong to THIS client: a
        # settings change installs the new ones before it is let go (CX-MQTT-03)
        status_topic = self._status_topic = f"{self.config.topic_prefix}/status"
        self._client_broker = self._configured_broker()
        self.client.will_set(status_topic, payload="offline", qos=1, retain=True)

        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=60)

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        """Handle connection established."""
        self.connects = getattr(self, 'connects', 0) + 1     # a (re)connect, for whoever republishes retained state
        if reason_code == 0:
            self.connected = True
            self.connection_count += 1
            self.last_disconnect_ts = None
            self.last_error = ''
            logger.info(f"MQTT connected to {self.config.broker}:{self.config.port}")

            # Clear cache to force re-publish of all current values
            # (broker restart loses retained messages)
            with self.lock:
                self.last_values.clear()
            # availability cache too (audit DP-15): a broker that lost retained
            # state would otherwise show every device topic EMPTY until the
            # device next flips state — could be days
            self._availability_last.clear()
            self._runtime_last.clear()
            # heartbeat clocks reset with the value cache — a surviving clock
            # would defer the first post-reconnect heartbeat by a full period
            with self.lock:
                self.last_publish_at.clear()

            # Re-publish online status
            status_topic = self._status_topic or f"{self.config.topic_prefix}/status"
            try:
                self.client.publish(status_topic, "online", qos=1, retain=True)
            except Exception:
                pass

            # plain command topics survive a reconnect like the HA ones do
            for _topic in list(self._topic_handlers):
                try:
                    self.client.publish(_topic, "", retain=True)
                    self.client.subscribe(_topic)
                except Exception:  # noqa: BLE001
                    pass
            # Re-publish HA discovery on reconnect (primary + any registered
            # hooks: non-primary devices, virtual meters)
            if self.config.ha_discovery_enabled:
                self.publish_ha_discovery()
                for hook in list(self.discovery_hooks):
                    try:
                        hook()
                    except Exception as e:  # noqa: BLE001
                        logger.warning(f"discovery hook failed: {e}")
            # last: what was just announced again is no longer owed a clear
            self.settle_clears()
        else:
            self.connected = False
            self.last_error = str(reason_code)
            logger.error(f"MQTT connection failed: {reason_code}")

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        """Handle disconnection. Recovery is paho's job: with the network loop
        running and reconnect_delay_set(), it retries with backoff on its own.
        Spawning our thread here too would give TWO writers racing on the same
        socket — the custom thread exists only for the never-connected case
        (see connect()). Here we just record state for observability."""
        self.connected = False
        if reason_code != 0:
            self.last_disconnect_ts = time.time()
            # the refusal said at connect is the reason, not the close after it
            self.last_error = getattr(self, 'last_error', '') or str(reason_code)
            logger.warning(f"MQTT disconnected unexpectedly: {reason_code} — paho auto-reconnect active")

    def _try_connect(self) -> bool:
        """Attempt a single connection."""
        if getattr(self, "_tls_broken", False):
            logger.error("MQTT: TLS requested but setup failed — not connecting "
                         "(fail-closed); no cleartext fallback")
            self.last_error = 'TLS setup failed'
            return False
        try:
            self._client_broker = self._configured_broker()     # what is owed is per broker
            self.client.connect(self.config.broker, self.config.port, keepalive=60)
            self.client.loop_start()

            for _ in range(10):
                if self.connected:
                    break
                time.sleep(0.1)

            return self.connected
        except Exception as e:
            self.last_error = str(e) or type(e).__name__
            logger.warning(f"MQTT connection failed: {e}")
            return False

    def connect(self) -> bool:
        """Connect to MQTT broker with retry logic."""
        if not self.config.enabled:
            logger.info("MQTT publishing disabled")
            return False

        delay = RETRY_INITIAL_DELAY

        for attempt in range(1, RETRY_MAX_ATTEMPTS + 1):
            if self._try_connect():
                return True

            if attempt < RETRY_MAX_ATTEMPTS:
                logger.info(f"MQTT connection attempt {attempt}/{RETRY_MAX_ATTEMPTS} failed, retrying in {delay}s...")
                time.sleep(delay)
                delay = min(delay * RETRY_BACKOFF_FACTOR, RETRY_MAX_DELAY)

        logger.warning(f"MQTT: all {RETRY_MAX_ATTEMPTS} connection attempts failed. Will retry in background.")
        self._start_reconnect_thread()
        return False

    def _start_reconnect_thread(self):
        """Start background reconnection thread."""
        # Clear the stop flag before the alive-check: a previous thread still
        # winding down (past the join timeout) must resume duty rather than see
        # a stale set flag and exit, which would leave no retry running.
        self._stop_reconnect.clear()
        if self._reconnect_thread is not None and self._reconnect_thread.is_alive():
            return

        self._reconnect_thread = threading.Thread(
            target=self._reconnect_loop,
            name="MQTT-Reconnect",
            daemon=True
        )
        self._reconnect_thread.start()
        logger.info("MQTT reconnection thread started")

    def _reconnect_loop(self):
        """Background loop for the never-connected case only: paho cannot
        auto-reconnect before a first successful connect() (there is no session
        to resume). Once the first connection succeeds, this thread exits and
        paho owns all subsequent recovery."""
        while not self._stop_reconnect.is_set():
            if not self.connected:
                logger.debug("Attempting MQTT reconnection...")
                if self._try_connect():
                    logger.info("MQTT reconnected successfully")
                    break
            else:
                break
            self._stop_reconnect.wait(RECONNECT_CHECK_INTERVAL)

    def disconnect(self):
        """Disconnect from MQTT broker."""
        self._stop_reconnect.set()
        if self._reconnect_thread and self._reconnect_thread.is_alive():
            self._reconnect_thread.join(timeout=2)
        self._stop_commands.set()
        if self._command_worker and self._command_worker.is_alive():
            self._command_worker.join(timeout=2)

        if self.client:
            # Flush the retained "offline" status with qos=1 and WAIT for it to
            # leave before stopping the loop — otherwise loop_stop() can kill the
            # network thread before the message is sent, leaving a stale retained
            # "online" ghost that consumers (HA, alertd) never see clear.
            # on its own topic: under a new prefix the word would land in a
            # namespace that may be another gateway's. A prefix given up is
            # emptied, not left "offline" for ever.
            now_topic = f"{self.config.topic_prefix}/status"
            own = self._status_topic or now_topic
            try:
                info = self.client.publish(own, "offline" if own == now_topic else "", qos=1, retain=True)
                info.wait_for_publish(timeout=2)
            except Exception:  # noqa: BLE001
                pass
            self.client.loop_stop()
            self.client.disconnect()
        self.connected = False
        logger.info("MQTT disconnected")

    def publish_state(self, subtopic: str, payload: str, retain: bool = True) -> None:
        """Publish a raw payload to ``{prefix}/{subtopic}`` (e.g. virtual-meter
        state for alertd to monitor). No-op if disconnected; never raises."""
        try:
            if not self.connected or not self.client:
                return
            # via _publish so compat aliases apply (old-prefix consumers keep
            # seeing the retained state topics during a migration)
            self._publish(f"{self.config.topic_prefix}/{subtopic}", payload,
                          retain=retain)
        except Exception as e:  # noqa: BLE001
            logger.debug("publish_state(%s) failed: %s", subtopic, e)

    def _build_topic(self, register: SelectedRegister,
                     topic_prefix: Optional[str] = None) -> str:
        """Build MQTT topic for a register. ``topic_prefix`` is the per-device
        routing prefix (Tier 2); None = the legacy global prefix, which is also
        what device #1 passes — topics stay byte-identical."""
        prefix = topic_prefix or self.config.topic_prefix
        if register.mqtt_topic:
            return f"{prefix}/{register.mqtt_topic}"
        else:
            safe_name = register.name.lower().replace('[', '_').replace(']', '').replace('_g_', '')
            return f"{prefix}/{safe_name}"

    def register_topics(self, registers, topic_prefix: Optional[str] = None) -> set:
        """The state topics these registers publish to (MQTT-enabled ones)."""
        return {self._build_topic(r, topic_prefix) for r in (registers or [])
                if getattr(r, 'mqtt_enabled', True)}

    def clear_topics(self, topics) -> int:
        """Delete retained values nobody publishes any more — a row that was
        unticked, a device that was deleted. An empty retained payload removes
        the message from the broker; without it a subscriber reads the last
        value forever, as if it were still measured. The change cache forgets
        the topic too, so a row ticked again publishes at once.

        One that could not be sent (the broker is away) stays owed and goes out
        at the next connection, after a restart too (CX-MQTT-01). Returns the
        number sent now."""
        n, unsent = 0, set()
        for topic in sorted(topics or ()):
            with self.lock:
                self._forget_topic_locked(topic)
            # a standby takes nothing back: its partner may publish there. It stays owed, for when this one is active
            if gateway_role.is_active() and self.connected and self._publish(topic, "", retain=True):
                n += 1
            else:
                unsent.add(topic)
        if unsent:
            self._owe(unsent)
        if n:
            logger.info("MQTT: cleared %d retained topic(s) no longer published", n)
        return n

    def _forget_topic_locked(self, topic: str) -> None:
        self.last_values.pop(topic, None)
        self.last_publish_at.pop(topic, None)
        self._throttle_pending.pop(topic, None)

    # ── clears that could not be sent ────────────────────────────────────────
    MAX_OWED = 20_000

    def _configured_broker(self) -> str:
        return f"{self.config.broker}:{self.config.port}"

    def _owe(self, topics) -> None:
        """Owed to the broker that holds the values, not to the next one."""
        with self._owed_lock:
            mine = self._owed.setdefault(self._client_broker or self._configured_broker(), set())
            new = sorted(t for t in set(topics) - mine if self._publishable(t))
            mine.update(new[:max(0, self.MAX_OWED - len(mine))])
            # a caller that asks again every cycle must not write the disk every cycle
            if new or (self._owed_dirty and time.monotonic() - self._owed_saved > 30):
                self._save_owed_locked()

    @staticmethod
    def _publishable(topic: str) -> bool:
        """A topic the client can publish to at all: one with a wildcard never
        goes out, so nothing is retained there and nothing may wait for it."""
        return bool(topic) and not set(topic) & set("#+\0")

    def _paid(self, topic: str) -> None:
        """The broker holds something newer for this topic (a value, or nothing)."""
        with self._owed_lock:
            mine = self._owed.get(self._client_broker or self._configured_broker())
            if mine and topic in mine:
                mine.discard(topic)
                self._owed_dirty = True

    def settle_clears(self) -> int:
        """Send what is owed to this broker. A topic published again meanwhile is
        not touched; the first failure ends the round."""
        if not self._owed or not gateway_role.is_active():
            return 0                              # a standby takes nothing back
        self._owed_tried = time.monotonic()
        broker = self._client_broker or self._configured_broker()
        with self._owed_lock:
            todo = sorted(self._owed.get(broker, ()))
        n = failed = 0
        for topic in todo:
            with self.lock, self._wire_lock:      # a value and its clear never cross
                if topic not in self._owed.get(broker, ()):
                    continue
                if topic in self._throttle_pending:
                    self._paid(topic)             # a live value waits: it replaces the old one
                    continue
                self._forget_topic_locked(topic)
                ok = self._publish(topic, "", retain=True)
            if ok:
                n += 1
                continue
            failed += 1
            if failed >= 5 or not self.connected:
                break                             # it is the connection, not the topic
        if n:
            logger.info("MQTT: cleared %d retained topic(s) left from when the broker was away", n)
        with self._owed_lock:
            if self._owed_dirty:
                self._save_owed_locked()
        return n

    def keep_owed_in(self, path) -> None:
        """Remember the owed clears in this file, and take up those a previous
        run left there."""
        self._owed_path = str(path)
        try:
            with open(self._owed_path, encoding="utf-8") as f:
                data = json.load(f)
            with self._owed_lock:
                for broker, topics in data.items():
                    self._owed.setdefault(str(broker), set()).update(
                        t for t in topics if isinstance(t, str) and self._publishable(t))
        except FileNotFoundError:
            return
        except Exception as e:  # noqa: BLE001 — never a reason not to start
            logger.warning("MQTT: the list of owed clears is unreadable (%s)", e)
            return
        if self.connected:
            self.settle_clears()

    def _save_owed_locked(self) -> None:
        self._owed_dirty, self._owed_saved = False, time.monotonic()
        self._owed = {b: t for b, t in self._owed.items() if t}
        if not self._owed_path:
            return
        try:
            if not self._owed:
                if os.path.exists(self._owed_path):
                    os.unlink(self._owed_path)
                return
            tmp = self._owed_path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({b: sorted(t) for b, t in self._owed.items()}, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self._owed_path)
        except OSError as e:
            self._owed_dirty = True               # with the next change
            logger.warning("MQTT: the owed clears could not be saved: %s", e)

    def forget_device(self, prefix: str) -> int:
        """Drop a deleted device's change-detection cache entries by its topic
        prefix (DUP-13): all four topic-keyed caches, including availability and
        runtime which ``clear_topics`` (value topics only) does not reach, so they
        do not leak after the device is gone. Caches only — no MQTT traffic."""
        if not prefix:
            return 0
        pre = prefix.rstrip("/") + "/"
        n = 0
        with self.lock:
            for cache in (self.last_values, self.last_publish_at,
                          self._availability_last, self._runtime_last,
                          self._throttle_pending):
                for k in [t for t in cache if t == prefix or t.startswith(pre)]:
                    cache.pop(k, None)
                    n += 1
        return n

    def _should_publish(self, topic: str, value: Any, mode: Optional[str] = None,
                        heartbeat: Optional[int] = None) -> bool:
        """
        Check if value should be published based on mode.
        Does NOT update cache — cache is updated after successful publish
        via _confirm_publish() to prevent data loss.
        """
        # NaN guard FIRST — a NaN must never be published (it serializes to the
        # non-numeric text "nan" that consumers can't parse), and NaN != NaN
        # would also bypass change detection below.
        if isinstance(value, float) and not math.isfinite(value):
            return False
        if (mode or self.publish_mode) == 'all':
            return True

        with self.lock:
            return self._should_publish_locked(topic, value, mode, heartbeat)

    def _should_publish_locked(self, topic: str, value: Any, mode: Optional[str] = None,
                               heartbeat: Optional[int] = None) -> bool:
        """Body of _should_publish; caller holds self.lock. ``mode`` and
        ``heartbeat`` are a device's own publishing (its `mqtt:` block); None =
        the gateway's (Settings → MQTT)."""
        mode = mode or self.publish_mode
        heartbeat = self.heartbeat_interval if heartbeat is None else int(heartbeat)
        # NaN/Inf guard — see _should_publish (this body is also entered
        # directly by publish_if_changed, so the guard lives here too)
        if isinstance(value, float) and not math.isfinite(value):
            return False
        if mode == 'all':
            return True
        if topic not in self.last_values:
            return True

        # compare what would actually be SENT: floats publish rounded to 3
        # decimals, and the cache stores the rounded form — comparing the raw
        # float against it made every sub-millidigit wiggle look like a change
        # (audit DP-24: 'changed' degenerated toward 'all' on noisy registers)
        cmp_value = round(value, 3) if isinstance(value, float) else value
        if self.last_values[topic] != cmp_value:
            return True

        # heartbeat: unchanged, but republish if it's been quiet too long so
        # the value keeps a fresh timestamp for HA/consumers
        if heartbeat > 0:
            last = self.last_publish_at.get(topic, 0)
            if time.monotonic() - last >= heartbeat:   # F-58: step-proof
                return True

        return False

    def _confirm_publish(self, topic: str, value: Any):
        """
        Update cache after successful publish.
        Store rounded float to match what was actually sent as payload,
        preventing phantom re-publishes from floating-point drift.
        """
        with self.lock:
            self._confirm_publish_locked(topic, value)

    def _confirm_publish_locked(self, topic: str, value: Any) -> None:
        """Body of _confirm_publish; caller holds self.lock."""
        if isinstance(value, float):
            self.last_values[topic] = round(value, 3)
        else:
            self.last_values[topic] = value
        self.last_publish_at[topic] = time.monotonic()   # heartbeat reference (monotonic)

    def publish_topic(self, topic: str, payload: str,
                      retain: bool = True) -> bool:
        """Public raw-topic publish for feature modules (PQ recorder etc.) —
        the caller owns the full topic (e.g. a per-device prefix)."""
        return self._publish(topic, payload, retain)

    def _publish(self, topic: str, payload: str, retain: bool = None) -> bool:
        """Internal publish method."""
        if not self.connected:
            return False

        if retain is None:
            retain = self.config.retain

        try:
            with self._wire_lock:
                result = self.client.publish(topic, payload, qos=self.config.qos, retain=retain)
                if result.rc == mqtt.MQTT_ERR_SUCCESS and self._owed and (retain or payload == ""):
                    self._paid(topic)
            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                self.messages_published += 1
                self.last_publish_ts = time.time()
                # compat aliases: republish under the old prefix (leaf renames
                # applied) so not-yet-migrated consumers see identical topics.
                # Direct client.publish — never recursive, never affects the
                # primary result or the change-detection cache.
                for src, dst, leaves in self._compat_aliases:
                    if topic.startswith(src):
                        leaf = topic[len(src):]
                        alias_topic = f"{dst}/{leaves.get(leaf, leaf)}"
                        try:
                            info = self.client.publish(alias_topic, payload,
                                                       qos=self.config.qos, retain=retain)
                            # count on the rc, not on the attempt (audit
                            # DP-22: the counter used to report failures as
                            # successes, making alias loss invisible)
                            if info.rc == mqtt.MQTT_ERR_SUCCESS:
                                self.messages_aliased += 1
                                if self._owed and retain:
                                    self._paid(alias_topic)
                            else:
                                self.aliases_failed += 1
                        except Exception:  # noqa: BLE001
                            self.aliases_failed += 1
                return True
            # NO_CONN/CONN_LOST: the socket died between the keepalive and this
            # publish. Connection state is owned by the paho callbacks
            # (on_disconnect fires and paho reconnects) — just count the miss.
            self.messages_failed += 1
            if result.rc in (mqtt.MQTT_ERR_NO_CONN, mqtt.MQTT_ERR_CONN_LOST):
                logger.warning("MQTT connection lost during publish")
            return False
        except Exception as e:
            self.messages_failed += 1
            logger.error(f"MQTT publish error: {e}")
            return False

    def publish(self, topic: str, value: Any, retain: bool = None) -> bool:
        """Publish a value to topic."""
        if isinstance(value, (dict, list)):
            payload = json.dumps(value)
        elif isinstance(value, float):
            payload = str(round(value, 3))
        else:
            payload = str(value)

        return self._publish(topic, payload, retain)

    def publish_if_changed(self, topic: str, value: Any, retain: bool = None,
                           mode: Optional[str] = None, heartbeat: Optional[int] = None) -> bool:
        """Publish only if value changed — the WHOLE check→publish→confirm
        sequence holds the cache lock (audit DP-21): two threads racing the
        same topic (a calc register colliding with a raw one) could otherwise
        interleave as send(old)/send(new)/confirm(new)/confirm(old), leaving
        the broker retaining one value while the cache believed another — and
        the right value was never resent. client.publish is a queue append,
        so holding the lock across it costs microseconds."""
        with self.lock:
            if not self._should_publish_locked(topic, value, mode, heartbeat):
                self.messages_skipped += 1
                return False
            if self.publish(topic, value, retain):
                self._confirm_publish_locked(topic, value)
                return True
            return False

    def publish_register_data(self, poll_group: str, data: Dict[int, Dict],
                              topic_prefix: Optional[str] = None,
                              mode: Optional[str] = None, heartbeat: Optional[int] = None):
        """Publish register data from a poll group. ``topic_prefix`` routes the
        values of one device (Tier 2); omitted = legacy global prefix. ``mode``
        and ``heartbeat``: the device's own publishing, None = the gateway's."""
        if not self.connected:
            # audit DP-25: an outage used to be invisible in stats (skipped and
            # failed both flat) — count the values that never got a chance
            self.publish_drops += sum(
                1 for it in data.values()
                if it.get('register') is not None and it['register'].mqtt_enabled)
            if self._throttle_pending:        # what waits must be the newest at the reconnect
                with self.lock:
                    for it in data.values():
                        reg = it.get('register')
                        if reg is None or not reg.mqtt_enabled or it.get('value') is None:
                            continue
                        topic = self._build_topic(reg, topic_prefix)
                        if topic in self._throttle_pending:
                            self._throttle_pending[topic] = it['value']
            return

        throttle = self._throttle_for(poll_group)
        for address, item in data.items():
            register = item.get('register')
            value = item.get('value')

            if register is None or not register.mqtt_enabled:
                continue

            topic = self._build_topic(register, topic_prefix)
            if throttle is None:
                self.publish_if_changed(topic, value, mode=mode, heartbeat=heartbeat)
            else:
                # a percentage of a lifetime total is a day's energy: a counter only waits its
                # interval, never a deadband (AUD-MQTT-1)
                every, band = throttle
                counts = is_cumulative_field(register.name) or getattr(register, 'state_class', '') == 'total_increasing'
                self._publish_throttled(topic, value, mode, heartbeat, every, 0.0 if counts else band)
        if self._throttle_pending:
            self.flush_throttled()
        # a clear refused on a live connection: no reconnect will bring it back
        if self._owed and self.connected and time.monotonic() - self._owed_tried > 10:
            self.settle_clears()

    # ── MQTT-RATE-1: optional per-topic rate limit + deadband ─────────────────
    # A poll interval and min_interval_s of the same length must not halve the
    # rate on jitter (a read 0.98 s after the last publish): the gate accepts
    # an elapsed time down to this share of the interval.
    _THROTTLE_SLACK = 0.9

    def _throttle_for(self, poll_group: str):
        """``(min_interval_s, deadband_pct)`` when throttling applies to this
        poll group, else None (the unthrottled path, exactly as before)."""
        c = self.config
        mi = float(getattr(c, 'min_interval_s', 0) or 0)
        db = float(getattr(c, 'deadband_pct', 0) or 0)
        if mi <= 0 and db <= 0:
            return None
        groups = getattr(c, 'throttle_poll_groups', None) or []
        if groups and poll_group not in groups:
            return None
        return max(mi, 0.0), max(db, 0.0)

    @staticmethod
    def _is_num(v) -> bool:
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    def _publish_throttled(self, topic: str, value: Any, mode: Optional[str],
                           heartbeat: Optional[int], min_interval: float,
                           deadband_pct: float) -> bool:
        with self.lock:
            if not self._should_publish_locked(topic, value, mode, heartbeat):
                # equal to what the broker holds: an older held-back value is moot
                self._throttle_pending.pop(topic, None)
                self.messages_skipped += 1
                return False
            now = time.monotonic()
            last_at = self.last_publish_at.get(topic)
            last = self.last_values.get(topic)
            if (deadband_pct > 0 and last_at is not None
                    and self._is_num(value) and self._is_num(last)):
                hb = self.heartbeat_interval if heartbeat is None else int(heartbeat)
                hb_due = hb > 0 and now - last_at >= hb
                if (not hb_due
                        and abs(value - last) <= abs(last) * deadband_pct / 100.0):
                    self._throttle_pending.pop(topic, None)
                    self.messages_throttled += 1
                    return False
            if (min_interval > 0 and last_at is not None
                    and now - last_at < min_interval * self._THROTTLE_SLACK):
                self._throttle_pending[topic] = value     # the latest wins
                self.messages_throttled += 1
                self._ensure_throttle_flusher(min_interval)
                return False
            if self.publish(topic, value):
                self._throttle_pending.pop(topic, None)
                self._confirm_publish_locked(topic, value)
                return True
            # refused: held like a value that came too early. It may be the last
            # one of its series (a push meter gone quiet), CX-MQTT-02
            if self._publishable(topic):
                self._throttle_pending[topic] = value
                self._ensure_throttle_flusher(min_interval)
            return False

    def flush_throttled(self) -> int:
        """Send every held-back value whose interval has elapsed. Returns the
        number sent. Called after each batch and by the flusher thread, so the
        final value of a series goes out even when no new reading follows."""
        mi = float(getattr(self.config, 'min_interval_s', 0) or 0)
        if not self.connected:
            return 0
        n = failed = 0
        with self.lock:
            now = time.monotonic()
            for topic, value in list(self._throttle_pending.items()):
                last_at = self.last_publish_at.get(topic)
                if last_at is not None and now - last_at < mi * self._THROTTLE_SLACK:
                    continue
                if not self.publish(topic, value):
                    failed += 1                    # it stays; the next flush tries again
                    if failed >= 5 or not self.connected:
                        break
                    continue
                del self._throttle_pending[topic]
                self._confirm_publish_locked(topic, value)
                n += 1
        return n

    def _ensure_throttle_flusher(self, min_interval: float) -> None:
        t = self._throttle_flusher
        if t is not None and t.is_alive():
            return

        def _run():
            while not self._stop_reconnect.is_set():
                period = float(getattr(self.config, 'min_interval_s', 0) or 0)
                self._stop_reconnect.wait(min(max(period / 2, 0.1), 5.0)
                                          if period > 0 else 1.0)
                if self._throttle_pending:
                    try:
                        self.flush_throttled()
                    except Exception as e:  # noqa: BLE001 — never kill the flusher
                        logger.debug("MQTT throttle flush failed: %s", e)

        self._throttle_flusher = threading.Thread(target=_run, daemon=True,
                                                  name="mqtt-throttle-flush")
        self._throttle_flusher.start()

    @_one_discovery
    def publish_ha_discovery(self) -> int:
        """Publish Home Assistant MQTT autodiscovery configs."""
        if not gateway_role.is_active():          # the active gateway announces, not a standby
            return 0
        if not self.connected or not self.config.ha_discovery_enabled:
            return 0
        if not self.has_primary:
            # no device #1: nothing of it to announce (only what an earlier
            # announcement left is cleared)
            cleared, failed = self._clear_stale_discovery(self._ha_discovery_topics)
            self._ha_discovery_topics = failed
            return 0

        count = 0
        device_info = self._build_ha_device_info()

        published: set = set()
        for register in self.registers:
            if not register.mqtt_enabled:
                continue

            config = self._build_ha_sensor_config(register, device_info)
            if config:
                safe_id = f"{register.address}_{register.name.lower().replace('[', '_').replace(']', '')}"
                discovery_topic = f"{self.config.ha_discovery_prefix}/sensor/multibus/{safe_id}/config"
                published.add(discovery_topic)
                if self._publish(discovery_topic, json.dumps(config), retain=True):
                    count += 1

        # clear configs we published before but no longer do → no ghost sensor.
        # FAILED clears stay in the tracking set so the next republish retries
        # them (audit DP-25: a clear lost to a broker blip left the ghost HA
        # entity alive forever).
        cleared, failed_clear = self._clear_stale_discovery(
            self._ha_discovery_topics - published)
        self._ha_discovery_topics = published | failed_clear
        logger.info(f"Published {count} HA discovery configs" +
                    (f" (cleared {cleared} stale)" if cleared else ""))
        return count

    def _clear_stale_discovery(self, topics):
        """Delete retained HA discovery configs by publishing an empty payload
        (HA treats an empty retained config as 'remove this entity').
        Returns (cleared_count, failed_set) — the caller keeps failures
        tracked so they retry on the next republish (audit DP-25)."""
        n, failed = 0, set()
        for topic in topics:
            if self._publish(topic, "", retain=True):
                n += 1
            else:
                failed.add(topic)
        return n, failed

    @_one_discovery
    def publish_device_discovery(self, device_id: str, device_name: str,
                                 topic_prefix: str, registers: List[SelectedRegister],
                                 model: str = "", write_rules: Dict = None, ha_node: str = "") -> int:
        """HA autodiscovery for a NON-primary device: each becomes its own HA
        device (linked to the app via via_device=janitza_umg512), with sensors
        namespaced by device id so nothing collides with device #1 or other
        devices. Device #1 keeps using publish_ha_discovery() unchanged.

        ``write_rules`` (address → write rule) is supplied by the caller ONLY
        when writes are fully enabled (allow_write_entities + allow_writes); a
        register present there is published as a controllable number/select and
        its command topic is subscribed. The caller owns the gate; the actual
        write is re-validated by the command handler."""
        if not gateway_role.is_active():          # the active gateway announces, not a standby
            return 0
        if not self.connected or not self.config.ha_discovery_enabled:
            return 0
        node = self._ha_node(device_id, ha_node)
        self._device_discovery_cleared.discard(device_id)
        write_rules = write_rules or {}
        device_info = {
            "identifiers": [node],
            "name": device_name or device_id,
            "manufacturer": "multi-bus-gateway",
            "model": model or "Modbus device",
        }
        if self.has_primary:
            device_info["via_device"] = PRIMARY_HA_ID
        count = 0
        published: set = set()
        # rebuild this device's command subscriptions from scratch
        self._drop_device_commands(device_id)
        for register in registers:
            if not register.mqtt_enabled:
                continue
            safe_name = register.name.lower().replace('[', '_').replace(']', '').replace('_g_', '')
            topic = f"{topic_prefix}/{register.mqtt_topic or safe_name}"
            config = {
                "name": register.label or register.name,
                "state_topic": topic,
                # the DEVICE's own availability (publish_device_availability),
                # not the gateway's: an inverter asleep at night must show as
                # unavailable even while the gateway and its primary meter live
                "availability_topic": f"{topic_prefix}/availability",
                # a value a meter gives the device is known by its name: its
                # synthetic address follows the device's own calculated fields
                "unique_id": (f"{node}_{register.discovery_key}"
                              if getattr(register, 'discovery_key', '')
                              else f"{node}_{register.address}_{safe_name}"),
                "device": device_info,
            }
            component = "sensor"
            rule = write_rules.get(store_key(register.address,
                                             getattr(register, 'register_type', 'holding') or 'holding'))
            if rule is not None and getattr(rule, 'name', register.name) == register.name:
                component = self._write_entity_config(config, register, rule,
                                                      f"{topic}/set", device_id)
            else:
                apply_ha_typing(config, register)
            # a value that can be absent (an input/output pair's efficiency):
            # HA's MQTT sensor ignores an empty state, so it is told when a
            # silence means "no value" — the gateway re-sends the value while
            # it exists (linked_meter.pair_heartbeat)
            if getattr(register, 'ha_expire_after', None):
                config["expire_after"] = int(register.ha_expire_after)
            _dk = getattr(register, 'discovery_key', '') or f"{register.address}_{safe_name}"
            disc = f"{self.config.ha_discovery_prefix}/{component}/{node}/{_dk}/config"
            published.add(disc)
            if component == "text":
                # before its map had a format it was a number entity, perhaps of a previous run
                self._clear_stale_discovery({disc.replace("/text/", "/number/", 1)})
            if self._publish(disc, json.dumps(config), retain=True):
                count += 1
        # per-device connectivity binary_sensor (online/offline), fed by
        # publish_device_availability() from the health harvester
        bs = {
            "name": "Connectivity", "state_topic": f"{topic_prefix}/availability",
            "payload_on": "online", "payload_off": "offline",
            "device_class": "connectivity", "entity_category": "diagnostic",
            "availability_topic": f"{self.config.topic_prefix}/status",
            "unique_id": f"{node}_connectivity", "device": device_info,
        }
        bs_disc = f"{self.config.ha_discovery_prefix}/binary_sensor/{node}/connectivity/config"
        published.add(bs_disc)
        if self._publish(bs_disc, json.dumps(bs), retain=True):
            count += 1
        # clear this device's configs for registers it no longer exposes;
        # failed clears stay tracked and retry on the next republish (DP-25)
        cleared, failed_clear = self._clear_stale_discovery(
            self._device_discovery_topics.get(device_id, set()) - published)
        self._device_discovery_topics[device_id] = published | failed_clear
        logger.info(f"Published {count} HA discovery configs for device {device_id}" +
                    (f" (cleared {cleared} stale)" if cleared else ""))
        return count

    @staticmethod
    def _ha_node(device_id: str, stored: str = "") -> str:
        """A non-primary device's HA node: the one stored with it (ADR-0026
        §3), else `mbg_dev_<id>` (every device before the scope existed)."""
        from multibus.core.identity import legacy_node
        return stored or legacy_node(device_id)

    @_one_discovery
    def clear_device_discovery(self, device_id: str, registers: List[SelectedRegister] = (),
                               write_keys=(), ha_node: str = "", every_kind: bool = False) -> bool:
        """Take a non-primary device's HA entities back (its MQTT output or
        its discovery turned off, ADR-0025): an empty retained config for
        everything announced this run, and for what its registers would have
        announced (a previous run's) — a sensor per published value, a
        number/select only for a register in ``write_keys`` (store keys of
        the write entities it would have), the connectivity sensor. True
        when it is all gone (the caller keeps that across restarts); False
        when it could not be done now. Failed clears retry (DP-25).

        ``every_kind``: the device is going away (deleted), so what it may have
        announced under ANY kind is taken back — each register as sensor,
        number and select — whatever the write settings say now (HA-DISC-3:
        the delete path cleared only ``sensor/*``, leaving write entities)."""
        if not gateway_role.is_active():
            return False
        if not self.config.ha_discovery_enabled or not (self.connected or every_kind):
            return False
        if device_id in self._device_discovery_cleared and not every_kind:
            return True                        # (a delete clears again: every kind)
        pref = self.config.ha_discovery_prefix
        node = self._ha_node(device_id, ha_node)
        writable = set(write_keys or ())
        topics = set(self._device_discovery_topics.get(device_id, set()))
        for r in registers or []:
            if not getattr(r, 'mqtt_enabled', True):
                continue                       # never announced
            safe_name = r.name.lower().replace('[', '_').replace(']', '').replace('_g_', '')
            dk = getattr(r, 'discovery_key', '') or f"{r.address}_{safe_name}"
            key = store_key(r.address, getattr(r, 'register_type', 'holding') or 'holding')
            kinds = (('sensor', 'number', 'select', 'text') if every_kind
                     else ('number', 'select', 'text') if key in writable else ('sensor',))
            for component in kinds:
                topics.add(f"{pref}/{component}/{node}/{dk}/config")
        topics.add(f"{pref}/binary_sensor/{node}/connectivity/config")
        self._drop_device_commands(device_id)
        cleared, failed = self._clear_stale_discovery(topics)
        if failed and every_kind:
            # the device is gone: nobody will come back to retry them
            self._owe(failed)
            self._device_discovery_topics.pop(device_id, None)
        elif failed:
            self._device_discovery_topics[device_id] = failed
        else:
            self._device_discovery_topics.pop(device_id, None)
            self._device_discovery_cleared.add(device_id)
        logger.info(f"Cleared {cleared} HA discovery configs for device {device_id}")
        return not failed

    def _write_entity_config(self, config: Dict, register, rule,
                             command_topic: str, device_id: str) -> str:
        """Turn a sensor config into a controllable number/select/text, register its
        command topic, and subscribe. Returns the HA component name. A register
        with an enum map → select (options = its labels), with a format → text; else → number (bounds
        from the write envelope). Enum/select carry no numeric typing."""
        config["command_topic"] = command_topic
        if getattr(register, "enum", None):
            component = "select"
            # options are the decoded labels — the state topic already carries
            # the decoded text, so HA's current option matches a label
            config["options"] = list(dict.fromkeys(str(v) for v in register.enum.values()))
        elif format_of(register):
            component = "text"                   # its state is a text ("05:55"), no number entity takes it
            apply_ha_typing(config, register)
            config["max"] = 5
        else:
            component = "number"
            apply_ha_typing(config, register)
            config.pop("state_class", None)      # invalid on a number entity
            if getattr(rule, "write_min", None) is not None:
                config["min"] = rule.write_min
            if getattr(rule, "write_max", None) is not None:
                config["max"] = rule.write_max
            config["mode"] = "box"               # free numeric entry (step-agnostic)
        self._command_map[command_topic] = (device_id, register)
        if self.client is not None:
            try:
                # clear any RETAINED command first (external audit E7): an
                # operator's one-off `mosquitto_pub -r` test or an HA
                # automation with retain:true would otherwise re-write the
                # hardware on EVERY reconnect/resubscribe, forever — each
                # replay passing validation and looking like a legitimate
                # write in the audit log
                self.client.publish(command_topic, "", retain=True)
                self.client.subscribe(command_topic)
            except Exception:  # noqa: BLE001
                pass
        return component

    def _drop_device_commands(self, device_id: str) -> None:
        """Forget (and unsubscribe) a device's command topics before a rebuild."""
        for topic in [t for t, (d, _r) in self._command_map.items() if d == device_id]:
            self._command_map.pop(topic, None)
            if self.client is not None:
                try:
                    self.client.unsubscribe(topic)
                except Exception:  # noqa: BLE001
                    pass

    def publish_device_availability(self, topic_prefix: str, online: bool) -> None:
        """Publish a device's online/offline state (retained) for its HA
        connectivity binary_sensor. No-op when disconnected or unchanged."""
        if not gateway_role.is_active():          # the active gateway announces, not a standby
            return
        if not self.connected or not topic_prefix:
            return
        topic = f"{topic_prefix}/availability"
        payload = "online" if online else "offline"
        if self._availability_last.get(topic) == payload:
            return
        # confirm AFTER a successful publish (audit DP-15): marking first meant
        # a dropped 'offline' was never retried — a dead device stayed 'online'
        # in HA indefinitely. On failure the cache keeps the old state, so the
        # next tick retries.
        if self._publish(topic, payload, retain=True):
            self._availability_last[topic] = payload

    def publish_device_runtime(self, topic_prefix: str, online: bool,
                               last_seen: Optional[str],
                               read_errors: Optional[int] = None) -> None:
        """Publish a device's runtime heartbeat (retained): ``runtime/status``
        ("online"/"offline"), ``runtime/last_seen`` (ISO timestamp of the last
        successful read) and ``runtime/read_errors`` (cumulative failed reads).

        ``online`` is the product's ONE liveness verdict — data freshness, not
        socket state (see ``device_registry.client_is_live``). Leaf names match
        the long-lived collector convention, so liveness consumers (flow
        dashboards, heartbeat watchers) keep working on the new namespace.
        A ``None`` component is left untouched rather than published empty.
        Change-only, same confirm-after-publish discipline as availability."""
        if not gateway_role.is_active():          # the active gateway announces, not a standby
            return
        if not self.connected or not topic_prefix:
            return
        for leaf, value in (("status", "online" if online else "offline"),
                            ("last_seen", last_seen),
                            ("read_errors", read_errors)):
            if value is None:
                continue
            topic = f"{topic_prefix}/runtime/{leaf}"
            payload = str(value)
            if self._runtime_last.get(topic) == payload:
                continue
            # confirm AFTER a successful publish: a dropped heartbeat must be
            # retried on the next tick, not cached away as delivered
            if self._publish(topic, payload, retain=True):
                self._runtime_last[topic] = payload

    def register_command(self, topic: str, fn: Callable) -> None:
        """Subscribe a plain command topic and hand its payloads to ``fn`` on
        the command worker — the same thread, queue and retained-replay guard
        the HA write entities use, so a controller's command and an operator's
        HA slider are treated exactly alike."""
        self._topic_handlers[topic] = fn
        self._start_command_worker()
        if self.client is not None and self.connected:
            try:
                self.client.publish(topic, "", retain=True)   # never replay a stale command
                self.client.subscribe(topic)
            except Exception:  # noqa: BLE001
                pass

    def unregister_command(self, topic: str) -> None:
        """Drop one command topic, exactly (never its neighbours)."""
        if self._topic_handlers.pop(topic, None) is not None and self.client is not None and self.connected:
            try:
                self.client.unsubscribe(topic)
            except Exception:  # noqa: BLE001
                pass

    def unregister_commands(self, prefix: str) -> None:
        for topic in [t for t in self._topic_handlers if t.startswith(prefix)]:
            self._topic_handlers.pop(topic, None)
            if self.client is not None and self.connected:
                try:
                    self.client.unsubscribe(topic)
                except Exception:  # noqa: BLE001
                    pass

    def set_command_write_handler(self, fn) -> None:
        """Install the gated executor for HA write commands. ``fn(device_id,
        register, payload_str)`` performs the fully-validated write (re-checks
        allow_writes + the template write envelope + rate limit + audit). Without
        it, incoming commands are ignored."""
        self._write_handler = fn
        self._start_command_worker()

    def _start_command_worker(self) -> None:
        if self._command_worker is not None and self._command_worker.is_alive():
            return
        self._stop_commands.clear()
        self._command_worker = threading.Thread(
            target=self._command_loop, name="mqtt-command-worker", daemon=True)
        self._command_worker.start()

    def _command_loop(self) -> None:
        """Drain HA write commands one at a time, in arrival order. The
        task_done/join pair lets tests wait deterministically."""
        while not self._stop_commands.is_set():
            try:
                device_id, register, payload = self._command_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                if callable(register):                  # a plain command topic
                    register(payload)
                else:
                    self._write_handler(device_id, register, payload)
            except Exception as e:  # noqa: BLE001
                logger.warning("MQTT command for %s addr=%s failed: %s", device_id,
                               getattr(register, "address", "?"), e)
            finally:
                self._command_queue.task_done()

    def _on_message(self, client, userdata, message):
        """Hand a command topic to the write worker. Every gate lives in the
        handler; here we only look the topic up, decode the payload and
        enqueue — the handler does blocking Modbus I/O, which must not run on
        paho's network thread. Never raises into the paho loop."""
        try:
            entry = self._command_map.get(message.topic)
            fn = self._topic_handlers.get(message.topic)
            if fn is None and (entry is None or self._write_handler is None):
                return
            # a RETAINED delivery is the broker replaying the past, not an
            # operator acting now — never actuate hardware from it (external
            # audit E7; the read path guards retained the same way)
            if getattr(message, "retain", False):
                if message.payload:                    # ignore our own clears
                    logger.warning("MQTT command on %s ignored: retained "
                                   "message (stale write replay)", message.topic)
                return
            payload = message.payload.decode("utf-8", "replace").strip()
            # an empty message is how a retained one is cleared, by us on every connect as well, and whoever is
            # subscribed at that moment gets it live: never a command, not even one without parameters (MQTT-EMPTY-1)
            if not payload:
                logger.debug("MQTT command on %s ignored: empty (a retained message was cleared)", message.topic)
                return
            if fn is not None:
                self._command_queue.put_nowait((None, fn, payload))
                return
            device_id, register = entry
            self._command_queue.put_nowait((device_id, register, payload))
        except queue.Full:
            self.commands_dropped += 1
            logger.warning("MQTT command on %s dropped: write queue full",
                           getattr(message, "topic", "?"))
        except Exception as e:  # noqa: BLE001
            logger.warning("MQTT command on %s failed: %s",
                           getattr(message, "topic", "?"), e)

    def forget_vmeter(self, mid: str, entities: bool = True) -> None:
        """A virtual meter that no longer serves leaves the broker: its state, and (``entities``) its
        Home Assistant configs. What cannot go out now stays owed (AUD-VM-1)."""
        topics = {f"{self.config.topic_prefix}/vmeter/{mid}/state"}
        if entities:
            node = "janitza_vmeter" if self.has_primary else "mbg_vmeter"
            topics |= {f"{self.config.ha_discovery_prefix}/{c}/{node}/{mid}_{k}/config" for k, c in VMETER_ENTITIES}
        self.clear_topics(topics)

    @_one_discovery
    def publish_vmeter_discovery(self, meters: List[Dict]) -> int:
        """Publish HA autodiscovery for the virtual meters. Each meter becomes an
        HA device (linked to the Janitza via `via_device`) exposing serving
        state, throughput, connections, freshness, uptime and last error — read
        from the retained `…/vmeter/<id>/state` JSON. No electrical data here."""
        if not gateway_role.is_active():          # the active gateway announces, not a standby
            return 0
        if not self.connected or not self.config.ha_discovery_enabled:
            return 0
        # (key, friendly, component, value_template, extra)
        specs = [
            ("serving", "serving", "binary_sensor",
             "{{ 'ON' if value_json.running else 'OFF' }}",
             {"payload_on": "ON", "payload_off": "OFF", "device_class": "connectivity"}),
            ("state", "state", "sensor", "{{ value_json.state }}", {"icon": "mdi:state-machine"}),
            ("req_rate", "req/s", "sensor", "{{ value_json.req_rate }}",
             {"unit_of_measurement": "req/s", "state_class": "measurement", "icon": "mdi:speedometer"}),
            ("requests", "requests", "sensor", "{{ value_json.requests }}",
             {"state_class": "total_increasing", "icon": "mdi:counter"}),
            ("errors", "errors", "sensor", "{{ value_json.errors }}",
             {"state_class": "total_increasing", "icon": "mdi:alert-circle-outline"}),
            ("connections", "connections", "sensor", "{{ value_json.conn_count }}",
             {"state_class": "measurement", "icon": "mdi:lan-connect"}),
            ("freshness", "data age", "sensor", "{{ value_json.freshness_age_s }}",
             {"unit_of_measurement": "s", "device_class": "duration", "icon": "mdi:clock-outline"}),
            ("uptime", "uptime", "sensor", "{{ value_json.uptime_s }}",
             {"unit_of_measurement": "s", "device_class": "duration", "icon": "mdi:timer-outline"}),
            ("last_error", "last error", "sensor",
             "{{ value_json.last_error.kind if value_json.last_error else 'none' }}",
             {"icon": "mdi:alert"}),
        ]
        count = 0
        # an install with the legacy primary keeps the ids its HA entities
        # carry; one without names no Janitza (ADR-0024)
        node = "janitza_vmeter" if self.has_primary else "mbg_vmeter"
        for m in meters:
            mid = m.get("id")
            if not mid:
                continue
            state_topic = f"{self.config.topic_prefix}/vmeter/{mid}/state"
            device = {
                "identifiers": [f"{node}_{mid}"],
                "name": f"Virtual Meter: {m.get('name', mid)}",
                "manufacturer": "multi-bus-gateway",
                "model": "Virtual Modbus meter",
            }
            if self.has_primary:
                device["via_device"] = PRIMARY_HA_ID
            for key, friendly, component, tmpl, extra in specs:
                config = {
                    "name": friendly,
                    "state_topic": state_topic,
                    "value_template": tmpl,
                    "availability_topic": f"{self.config.topic_prefix}/status",
                    "unique_id": f"{node}_{mid}_{key}",
                    "device": device,
                }
                config.update(extra)
                topic = f"{self.config.ha_discovery_prefix}/{component}/{node}/{mid}_{key}/config"
                self._vmeter_discovery_topics.add(topic)
                if self._publish(topic, json.dumps(config), retain=True):
                    count += 1
        logger.info(f"Published {count} virtual-meter HA discovery configs ({len(meters)} meters)")
        return count

    def _build_ha_device_info(self) -> Dict:
        """Build Home Assistant device info block."""
        return {
            "identifiers": [PRIMARY_HA_ID],
            "name": self.config.ha_device_name or LEGACY_HA_DEVICE_NAME,
            "manufacturer": "Janitza electronics GmbH",
            "model": "UMG 512-PRO",
            "sw_version": __version__,
        }

    def _build_ha_sensor_config(self, register: SelectedRegister, device_info: Dict) -> Dict:
        """Build Home Assistant sensor discovery config."""
        topic = self._build_topic(register)

        safe_name = register.name.lower().replace('[', '_').replace(']', '').replace('_g_', '')
        unique_id = f"janitza_umg512_{register.address}_{safe_name}"

        config = {
            "name": register.label,
            "state_topic": topic,
            "availability_topic": f"{self.config.topic_prefix}/status",
            "unique_id": unique_id,
            "device": device_info,
        }

        apply_ha_typing(config, register)
        return config

    def update_config(self, new_config: MQTTConfig) -> bool:
        """Update MQTT configuration; True: it reconnected. A change to the connection identity
        (broker/credentials/TLS/topic prefix) forces a reconnect: the LWT is
        armed at client setup with the OLD prefix (audit DP-23), so without
        it a prefix change left the death notice on a topic nobody watches
        and a stale retained 'online' on the old prefix forever."""
        old = self.config
        ident = ('broker', 'port', 'username', 'password', 'topic_prefix',
                 'tls_enabled', 'tls_ca_cert', 'tls_client_cert',
                 'tls_client_key', 'tls_insecure')
        changed = any(getattr(old, k, None) != getattr(new_config, k, None)
                      for k in ident)
        prefix_changed = old.topic_prefix != new_config.topic_prefix
        if prefix_changed and self.connected:
            # clear the OLD prefix's retained liveness topics while we still
            # can — consumers must not read a ghost 'online' forever
            try:
                self.client.publish(f"{old.topic_prefix}/status", "", qos=1, retain=True)
            except Exception:  # noqa: BLE001
                pass
        self.config = copy.copy(new_config)
        if old.ha_discovery_enabled and (not new_config.ha_discovery_enabled
                                         or old.ha_discovery_prefix != new_config.ha_discovery_prefix):
            self._withdraw_discovery()            # after the switch: nothing announces them again
        self.publish_mode = new_config.publish_mode
        self.heartbeat_interval = int(getattr(new_config, 'heartbeat_interval', 0) or 0)
        self._compat_aliases = self._build_compat_aliases(new_config)   # DP-22
        logger.info(f"MQTT config updated: {new_config.broker}:{new_config.port}")
        if changed and self.config.enabled:
            logger.info("MQTT connection identity changed — reconnecting to re-arm LWT")
            return self.reconnect()
        return False

    def _withdraw_discovery(self) -> None:
        """Home Assistant discovery switched off, or moved to another prefix: every entity this gateway
        announced leaves (MQTT-HA-1). What cannot go out now stays owed. The quick actions take back their own."""
        with self._disc_lock:
            topics = self._ha_discovery_topics | self._vmeter_discovery_topics
            for device_id, some in self._device_discovery_topics.items():
                topics |= some
                self._drop_device_commands(device_id)
            self._ha_discovery_topics, self._vmeter_discovery_topics, self._device_discovery_topics = set(), set(), {}
            self.clear_topics(topics)

    def switch_discovery(self, on: bool) -> None:
        """Only Home Assistant discovery, on or off; the rest of what is saved waits for its own Apply."""
        if bool(on) != self.config.ha_discovery_enabled:
            self.config.ha_discovery_enabled = bool(on)
            if not on:
                self._withdraw_discovery()

    def update_registers(self, registers: List[SelectedRegister]):
        """Update register list."""
        self.registers = registers
        self._register_map = {r.address: r for r in registers if r.mqtt_enabled}
        logger.info(f"MQTT registers updated: {len(self._register_map)} enabled")

    def reconnect(self) -> bool:
        """Reconnect to MQTT broker with current config."""
        logger.info("MQTT reconnecting...")
        self.disconnect()

        if not self.config.enabled:
            logger.info("MQTT disabled, not reconnecting")
            return False

        # disconnect() raised it for the threads of the old client; the throttle
        # flusher of the new one ended at once on it
        self._stop_reconnect.clear()
        self._setup_client()
        # disconnect() joined the HA command worker; without a restart every
        # post-reconnect command silently filled the queue to its cap and the
        # "queue full" warning blamed the wrong cause (audit DP-16)
        if self._write_handler is not None:
            self._start_command_worker()

        if self._try_connect():
            logger.info("MQTT reconnected successfully")
            return True
        else:
            logger.warning("MQTT reconnection failed, starting background retry")
            self._start_reconnect_thread()
            return False

    def get_stats(self) -> Dict:
        """Return publisher statistics."""
        return {
            'enabled': self.config.enabled,
            'connected': self.connected,
            'last_error': '' if self.connected else getattr(self, 'last_error', ''),
            'broker': self.config.broker,
            'port': self.config.port,
            'prefix': self.config.topic_prefix,
            'messages_published': self.messages_published,
            'last_publish_ts': self.last_publish_ts,
            'last_contact_age_s': round(time.time() - self.last_publish_ts, 1) if self.last_publish_ts else None,
            'messages_skipped': self.messages_skipped,
            'messages_failed': self.messages_failed,
            'messages_aliased': self.messages_aliased,
            'aliases_failed': self.aliases_failed,
            'publish_drops': self.publish_drops,
            'commands_dropped': self.commands_dropped,
            'publish_mode': self.publish_mode,
            'connection_count': self.connection_count,
            'registered_topics': len(self._register_map),
            'disconnected_for_s': (round(time.time() - self.last_disconnect_ts, 1)
                                   if (not self.connected and self.last_disconnect_ts) else None),
        }
