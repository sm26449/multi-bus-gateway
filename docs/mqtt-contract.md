# MQTT contract

Every topic the gateway publishes or subscribes to, in one place: pattern,
direction, retain/QoS, payload, when it fires and which `config.yaml` key
controls it. Derived from the code (file paths are given per family so a
maintainer can verify). Consumers — Node-RED, Home Assistant, alertd, another
gateway — should build on this document, not on what MQTT Explorer happens to
show today. Configuration keys are described in
[config-reference.md](config-reference.md); the topic leaves of measured values
are the canonical names in [canonical-fields.md](canonical-fields.md).

**What is promised:** topic patterns, retain flags and payload keys change only
with a **BREAKING** note in the [changelog](../CHANGELOG.md). A new topic, a new
key in a JSON payload or a new word in a text such as `reason` is not a break:
ignore the keys you do not know.

## Prefixes and global knobs

| Knob | Default | Effect |
|---|---|---|
| `mqtt.enabled` | `true` | the whole MQTT output; off = nothing below is published or subscribed (MQTT device sources have their own connection) |
| `mqtt.topic_prefix` | `mbg/gateway` (an older install: `multibus/umg512`) | the root of the gateway-level topics (`status`, `alert`, `vmeter/…`, `bridges/…`, `data_health`, `site/meta`); also the legacy **primary** device's prefix where there is one (`primary_device` in the config reference) |
| `devices[].mqtt.topic_prefix` | seeded from `mqtt.default_topic_pattern` | every other device's prefix (`${device_id}` substituted); fixed once persisted. A new one is refused when it equals, or sits inside or over, another device's, component's or installation's prefix or `<gw>`, when it holds `+`/`#`, or when it starts or ends with `/` or a space or holds `//` |
| `devices[].mqtt.publish_mode` / `.heartbeat_interval` | the global ones | the same two knobs as below, for one device |
| `mqtt.default_topic_pattern` | per `identity_scope`: `mbg/devices/{device}` (`legacy`, every install before 3.97), `mbg/{gateway}/devices/{device}` (`gateway`, a fresh install) | pattern for **new** devices only; `{gateway}` = `gateway.id`, `{device}` (or `{device_id}`) = the device. The Virtual BMS topics follow it always |
| `mqtt.retain` | `true` | retain flag of the **value** topics: device and calculated values, installation totals. Everything else has its own flag, given below: liveness, `meta`, states and discovery are always retained, alerts and results never |
| `mqtt.qos` | `0` | QoS of everything that goes through `MQTTPublisher._publish`; a few topics are hard-wired to QoS 1 (marked below) |
| `mqtt.publish_mode` | `changed` | `changed` = a value topic publishes only when the rounded value differs from the last confirmed publish; `all` = every poll |
| `mqtt.heartbeat_interval` | `0` (off) | in `changed` mode, republish an unchanged value after this many seconds |
| `mqtt.min_interval_s` | `0` (off) | device/calc value topics: a changed value publishes at most every N s per topic; a value held back is sent once the interval elapses (the latest wins; the final value of a series is never lost). Elapsed time down to 90 % of N counts, so a poll of the same period is not halved by jitter. Virtual meters and rules read in-process, unthrottled |
| `mqtt.deadband_pct` | `0` (off) | device/calc value topics: a numeric change within this % of the last **published** value is not published (the heartbeat still republishes). Counters (`total_increasing` and other cumulative fields) are exempt: they only wait for the interval |
| `mqtt.throttle_poll_groups` | `[]` (all) | poll-group names the two knobs above apply to (e.g. `[realtime]`); empty = every group |
| `mqtt.compat_aliases` | `[]` | dual-publish: every topic starting with `from` is also published under `to` (with `leaves` renames); see below |
| `mqtt.ha_discovery.enabled` / `.prefix` | `true` / `homeassistant` | Home Assistant discovery |
| `mqtt.allow_write_entities` | `false` | gate for every inbound write topic (commands, HA `…/set`) together with `security.allow_writes`; refused while `mqtt.username` is empty |

Throughout this document `<gw>` is `mqtt.topic_prefix`, `<dev>` is one
device's prefix (for the primary, `<dev>` = `<gw>`), and `<ha>` is the
discovery prefix. Example values use `mbg/devices/sdm630_garage` and
`gateway.example.lan` as the broker.

The roots `mbg/endpoints`, `mbg/rules`, `mbg/actions`, `mbg/drm` and `mbg/sequences` do
not carry the gateway's id: two gateways on one broker need different ids
there (for installation totals, `aggregate_prefix` also does it).

