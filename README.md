# Multi-Bus Gateway

🇬🇧 **English** | [🇷🇴 Română](README.ro.md)

[![Release](https://img.shields.io/github/v/release/sm26449/multi-bus-gateway?sort=semver)](https://github.com/sm26449/multi-bus-gateway/releases)
[![Container](https://img.shields.io/badge/container-ghcr.io-2496ED?logo=docker&logoColor=white)](https://github.com/sm26449/multi-bus-gateway/releases/latest)
![Modbus → MQTT](https://img.shields.io/badge/Modbus-MQTT-6f42c1)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-autodiscovery-41BDF5?logo=homeassistant&logoColor=white)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)

> **A software-defined protocol gateway — acquire, verify, monitor and
> route field data. Retrofit, don't replace.**

Multi-Bus Gateway reads the equipment you already have — energy meters, PV
inverters, batteries, sensors — over **Modbus TCP**, **Modbus RTU**,
**HTTP/JSON** (Fronius Solar API, Shelly, Tasmota…), **MQTT**, **CAN**
(listen-only) or the **Seplos V2** BMS protocol, and routes the data to
**MQTT, InfluxDB/Grafana, Home Assistant and REST/JSON feeds**. It can also
re-serve any source as a **virtual Modbus meter** (Carlo Gavazzi EM24,
Fronius Smart Meter, SunSpec), so a Victron GX, a Fronius inverter or a
PLC sees the meter it expects. One container, your hardware.

**Where it runs.** This is the gateway behind the author's own PV
installation, in continuous operation since the 3.0.0 release in July 2026
— and, as the Janitza monitor it grew out of, since March 2026: a Janitza
UMG 512-PRO polled at 250 ms, four Fronius inverters read through Solar API
and SunSpec with power-limit commands and rules, a Fronius Smart Meter over
RTU, and a virtual EM24 that a Victron Ekrano GX consumes as its grid
meter. About 280 MB of RAM with 26 devices. Less exercised so far: the serial bridge for
remote RS-485 and the PQ recorder, which has a
single meter behind it. See [History](#history) for where it came from.

- 🔌 **Retrofit instead of replacement** — digitize installed equipment;
  **zero new hardware**.
- 🧩 **Multi-source, multi-sink** — each device with its own routing (MQTT
  topic prefix, InfluxDB bucket, opt-in outputs), independent pipelines.
- 🪞 **One meter, many consumers** — emulated virtual meters with explicit
  staleness policies and an in-band quality block.
- 🏭 **OPC UA server for SCADA and HMI** — every device and value with its
  quality and the time it was read, under stable node ids; encrypted, with
  the gateway's own accounts ([guide](docs/opcua.md)).
- 🛠️ **Operator-grade UI** — Add Device with a read check before saving,
  bus scan, frame-level diagnostics, config snapshots with rollback, roles
  and an audit trail.
- ⚡ **PQ event recorder (Janitza)** — permanently archives the meter's
  on-device power-quality event ring (dips/outages/RVC + RMS waveforms),
  with a dedicated tab, alerts and a queryable history —
  [manual §11c](docs/MANUAL.md#11c-power-quality--the-pq-event-recorder-janitza).

> **Deliberate scope:** it is a **protocol gateway**, not an
> energy/reporting application — cost, tariffs, billing and analytics stay
> downstream.

📖 **[User Manual](docs/MANUAL.md)** ·
🏗️ **[Architecture (diagrams)](docs/architecture.md)** ·
🔌 **[API Reference](docs/API.md)** ·
🤝 **[API contract](docs/api-contract.md)** ·
🧪 **[API by example](docs/api-examples.md)** ·
📡 **[Virtual meter spec](docs/virtual-meter-spec.md)** ·
🏭 **[OPC UA server](docs/opcua.md)** ·
🖥️ **[FUXA on the gateway](docs/fuxa.md)** ·
🗂️ **[Device catalog](docs/device-catalog.md)** ·
🧩 **[Write a device template](docs/device-templates.md)** ·
🧮 **[Templates, advanced: calculated fields, commands, display, scan recognition](docs/templates-advanced.md)** ·
🔌 **[RS-485 over the network (bridges)](docs/rtu-over-network.md)** ·
🧠 **[Rules: guide & recipes](docs/rules.md)** ·
⚙️ **[A Delta VFD-EL drive: read and control](docs/delta-vfd-el.md)** ·
🖼️ **[Visual UI guide](docs/UI-GUIDE.md)** ([în română](docs/GHID-UI.md)) ·
🛡️ **[Reliability & fail-safety](docs/reliability.md)** ·
⚙️ **[Config reference](docs/config-reference.md)** ·
⬆️ **[Upgrade guide](docs/upgrade-guide.md)** ·
📥 **[YAML import](docs/yaml-import.md)** ·
🚀 **[Install](docs/install.md)** ·
🔧 **[Operations (upgrade, backup, uninstall)](docs/operations.md)** ·
🩺 **[Troubleshooting](docs/troubleshooting.md)** ·
📨 **[MQTT contract](docs/mqtt-contract.md)** ·
🗄️ **[InfluxDB schema](docs/influxdb-schema.md)** ·
🔒 **[Security hardening](docs/security-hardening.md)** ·
🏷️ **[Releasing](docs/releasing.md)**

## Why software, not a box?

A dedicated Modbus-to-MQTT appliance is one option. This is the other: the
same job in software you own and can extend — on hardware you already have,
or on a ~€50 Raspberry Pi with a USB/HAT RS-485 adapter, DIN-rail-mountable
all the same. No vendor lock-in, no per-box cost.

- ⚡ **Configurable sub-second polling** — per poll-group, from 50 ms up (we
  run 250 ms on the realtime group). What a device really gives depends on
  its line and its map; the device page shows the time a sweep takes.
- ♾️ **No device / value caps** — bounded only by your host.
- 🪞 **Virtual meters** — a read-only gateway can't re-serve data as
  emulated devices; this one can.
- 🔓 **Open source, commodity hardware** — inspect it, fork it, add a
  protocol.
- 🍓 **Frugal, measured on constrained hardware** — ~90 MB RAM and a few
  percent CPU on a typical install, no leaks. An **RPi 3 comfortably runs
  ~4–5 devices + ~3 virtual meters** (realtime ≥ 1 s), a Pi 4/5 far more.
  Full capacity envelope + recommended profile: [MANUAL §18b](docs/MANUAL.md#18b-running-on-constrained-hardware-raspberry-pi).

## Features

**Southbound (acquisition)**
- **Modbus TCP** and **Modbus RTU master** (RS-485 serial), with batched
  reads, retries and an error taxonomy
  (`timeout` / `exception_N` / `connection`).
- **Modbus RTU listen-only tap** — observe a bus that already has a master
  (a BMS master pack, a vendor datalogger) without ever transmitting:
  CRC-driven framing, request/response pairing, FC01/03/04 decode, writes
  watched; configurable from Add Device
  ([rtu-serial.md §7](docs/rtu-serial.md)).
- **CAN, listen-only** — SocketCAN (a USB adapter, a HAT), signals decoded
  from the template with DBC semantics (frame id, start bit, length, byte
  order); a CAN device has no transmit path, and the interface's own
  listen-only flag is checked and shown. First map: the Pylontech BMS →
  inverter link. **Settings → CAN** shows each interface's mode and can
  switch it (opt-in `CAP_NET_ADMIN`, [manual §5.5](docs/MANUAL.md#55-can)).
- **Seplos V2 BMS** — the packs' RS485 ASCII protocol, read-only by
  construction: poll a pack, or listen on a bus a master pack already
  polls (the inter-pack summary of a parallel bank), on a local port or
  through a serial bridge.
- **HTTP/JSON** — any JSON endpoint, per-register `json_path`, SSRF-guarded
  (private LAN only by default).
- **MQTT-in** — subscribe to a broker; value from the JSON payload
  (`json_path`) or the bare payload; per-register topics with `+`/`#`
  wildcards.
- **Device templates** — the register map as a portable JSON file; 84
  bundled maps with documented provenance, those not yet tried on a device
  marked *preview, untested*
  ([catalog](docs/device-catalog.md)): Janitza UMG 512-PRO (4,126
  registers), ABB B21/B23, Carlo Gavazzi EM24, Eastron SDM120/SDM630,
  Schneider iEM3000, Fronius Smart Meter 65A-3, Fronius SunSpec inverter
  and meter, three Fronius Solar API maps (inverter, per-phase inverter,
  site, meter), Huawei SUN2000 with its DTSU666 meter and LUNA2000
  battery, a Deye single-phase hybrid inverter, Seplos BMS V2 (a pack, and
  the inter-pack tap of a parallel bank) and V3 (RTU tap per pack, MQTT
  pack and bank), a Pylontech-protocol BMS → inverter CAN link, a Victron
  GX over MQTT, a Samsung heat pump, a Delta VFD-EL drive, ABB Terra AC and go-e
  EV chargers, Waveshare 8-relay boards and MQTT maps
  (Zigbee2MQTT, Theengs BLE, Tasmota, generic JSON).
  Provenance and confidence are stated per map in the catalog.
  In-UI editor + upload + export + **CSV/YAML import**
  ([CSV](docs/csv-import.md), [YAML](docs/yaml-import.md)). Per-register
  status decode (`enum`/`bits` → text, e.g. the EM24/Fronius identity
  codes), `nan` sentinels, a symmetric **monotonic** counter filter and
  `offset` — identical on every transport.
- **Canonical field naming** — uniform register names across every device
  (`voltage_l1_n` everywhere), so MQTT topics and InfluxDB fields are
  predictable — and **the unit is part of the contract** (energy = the Wh
  family; the editor flags a mismatched unit amber, the save warns).
  One-click **Auto-canonicalize** infers names for a cryptic imported map,
  conservatively ([dictionary](docs/canonical-fields.md)).
- **Add Device** — pick the model (search, type chips) or start from the
  connection; the connection asked in order (port, where the bus is,
  **Master / Listen-only**, protocol, line, address), serial ports picked
  from the host's list, CAN interfaces from the host's; a **read check**
  before saving (the values with their quality, the identity the device
  reports, the components found, the load it adds — reads only, never a
  write); then name, type, attributes and outputs on one page. A new device
  starts **write-locked**.
- **Many of the same on one bus** — scan a serial line, a bridge port or a
  TCP gateway for answering units (or *listen* for them on a bus another
  master polls), tick the ones to add and create them in one batch.
- **Discovery** — CIDR scan on the Modbus port, unit-ID sweep (TCP and RTU),
  **SunSpec model walk**, MQTT topic browse with payload previews, Fronius
  Solar API discover, **ESPHome node scan** (native API 6053, works from
  Docker without mDNS); "Use" opens Add Device with it filled in.
- **Device types and identity** — a type catalog (meter, inverter, battery,
  heat pump, drive, converter… and your own types), and identity attributes
  per device: description, where it is mounted, labels, the nameplate
  (manufacturer, model, serial number — published only when you allow it —,
  firmware, installed on).
- **The device page** — one technical line saying how it is reached, one ⋯
  menu on every surface (each unavailable action says why), Live / Data /
  Setup / Diagnose tabs, and **one Edit dialog** with one Save (a dry run
  says what it will do, a change made elsewhere meanwhile is merged rather
  than overwritten); measurements and commands are edited full screen.
- **Undo and restore** — a delete ends with **Undo** for 10 s; deleted
  devices keep their definition and come back from a **Restore** dialog
  (write-locked, bindings off), or are forgotten for good.

**Measurements**
- Per-device selected registers, **poll groups**
  (realtime/normal/slow, 0.05 s–24 h intervals, hot-reload).
- **Calculated registers** — a safe expression engine (whitelisted AST)
  with `prev()` and `dt` for rates (`(E - prev(E)) / dt * 3600`),
  cross-device references, live preview, reusable presets; they flow to
  every output.
- Per-register **thresholds** (warning/danger color coding) on the
  dashboard.

**Control and integration**
- **Installations** — one datalogger, many units: groups of inverters, a
  grid meter and site totals, each unit an ordinary device, read over
  several sources in order of precedence (Solar API and Modbus), with
  group totals and one write lock ([manual §5b](docs/MANUAL.md#5b-installations--one-datalogger-many-units)).
- **Commands** — named, guarded writes declared by the template
  (`power_limit = 60 %`): guard reads, one frame, read-back verification,
  a test that writes nothing, and the same gates from the UI, the API,
  MQTT and Home Assistant. Every write goes through **one lane per wire**:
  a slow device delays only its own bus, a newer value replaces one still
  waiting, nothing is written late, and every MQTT / HA outcome is
  published on `cmd/result`. A channel's pace (minimum interval, on/off
  times, starts per hour) can be set per device.
- **Rules** — a declarative controller: steps, conditions, trims and
  schedules with timers, several rules on one target as layers, sequences
  of commands; new rules run in **shadow** (they decide and log, write
  nothing) until armed; a rule's write is checked once more just before it
  reaches the bus, and its corrections respect the channel's pace
  ([rules guide](docs/rules.md)).
- **OPC UA server** — every device and value for SCADA and HMI panels,
  with quality and read time ([guide](docs/opcua.md)).
- **Components** — the batteries and sensors a Victron GX holds, each its
  own device on the GX's single connection.
- **Meters with roles** — a device measured by other meters (consumption,
  or input and output): power, energy, loss, efficiency and load,
  published only when the readings can be trusted.
- **Bridges** — serial buses reached over the network (our serial bridge
  or an RS-485-to-Ethernet converter), several slaves per bus, and how
  busy each wire really is.
- **Asset attributes** — what the equipment is (location, grid connection
  limits, PV inputs, ratings) for an EMS or a SCADA ([guide](docs/attributes.md)).
- **Virtual BMS (experimental)** — several battery packs aggregated into one
  BMS served to an inverter over CAN (Pylontech LV), EMS-commandable within
  configured bounds, with guided arming, slow pack return and a ramp from 0.
  Not yet validated on hardware: do not arm it on an inverter in service
  ([manual §11e](docs/MANUAL.md#11e-virtual-bms--experimental)).
- **Nothing is deleted while something uses it** — a device, an
  installation or a template in use says what uses it and offers Disable
  instead.

**Northbound sinks — all opt-in, per device**
- **MQTT** — `changed`/`all` modes, retain/QoS, TLS/mTLS, Last-Will +
  per-device retained availability, optional heartbeat,
  **Home Assistant autodiscovery** (separate HA device per source, stable
  `mbg_dev_*` unique ids, a connectivity sensor, and writable registers
  become **`number`/`select` entities** with template-declared bounds).
- **InfluxDB** — per-device bucket (auto-created), timestamps = read time,
  **disk-persisted store-and-forward buffer** (no data loss across
  outages; idempotent replay with original timestamps); an unchanged value
  is written again every 10 minutes (`heartbeat_interval`), so a steady
  state never looks like a gap. Static tags per
  device/unit (`battery_id = ${unit_id}`), and an installation's totals can
  also be written under a measurement and field names of your choosing —
  how a dashboard that reads its own schema survives a change of source.
- **Gateway identity** — a fresh install names new devices under its own
  gateway id (`mbg/<gateway>/devices/<id>`, bucket `<gateway>-<id>`), so
  several gateways can share one broker and one InfluxDB; an existing
  install keeps every name it has.
- **REST push** — periodic JSON telemetry POST to a URL/webhook,
  `native`/`flat` formats, masked auth headers, redirects refused.
- **HTTP/JSON output** — live values as a read-only feed at
  `GET /api/meters/<id>` (Solar-API style).

**Virtual meters**
- Emulations: **Carlo Gavazzi EM24** (Victron), **Fronius Smart Meter TS**,
  **SunSpec 213** — plus any user YAML template.
- **Multi-source composites**: rows from several devices
  (`device.register`), sums, constants; per-row freshness bounds.
- **Staleness policies** (`legacy`/`fail`/`sentinel`/`hold`) — absence is
  never served as 0/false; sums take their worst member's quality.
- **In-band quality block at 61440** (convention v1) — data quality on the
  same Modbus connection ([spec](docs/virtual-meter-spec.md)).
- Full observability: last-1024 query log, stats, address-range decode, a
  freshness watchdog (stale source → the server goes silent so the
  consumer's fail-safe engages).

**ESP nodes** — flashing ESP32/ESP8266 boards from the browser and the node
list are a separate open project, [multi-bus-gateway-esphome](https://github.com/sm26449/multi-bus-gateway-esphome),
behind the gateway's own login
(`/api/auth/forward`) and linked from Devices (`ui.nodes_url`). A node
publishing over MQTT is an ordinary MQTT device here.

**Diagnostics (commissioning)**
- Frame-level **bus monitor** — TX/RX hex, decode, latency, **each retry as
  its own entry**; RAM-only ring, disabled by default.
- **Register probe** — data type × word order matrix
  (ABCD/CDAB/BADC/DCBA), hex + ASCII: the endianness workbench.
- **Payload sample** for the `json_path` picker; **SunSpec scan**.

**Config safety**
- **Automatic snapshots** on every config change (50 kept) + manual ones,
  **semantic diff** between snapshots, reversible **rollback**, and a
  **last-known-good boot seatbelt** (a broken config.yaml is restored
  automatically at boot).
- **Backup export/import ZIP** — secrets stripped by default (incl.
  webhook tokens); includes per-device registers,
  templates, virtual meters and calculated presets;
  passkeys only in a secret-bearing backup. Identity files (`passkeys.json`,
  `audit.jsonl`) are created `0600`. Import merges
  import (secrets survive the round-trip).

**Security (all opt-in; trusted-LAN by default)**
- **Login** with sessions + per-IP lockout; **admin / operator / viewer
  roles** (operator = live actions, no configuration changes).
- **Passkeys (WebAuthn)** — require a secure context (localhost or a
  hostname over HTTPS).
- **Audit trail** (rotated JSONL; logins, writes, exports; redacted
  payloads), **API key** (`X-API-Key`), **IP allowlist**,
  `ui.trusted_proxies` for reverse proxies (Traefik), built-in HTTPS,
  **canonical-address redirect** (`ui.canonical_url`, `?local` escape hatch).
- **Gated Modbus writes** — off by default; template allowlist with
  `write_min`/`write_max`, **crash-safe dead-man leases** (auto-revert to
  `write_safe`), the primary device locked by default (unlock it deliberately);
  every new device starts write-locked, a write needs a login or an API key,
  and a bus a device only listens on is never transmitted on.
- **Two tabs never overwrite each other** — every device write carries the
  device's `ETag` (`If-Match`); a change made elsewhere meanwhile is refused
  (412) and shown, not silently lost.

**Observability & UX**
- **Prometheus `/metrics`** (device/sink/vmeter/bus series; loopback or
  `security.metrics_allowlist`), a **Status** page
  with the error taxonomy, a **persisted event log**, and a
  container-probe-correct `/health`.
- **Alerts** — device, sink, template-alarm, bus-health, virtual-meter and
  threshold events. For notifications on SMS, Telegram, e-mail or any other
  channel they go to **[Klopot](https://klopot.dev)** as structured events,
  with a downloadable config pack; MQTT and a webhook for your own
  automation ([guide](docs/alerts-webhooks.md)).
- **EN+RO i18n** — the whole UI in both languages, with the language's
  plural forms and date format (languages are `ui/languages/*.json` files
  — no rebuild),
  configurable **timezone** for monthly reports, real-time WebSocket,
  hot-reload nearly everywhere.

## 🔌 Virtual meters

One meter at the grid connection point measures everything. But Victron
wants a *Carlo Gavazzi EM24*, Fronius wants a *Fronius Smart Meter*,
another system wants SunSpec. Instead of buying three meters, you **define
them as templates** and serve them all from the sources you already have —
each an isolated Modbus-TCP server fed from live values.

```mermaid
flowchart LR
    SRC["Sources: Modbus · HTTP/JSON · MQTT"] --> ENG["Virtual Meter Engine"]
    ENG -->|"EM24 map :1502"| V["Victron ESS"]
    ENG -->|"Fronius SM :502"| F["Fronius DataManager"]
    ENG -->|"SunSpec 213"| X["any SunSpec client"]
```

**Two modes:** ① run *parallel* to the real meter to validate risk-free,
then ② *consolidate* — the virtual meter replaces the physical one. With
full query-log observability the whole way — the very tool we used to
reverse-engineer the Fronius Smart Meter protocol.

### Composite meters (multi-source aggregator)

A virtual meter can gather registers from **several sources at once** — a
Modbus meter + an HTTP inverter + MQTT sensors — into one Modbus TCP map
and one JSON feed (`/api/virtual-meters/<id>/values`): a PLC/SCADA reads
everything in a single poll.

**The staleness convention** (absence is NEVER served as 0/false — a frozen
value can mislead a control loop):

| Policy (`on_stale`) | Stale/missing register | Use for |
|---|---|---|
| `legacy` (default) | classic single-source behavior: one instance-level watchdog | existing meters — untouched |
| `fail` | any read touching it → **Modbus exception**; spanning blocks refused (no partial truth) | control consumers (Victron, PLC) |
| `sentinel` | **SunSpec N/A**: float→NaN, int16→0x8000, uint16→0xFFFF… | sentinel-aware consumers |
| `hold` | last value up to `max_hold_s`, then like `fail` | tolerant displays |

One exception: a **cumulative energy counter** of a redundant meter stays at its
last value for as long as its source is away, under every policy and without
the `max_hold_s` limit. It is still true ("delivered so far") and does not jump
to another meter's total, but it is not moving: do not bill from it while the
source is down.

Sums take the quality of their **worst** member — never partial totals.
Optionally, the **in-band quality block at 61440** puts the data quality on
the Modbus connection itself ([spec](docs/virtual-meter-spec.md)).

![Virtual Meters — Logs](docs/img/vm-logs.png)

## Quick start

You need Docker with Compose v2 and about five minutes. Two equal paths —
the **published image** (nothing to build) or **from source**:

```bash
# A) published image — only the compose file and the env example are needed
mkdir multi-bus-gateway && cd multi-bus-gateway
curl -fsSLO https://raw.githubusercontent.com/sm26449/multi-bus-gateway/main/docker-compose.yml
curl -fsSL  https://raw.githubusercontent.com/sm26449/multi-bus-gateway/main/.env.example -o .env
mkdir -p mosquitto/config && curl -fsSL https://raw.githubusercontent.com/sm26449/multi-bus-gateway/main/mosquitto/config/mosquitto.conf -o mosquitto/config/mosquitto.conf
#   the four REQUIRED secrets (MQTT, InfluxDB ×2, Grafana), random; keep a copy of .env
for v in MQTT_PASSWORD DOCKER_INFLUXDB_INIT_PASSWORD DOCKER_INFLUXDB_INIT_ADMIN_TOKEN GF_SECURITY_ADMIN_PASSWORD; do
  sed -i "s|^# *$v=.*|$v=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')|" .env
done
docker compose pull && docker compose up -d     # gateway + broker + InfluxDB + Grafana

# B) from source — same stack, built locally
git clone https://github.com/sm26449/multi-bus-gateway.git && cd multi-bus-gateway
cp .env.example .env                            # then the same loop as above, for the four secrets
docker compose up -d --build

# then, either way — the admin password is generated on the first boot and printed once:
docker compose logs multi-bus-gateway | grep -A3 'FIRST RUN'
# UI: http://localhost:8080 · Grafana: http://localhost:3000
# topic browser when you want it: docker compose --profile debug up -d  →  http://127.0.0.1:4000
```

Nothing external to install: the broker ships in the stack (authenticated
with the credentials from `.env`; the gateway logs in with the same pair
from the first boot) and InfluxDB self-configures. Want minimal?
`docker compose up -d multi-bus-gateway mosquitto`. Your own broker or
Influx? Repoint the gateway from the UI whenever you like — the bundled
ones are ordinary containers. Pin a release with `MBG_VERSION=<version>`
(e.g. `3.120.1`) in `.env`; every install path in detail: [docs/install.md](docs/install.md),
day-two operations: [docs/operations.md](docs/operations.md). One page each:
[what an alarm means](docs/alarms.md) · [the disk is full](docs/disk-full.md) ·
[replacing a broken device](docs/replace-device.md) · [handing over a site](docs/handover.md).

Already running a stack on the shared network (existing broker + Influx)?
Use the overlay and start only the gateway — it joins the existing network
(default `pv-stack-network`, overridable via `PV_STACK_NETWORK`):

```bash
docker compose -f docker-compose.yml -f docker-compose.external-network.yml \
  up -d multi-bus-gateway
```

### Prebuilt image (no local build)

A multi-arch image (amd64 + arm64, Raspberry Pi included) is published to
the GitHub Container Registry on every release:

```bash
docker run -d --name multi-bus-gateway --restart unless-stopped \
  -p 8080:8080 -p 1502-1512:1502-1512 -p 502:502 \
  --sysctl net.ipv4.ip_unprivileged_port_start=0 \
  --env-file .env -v "$PWD/config:/app/config" \
  ghcr.io/sm26449/multi-bus-gateway:latest
```

> **Note:** `docker run` starts ONLY the gateway — no bundled MQTT broker,
> so point `MQTT_BROKER` at an existing one (or use compose, which brings
> the whole stack).

With compose the same image is the default: `docker-compose.yml` names
`ghcr.io/sm26449/multi-bus-gateway:${MBG_VERSION:-latest}`, so

```bash
sed -i '/^#* *MBG_VERSION=/d' .env && echo 'MBG_VERSION=3.120.1' >> .env
docker compose pull && docker compose up -d
```

runs a release without building anything (`docker compose build` still
builds from source when you want to). The RTU serial bridge is published the
same way as `ghcr.io/sm26449/multi-bus-gateway-serial-bridge`. Upgrades and
rollbacks by tag: [docs/upgrade-guide.md](docs/upgrade-guide.md); how a
release is cut: [docs/releasing.md](docs/releasing.md).

> **Ports:** `8080` = Web UI · `4840` = OPC UA (when enabled, publish it) · `1502-1512` = virtual meters (grow via
> `VMETER_PORT_START/END`) · `502` = the standard Modbus port some
> consumers poll (drop it if it's taken on the host; it is a privileged
> port and the app runs non-root since 3.24.1, hence the
> `net.ipv4.ip_unprivileged_port_start=0` sysctl above — drop them together). For RTU start the bundled
> serial bridge — `docker compose --profile rtu-bridge up -d` (recommended) —
> or pass the adapter into the container (`devices:` in compose). Full guide:
> [docs/MANUAL.md](docs/MANUAL.md).

### InfluxDB and Grafana

They are **part of the default stack** — nothing to start separately. On
first boot InfluxDB self-configures (org/bucket `multibus`; change the
password/token in `.env`), then enable the sink in the UI (System →
Settings → InfluxDB) and paste the token. Grafana: `http://localhost:3000`. Don't
want them? `docker compose up -d multi-bus-gateway mosquitto` starts just
the core.

## Configuration

> **You can configure everything from the UI.** Device connections, MQTT
> and InfluxDB are editable live — saved to `config/config.yaml` (a mounted
> volume) and applied **without a restart**. The `.env` variables are
> **optional**: use them to pre-seed a fresh deploy or to pin values in an
> immutable setup. A setting provided via env takes precedence and shows as
> **locked** in the UI. Note: `docker-compose.yml` ships with the
> Modbus/MQTT/InfluxDB `environment:` pass-through lines **commented out** —
> uncomment the ones you want, or a `.env` value never reaches the container
> (with plain `docker run`, `--env-file .env` passes everything directly).

The `.env` essentials (full list in the
[manual](docs/MANUAL.md#3-first-configuration)):

```bash
MODBUS_HOST=192.168.1.100     # the primary device
MQTT_BROKER=mosquitto
INFLUXDB_ENABLED=false
UI_PORT=8080
API_KEY=                      # optional: require X-API-Key on mutations
```

Files under `config/` (the volume): `config.yaml` (globals + devices),
`selected_registers.json` + `devices/<id>/selected_registers.json`
(register selections), `templates/` (vmeter templates),
`virtual_meters.yaml` (instances), `snapshots/` (automatic snapshots),
`audit.jsonl`, `events.jsonl`, `passkeys.json`.

## Web UI

One navigation row — **Dashboard** · **Assets** (Devices, Virtual Meters,
Virtual BMS) · **Configuration** (Rules, Templates) · **System**
(Diagnostics, Settings) · **Status**. A device's page groups its tabs into
Live, Data, Setup and Diagnose; everything that changes it is in its ⋯
menu. Everything specific to one device lives with the device, not in a
global menu. Full tab-by-tab tour:
[manual §4](docs/MANUAL.md#4-the-web-ui-tab-by-tab).

## API

140+ REST endpoints + WebSocket, grouped by domain (devices, registers,
virtual meters, diagnostics, config, snapshots, audit, metrics), each with
its minimum required role — the full reference, hand-maintained and
checked against the routes in the code:
**[docs/API.md](docs/API.md)**. Recipes to copy (commands, rules, MQTT, a
Python client): **[docs/api-examples.md](docs/api-examples.md)**.

```bash
curl -s http://localhost:8080/api/status | jq .devices
curl -s http://localhost:8080/metrics | grep gateway_device_up
```

## Security

By default the appliance targets a **trusted LAN** — everything is open
locally and every defense layer is opt-in:

> **🔐 First boot generates a login.** A fresh install (no `config.yaml`)
> starts with authentication **enabled**: an admin password is generated,
> stored hashed, and printed **once** to the log —
> `docker compose logs multi-bus-gateway | grep -A3 'FIRST RUN'`. Change it
> after the first login (Settings → Security). On bare metal the UI binds to
> `127.0.0.1` by default; the container image explicitly sets
> `UI_HOST=0.0.0.0` (exposure is governed by the compose port mapping).
> Anyone who can reach the port can also reach the Modbus writes and the
> virtual-meter servers — treat access accordingly.

- **Login + roles** (admin/operator/viewer), per-IP lockout, **WebAuthn
  passkeys**, HttpOnly sessions (7-day sliding).
- **API key** (`API_KEY` → `X-API-Key` on mutations), **IP allowlist**,
  built-in **HTTPS** or a reverse proxy with `ui.trusted_proxies`
  (Traefik), **canonical address** (`ui.canonical_url`) with a `?local`
  escape hatch.
- **Modbus writes** off by default and, even when enabled, only on
  registers declared writable in the template, with bounds and dead-man
  leases; an **audit trail** for everything.
- SSRF guards on server-side fetches, refused redirects, origin-based CSRF
  checks, secrets redacted from logs and backups.

Details and concrete steps: [manual §16](docs/MANUAL.md#16-security).

## Project structure

```
multi-bus-gateway/
├── main.py                    # Entry point
├── config/                    # Config volume (examples, virtual meter templates)
├── docs/                      # Manual EN/RO, API, guides
├── multibus/                  # The Python package (gateway engine)
│   ├── api/                   # FastAPI application, WebSocket, start and stop
│   ├── routes/                # REST routes, by domain
│   ├── lifecycle/             # Snapshots, restore, what a backup holds
│   ├── commissioning/         # Discovery, scans, the check of Add Device
│   ├── control/               # Rules, sequences, commands, write leases
│   ├── devices/               # Devices, installations, calculated registers
│   ├── outputs/               # MQTT, InfluxDB, REST push, OPC UA, virtual meters, alerts
│   ├── vbms/                  # Virtual BMS (experimental)
│   ├── vendors/               # What belongs to one vendor
│   ├── transports/            # Modbus TCP/RTU, HTTP, MQTT, CAN
│   ├── catalog/ · codec/      # Templates, standard names · register decoding
│   ├── core/                  # Configuration, audit, event log
│   └── device_templates/      # Bundled register maps
├── ui/                        # Vanilla-JS SPA (texts in ui/languages/)
├── tests/                     # Test suite (pytest)
├── mosquitto/config/          # Bundled broker config
├── serial-bridge/             # ser2net companion (rtu-bridge profile)
├── scripts/                   # Access to serial ports
├── Dockerfile · docker-compose.yml · docker-compose.external-network.yml · docker-compose.esp.yml
└── CHANGELOG.md
```

## Using an existing MQTT / InfluxDB stack

To point the gateway at brokers/databases you already run (instead of the
bundled ones), set the connection details in the UI (System → Settings → MQTT / InfluxDB) —
they persist to `config/config.yaml` and apply live, no restart — and start
only the gateway service:

```bash
docker compose up -d multi-bus-gateway
```

Prefer seeding from the environment instead? The matching `environment:`
lines in `docker-compose.yml` ship **commented out**, so first uncomment the
ones you need there, then set them in `.env` — e.g. `MQTT_BROKER`,
`MQTT_PORT`, `INFLUXDB_URL`, `INFLUXDB_TOKEN` (see `.env.example` for the
full list). Variable names are **unprefixed** (the app reads `MODBUS_HOST`);
an env value overrides the UI/yaml on every start and shows as **locked** in
the UI. `API_KEY` is also honoured as `JANITZA_API_KEY` (historical
compatibility).

## Development

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python main.py --debug

# tests (the test image has pytest; the runtime image does NOT)
docker build -f Dockerfile.test -t multi-bus-gateway:test .
docker run --rm -v "$(pwd)":/app -w /app --entrypoint sh \
  multi-bus-gateway:test -c "python -m pytest -q"
```

## Contributing

Found a bug or have a feature request? Please open an issue on
[GitHub Issues](https://github.com/sm26449/multi-bus-gateway/issues).
Contributed register maps (templates, CSV) are welcome — with verifiable
provenance, see [docs/device-catalog.md](docs/device-catalog.md).

## History

Multi-Bus Gateway 3.0.0 (July 2026) is the direct successor of the
[Janitza UMG 512 Modbus/MQTT monitor](https://github.com/sm26449/janitza-monitor)
(March 2026): the same field-tested polling engine, generalized into a
protocol gateway — multiple southbound sources, a device-template catalog,
composite virtual meters with an in-band quality convention, and an
operator UI with commissioning diagnostics. The Janitza UMG 512-PRO remains
a first-class device (bundled template, verified register map). Every
release since is in the [changelog](CHANGELOG.md).

## Authors

Built by **Stefan Maldaianu** ([stefan@multibus.dev](mailto:stefan@multibus.dev)),
with development assistance from Claude (Anthropic). The code, the control logic and the
interface were also audited by Codex (OpenAI) and DeepSeek; what they found and we could
confirm is corrected in the releases.

## License

**GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)** —
free and open-source software.

Copyright (c) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>

You may use, study, modify, and distribute this software, **including
commercially**. The AGPL condition: if you distribute modified versions — or
offer them as a **network service** (SaaS) — you must make the **complete
source code** available to those users, under the same license. Full terms in
[LICENSE](LICENSE) · <https://www.gnu.org/licenses/agpl-3.0.html>

The bundled device register maps are factual interoperability data
transcribed from the manufacturers' publicly available Modbus documentation
or, where there is none, from community implementations; each map names its
sources — provenance and licensing position in
[docs/VENDOR-DATA.md](docs/VENDOR-DATA.md).

---

**Disclaimer**: This software is provided "as is", without warranty of any
kind. Use at your own risk when monitoring critical energy systems.
