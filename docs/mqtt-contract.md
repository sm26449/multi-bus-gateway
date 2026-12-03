# MQTT contract

Every topic the gateway publishes or subscribes to, in one place: pattern,
direction, retain/QoS, payload, when it fires and which `config.yaml` key
controls it. Derived from the code (file paths are given per family so a
maintainer can verify). Consumers — Node-RED, Home Assistant, alertd, another
gateway — should build on this document, not on what MQTT Explorer happens to
show today. Configuration keys are described in
[config-reference.md](config-reference.md); the topic leaves of measured values
are the canonical names in [canonical-fields.md](canonical-fields.md).

## Prefixes and global knobs

| Knob | Default | Effect |
|---|---|---|
| `mqtt.topic_prefix` | `mbg/gateway` (an older install: `multibus/umg512`) | the root of the gateway-level topics (`status`, `alert`, `vmeter/…`, `data_health`, `site/meta`); also the legacy **primary** device's prefix where there is one (`primary_device` in the config reference) |
| `devices[].mqtt.topic_prefix` | seeded from `mqtt.default_topic_pattern` | every other device's prefix (`${device_id}` substituted); fixed once persisted. A new one is refused when it equals, or sits inside or over, another device's, component's or installation's prefix or `<gw>`, or holds `+`/`#` |
| `mqtt.default_topic_pattern` | per `identity_scope`: `mbg/devices/{device}` (`legacy`, every install before 3.97), `mbg/{gateway}/devices/{device}` (`gateway`, a fresh install) | pattern for **new** devices only; `{gateway}` = `gateway.id` |
| `mqtt.retain` | `true` | retain flag of every value/liveness/discovery publish that goes through `MQTTPublisher._publish` |
| `mqtt.qos` | `0` | QoS of the same publishes; a few topics are hard-wired to QoS 1 (marked below) |
| `mqtt.publish_mode` | `changed` | `changed` = a value topic publishes only when the rounded value differs from the last confirmed publish; `all` = every poll |
| `mqtt.heartbeat_interval` | `0` (off) | in `changed` mode, republish an unchanged value after this many seconds |
| `mqtt.min_interval_s` | `0` (off) | device/calc value topics: a changed value publishes at most every N s per topic; a value held back is sent once the interval elapses (the latest wins; the final value of a series is never lost). Elapsed time down to 90 % of N counts, so a poll of the same period is not halved by jitter. Virtual meters and rules read in-process, unthrottled |
| `mqtt.deadband_pct` | `0` (off) | device/calc value topics: a numeric change within this % of the last **published** value is not published (the heartbeat still republishes) |
| `mqtt.throttle_poll_groups` | `[]` (all) | poll-group names the two knobs above apply to (e.g. `[realtime]`); empty = every group |
| `mqtt.compat_aliases` | `[]` | dual-publish: every topic starting with `from` is also published under `to` (with `leaves` renames); see below |
| `mqtt.ha_discovery.enabled` / `.prefix` | `true` / `homeassistant` | Home Assistant discovery |
| `mqtt.allow_write_entities` | `false` | gate for every inbound write topic (commands, HA `…/set`) together with `security.allow_writes`; refused while `mqtt.username` is empty |

Throughout this document `<gw>` is `mqtt.topic_prefix`, `<dev>` is one
device's prefix (for the primary, `<dev>` = `<gw>`), and `<ha>` is the
discovery prefix. Example values use `mbg/devices/sdm630_garage` and
`gateway.example.lan` as the broker.

The Last Will is armed at client setup with the current `<gw>`; changing the
prefix forces a reconnect and clears the old `<gw>/status`
(`mqtt_publisher.py`, `update_config`).

## Gateway liveness — `<gw>/status`

| | |
|---|---|
| Pattern | `<gw>/status` |
| Direction | gateway publishes (Last Will and Testament) |
| Retained / QoS | yes / **1** (hard-wired) |
| Payload | `online` or `offline` |
| When | `online` on every (re)connect; `offline` on clean shutdown (flushed before the loop stops) and by the broker's LWT on an unclean drop |
| Code | `multibus/outputs/mqtt_publisher.py` — `_setup_client`, `_on_connect`, `disconnect` |

This is the `availability_topic` of the primary's HA sensors and of every
virtual-meter and connectivity entity.

## Device values — `<dev>/<topic>`