The Last Will is armed at client setup with the current `<gw>`; changing the
prefix forces a reconnect and clears the old `<gw>/status`
(`multibus/outputs/mqtt_publisher.py`, `update_config`).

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
| Payload | bare value: a number (floats rounded to 3 decimals, `1234.5`), or decoded text for a register with an `enum` or `bits` map (`Running`; several bits joined by `, `; a code with no word is `unknown (<n>)`), or a time of day for one with `format: hhmm` (`05:55`). **Coils and discrete inputs are `1`/`0`**, also when their map has words for them (only a listen-only tap says the words). Never `nan`/`inf` — non-finite values are dropped |
| When | after each poll group read, or when a source delivers (MQTT, CAN), per `mqtt.publish_mode` (+ heartbeat). Calculated registers (`status/text`, `status/alarm`, energy deltas…) follow the same path |
| Off switch | `devices[].mqtt.enabled: false` (whole device), per-register `mqtt.enabled: false` |
| Code | `multibus/outputs/mqtt_publisher.py` — `_build_topic`, `publish_register_data`, `publish_if_changed`; routed from `multibus/devices/ingest.py` (`DataCallbackFactory.make_data_callback`) and `multibus/devices/calc_engine.py` |

A **held** sample — a monotonic-counter glitch, a day counter dipping at
sunset (`DailyCounterFilter`), a missing scale factor —
is not published at all; the retained topic keeps its last good value.

Cache semantics: on every broker (re)connect the change-detection cache is
cleared, so every value is republished once (a restarted broker lost its
retained state).

**Components.** A device's component (`components:` of the parent) is a device
for this whole page: its own prefix, seeded from `mqtt.default_topic_pattern`
when it is added, its own liveness, `meta` and discovery. It takes over the
parent's `mqtt.enabled` and `mqtt.ha_discovery` unless it has its own, and it is
`write_locked` unless told otherwise.

**Removed values are cleared.** The gateway publishes an empty retained
payload, which deletes the message from the broker, when:
- a row is unticked from Measurements, or its MQTT output is switched off,
  or its topic changes (the old topic);
- a device gets another template (the topics the new map does not publish);
- a value that another meter gives to the device is no longer given;
- a device is deleted, with its components, or an installation with its units.

