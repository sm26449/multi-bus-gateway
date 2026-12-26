# Alerts & notifications

The gateway **detects**; it does not send SMS, chat or e-mail itself. It
raises alert events and delivers them to:

- **[Klopot](https://klopot.dev)** — the recommended route for notifications
  on any channel (SMS, Telegram, e-mail and whatever else you configure
  there). The gateway posts each event to Klopot as a structured event;
  Klopot routes it by type and severity and owns throttling, retries, snooze
  and escalation. See [Klopot](#klopot-notifications-on-any-channel).
- **MQTT** (`<topic_prefix>/alert`) and an **HTTP webhook** — the raw alert
  JSON, for your own automation (Node-RED, Home Assistant, a script).

The alert families: infrastructure health (a device or sink goes down, read
latency stays high, the InfluxDB buffer backs up), device alarms declared
by templates, serial bus health, virtual meters, and value thresholds — a
register crossing its warning/danger limits ("grid current > 72 A"),
evaluated by the built-in per-register **threshold engine** (off by
default, see below). Each is a compact JSON event, rate-limited per key.

## Signals

An alert fires on these conditions (each toggleable), plus three ungated ones: config-load failure, a newer `config_version` stamp (downgrade), and InfluxDB rejecting writes (auth/bucket):

| Signal | Default | Fires when |
|---|---|---|
| `device` | on | a source device goes down / recovers |
| `sink`   | on | MQTT or InfluxDB disconnects / reconnects |
| `latency`| on | a source's read latency stays above `latency_ms` |
| `buffer` | on | the InfluxDB store-and-forward buffer grows past `buffer_points` (or drops points) |
| `threshold` | **off** | a register value crosses one of its warning/danger thresholds (see next section) |
| `bridge` | **off** | a bus behind our serial bridge goes over one of its limits: line errors per minute (frame, parity, overrun, break), the bus silent while the gateway asks it, TCP reconnects per 10 minutes — and once more (`info`) when it is back under. See [Bus health](#bus-health-the-bridge-signal) |
| `vmeter` | on | a virtual meter gives its consumers no live answer, serves held values, or is no longer polled by its consumer; limits `alerts.vmeter` (`not_serving_s` 30, `held_s` 20, `consumer_idle_s` 120), per meter in `virtual_meters.yaml` |
| `alarm` | on | an **alarm field its template declares** (`display.alarms`: an error code, a fault word, a calculated flag) turns active and stays so for its `for_s`; again on a new value (another error code); an `info` when it clears. Only while the device is live |

Saving the alerts form changes only the signals it shows; a signal set in
`config.yaml` that the form does not show stays as it is.

Each alert is **rate-limited per key** (`min_interval_s`) so a flapping signal
can't spam. Every alert is also mirrored into the persisted event log and shown
on the **Status** page.

## Value thresholds (the threshold engine)

Every selected register can carry **thresholds**
(`dangerLow` / `warningLow` / `warningHigh` / `dangerHigh`) — the same limits
that color the dashboard and gauges. With `alerts.signals.threshold: true`,
those limits also become alert **events**:

- **Five bands, one band per value** — `danger_low`, `warning_low`, `normal`,
  `warning_high`, `danger_high`. A value sits in exactly one band, so a higher
  severity inherently suppresses the lower one (no double-firing).
- **Fires only on band transitions** — steady state is silent; a return to
  `normal` fires one "back to normal" info event. `AlertManager`'s per-key
  rate limit still applies as a backstop.
- **Fast to alarm, slow to clear (hysteresis)** — escalation fires on the raw
  limit; clearing requires the value to retreat past the boundary by
  `threshold_deadband_pct` (default 2 % of the boundary value). A value
  hovering exactly at a limit cannot flap.
- **Startup** — `threshold_alert_on_start` (default `true`): a value that is
  *already* in an alarm band on the very first evaluation fires once, so a
  condition that was true across a restart is still surfaced.
- **Stale suppression** — a register the device has stopped refreshing
  (down/frozen link) is **not** evaluated: no alarm can fire off frozen data.
  The bound is roughly 2.5× the register's poll interval (minimum 15 s); the
  band holds and evaluation resumes cleanly on reconnect. Band state is pruned
  when a register or device is removed, so a deleted limit can't leave a stuck
  alarm.
- **Off the hot path** — evaluation runs in the ~5 s health harvester over
  each device's live value store; the poll loop is untouched.

A threshold event has `key` = `thr:<device-id>:<address>`, `severity` =
`error` (danger band), `warn` (warning band) or `info` (back to normal), and a
message like `Grid current L1 = 74.2 A — above danger limit 72 A` /
`… — back to normal`.

## Bus health (the `bridge` signal)

Our serial bridge reports the line and the TCP side of each bus it serves
(`docs/serial-bridge-api.md`, Diagnostics); the gateway asks every bridge
every 30 s and compares over the last 5 minutes. With `signals.bridge: true`
three conditions fire per bus, each with hysteresis: `warn` after **two
polls in a row** over the limit, `info` "back to normal" after two polls in a
row under **80 %** of it. Line errors and reconnects are rates and are judged
only once the bus has a **full 5-minute window** of history (no alert from
one reconnect right after a restart). A bridge older than diagnostics is
reported `unsupported` and never alerts. Switching the signal off, or
removing the bridge, forgets the alert states without a "back to normal":

| Key | Fires when | Limit (default) |
|---|---|---|
| `bridge:<bridge>:<port>:line` | line errors per minute over the window are above the limit. An adapter that counts no line errors (CH340) never fires it | `line_errors_per_min` (10) |
| `bridge:<bridge>:<port>:silent` | nothing has come from the bus for this long **while** the gateway sends to it; never less than twice the bus's longest poll interval (a device read every 4 minutes is silent 4 minutes between reads) | `silent_s` (120) |
| `bridge:<bridge>:<port>:reconnects` | TCP clients connecting, scaled to 10 minutes | `reconnects_per_10min` (6) |

The limits are set for every bus in `alerts.bridge`, and a bridge or one of
its buses may carry its own in `config.yaml`; the bus's own wins, then the
bridge's, then `alerts.bridge`. `enabled: false` mutes a bus:

```yaml
alerts:
  signals: { bridge: true }
  bridge: { line_errors_per_min: 10, silent_s: 120, reconnects_per_10min: 6 }
bridges:
  - id: pi-garage
    type: mbg_serial_bridge
    host: 192.168.1.50
    alerts: { silent_s: 600 }                  # a slow bus on this bridge
    ports:
      - { port: 7002, alerts: { enabled: false } }   # a bus under test
```

A standby gateway neither alerts nor publishes.

## Configure (`config.yaml`, applied on restart; live-tunable from Settings → Alerts)

```yaml
alerts:
  enabled: true
  mqtt: true                                   # publish to <mqtt.topic_prefix>/alert
  alertd:                                      # the Klopot integration (key name kept for compatibility)
    enabled: true
    url: "http://klopot:5090/v1/fire"
    api_key: "…"
    source: "multi-bus-gateway"
  webhook_url: "https://automation.example/hooks/gateway"  # your own receiver; empty = webhook off
  webhook_headers: { "X-API-Key": "secret" }   # auth / any headers the receiver needs
  webhook_body: { "message": "{severity} {source}: {message}" }
  min_interval_s: 300
  latency_ms: 1000
  buffer_points: 1000
  signals: { device: true, sink: true, latency: true, buffer: true,
             threshold: true }                 # threshold defaults to false
  threshold_deadband_pct: 2.0                  # clear-side hysteresis, % of the boundary
  threshold_alert_on_start: true               # fire once if already in alarm at start
```

### The webhook payload

Every alert is the JSON object:

```json
{ "ts": 1751560000.0, "severity": "error", "source": "fronius-solar",
  "message": "device down", "key": "dev:fronius-solar", "host": "multi-bus-monitor" }
```

- **Without `webhook_body`** that raw object is POSTed as-is.
- **With `webhook_body`** (a dict), each string value is rendered with the alert
  fields as `{placeholders}` (at any depth: nested objects and lists too) and
  the resulting dict is POSTed. Available fields:
  `{ts}` `{severity}` `{source}` `{message}` `{key}` `{host}`.

Example — a receiver of your own that wants the fields nested:

```yaml
  webhook_url: "https://automation.example/hooks/gateway"
  webhook_body: { "event": "gateway_alert",
                  "detail": { "severity": "{severity}", "source": "{source}",
                              "message": "{message}", "key": "{key}" } }
```

For SMS, chat or e-mail, use Klopot (next section) rather than a webhook
straight to a messaging gateway: Klopot adds the routing, throttling and
retries a direct webhook does not have.

MQTT subscribers get the raw alert object on `<topic_prefix>/alert` regardless of
`webhook_body` (the body template only shapes the webhook POST).

## Klopot: notifications on any channel

[Klopot](https://klopot.dev) is a notification service: it delivers events on
SMS, Telegram, e-mail and the other channels you set up in it, by type and
severity, with throttling, retries, snooze and escalation. The gateway is
one of its producers.

**Set up (Settings → Alerts, with alerting enabled):** tick *Send to the
Klopot notification service*, give its fire URL (in the bundled Docker
network typically `http://klopot:5090/v1/fire`), its API key and a *Source*
name (default `multi-bus-gateway`), Save & Apply — applied live. Then
**Download Klopot config pack** and import it into Klopot once: it holds a
template and a route for each event type below, routed to the Klopot
channels you name (`?channels=a,b`, default `ui_default,banner_default`).
The pack carries no secrets. Test it with **Test** (below).

In `config.yaml` it is the `alerts.alertd` block and the pack is
`GET /api/alerts/alertd-pack`; both keep their older names for
compatibility.

**What is sent.** Each **event** is posted once, as JSON, with
`X-API-Key`:

```json
{ "type": "mbg_device",
  "context": { "source": "fronius-solar", "message": "device down",
               "key": "dev:fronius-solar", "host": "gw-1", "ts": 1751560000.0,
               "severity": "critical", "device_id": "fronius-solar" },
  "source": "multi-bus-gateway" }
```

- `severity`: `info`, `warning` or `critical` (the gateway's `warn` →
  `warning`; `error` → `critical`).
- `context` may also carry `device_id`, `field`, `label`, `value`, `unit`,
  `band`, `code` when the alert has them.
- Event types: `mbg_device` (a device down/up), `mbg_sink` (MQTT or
  InfluxDB down/up), `mbg_influx_auth`, `mbg_influx_dropped`,
  `mbg_device_alarm` (template alarms), `mbg_bridge` (serial bus health),
  `mbg_vmeter`, `mbg_rules_engine` (the rules engine stopped deciding),
  `mbg_config` (config load, downgrade), `mbg_gateway` (role, services, a
  rule that failed), `mbg_event` (anything else), `mbg_test`.
- **Paired alerts are Klopot episodes.** A device or sink down/up, a
  template alarm (per value), a bus-health alert, a virtual-meter condition
  and the rules-engine stall each open an episode with an `idempotency_key`
  (`mbg:<gateway id>:<what>`) and a `resolved_type` (`mbg_device_ok`,
  `mbg_sink_ok`, `mbg_device_alarm_ok`, `mbg_bridge_ok`, `mbg_vmeter_ok`,
  `mbg_rules_engine_ok`, all `info`); the recovery closes it with
  `status: "resolved"`, so "back up" arrives as an info notice and both are
  one incident in Klopot. A new alarm code closes the old code's episode and
  opens its own. An episode is also closed — with the reason as its message —
  when its device, meter, bridge or sink leaves the configuration or is
  disabled, when its signal is switched off, or when the gateway becomes
  standby. Without a `gateway.id` the key uses an instance id the gateway
  keeps in `alertd_episodes.json` beside `config.yaml`.
- **Conditions are not posted:** latency (`mbg_latency`), InfluxDB buffer
  backlog (`mbg_influx_buffer`) and value thresholds (`mbg_threshold`) stay
  on MQTT for a Klopot rule to evaluate over the gateway's values; the pack
  ships their templates.
- **Retries.** An episode's posts (open, close) are kept in
  `alertd_episodes.json` and retried, in order, until Klopot answers — so an
  outage and its recovery survive a Klopot restart, a network blip and a
  gateway restart (an episode left open by a restart is closed once the
  gateway sees the device read, the sink connected, the alarm cleared…). An
  opening that Klopot held back (a snooze, quiet hours, a throttle) or could
  not deliver on any channel is sent again every 15 minutes while it lasts, so
  it is announced once nothing holds it; one that was announced is never sent
  again. A
  `400`/`403`/`404`/`422` is not retried. Other events are posted once: a 2xx
  (Klopot answers 202) is delivered and Klopot's outbox owns it from there; a
  failed post is written to the event log. Redirects are refused, so the API
  key cannot be replayed to another host.
- **Import the new pack before upgrading** a gateway that posts to Klopot:
  without the `*_ok` templates Klopot sends no recovery notice. An API key
  limited to some types (`allowed_types`) must allow them (`mbg_*`).
- **Downgrading:** an older gateway never closes the episodes a newer one
  opened: resolve them on Klopot's *Incidents* page (source `fire`, key
  `mbg:…`), and delete `alertd_episodes.json` before upgrading again.
- The Status page's *Outputs* tab shows the destination and the last
  delivery.

### Security notes

- The webhook has **no LAN/SSRF restriction** (unlike HTTP *device* fetches) —
  it is meant to reach your own receivers outside the LAN.
  Authenticate to the receiver with `webhook_headers` (e.g. an API key).
- Delivery is **best-effort** (fire-and-forget, no retry). A failed POST is
  logged and dropped. For guaranteed delivery use Klopot (its outbox retries),
  or subscribe to the MQTT topic with a durable consumer.

## Test the wiring

You don't have to wait for a real alert. In Settings → Alerts, or on the
**Status** page's *Outputs* tab next to the alerts, click **Test** — it fires a synthetic alert over the configured
channels and reports per-channel `sent` / `failed`. It bypasses `enabled` and the
rate limit, so you can verify config before going live.

A test-fire drives **real** outbound traffic (Klopot → your channels, the
webhook, MQTT), so it is
guarded like a Modbus write:

- **Credentialed** — refused (`403`) unless login (`ui.auth`) is enabled or an
  `API_KEY` is set. On a default LAN-open deployment it can't be spammed anonymously.
- **Throttled** — a short cooldown between fires (`429` if you retry too soon).
- **No redirects** (this applies to EVERY webhook POST, not just tests) — the webhook POST carries your `webhook_headers` (e.g.
  `X-API-Key`); a `3xx` from the target is refused rather than followed, so those
  credentials can't be replayed to an unintended host.

API equivalent (send the API key / an authenticated session):

```bash
curl -X POST http://<gateway>:8080/api/alerts/test \
     -H 'Content-Type: application/json' -H 'X-API-Key: <key>' -d '{"message":"hello"}'
# -> { "delivered": true, "channels": { "mqtt": "sent", "webhook": "sent (HTTP 200)",
#                                  "alertd": "…" },   # the Klopot post (older key name)
#      "sent_body": { "message": "[info] test: hello" } }
```

`GET /api/alerts` returns the current config/channels + recently fired alerts.