| | |
|---|---|
| Pattern | `<dev>/<canonical topic>` — e.g. `mbg/devices/sdm630_garage/power/active/total`; a register's `mqtt.topic` override replaces the leaf, otherwise the leaf is the register name lower-cased (`[`→`_`, `]` and `_g_` stripped) |
| Direction | gateway publishes |
| Retained / QoS | `mqtt.retain` / `mqtt.qos` |
| Payload | bare value: a number (floats rounded to 3 decimals, `1234.5`), or decoded text for enum/bitfield/status registers (`Running`). Never `nan`/`inf` — non-finite values are dropped |
| When | after each poll group read, per `mqtt.publish_mode` (+ heartbeat). Calculated registers (`status/text`, `status/alarm`, energy deltas…) follow the same path |
| Off switch | `devices[].mqtt.enabled: false` (whole device), per-register `mqtt.enabled: false` |
| Code | `multibus/outputs/mqtt_publisher.py` — `_build_topic`, `publish_register_data`, `publish_if_changed`; routed from `multibus/api.py` (`_on_poll_data`, ~line 626) and `multibus/devices/calc_engine.py` |

A **held** sample — a monotonic-counter glitch, a day counter dipping at
sunset (`DailyCounterFilter`), a missing scale factor, an undecodable enum —
is not published at all; the retained topic keeps its last good value.

Cache semantics: on every broker (re)connect the change-detection cache is
cleared, so every value is republished once (a restarted broker lost its
retained state).

**Removed values are cleared.** The gateway publishes an empty retained
payload, which deletes the message from the broker, when:
- a row is unticked from Measurements, or its MQTT output is switched off,
  or its topic changes (the old topic);
- a device is deleted, or an installation with its units.

A subscriber therefore never reads a value nobody measures any more as if
it were live. An edit that only restarts a device does not clear anything.

## Device liveness — `<dev>/availability`, `<dev>/runtime/*`

| Topic | Payload | Notes |
|---|---|---|
| `<dev>/availability` | `online` / `offline` | HA connectivity `binary_sensor` state |
| `<dev>/runtime/status` | `online` / `offline` | same verdict, legacy-collector leaf name |
| `<dev>/runtime/last_seen` | ISO timestamp of the last successful read (`2026-09-23T14:02:11.318452`, local time, no zone) | left untouched while no read succeeded yet |
| `<dev>/runtime/read_errors` | cumulative failed reads (`17`) | |

Direction: gateway publishes. Retained `true` (hard-wired), QoS `mqtt.qos`.
Evaluated every **5 s** by the health harvester, published **only on
change**; the verdict is data freshness (`ok`/`degraded` = online, `down` =
offline), not socket state. The primary publishes these too, under `<gw>`.
Code: `multibus/outputs/mqtt_publisher.py` — `publish_device_availability`,
`publish_device_runtime`; caller `multibus/api.py` (~line 855).

## Endpoint aggregates — `mbg/endpoints/<endpoint>/…`

| | |
|---|---|
| Pattern | `mbg/endpoints/<endpoint_id>/<canonical topic>` for the endpoint's first group; `mbg/endpoints/<endpoint_id>/<group_id>/<canonical topic>` for later groups. Override the root with `endpoints[].mqtt.aggregate_prefix` (`${endpoint_id}`, `${group_id}` substituted) |
| Census leaves | `…/units_online` (`3`), `…/units_total` (`4`), `…/status` (`online` / `partial` / `offline` / `asleep`); `…/units_asleep` for an inverter group whose installation has a location: inverters that are silent while the sun is below 5° count as asleep (0 W), not missing ([attributes.md](attributes.md)) |
| Direction | gateway publishes |
| Retained / QoS | `mqtt.retain` / `mqtt.qos` |
| When | every **10 s**, through the same change detection as device values (so census leaves republish only on change, plus heartbeat); nothing is published for a group with fewer than 2 enabled units |
| Off switch | `endpoints[].aggregates: false` |
| Code | `multibus/devices/endpoint_aggregator.py` — `aggregate_topic`, `EndpointAggregator._publish_mqtt` |