The full list is in [Retained-topic cleanup](#retained-topic-cleanup-on-removal).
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
change** and by the active gateway only; the verdict is data freshness
(`ok`/`degraded` = online, `down` and `idle` = offline), not socket state; only
a device that has not given a value yet is judged by its connection. A disabled
device says `offline`. The primary publishes these too, under `<gw>`.
Code: `multibus/outputs/mqtt_publisher.py` — `publish_device_availability`,
`publish_device_runtime`; caller `multibus/outputs/alerting/alert_harvest.py`;
verdict `client_is_live` in `multibus/devices/device_registry.py`.

## Endpoint aggregates — `mbg/endpoints/<endpoint>/…`

| | |
|---|---|
| Pattern | `mbg/endpoints/<endpoint_id>/<canonical topic>` for the endpoint's first group; `mbg/endpoints/<endpoint_id>/<group_id>/<canonical topic>` for later groups. Override the root with `endpoints[].mqtt.aggregate_prefix` (`${endpoint_id}` or `${id}`, and `${group_id}`, substituted; without `${group_id}` later groups still get `/<group_id>` after it) |
| Census leaves | `…/units_online` (`3`), `…/units_total` (`4`), `…/status` (`online` / `partial` / `offline` / `asleep`); `…/units_asleep` for an inverter group whose installation has a location: inverters that are silent while the sun is below 5° count as asleep (0 W), not missing ([attributes.md](attributes.md)) |
| Direction | gateway publishes |
| Retained / QoS | `mqtt.retain` / `mqtt.qos` |
| When | every **10 s**, through the same change detection as device values (so census leaves republish only on change, plus heartbeat); by the active gateway only; nothing is published for a group with fewer than 2 enabled units |
| Cleared | when the installation is deleted or disabled, its root changes, `aggregates` is switched off or fewer than 2 units remain: within one cycle, the census leaves too |
| Off switch | `endpoints[].aggregates: false` |
| Code | `multibus/devices/endpoint_aggregator.py` — `aggregate_topic`, `EndpointAggregator._publish_mqtt`, `_clear_left_bases` |

Sum/average/counter rules and the withheld-counter behaviour are described in
[config-reference.md](config-reference.md#endpoints--n-units-of-the-same-device-behind-one-endpoint).

## Asset attributes — `<dev>/meta`, `<installation root>/meta`, `<gw>/site/meta`

| | |
|---|---|
| Payload | JSON: `{"schema": 1, "rev": "…", "level": "device", "id": "pv-u1", "kind": "inverter", "type": "microinv", "type_label": "Micro-inverter", "attributes": {"identity": {"description": "…", "location": "roof, east", "labels": ["pv"], "manufacturer": "…", "model": "…", "firmware": "…", "installed_on": "2024-05-17"}, …}, "location": {"value": {…}, "from": "site"}}` |
| Kind and type | `kind` stays a built-in kind as it always was (inverter, meter, battery, sensor, site, ups, charger; a group's role as written; `null` for anything else) — a user type is published as its `behaves_like`. `type` / `type_label` (since 3.97, device level): the device's type from the catalog (a user type included) and its English words |
| Identity | `attributes.identity`: description, location (where it is mounted — not the coordinates), labels, manufacturer, model, firmware, installed_on; `serial_number` only when `attributes.yaml` `settings.publish_serials` is true (default off). OPC UA follows the same rule |
| Coordinates | as `settings.location_publish` says: coarse (2 decimals, the default), exact, or left out (`off`: then `identity.location` is left out too) |
| Direction | gateway publishes |
| Retained / QoS | yes / `mqtt.qos`; cleared when the device or the installation is deleted |
| Topics | `<dev>/meta`; `<installation totals root>/meta` (`mbg/endpoints/<id>/meta` by default, `aggregate_prefix` overrides); `<gw>/site/meta` |
| When | when a place's content changes; all after a (re)connect, a restore or an import, and when the gateway becomes active; **only the active gateway publishes**; a topic no longer published (prefix renamed, device MQTT off) is cleared |
| Reserved | a register may not be named `meta` |
| Code | `multibus/catalog/attributes.py` (`meta`), `multibus/api/discovery.py` (`_meta_topics`, `_publish_attribute_meta`); [attributes.md](attributes.md) |

## Virtual meters — `<gw>/vmeter/<id>/state`, `<gw>/data_health`

| | |
|---|---|
| Pattern | `<gw>/vmeter/<template_id>/state` |
| Direction | gateway publishes |
| Retained / QoS | yes / `mqtt.qos` |
| Payload | JSON health of the served Modbus TCP meter — no electrical data: `{"id": "site_meter", "name": "Site meter", "running": true, "state": "ok", "bind": "0.0.0.0", "port": 1502, "unit_id": 1, "registers": 42, "last_fresh": "2026-09-23T14:02:11.200000", "freshness_age_s": 0.8, "uptime_s": 86400, "connections": [{"ip": "192.168.1.20", "port": 51234, "connected_s": 5210}], "conn_count": 1, "peers": "192.168.1.20", "requests": 18234, "req_rate": 2.1, "errors": 0, "bytes_rx": 1, "bytes_tx": 1, "last_error": null, "on_stale": "hold", "stale_after_s": 30, "max_hold_s": 300, "quality": {"fresh": 40, "stale": 0, "missing": 0}, "failover": [], "enabled": true, "ts": 1758630132}` |
| Keys | `state` is `ok`, `stale` or `down`. `last_fresh` is local time, no zone, or `null`. `peers` is the clients' addresses, joined by commas. `last_error` is `null` or the last error or warning: `{"ts", "level", "kind", "message"}`. `failover` has one `{"addr", "candidates", "active", "on_primary"}` for each register with several sources |
| When | every **10 s**, unconditionally (no change detection). Cleared with an empty retained payload when the meter is removed or disabled, together with its Home Assistant configs |
| Code | `multibus/outputs/virtual_meter_manager.py` — `_publish_states`, `remove_instance`, `set_enabled`; `multibus/outputs/virtual_meter.py` — `status`; `multibus/outputs/mqtt_publisher.py` — `forget_vmeter` |

`<gw>/data_health` is published on the same tick, only where there is a legacy
**primary** device: its acquisition health as JSON (`{"status": "ok",
"stale": false, "staleness_age_s": 1.2, "last_success_ts": 1758630131.0,
"connected": true, "ts": 1758630132}`), retained, QoS `mqtt.qos`. `status` is
`ok`, `degraded`, `down` or `idle`. It also has `threshold_s`, `stale_groups`
(`{"group", "age_s", "interval_s"}` each), `groups_running`, `batch_failures`,
and a `reason` when it is not `ok` (`ModbusClient.data_health`).

## Bus health — `<gw>/bridges/<bridge>/<port>/health`

| | |
|---|---|
| Pattern | `<gw>/bridges/<bridge_id>/<tcp_port>/health` (`<gw>` = `mqtt.topic_prefix`) |
| Direction | gateway publishes |
| Retained / QoS | yes / `mqtt.qos` |
| Payload | JSON: `{"bridge": "pi-garage", "port": 7001, "adapter": "B0012345", "diagnosis": "wiring", "severity": "warn", "confidence": "high", "client": "192.168.1.10:40312", "connects_10min": 0, "silent_s": 0.0, "line": {"frame": 41, "parity": 3, "overrun": 0, "brk": 0, "buf_overrun": 0, "rx": 918233, "tx": 402112}, "line_note": "", "rates": {"window_s": 300, "line_errors_per_min": 8.8, "frame_per_min": 8.2, …, "mbg_timeouts_per_min": 2.8}, "window_s": 300, "ts": 1761400000.0}`. `rates` has `<counter>_per_min` for each line counter, `bytes_from_device_per_min`, `bytes_to_device_per_min` and `mbg_timeouts_per_min`, `mbg_connection_per_min`, `mbg_ok_per_min`. `line` is `null` when the adapter counts no line errors; a counter it does not keep is `null` |
| `diagnosis` | `ok`, `line_noise`, `timeouts`, `network`, `device_silent`, `wiring`, `host_overrun`, `collecting`, `no_data`, `unsupported` (a bridge older than diagnostics: nothing is known about the line) |
| When | every served bus of every bridge whose type answers over its API (`mbg_serial_bridge`), every 30 s; by the active gateway only. Cleared with an empty retained payload when the bridge is removed or no longer has that port |
| Code | `multibus/transports/serial/bridge_diag.py` — `BridgeDiag._publish` |

## Commands — `<dev>/cmd/<name>`

The command faces of a device's template (`multibus/control/commands.py`). Only
commands whose binding has `faces.mqtt: true` (default) get a topic.

| Topic | Direction | Retained / QoS | Payload |
|---|---|---|---|
| `<dev>/cmd/<name>` | gateway **subscribes** | — (retained deliveries are ignored; the gateway clears the topic on subscribe) | a bare number (`80` → `{"value": 80}`) or a JSON object of parameters (`{}` when it has none; an empty message is ignored); optional `source` names the caller in the audit trail, optional `id` comes back in the answer; `command`, `device_id`, `ts` envelope keys are ignored |
| `<group cmd prefix>/cmd/<name>` | gateway subscribes | same | same payload, fans out to every unit of the group; each unit answers on its own `<dev>/cmd/result` |
| `<dev>/cmd/result` | gateway publishes | no / **1** | `{"command": "power_limit", "status": "success", "params": {"value": 80}, "before": {...}, "after": {"WMaxLimPct": 80}, "ms": 412, "device": "fronius-u1", "via": "mqtt", "by": "node-red", "ts": 1758630132.418}`; a payload that cannot be read answers `{"command": …, "status": "rejected", "payload": "…", "reason": "…", "device": …, "via": "mqtt"}` (`payload`: its first 200 characters). Every command the gateway executes is told here, whoever asked: `via` is `mqtt`, `ha`, `api`, `rule:<id>`, `sequence:<id>`, `refresh` or `lease-revert`. Since 3.93 every outcome of an MQTT / HA command is published — refusals (`held: true` + `retry_after_s` when the channel's pace holds it, writes over MQTT off, not enabled, write-locked), `superseded`, `expired`, `cancelled` — with the payload's optional `id` (≤ 64 chars) echoed and `queued_ms`; a standby publishes nothing |
| `<dev>/cmd/<name>/state` | gateway publishes | yes / **1** | the last applied command (success / mismatch / unverified only — a refusal or an error is never retained): `{"status": "success", "params": {"value": 80}, "after": {"WMaxLimPct": 80}, "ts": 1758630132.418, "via": "mqtt", "by": "node-red"}` |

`status` is one of `success`, `mismatch`, `unverified`, `rejected`, `error`, or, for
a command that was never written, `superseded`, `expired`, `cancelled`. A result
may also carry `maybe_applied`, `already_set`, `frames_sent`, `frames`, `guard`,
`lease_armed`, `lease_reason` and `lease_ended`, when they apply. The legacy
primary has no command topics. Subscriptions are QoS 0.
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

Code: `multibus/api/command_service.py` — `_sync_command_topics`, `_mqtt_command`,
`_publish_command_result`, `_group_cmd_prefix`; `multibus/control/commands.py` —
`parse_payload`; `multibus/outputs/mqtt_publisher.py`
— `register_command`, `_on_message`.

## Home Assistant write entities — `<dev>/<topic>/set`

When `mqtt.allow_write_entities` **and** `security.allow_writes` are on, a
non-primary Modbus device's writable holding registers are advertised as HA
`number` (or `select`, when the register has an enum map; or `text`, when it is shown
as a time of day) entities with
`command_topic` = `<state topic>/set`. The gateway subscribes to it; the
payload is the number, or the option label for a select, or `05:55` for a time of day. Every write is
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
(MQTT face, `via:"ha"`); `multibus/routes/writes.py` (REST face, `via:"api"`);
`multibus/control/raw_writes.py` (the result); `multibus/api/discovery.py` —
`_ha_write_rules` (which registers are offered).

The result of a raw write: `command`, `register`, `params` (`{"value": …}`),
`device`, `via`, `by` (`ha-mqtt` over MQTT), `status`, `ts`, and, when they apply,
`read_back`, `verified`, `words`, `reason`, `queued_ms`, `maybe_applied`. A register
of an MQTT device is offered only when an enabled command writes it; HTTP
devices offer none.

## Rules — `mbg/rules/<rule_id>/…`

| Topic | Direction | Retained / QoS | Payload / when |
|---|---|---|---|
| `mbg/rules/<id>/state` | gateway publishes | yes / **1** | `{"id": "ov_limit", "label": "Overvoltage limit", "mode": "armed", "enabled": true, "state": "step1", "signal": 253.4, "units": {"fronius-u1": {"state": "step1", "want": {"value": 60}, "clamp": null, "paused_until": null, "last_action": "run", "ignored": false, "guarded": false, "run_today_min": 42, "run_total_h": 310.5, "starts_today": 3, "forced": null, "yielding_to": null}}, "decision": "run", "reason": "voltage_ln_avg 253.4 > 252.0", "ts": 1758630132.418}` — on change of anything but `ts`; `{}` when the rule is deleted; deleted while the broker is away, its topic is emptied once the broker is back. A rule that is not evaluated says so: `"state": "disabled"` (or `"error"`, with an `"error"` field saying why), `"signal": null`, and each unit `state` the same with `"want": null` — never the last state it had while it ran |
| `mbg/rules/<id>/event` | gateway publishes | no / **1** | `{"rule": "ov_limit", "device": "fronius-u1", "state": "step1", "signal": 253.4, "want": {"value": 60}, "actual": 100, "action": "run", "reason": "…", "ts": 1758630132.418}` — when a unit's decision changes |
| `mbg/rules/<id>/set` | gateway **subscribes** | — | `{"enabled": false}` (a controller taking over: an armed rule returns its target to the safe values, in the background), `{"clamp": {"max": 50, "expires_s": 3600}}`, `{"clamp": null}`, `{"override_s": 900}`, `{"force": {"value": 30, "seconds": 3600}}` (or `"params": {…}` in place of `value`), `{"force": null}`, optional `"source"`. Arming (`mode`) and `{"enabled": true}` are API/UI only. On a rule of the `safety` layer `override_s` and `force` are refused, with an alert. Obeyed only while the gates of a [command](#commands--devcmdname) are open. A refusal is only written in the gateway's log: nothing answers on MQTT |

Code: `multibus/control/rules_runtime.py` — `MQTT_ROOT`, `_publish_state`, `_event`,
`_sync_mqtt`, `_mqtt_set`, `delete`. The InfluxDB side of the same decisions
is the `rule_event` measurement ([influxdb-schema.md](influxdb-schema.md)).

## Sequences — `mbg/sequences/<id>/…`

| Topic | Direction | Retained / QoS | Payload / when |
|---|---|---|---|
| `mbg/sequences/<id>/run` | gateway **subscribes** | — (retained deliveries are ignored) | `{"params": {…}, "source": "panel"}` starts it, `{"cancel": true}` stops it. `{}` starts it with its default parameters. A payload that is not a JSON object starts nothing. Same gates as a [command](#commands--devcmdname). A refusal is only written in the gateway's log |
| `mbg/sequences/<id>/state` | gateway publishes | yes / **1** | `{"status": "running", "step": 0, "started": 1758630131.4, "ended": null, "reason": null, "warnings": [], "by": "panel", "via": "mqtt"}` (`warnings`: what was not confirmed, in words) — at the start, when it begins to undo, at the end, and after a restart that cut a run. `status` is `running`, `undoing`, `done`, `cancelled` or `aborted`; `step` counts from 0. A dry run is not published |

Code: `multibus/routes/sequences.py` — `_sync_mqtt`, `_mqtt_run`;
`multibus/control/sequences.py` — `_publish`. What a sequence is:
[rules.md](rules.md#310-sequences-commands-in-order).

## The grid operator's order — `mbg/drm/state`

Published by the active gateway, retained, on change, while inputs are set up: `{"export_limit_w": 25000.0, "connection_limit_w": 100000.0, "order_pct": 25.0,
"order_active": 1, "order_known": 1, "stop": 0, "disconnect": 0, "by": ["Contact 3"], "ts": 1758630132.4}`. A battery's energy manager follows it: while
`order_active` or `stop` is 1 it feeds nothing into the grid. `order_known` 0: an input was never read; `export_limit_w` and `order_pct` are then `null`, unless an order that is known stands (the limit is at most that). Emptied when the last input is removed. Home Assistant gets three entities (`mbg_drm_…`).

Code: `multibus/control/drm.py` — `_publish`, `_ha`.

## Quick actions — `mbg/actions/<id>/…`

Only an action with `mqtt: true` (default `false`) has topics; only the active
gateway listens and speaks.

| Topic | Direction | Retained / QoS | Payload / when |
|---|---|---|---|
| `mbg/actions/<id>/set` | gateway **subscribes** | — (retained deliveries are ignored) | `ON` / `OFF` for a switch, `PRESS` / `STOP` for a button (`STOP` also for a switch with `pause_s`), upper or lower case; or `{"do": "on", "id": "<8..64, one for each press>", "source": "ha"}`. An empty payload does nothing. Same gates as a [command](#commands--devcmdname) |
| `mbg/actions/<id>/state` | gateway publishes | yes / `mqtt.qos` | `{"id": "pump", "label": "Pump", "type": "switch", "state": "ON", "status": "idle", "available": true, "reason": null, "ends_at": null, "last": {"do": "on", "status": "done", "at": 1758630131.4, "by": "mqtt:ha"}, "ts": 1758630132.4}` — on change, looked at every 2 s. `state` is `ON`, `OFF` or `null` (not known; `unknown` then says why). `status` is `idle`, `sending`, `active` or `failed`. `last` may also have `reason` and `code`. While it holds rules back: `rules_paused`, `rules_paused_until` |
| `mbg/actions/<id>/result` | gateway publishes | no / `mqtt.qos` | `{"do": "on", "id": "…", "status": "done", "at": 1758630131.4, "by": "mqtt:ha"}`, with `reason`, `code` and `repeated` when they apply — how each request ended, a refusal (`rejected`) and one replaced by a later message (`superseded`) included |

Code: `multibus/control/quick_mqtt.py` — `QuickMqtt.sync`, `_heard`, `state`,
`_answer`, `tick`; [rules.md](rules.md) describes the actions.

## Virtual BMS — `<vbms>/…`

`<vbms>` is `mqtt.default_topic_pattern` with the id of the Virtual BMS
(`mbg/devices/<id>` or `mbg/<gateway>/devices/<id>`).

| Topic | Direction | Retained / QoS | Payload / when |
|---|---|---|---|
| `<vbms>/<field>` | gateway publishes | yes / `mqtt.qos` | the bare value the bank has for the inverter: `pack_voltage`, `battery_current`, `soc`, `charge_current_limit`, `manufacturer`…, only the fields that have a source |
| `<vbms>/armed` | gateway publishes | yes / `mqtt.qos` | `1` / `0` |
| `<vbms>/status` | gateway publishes | yes / `mqtt.qos` | JSON with `armed`, `running`, `channel`, `packs_total`, `packs_live`, `min_packs`, `data_state` (`ok`, `hold`, `silent`), `transmitting`, `last_error`, `limits_missing`, `limits_vetoed`, `temps_missing`, `left_out` (`{pack: [{why, …}]}`, `why`: `not_read`, `sensor_fault`, `is_a_bank`) |
| `<vbms>/cmd/<field>` | gateway **subscribes** | — (retained deliveries are ignored) | a bare number for `charge_current_limit`, `discharge_current_limit`, `charge_voltage_limit`, `discharge_voltage_limit`; `1` / `0` for `charge_enable`, `discharge_enable`. Held inside the field's `bounds`; a limit without bounds is refused. It lapses after `command_max_age_s` (default 60 s): repeat it. Same gates as a [command](#commands--devcmdname); nothing answers it |

Published on change, looked at every 2 s, and again every 30 s; armed or not.
Code: `multibus/vbms/vbms_wiring.py` — `VbmsCommandBridge`, `VbmsStatePublisher`;
`multibus/vbms/vbms_manager.py` — `command_topics`.

## Power-quality events — `<dev>/pq/event`

| | |
|---|---|
| Direction | gateway publishes |
| Retained / QoS | yes / `mqtt.qos` |
| Payload | `{"start": 1758630131.42, "end": 1758630131.61, "duration_ms": 190.0, "bound": 207.0, "vmax": 231.2, "vmin": 188.4, "vavg": 210.7, "causes": [{"cause": "under_voltage_ln", "channel": "L1"}]}` |
| When | once per **new** event found in the meter's recorder ring (read every `pq_recorder.poll_s`, default 300 s, at least 30); events already in the ring at the first read are not announced; the retained topic always shows the latest event |
| Knob | `pq_recorder.enabled` (per device; Janitza/Jasic firmware only) |
| Code | `multibus/vendors/pq_recorder.py` — `_announce` |

## Alerts — `<gw>/alert`

| | |
|---|---|
| Direction | gateway publishes |
| Retained / QoS | **no** / `mqtt.qos` |
| Payload | `{"ts": 1758630132.4, "severity": "error", "source": "Garage SDM630", "message": "down — not responding", "key": "dev:sdm630_garage:down", "host": "gateway", "device_id": "sdm630_garage"}` — `severity` is `info`, `warn`, `warning`, `error` or `critical` (read `warn` and `warning` as one). What the source knows is added: `device_id`, `field`, `label`, `value`, `unit`, `band`, `code` |
| When | on each alert (device down/recovered, sink lost, latency, buffer backlog, thresholds, alarms a template declares, rule failures, PQ events, `POST /api/alerts/fire`), rate-limited per `key` by `alerts.min_interval_s` (300); a change of band or of alarm is never held back |
| Knobs | `alerts.enabled` (default `false`), `alerts.mqtt` (default `true`) |
| Not here | the list of alarms (who acknowledged what) has no topic: it is on the REST API, `/api/alarms` |
| Code | `multibus/outputs/alerting/alerts.py` — `AlertManager.fire`, `_publish_mqtt` |

## Home Assistant discovery — `<ha>/…/config`

All retained, QoS `mqtt.qos`, JSON per the HA MQTT discovery schema.
Published by the active gateway on every (re)connect, when a device is added or
edited, and for virtual meters and quick actions when their configuration
changes. Configs that are no longer wanted are deleted by publishing an **empty
retained payload**; a failed delete is retried on the next republish. Knobs:
`mqtt.ha_discovery.*`, `devices[].mqtt.ha_discovery`.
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
| `<ha>/switch/mbg_actions/<id>/config`, `<ha>/button/mbg_actions/<id>/config` | a quick action with `mqtt: true`: `switch` for a switch and for a button with `duration_s`, else `button` | `mbg_action_<id>` | `<gw>/status` and `available` in `mbg/actions/<id>/state`, both |

`<node>` is a non-primary device's HA node, stored with it at creation
(`mqtt.ha_node`): `mbg_<gateway>_dev_<id>` for a device created
under `identity_scope: gateway` (a fresh install; `<gateway>` = `gateway.id`),
so two gateways on one broker never announce the same entity. A device with
no stored node — every device created before 3.97, and every one created
under `legacy` — is `mbg_dev_<id>` (unchanged). Changing the scope or the id
later names new devices only: no existing entity is renamed. Never edit
`mqtt.ha_node` by hand: it is the HA device every entity of the device hangs on.
`<name>` is the register name lower-cased with `[`→`_`, `]` removed (and
`_g_` removed for non-primary devices; the primary keeps it in the topic, not in
the `unique_id`). A value that another meter gives to the device has
`linked_<name>` in place of `<addr>_<name>`. Device blocks: the primary is
`identifiers: ["janitza_umg512"]`; every other device is
`identifiers: ["<node>"]` (quick actions: `["mbg_actions"]`), with `via_device: janitza_umg512` only when the
gateway has the legacy primary device (a fresh install has none). `device_class`
/ `state_class` come from the register's explicit HA typing or from the unit
heuristic (`apply_ha_typing`); text registers carry neither.
Code: `multibus/outputs/mqtt_publisher.py` — `publish_ha_discovery`,
`publish_device_discovery`, `publish_vmeter_discovery`; `multibus/api/discovery.py`;
`multibus/control/quick_mqtt.py` — `_ha`.

## What the gateway subscribes to

| Subscription | Purpose | Code |
|---|---|---|
| `<dev>/cmd/<name>`, `<group>/cmd/<name>` | template commands (above) | `multibus/api/command_service.py` |
| `<dev>/<topic>/set` | HA write entities (above) | `multibus/outputs/mqtt_publisher.py`, `multibus/api/command_exec.py` |
| `mbg/rules/<id>/set` | rule control (above) | `multibus/control/rules_runtime.py` |
| `mbg/sequences/<id>/run` | start or cancel a sequence (above) | `multibus/routes/sequences.py` |
| `mbg/actions/<id>/set` | press a quick action (above) | `multibus/control/quick_mqtt.py` |
| `<vbms>/cmd/<field>` | limits and enables of a Virtual BMS (above) | `multibus/vbms/vbms_wiring.py` |
| MQTT **device sources** (`connection.protocol: mqtt`) | a separate paho client per device, on `connection.broker`: subscribes to `connection.topic` and to every register's own `topic` (`+`/`#` wildcards allowed). A register with `json_path` extracts from a JSON payload; without one the whole payload is the value: a number, a text for a `string` register, or one of the words of its `enum`. **Retained deliveries are dropped** unless `accept_retained: true` — a retained value has no trustworthy measurement time — or the source declares **`availability`** (`{topic, online, offline}`, in the template's `protocol` or the connection): then its retained values are taken while it says online, wait while it has said nothing, and are dropped while offline, and its health follows what it says instead of the age of its last message (`stale_after_s`, default 30, without availability). `broker: "@gateway"` reads from the gateway's own broker | `multibus/transports/mqtt/mqtt_input.py` |
| `mbg/nodes/+/announce`, `tasmota/discovery/+/config`, your rules' topics | devices announcing themselves, listed under Devices → Found on MQTT; nothing is added by itself ([mqtt-discovery.md](mqtt-discovery.md)) | `multibus/commissioning/mqtt_discovery.py` |
| commissioning probes | short-lived subscriptions while the UI samples a topic, tests a device or discovers a source | `multibus/commissioning/discovery.py`, `multibus/commissioning/preview.py`, `multibus/routes/diagnostics.py`, `multibus/routes/device_tests.py` |

Announcements are subscribed at QoS 1, the rest at QoS 0.

**What it publishes on a device source's broker.** Two things, both QoS 0, not
retained, and never on a topic of the gateway's own:
- the source's `keepalive` (`{topic, first_payload, payload, every_s}`, from the
  template's `protocol` or the connection; `every_s` 5..3600, default 30):
  `first_payload` on connect, then `payload` every `every_s`. A standby sends it too;
- a command of that device, on the `write_topic` its template names.

Code: `multibus/transports/mqtt/mqtt_link.py`, `mqtt_input.py`;
`multibus/control/commands.py`.

## Compatibility aliases

`mqtt.compat_aliases` republishes, with the same payload/retain/QoS, every
topic that starts with `from` under `to`, renaming individual tails through
`leaves`. It covers everything routed through `MQTTPublisher._publish`
(values, liveness, `meta`, aggregates, vmeter state, bus health, quick actions,
Virtual BMS, PQ, alerts, discovery) but not
the QoS-1 direct publishes (`status`, `cmd/result`, `cmd/<name>/state`,
`mbg/rules/*`, `mbg/sequences/*`). Alias delivery is counted separately (`messages_aliased`,
`aliases_failed` in `/api/status`). Remove an entry once nothing subscribes to
the old prefix — and clear its retained topics (below).

## Subscribing from Node-RED / Home Assistant / another gateway

Minimal wildcard subscriptions. `<gw>` = `mqtt.topic_prefix`, `mbg/gateway` on a
fresh install. The device rows are for `identity_scope: legacy`; a fresh install
has its id in between: `mbg/<gateway.id>/devices/…`.

| Want | Subscribe to |
|---|---|
| every device value + liveness | `mbg/devices/#` (plus `<gw>/#` for the primary) |
| one quantity across devices | `mbg/devices/+/power/active/total` |
| endpoint totals | `mbg/endpoints/#` |
| is the gateway alive | `<gw>/status` (retained; `offline` arrives via LWT) |
| device up/down | `mbg/devices/+/availability` |
| alerts | `<gw>/alert` |
| rule decisions | `mbg/rules/+/state`, `mbg/rules/+/event` |
| sequences, quick actions | `mbg/sequences/+/state`, `mbg/actions/+/state`, `mbg/actions/+/result` |
| command outcomes | `mbg/devices/+/cmd/result`, `mbg/devices/+/cmd/+/state` |
| virtual-meter health | `<gw>/vmeter/+/state` |

Home Assistant needs no subscription of its own: enable
`mqtt.ha_discovery`, point HA at the same broker and the entities appear.
Another gateway can consume this one as an **MQTT device source**
(`connection.protocol: mqtt`, one register per topic) — leave `accept_retained`
off, so a stale retained value is not laundered as fresh.

Treat every payload here as data: values are bare numbers or text, everything
else is JSON or one of the words above. Do not act on a retained command echo; the gateway itself never
does.

## Retained-topic cleanup on removal

What the gateway clears by itself:

| Event | Cleared (empty retained payload) |
|---|---|
| device deleted (its components, and the units of a deleted installation, too) | its value topics, calculated ones included; `<dev>/meta`, `<dev>/availability`, `<dev>/runtime/*`; all its discovery configs (`sensor`, `number`, `select`, connectivity) |
| device gone after a restore or an import, unit taken out of an installation | the same |
| device gets another template | the value topics the new map does not publish |
| register unticked, its MQTT off, its topic changed | the old value topic; its discovery config on the next discovery republish |
| MQTT or discovery switched off for a device, or the device disabled | its discovery configs; `<dev>/meta` when its MQTT is off. A disabled device's `availability` and `runtime/status` become `offline` |
| installation deleted, disabled, renamed root, `aggregates: false`, fewer than 2 units | its totals and census leaves; `<installation root>/meta` when it is deleted or its root changes |
| virtual meter removed or disabled | `<gw>/vmeter/<id>/state` and its discovery configs |
| bridge removed, or a port it no longer has | `<gw>/bridges/<bridge>/<port>/health` |
| quick action deleted, or its `mqtt` switched off | `mbg/actions/<id>/state` and its discovery config |
| Virtual BMS deleted, or a field without a source | its topics |
| rule deleted, or gone after a restore or a hand edit of `rules.yaml` | `mbg/rules/<id>/state` (published as `{}`, not empty; not kept for later when the broker is away) |
| sequence deleted, or gone after a restore | `mbg/sequences/<id>/state` |
| `mqtt.ha_discovery` switched off for the whole gateway, or its prefix changed | every discovery config |
| `mqtt.topic_prefix` changed | old `<gw>/status` |

A delete made while the broker is away is not lost: most of these are kept in
`config/mqtt_clears_owed.json` and sent when the broker is back, also after a
restart. A standby clears nothing.
Code: `multibus/api/device_service.py` — `_clear_device_values`,
`_teardown_device`; `multibus/outputs/mqtt_publisher.py` — `clear_topics`,
`settle_clears`.

What stays behind and must be cleared by hand:
- `<dev>/cmd/<name>/state` and `<dev>/pq/event` of a deleted device;
- the last values of a device whose MQTT was switched off;
- what was under an old `mqtt.topic_prefix`, other than `status`;
- anything published under a retired `compat_aliases` prefix.

With mosquitto:

```sh
# list what is retained under a prefix
mosquitto_sub -h gateway.example.lan -u user -P pass -v --retained-only -W 3 -t 'mbg/devices/sdm630_garage/#'
# clear one topic (empty retained payload)
mosquitto_pub -h gateway.example.lan -u user -P pass -r -n -t 'mbg/devices/sdm630_garage/availability'
# clear every retained topic under a prefix
mosquitto_sub -h gateway.example.lan -u user -P pass --retained-only -W 3 -t 'mbg/devices/sdm630_garage/#' -F '%t' \
  | while read -r t; do mosquitto_pub -h gateway.example.lan -u user -P pass -r -n -t "$t"; done
```

An empty message on a topic the gateway listens on (`cmd/<name>`, `…/set`,
`…/run`) is never a command: that is how a retained message is cleared, and the
gateway clears those itself on every connect. A command without parameters is
sent as `{}`.

---

Verified against version 3.116.0 (2026-12-31).