Sum/average/counter rules and the withheld-counter behaviour are described in
[config-reference.md](config-reference.md#endpoints--n-units-of-the-same-device-behind-one-endpoint).

## Asset attributes — `<dev>/meta`, `<installation root>/meta`, `<gw>/site/meta`

| | |
|---|---|
| Payload | JSON: `{"schema": 1, "rev": "…", "level": "device", "id": "pv-u1", "kind": "inverter", "type": "microinv", "type_label": "Micro-inverter", "attributes": {"identity": {"description": "…", "location": "roof, east", "labels": ["pv"], "manufacturer": "…", "model": "…", "firmware": "…", "installed_on": "2024-05-17"}, …}, "location": {"value": {…}, "from": "site"}}` |
| Kind and type | `kind` stays a built-in kind as it always was (inverter, meter, battery, sensor, site, ups, charger; a group's role as written; `null` for anything else) — a user type is published as its `behaves_like`. `type` / `type_label` (since 3.97, device level): the device's type from the catalog (a user type included) and its English words |
| Identity | `attributes.identity`: description, location (where it is mounted — not the coordinates), labels, manufacturer, model, firmware, installed_on; `serial_number` only when `attributes.yaml` `settings.publish_serials` is true (default off). OPC UA follows the same rule |
| Coordinates | as `settings.location_publish` says: coarse (2 decimals, the default), exact, or left out (`off`) |
| Direction | gateway publishes |
| Retained | yes; cleared when the device or the installation is deleted |
| Topics | `<dev>/meta`; `<installation totals root>/meta` (`mbg/endpoints/<id>/meta` by default, `aggregate_prefix` overrides); `<gw>/site/meta` |
| When | when a place's content changes; all after a (re)connect, a restore or an import, and when the gateway becomes active; **only the active gateway publishes**; a topic no longer published (prefix renamed, device MQTT off) is cleared |
| Reserved | a register may not be named `meta` |
| Code | `multibus/catalog/attributes.py` (`meta`), `api.py` (`_publish_attribute_meta`); [attributes.md](attributes.md) |

## Virtual meters — `<gw>/vmeter/<id>/state`, `<gw>/data_health`

| | |
|---|---|
| Pattern | `<gw>/vmeter/<template_id>/state` |
| Direction | gateway publishes |
| Retained / QoS | yes / `mqtt.qos` |
| Payload | JSON health of the served Modbus TCP meter — no electrical data: `{"id": "site_meter", "name": "Site meter", "bind": "0.0.0.0", "port": 1502, "unit_id": 1, "registers": 42, "enabled": true, "running": true, "state": "serving", "connections": ["192.168.1.20:51234"], "conn_count": 1, "peers": "192.168.1.20", "requests": 18234, "req_rate": 2.1, "errors": 0, "bytes_rx": 1, "bytes_tx": 1, "last_fresh": 1758630131.2, "freshness_age_s": 0.8, "uptime_s": 86400, "last_error": null, "on_stale": "hold", "stale_after_s": 30, "max_hold_s": 300, "quality": {}, "failover": [], "ts": 1758630132}` |
| When | every **10 s**, unconditionally (no change detection). Cleared with an empty retained payload when the meter is removed or disabled |
| Code | `multibus/outputs/virtual_meter_manager.py` — `_publish_states`, `remove`, `set_enabled` |

`<gw>/data_health` is published on the same tick: the **primary** device's
acquisition health as JSON (`{"status": "ok", "stale": false,
"staleness_age_s": 1.2, "last_success_ts": 1758630131.0, "connected": true,
"ts": 1758630132}`), retained.

## Bus health — `<gw>/bridges/<bridge>/<port>/health`

| | |
|---|---|
| Pattern | `<gw>/bridges/<bridge_id>/<tcp_port>/health` (`<gw>` = `mqtt.topic_prefix`) |
| Direction | gateway publishes |
| Retained / QoS | yes / `mqtt.qos` |
| Payload | JSON: `{"bridge": "pi-garage", "port": 7001, "adapter": "B0045K08", "diagnosis": "wiring", "severity": "warn", "confidence": "high", "client": "192.168.1.10:40312", "connects_10min": 0, "silent_s": 0.0, "line": {"frame": 41, "parity": 3, "overrun": 0, "brk": 0, "buf_overrun": 0, "rx": 918233, "tx": 402112}, "line_note": "", "rates": {"window_s": 300, "line_errors_per_min": 8.8, "frame_per_min": 8.2, …, "mbg_timeouts_per_min": 2.8}, "window_s": 300, "ts": 1761400000.0}`. `line` is `null` when the adapter counts no line errors; a counter it does not keep is `null` |
| `diagnosis` | `ok`, `line_noise`, `timeouts`, `network`, `device_silent`, `wiring`, `host_overrun`, `collecting`, `no_data`, `unsupported` (a bridge older than diagnostics: nothing is known about the line) |
| When | every served bus of every bridge of kind `mbg_serial_bridge`, every 30 s; by the active gateway only. Cleared with an empty retained payload when the bridge is removed |
| Code | `multibus/transports/serial/bridge_diag.py` — `BridgeDiag._publish` |

## Commands — `<dev>/cmd/<name>`

The command faces of a device's template (`multibus/control/commands.py`). Only
commands whose binding has `faces.mqtt: true` (default) get a topic.

| Topic | Direction | Retained / QoS | Payload |
|---|---|---|---|
| `<dev>/cmd/<name>` | gateway **subscribes** | — (retained deliveries are ignored; the gateway clears the topic on subscribe) | a bare number (`80` → `{"value": 80}`) or a JSON object of parameters; optional `source` names the caller in the audit trail; `command`, `device_id`, `ts` envelope keys are ignored |
| `<group cmd prefix>/cmd/<name>` | gateway subscribes | same | same payload, fans out to every unit of the group |
| `<dev>/cmd/result` | gateway publishes | no / **1** | `{"command": "power_limit", "status": "success", "params": {"value": 80}, "before": {...}, "after": {"WMaxLimPct": 80}, "ms": 412, "device": "fronius-u1", "via": "mqtt", "by": "node-red", "ts": 1758630132.418}`; a rejected payload answers `{"command": …, "status": "rejected", "reason": "…", "device": …, "via": "mqtt"}`. Since 3.93 every outcome of an MQTT / HA command is published here — refusals (`held: true` + `retry_after_s` when the channel's pace holds it, writes over MQTT off, not enabled, write-locked), `superseded`, `expired`, `cancelled` — with the payload's optional `id` (≤ 64 chars) echoed and `queued_ms`; a standby publishes nothing |
| `<dev>/cmd/<name>/state` | gateway publishes | yes / **1** | the last applied command (success / mismatch / unverified only — a refusal or an error is never retained): `{"status": "success", "params": {"value": 80}, "after": {"WMaxLimPct": 80}, "ts": 1758630132.418, "via": "mqtt", "by": "node-red"}` |

`status` is one of `success`, `mismatch`, `unverified`, `rejected`, `error`.
The group prefix is the units' common parent when they sit at
`<parent>/<unit_id>` (e.g. `pv/inverters` for `pv/inverters/1`…`/4`),
otherwise `mbg/endpoints/<endpoint_id>/<group_id>`. Subscriptions are rebuilt
at boot, on every device/endpoint change and on reconnect.

Gates (all re-checked on every message, the broker is not trusted):
`security.allow_writes`, `mqtt.allow_write_entities`, a non-empty
`mqtt.username`, the command enabled with an MQTT face, the device not
`write_locked`, parameters inside their bounds. An MQTT message is taken
by one worker (queue of 32; a flood drops, never backs up) that hands the
command to the device's **lane**, one per wire (a Modbus bus, an MQTT
source), and never waits for a bus. In a lane, a newer value for the same
channel replaces one still waiting (the replaced one is told `superseded`);
a command still waiting after the channel's `max_age_s` (default 30 s) is
`expired`, never written late; at most 8 wait per channel. A command that
is not enabled has no topic, so nothing answers it.

Code: `multibus/api.py` — `_sync_command_topics`, `_mqtt_command`,
`_publish_command_result`, `_group_cmd_prefix`; `multibus/outputs/mqtt_publisher.py`
— `register_command`, `_on_message`.

## Home Assistant write entities — `<dev>/<topic>/set`

When `mqtt.allow_write_entities` **and** `security.allow_writes` are on, a
non-primary Modbus device's writable holding registers are advertised as HA
`number` (or `select`, when the register has an enum map) entities with
`command_topic` = `<state topic>/set`. The gateway subscribes to it; the
payload is the number, or the option label for a select. Every write is
re-validated with the FULL HTTP envelope (3.84.0): writability,
`write_min`/`write_max`, the exact `write_allowed` set, a pre-check that
refuses any value the encoder would have to clamp, the rate limit — and
audited. A register that a template command writes first (e.g. `WMaxLimPct`)
is executed *through* that command; one with `scale_from`, or whose fronting
command is disabled or not HA-faced, is refused rather than written with the
static scale — and discovery does not advertise such registers in the first
place. A register any command of the device writes (at any position, on
the same slave) is never written raw. Raw writes travel the device's lane
like commands, so one can never land inside a command's guard-read → write →
verify sequence; a newer value of the same register replaces one still
waiting (a slider dragged across its range writes the first and the last),
and a write that waited more than 30 s expires. Every outcome is published
on `<dev>/cmd/result` with `"command": "raw:holding@<address>"` and `"via":
"ha"` for a write that arrived over MQTT. The same raw write (and every named
command) issued over REST publishes the identical result here with `"via":
"api"` — since the §2 command seam (CMD-9/10), a REST command and an MQTT command
share one dispatch path and differ only in the `via`/`by` stamp. Retained
commands are ignored and cleared. Code: `multibus/api/command_exec.py`
(MQTT face, `via:"ha"`); `multibus/routes/writes.py` (REST face, `via:"api"`).

## Rules — `mbg/rules/<rule_id>/…`

| Topic | Direction | Retained / QoS | Payload / when |
|---|---|---|---|
| `mbg/rules/<id>/state` | gateway publishes | yes / **1** | `{"id": "ov_limit", "label": "Overvoltage limit", "mode": "armed", "enabled": true, "state": "step1", "signal": 253.4, "units": {"fronius-u1": {"state": "step1", "want": {"value": 60}, "clamp": null, "paused_until": null, "last_action": "run", "ignored": false, "guarded": false}}, "decision": "run", "reason": "voltage_ln_avg 253.4 > 252.0", "ts": 1758630132.418}` — on change of anything but `ts`; `{}` when the rule is deleted. A rule that is not evaluated says so: `"state": "disabled"` (or `"error"`, with an `"error"` field saying why), `"signal": null`, and each unit `state` the same with `"want": null` — never the last state it had while it ran |
| `mbg/rules/<id>/event` | gateway publishes | no / **1** | `{"rule": "ov_limit", "device": "fronius-u1", "state": "step1", "signal": 253.4, "want": {"value": 60}, "actual": 100, "action": "run", "reason": "…", "ts": 1758630132.418}` — on every per-unit state change |
| `mbg/rules/<id>/set` | gateway **subscribes** | — | `{"enabled": false}` (a controller taking over: an armed rule returns its target to the safe values, in the background), `{"clamp": {"max": 50, "expires_s": 3600}}`, `{"clamp": null}`, `{"override_s": 900}`, optional `"source"`. Arming (`mode`) is API/UI only |

Code: `multibus/control/rules_runtime.py` — `MQTT_ROOT`, `_publish_state`, `_event`,
`_sync_mqtt`, `_mqtt_set`, `delete`. The InfluxDB side of the same decisions
is the `rule_event` measurement ([influxdb-schema.md](influxdb-schema.md)).

## Power-quality events — `<dev>/pq/event`

| | |
|---|---|
| Direction | gateway publishes |
| Retained / QoS | yes / `mqtt.qos` |
| Payload | `{"start": 1758630131.42, "end": 1758630131.61, "duration_ms": 190.0, "bound": 207.0, "vmax": 231.2, "vmin": 188.4, "vavg": 210.7, "causes": [{"cause": "under_voltage_ln", "channel": "L1"}]}` |
| When | once per **new** event found in the meter's recorder ring (`pq_recorder.poll_s`); the retained topic always shows the latest event |
| Knob | `pq_recorder.enabled` (per device; Janitza/Jasic firmware only) |
| Code | `multibus/vendors/pq_recorder.py` — `_announce` |

## Alerts — `<gw>/alert`

| | |
|---|---|
| Direction | gateway publishes |
| Retained / QoS | **no** / `mqtt.qos` |
| Payload | `{"ts": 1758630132.4, "severity": "warn", "source": "Garage SDM630", "message": "device down", "key": "dev:sdm630_garage", "host": "gateway"}` — `severity` is `info` / `warn` / `error` |
| When | on each alert (device down/recovered, sink lost, latency, buffer backlog, thresholds, rule failures, PQ events), rate-limited per `key` by `alerts.min_interval_s` |
| Knobs | `alerts.enabled`, `alerts.mqtt` |
| Code | `multibus/outputs/alerting/alerts.py` — `AlertManager.fire`, `_publish_mqtt` |

## Home Assistant discovery — `<ha>/…/config`

All retained, QoS `mqtt.qos`, JSON per the HA MQTT discovery schema.
Published on every (re)connect, when a device is added or edited, and (virtual
meters) about every 5 minutes. Configs that are no longer wanted are deleted
by publishing an **empty retained payload**; a failed delete is retried on the
next republish. Knobs: `mqtt.ha_discovery.*`, `devices[].mqtt.ha_discovery`.
A device's discovery is published only while its MQTT output is on: turning
MQTT or its discovery off takes its entities back once (remembered in
`config/ha_discovery_cleared.json`, so a restart does not send the deletes
again).

| Topic | Component | `unique_id` | Availability |
|---|---|---|---|
| `<ha>/sensor/multibus/<addr>_<name>/config` (primary) | `sensor` | `janitza_umg512_<addr>_<name>` | `<gw>/status` |
| `<ha>/<component>/<node>/<addr>_<name>/config` (other devices) | `sensor`, or `number` / `select` for write entities | `<node>_<addr>_<name>` | `<dev>/availability` |
| `<ha>/binary_sensor/<node>/connectivity/config` | `binary_sensor` (`connectivity`, diagnostic) | `<node>_connectivity` | `<gw>/status` |
| `<ha>/<component>/<vnode>/<id>_<key>/config` (`<vnode>`: `janitza_vmeter` with the legacy primary, else `mbg_vmeter`) | one `binary_sensor` + 8 `sensor`s reading `<gw>/vmeter/<id>/state` with `value_template` | `<vnode>_<id>_<key>` | `<gw>/status` |

`<node>` is a non-primary device's HA node, stored with it at creation
(`mqtt.ha_node`): `mbg_<gateway>_dev_<id>` for a device created
under `identity_scope: gateway` (a fresh install; `<gateway>` = `gateway.id`),
so two gateways on one broker never announce the same entity. A device with
no stored node — every device created before 3.97, and every one created
under `legacy` — is `mbg_dev_<id>` (unchanged). Changing the scope or the id
later names new devices only: no existing entity is renamed. Never edit
`mqtt.ha_node` by hand: it is the HA device every entity of the device hangs on.
`<name>` is the register name lower-cased with `[`→`_`, `]` removed (and
`_g_` removed for non-primary devices). Device blocks: the primary is
`identifiers: ["janitza_umg512"]`; every other device is
`identifiers: ["<node>"]`, with `via_device: janitza_umg512` only when the
gateway has the legacy primary device (a fresh install has none). `device_class`
/ `state_class` come from the register's explicit HA typing or from the unit
heuristic (`apply_ha_typing`); text registers carry neither.
Code: `multibus/outputs/mqtt_publisher.py` — `publish_ha_discovery`,
`publish_device_discovery`, `publish_vmeter_discovery`.

## What the gateway subscribes to

| Subscription | Purpose | Code |
|---|---|---|
| `<dev>/cmd/<name>`, `<group>/cmd/<name>` | template commands (above) | `multibus/api.py` |
| `<dev>/<topic>/set` | HA write entities (above) | `multibus/outputs/mqtt_publisher.py` |
| `mbg/rules/<id>/set` | rule control (above) | `multibus/control/rules_runtime.py` |
| MQTT **device sources** (`connection.protocol: mqtt`) | a separate paho client per device, on `connection.broker`: subscribes to `connection.topic` and to every register's own `topic` (`+`/`#` wildcards allowed). A register with `json_path` extracts from a JSON payload; without one the whole payload must be a number. **Retained deliveries are dropped** unless `accept_retained: true` — a retained value has no trustworthy measurement time — or the source declares **`availability`** (`{topic, online, offline}`, in the template's `protocol` or the connection): then its retained values are taken while it says online, wait while it has said nothing, and are dropped while offline, and its health follows what it says instead of the age of its last message (`stale_after_s`, default 30, without availability). `broker: "@gateway"` reads from the gateway's own broker | `multibus/transports/mqtt/mqtt_input.py` |
| `mbg/nodes/+/announce`, `tasmota/discovery/+/config`, your rules' topics | devices announcing themselves, listed under Devices → Found on MQTT; nothing is added by itself ([mqtt-discovery.md](mqtt-discovery.md)) | `multibus/commissioning/mqtt_discovery.py` |
| commissioning probes | short-lived subscriptions while the UI samples a topic or discovers a source | `multibus/commissioning/discovery.py`, `multibus/routes/diagnostics.py` |

## Compatibility aliases

`mqtt.compat_aliases` republishes, with the same payload/retain/QoS, every
topic that starts with `from` under `to`, renaming individual tails through
`leaves`. It covers everything routed through `MQTTPublisher._publish`
(values, liveness, aggregates, vmeter state, PQ, alerts, discovery) but not
the QoS-1 direct publishes (`status`, `cmd/result`, `cmd/<name>/state`,
`mbg/rules/*`). Alias delivery is counted separately (`messages_aliased`,
`aliases_failed` in `/api/status`). Remove an entry once nothing subscribes to
the old prefix — and clear its retained topics (below).

## Subscribing from Node-RED / Home Assistant / another gateway

Minimal wildcard subscriptions (assuming the default `mbg/…` patterns and
`<gw>` = `mqtt.topic_prefix`, `mbg/gateway` on a fresh install):

| Want | Subscribe to |
|---|---|
| every device value + liveness | `mbg/devices/#` (plus `<gw>/#` for the primary) |
| one quantity across devices | `mbg/devices/+/power/active/total` |
| endpoint totals | `mbg/endpoints/#` |
| is the gateway alive | `<gw>/status` (retained; `offline` arrives via LWT) |
| device up/down | `mbg/devices/+/availability` |
| alerts | `<gw>/alert` |
| rule decisions | `mbg/rules/+/state`, `mbg/rules/+/event` |
| command outcomes | `mbg/devices/+/cmd/result`, `mbg/devices/+/cmd/+/state` |
| virtual-meter health | `<gw>/vmeter/+/state` |

Home Assistant needs no subscription of its own: enable
`mqtt.ha_discovery`, point HA at the same broker and the entities appear.
Another gateway can consume this one as an **MQTT device source**
(`connection.protocol: mqtt`, one register per topic) — leave `accept_retained`
off, so a stale retained value is not laundered as fresh.

Treat every payload here as data: values are bare numbers or text, everything
else is JSON. Do not act on a retained command echo; the gateway itself never
does.

## Retained-topic cleanup on removal

What the gateway clears by itself:

| Event | Cleared (empty retained payload) |
|---|---|
| device deleted | `<ha>/sensor/mbg_dev_<id>/*/config` for its MQTT-enabled registers (`multibus/api.py`, `_teardown_device`) |
| register removed/disabled, device edited | its discovery config, on the next discovery republish |
| virtual meter removed or disabled | `<gw>/vmeter/<id>/state` |
| rule deleted | `mbg/rules/<id>/state` (published as `{}`) |
| `mqtt.topic_prefix` changed | old `<gw>/status` |

What stays behind and must be cleared by hand (the gateway does not track
it): a deleted device's **value topics**, `availability`, `runtime/*`,
`cmd/<name>/state`, `pq/event`, its `number`/`select` discovery configs and
its `binary_sensor/…/connectivity` config; an endpoint's `mbg/endpoints/<id>/#`;
anything published under a retired `compat_aliases` prefix. With mosquitto:

```sh
# list what is retained under a prefix
mosquitto_sub -h gateway.example.lan -u user -P pass -v --retained-only -W 3 -t 'mbg/devices/sdm630_garage/#'
# clear one topic (empty retained payload)
mosquitto_pub -h gateway.example.lan -u user -P pass -r -n -t 'mbg/devices/sdm630_garage/availability'
# clear every retained topic under a prefix
mosquitto_sub -h gateway.example.lan -u user -P pass --retained-only -W 3 -t 'mbg/devices/sdm630_garage/#' -F '%t' \
  | while read -r t; do mosquitto_pub -h gateway.example.lan -u user -P pass -r -n -t "$t"; done
```

Never clear `<dev>/cmd/<name>` with a *non-empty* payload: the gateway
ignores retained commands, but another subscriber might not.

---

Verified against `multibus/__init__.py` `__version__ = "3.83.0"`.
