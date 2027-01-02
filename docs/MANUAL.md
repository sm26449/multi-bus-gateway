# User Manual — Multi-Bus Gateway

🇬🇧 **English** | [🇷🇴 Română](MANUAL.ro.md)

A step-by-step guide for the technician/integrator: from a fresh install to a
multi-device gateway with virtual meters, diagnostics and hardened access.
Companion documents:

- **[UI-GUIDE.md](UI-GUIDE.md)** — the visual guide: every page of the interface, in pictures.
- **[architecture.md](architecture.md)** — how the engine works (diagrams).
- **[API.md](API.md)** — full REST endpoint reference with required roles.
- **[api-examples.md](api-examples.md)** — the API by example: commands, rules, MQTT, a Python client.
- **[api-contract.md](api-contract.md)** — what a program may rely on in the API, and the number it pins.
- **[virtual-meter-spec.md](virtual-meter-spec.md)** — the wire-level contract
  of a virtual meter (staleness policies, quality block at 61440).
- **[device-catalog.md](device-catalog.md)** — every bundled register map and
  the source it was verified against.
- **[csv-import.md](csv-import.md)** — importing a vendor CSV register map.
- **[alerts-webhooks.md](alerts-webhooks.md)** — infrastructure + value-threshold alerting.

## Contents
1. [What you need](#1-what-you-need)
2. [Install (Docker)](#2-install-docker)
3. [First configuration](#3-first-configuration)
4. [The Web UI, tab by tab](#4-the-web-ui-tab-by-tab)
5. [Devices & device templates (multi-device)](#5-devices--device-templates-multi-device)
5b. [Installations — one datalogger, many units](#5b-installations--one-datalogger-many-units)
6. [Registers, poll groups & thresholds](#6-registers-poll-groups--thresholds)
7. [Calculated registers](#7-calculated-registers)
8. [MQTT & Home Assistant](#8-mqtt--home-assistant)
9. [InfluxDB & Grafana](#9-influxdb--grafana)
10. [REST push & the HTTP/JSON feed](#10-rest-push--the-httpjson-feed)
11. [Virtual Meters — step by step](#11-virtual-meters--step-by-step)
11b. [ESP nodes — a separate service](#11b-esp-nodes--a-separate-service)
11c. [Power Quality — the PQ event recorder (Janitza)](#11c-power-quality--the-pq-event-recorder-janitza)
11d. [OPC UA server — for SCADA and HMI panels](#11d-opc-ua-server--for-scada-and-hmi-panels)
11e. [Virtual BMS — experimental](#11e-virtual-bms--experimental)
12. [Alerts & notifications](#12-alerts--notifications)
13. [Diagnostics](#13-diagnostics)
14. [Modbus writes & dead-man leases](#14-modbus-writes--dead-man-leases)
14b. [Commands — named writes from the template](#14b-commands--named-writes-from-the-template)
14c. [Rules — the declarative controller](#14c-rules--the-declarative-controller)
15. [Config safety: snapshots, rollback, backup](#15-config-safety-snapshots-rollback-backup)
16. [Security](#16-security)
17. [Observability: Status, /metrics, events](#17-observability-status-metrics-events)
18. [Languages & timezone](#18-languages--timezone)
19. [Troubleshooting](#19-troubleshooting)

---

> The defensive design behind everything in this manual — every fail-safe,
> delivery guarantee and self-heal — is cataloged in
> [reliability.md](reliability.md).

## 1. What you need

- At least one southbound source: a **Modbus TCP** device (e.g. a Janitza
  UMG 512-PRO — port 502 enabled), a **Modbus RTU** device on a serial line
  (`/dev/ttyUSB0` + RS-485 adapter), an **HTTP/JSON** endpoint (Fronius Solar
  API, Shelly, Tasmota…), or an **MQTT** broker with telemetry topics.
- A host with **Docker + Docker Compose** (amd64 or arm64 — a Raspberry Pi
  works).
- *(Optional)* your **own** MQTT broker and/or InfluxDB, if you prefer them
  over the bundled ones — the default compose stack ships both.

---

## 2. Install (Docker)

```bash
# 1) Get the code
git clone https://github.com/sm26449/multi-bus-gateway.git
cd multi-bus-gateway

# 2) Create your environment file — REQUIRED: the four stack secrets have no defaults
cp .env.example .env
for v in MQTT_PASSWORD DOCKER_INFLUXDB_INIT_PASSWORD DOCKER_INFLUXDB_INIT_ADMIN_TOKEN GF_SECURITY_ADMIN_PASSWORD; do
  sed -i "s|^# *$v=.*|$v=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')|" .env
done
#    random secrets, written into .env: keep a copy of the file off this machine

# 3) Start the COMPLETE stack — gateway + MQTT broker (mosquitto) +
#    InfluxDB + Grafana (MQTT Explorer only with --profile debug). Everything the product
#    needs ships in this one file; nothing external to install.
docker compose up -d

# 4) Grab the generated admin password (first boot only), then open the UI
docker compose logs multi-bus-gateway | grep -A3 'FIRST RUN'
#    http://<host>:8080
```

Out of the box the pipeline is live end-to-end: the gateway publishes to
the bundled broker (its default broker host is `mosquitto`), InfluxDB self-configures on first boot (org/bucket `multibus`), and
**MQTT Explorer** shows every topic flowing when you start it
(`docker compose --profile debug up -d`, then `127.0.0.1:4000` on the host).
For history, enable the sink in Settings → InfluxDB and paste the token, `DOCKER_INFLUXDB_INIT_ADMIN_TOKEN` from `.env`;
Grafana is on `:3000` (`GF_SECURITY_ADMIN_PASSWORD`). Want less? Start only what you need:
`docker compose up -d multi-bus-gateway mosquitto`. Prefer your own broker
or InfluxDB later? Point the gateway at them from the UI — the bundled ones
are ordinary containers you can simply stop.

Already running a wider stack on the shared network? The base file *names*
its network `pv-stack-network` (override: `PV_STACK_NETWORK` in `.env`), so
a fresh install creates it and later services can join. If the network —
and the broker/InfluxDB — **already exist**, use the overlay and start only
the gateway services:

```bash
docker compose -f docker-compose.yml -f docker-compose.external-network.yml \
  up -d multi-bus-gateway
```

Ports published by the default compose file: `8080` (UI/API), `1883` +
`9001` (bundled MQTT + WebSockets), `4000` (MQTT Explorer, `--profile debug` only, on 127.0.0.1), `8086`
(InfluxDB), `3000` (Grafana), `1502–1512` (virtual-meter range, grow via
`VMETER_PORT_START/END`), and `502` (standard Modbus, for consumers that
insist on it — drop it if the host already uses it). The containers run **non-root** (gateway uid 10001; the
serial bridge uid 10002 with `/dev` read-only and tty-only device access),
which is why the compose sets `net.ipv4.ip_unprivileged_port_start=0` —
scoped to the container's own network namespace, so an unprivileged process
may bind `:502`; nothing changes on the host. For an RTU device either
start the bundled serial bridge — `docker compose --profile rtu-bridge up
-d` (recommended; see [rtu-serial.md](rtu-serial.md)) — or pass the adapter
through directly: `devices: ["/dev/ttyUSB0:/dev/ttyUSB0"]` in a compose
override.

Logs: `docker compose logs -f`.

---

## 3. First configuration

> **Tip:** after the first start you can set everything from the UI — device
> connections on the **Devices** page, MQTT/InfluxDB under **Settings** — it
> persists to `config/config.yaml` and applies without a restart. `.env` only
> pre-seeds a fresh deploy; an env value takes precedence and **locks** that
> field in the UI (remove it from the environment to edit it again).

The optional env variables:

| Variable | What it is | Example |
|----------|-----------|---------|
| `MODBUS_HOST` / `MODBUS_PORT` / `MODBUS_UNIT_ID` | primary device connection | `192.168.1.100` / `502` / `1` |
| `MQTT_ENABLED` / `MQTT_BROKER` / `MQTT_PORT` | MQTT sink | `true` / `mosquitto` / `1883` |
| `MQTT_USERNAME` / `MQTT_PASSWORD` / `MQTT_PREFIX` / `MQTT_PUBLISH_MODE` | MQTT details | — |
| `INFLUXDB_ENABLED` / `INFLUXDB_URL` / `INFLUXDB_TOKEN` / `INFLUXDB_ORG` / `INFLUXDB_BUCKET` | InfluxDB sink | — |
| `UI_PORT` | Web UI port | `8080` |
| `UI_HOST` | bind address — bare-metal default is loopback (`127.0.0.1`); the container image sets `0.0.0.0` (exposure is governed by the compose port mapping) | `0.0.0.0` |
| `API_KEY` | require `X-API-Key` on mutating requests | — |
| `VMETER_PORT_START` / `VMETER_PORT_END` | virtual-meter port range | `1502` / `1512` |

**Status** in the menu carries a red or amber number while something needs
attention, and nothing when all is well; its *Outputs* tab says whether MQTT
and InfluxDB are connected.

---

## 4. The Web UI, tab by tab

Open `http://<host>:8080`. The top navigation is one row:

**Dashboard** · **Actions** · **Analysis ▾** (Energy, History, Alarms) · **Assets ▾** (Devices, Virtual Meters, Virtual BMS
*Experimental*, DRM, Point list, Installation check, Templates) · **Automations** (Rules, Sequences) · **System ▾**
(Diagnostics, Settings) · **Status** · **Help** (the **?** at the end of the row).

A group opens a small menu; its button is lit while one of its pages is
open. On a narrow screen the row folds into one **Navigation** button (Esc closes
it) and the status sign stays beside it. On a phone its menu fills the screen: Dashboard, Actions, Alarms, Automations and
Status first, the other pages under the title of their group, then the language, the theme and the sign-out. Each page has its own address (`#/devices`, `#/rules`, `#/config`…), so
Back, Forward, a reload and a bookmark land on the same view; a device's
dashboard view is `#/dashboard/<device>`. The pages:

- **Actions** — one press for what the plant is told most often (charge now, no export): a button runs one
  command or one sequence, for the duration you chose, then the safe value comes back. An administrator
  adds and arranges them there (**Add action**, **Manage**), an operator presses them, a viewer sees their
  state. Open `#/actions` on a phone and add it to the home screen. The dashboard has a line with the time
  left and **Stop** while one is active, and the button itself only when the action says **Show on the
  dashboard too**. See [rules.md §6](rules.md#6-actions-one-press).
- **Dashboard** — the **energy overview** once an administrator has set it up
  (**Set up** on the dashboard): solar, grid, battery and consumption now, two
  bars that say where the power comes from and where it goes, and the energy of
  today (from InfluxDB). For each one choose the device or installation that
  measures it, its power, and what a positive value means; the reading under it
  says at once whether that is right. Say "there is none here" for a missing
  battery or solar: without that no consumption is calculated. Below it, a
  **site strip** (one card per installation with its live
  aggregate power and units online, plus devices pinned to the overview via
  the pin on their fleet row — each pinned card is personalizable: pick the
  metric it shows, give it a label, reorder; the gateway's own pipeline
  counters live on the Status page) + a **fleet overview**: with two
  or more devices the page opens on one row per device (health dot,
  explicit-threshold alarm counts, its first dashboard registers as hero
  metrics), grouped by installation and sorted worst-first, with search
  and an *Only problems* filter. Clicking a row opens that device's view:
  up to 12 hero widgets (picked and ordered in *Customize*) above collapsible
  sections grouping EVERY value by measurement; a device switcher button sits
  next to *All devices* for quick lateral jumps. Default widget colors follow
  the phase convention configured under Settings → General. A single-device
  install skips the overview and opens straight on the device view.
- **Assets → Devices** — every southbound source with its live health, grouped by
  installation. Find one with the search box (`/` jumps to it) and the
  filters: *type* (meter, inverter, battery, heat pump… and your own types,
  §5c), *label*, *state*, *protocol*. **Add Device** (§5.2), **Add
  Installation** (§5b), **Discover devices** and the
  **bridges** (the boxes a serial bus is reached through) live here.
  Opening a device gives its page — it **observes and operates; it does not
  edit**. Its header says the device in one technical line, the same line
  its row on the list and its bridge card say, e.g.
  `Modbus RTU · /dev/ttySC1 · 9600 8E1 · unit 1 · Master · 2 s/10 s`
  (an MQTT device: its broker, port and TLS — the topic stays ••••). Beside
  it: the write lock (*writes locked* / *writes allowed*), each output on or
  off in words, and *via* links to the bridge, the parent device or the
  installation it is reached through. The header's buttons only operate:
  **Test**, **Preview** (operator and up), and, where the device has them,
  **Run command…** and **Write…**. One that cannot run now stays, disabled,
  and says why (for example *Writes locked — Unlock writes… first*).
  Its tabs, in four groups:
  - *Live* — *Overview* (what it reads now, data health, last read),
    *History*, *Energy*, and *Power Quality* on a meter that records it;
  - *Data* — *Measurements* (what is read, with live values),
    *Calculated*, *Commands* (§14b: run and test them);
  - *Setup* — what the device is told, **read-only and for every role**,
    viewers included: its connection (with what cannot be changed and
    why), polling, identity and attributes, outputs, writes, meters; a
    value equal to its default says *(default)*;
  - *Diagnose* — *Monitor* (its frames on the wire) and *Logs* (its
    acquisition events).

  Everything that changes the device is in the **⋯ menu**. It is one menu,
  the same on the device page, on its row in the list, on a bridge card and
  on an installation's unit row, and every role sees it. Its groups are
  fixed and always in this order, separated by a line:

  | Group | Items |
  |---|---|
  | Operate | **Test**, **Preview**, **Reconnect**, **Run a command…**, **Write a value…** |
  | Edit | **Edit device…**, **Edit connection…**, **Polling…**, **Outputs…**, **Edit bus line…** (a device on a serial bus), **Rename…** (a unit or a component) |
  | Data | **Measurements…**, **Download map**, **Calculated…**, **Commands & bindings…**, **Meters…** (§5.4), **Components…**, **Update from template…** |
  | Device | **Type: <type>…**, **About (attributes)…** (§5c), **Duplicate…**, **Open installation** (a unit) / **Open device** (a component), **Show settings** |
  | Safety | **Unlock writes…** (it asks first) / **Lock writes** (at once), **Disable…** / **Enable** |
  | Danger | **Delete…** (a component: **Remove…**) |
  | — | **Deleted devices: restore…** (the closing line, §5.2) |

  A viewer sees **Download map**, **Show settings** and the *Open* items; an
  operator also **Test**, **Preview**, **Run a command…** and **Write a
  value…**; an administrator sees everything. An item your role may use is
  always there for that kind of device. When it cannot run now it is
  disabled, with one line of why — the same facts the gateway checks — and
  choosing it takes you to where that changes: *Writes locked — Unlock
  writes… first*, *It is off: Enable it first*, *Set on the installation
  X*, *Used by 2 — see Used by*, *The primary meter always polls*. While the
  gateway is still being asked (what uses the device, whether its template
  changed) the item says *checking…*; the menu never reflows. The menu is a
  keyboard menu: arrows, Home/End, Esc back to ⋯.

  The **E** key (an administrator, nothing focused in a field) opens the
  editor of what is in view, and the menu marks that item with *E*: a data
  tab's own editor (Measurements, Calculated, Commands), a *Setup* section's
  own, else **Edit connection…** (a device measured by its meters: its
  identity).

  **The Edit device dialog.** **Edit device…**, **Edit connection…**,
  **Polling…**, **Type: <type>…**, **Outputs…** and **Rename…** open one dialog, at
  the section they name (**E**: the section in view). Its sections, in a
  rail on the left (a list to pick from on a phone): *Model* (the template;
  a change restarts acquisition), *Connection* (the same form as Add Device;
  a field the bus, the bridge or the template decides is shown, marked, with
  the reason, and keeps its value), *Polling* (acquisition on/off and each
  poll group's interval — an interval applies at once), *Identity* (name,
  type with **+ Add type…**, the fixed id, and the description, where it
  is, labels and nameplate) and *Outputs* (below).
  Nothing is sent while you edit: every change, output switches included,
  is staged, and the rail marks the sections that changed. The footer says
  what one **Save** would do, checked with the gateway (a dry run) as you
  type: *2 changes · applies live*, or *1 change · restarts acquisition* —
  and then the button reads **Save & restart acquisition**. **Show changes**
  lists each setting, stored → after Save (secrets masked). A refusal is
  said at its field and listed at the top, each line a link to the field.
  Before a change that matters on a bus or to a consumer — Master ↔
  Listen-only, a move to another bus (serial port, bridge, adapter, CAN link,
  the address of a Modbus TCP/UDP device, a tap or a converter), a template
  change, an output going off, acquisition off — the page asks first,
  listing them. If the device was changed elsewhere since the dialog opened
  (another tab, the API), nothing is saved: the dialog says so, reads the
  stored version, puts your edits back over it, marks each field both of
  you changed (*Your edit, kept. Stored now: …*) and waits for **Save**
  again; the dry run usually finds this before you press **Save**. **Esc**, **✕**, **Cancel**, **Back**, a link and a reload ask before
  dropping unsaved edits; while it saves the dialog cannot be changed or
  closed, and a value changed meanwhile keeps it open (*Saved.* — Save again).
  The write lock is never part of it (its own dialog). Every kind of device
  is edited in this dialog. The gateway's own meter (the primary) shows the
  sections its edit takes — Connection (its Modbus TCP address only),
  Polling (its intervals; it always polls), Identity and Outputs — each
  fixed field held with its reason and, where there is one, the way to it
  (the gateway's Home Assistant switch: Settings → MQTT). **Identity** holds,
  beside the name and the type, the device's description, where it is,
  labels and nameplate (its attributes): one **Save** writes them all. When a
  Save writes more than one place (the device, its attributes, a unit's
  installation outputs, the PQ recorder) and one of them refuses, the dialog
  says what was saved and what was not, keeps what was not, and marks the
  refused field.

  A unit of an installation is edited in the same dialog: its name and its
  attributes are its own; its connection and polling say *set on the
  installation X*, with the way there. Its **Outputs** are shared: HTTP/JSON
  and REST push are set on the installation (every unit of it), OPC UA and
  the publishing rhythm on its group — edited here, staged, and the summary
  names the units a change reaches. A component is edited there too: its
  name and its on/off (held, saying why, while its device is off); the rest
  is its device's.

  **Edit bus line…** (⋯, or the line lock in the *Connection* section, or
  the *Setup* tab's connection) sets one line — baud rate, parity, data bits,
  stop bits — for **every** device on a serial bus at once; a bus has one
  line. **Check…** lists the devices that change and restart (a short gap in
  their readings), then **Apply and restart N devices** writes the
  configuration once, with one audit record. On a port of the MBG serial
  bridge the bridge port's own line is set through its API in the same step.
  A converter, a transparent bridge or a Modbus TCP gateway keeps its own
  line (*Set on the box*); a bus whose line is set by an installation or by a
  device's component says so and points there. It is refused while a write to
  one of its devices is running. Administrator only.

  **Measurements…** (with its *Calculated* part and the map's tools: Import
  CSV, Upload map, Download map, Raw JSON) and **Commands & bindings…** open
  full screen: an edit bar on top (*Editing: …*) with **Save** and **Done**,
  nothing written until Save, the page behind out of reach. **Esc** is
  **Done**. **Done** with edits not saved asks first (*Discard your
  changes?* — **Keep editing** / **Discard**), and so does every way of
  leaving — Back, a link, a navigation tab, another device, a reload; one
  move asks one question. A Save that writes several parts (the selection,
  calculated values, command bindings) and fails on one says what was saved
  and what was not, and keeps what was not. If the selection was changed elsewhere
  meanwhile, Save reads it again, puts your changes back over it, says which
  rows both changed, and waits for Save again. The dashboard's shortcut to a
  device's measurements opens this same editor. **Meters…** and **About…**
  stay editors of the page, each with its own Save. A link to a tab
  that is no longer one (`#/devices/<id>/connection`, `…/outputs`,
  `…/attributes`, `…/meters`, `…/edit`) opens *Setup* at that section. A
  dialog with unsaved edits asks before **Esc** or **✕** closes it.
  A device something uses — a rule, a virtual meter, a device it measures,
  a formula that names it — cannot be deleted: the page lists what uses it (*Used by*) and
  offers **Disable** instead. Remove those uses first; that is the
  operator's call, never done for you.
- **Outputs** (in a device) — where its values go. On the left, every
  output (MQTT, InfluxDB, HTTP/JSON, OPC UA, REST push) with its state and
  where it goes (topic, bucket, how many values); on the right, the chosen
  one's settings. MQTT and InfluxDB also say **when** a value goes out —
  on change or at every reading, how often an unchanged one is resent (MQTT),
  at most how often a point is written and how often an unchanged one is
  rewritten (InfluxDB, its heartbeat: *gateway: N s* beside an empty field)
  — as in Settings or the
  device's own (an installation's units share their group's). They are the
  Edit device dialog's *Outputs* section (⋯ → **Outputs…**): each switch and
  setting is staged and sent with its one **Save**, applied with no poller
  restart; **Test push** tries the saved REST push, from *Setup*. The arrow
  keys move along the list; the open output is remembered. *Setup* shows
  them read-only. The gateway's own meter and an installation's unit are
  edited there too (a unit's outputs are its installation's or its group's,
  said so). The **write lock** is a pill in the device's header, switched
  from ⋯ (**Unlock writes…** / **Lock writes**); the **PQ event recorder** is
  with the outputs, staged and saved with the same **Save** (its interval:
  seconds, at least 30), its events on the *Power Quality* tab.
- **Assets → Virtual Meters** — serve the live values as standard Modbus
  meters (see §11).
- **Assets → Virtual BMS** *(Experimental)* — aggregate battery packs into one
  logical BMS served to an inverter over CAN (see §11e). Not yet validated
  on hardware: do not arm one on an inverter in service.
- **Assets → Point list** — every measurement of the installation: where it is read, under which name it goes
  out (MQTT, InfluxDB, OPC UA), its value and quality; as CSV for a SCADA, and as an **acceptance report** to
  print and sign. *OK* in the report means that the point is being read, not that its value is right: that is
  what the *Compared* column is for. *TO CHECK* marks a value that is unlikely (wrong type, scale or byte order);
  a value whose device does not answer now is *NOK*, with the device's state and the value's age.
- **Assets → DRM** — what each contact of the grid operator's equipment asks of the whole plant, the export allowed now, and
  what was asked until now (see §5.8).
- **Assets → Installation check** — what the values say about the wiring: clamps on the wrong phase or turned round, wrong
  scales, counters that do not follow the power, solar + grid + battery that do not add up (see §5.7).
- **Automations** — **Rules**, the declarative controller: one row per rule, grouped by what they drive, with what they ask for and
  what the device has; those in shadow are folded. Each rule has its own page: Now, History, Logic, Versions (see §14c).
  **Sequences** is the second tab.
- **Assets → Templates** — the catalog behind your devices, in four
  tabs: **Device templates** (how a real device is read), **Meter emulations**
  (the virtual-meter templates of §11) — bundled, uploaded, imported from
  CSV/YAML, edited — **Canonical fields** and **Device types** (§5c).
  *Canonical fields* is the gateway's dictionary of standard names (§6.1):
  each name with its unit, category (its InfluxDB measurement), MQTT topic
  leaf and description, searchable and filtered by category. An
  administrator adds **your own field** for a quantity the dictionary does
  not cover (`<quantity>_<where>`, lower-case, e.g. `pool_chlorine`); it is
  then canonical everywhere and travels with a template you export. Once a
  device reads a field, its category and topic stay as they are (they hold
  history); its unit and description can still change.
- **System → Diagnostics** — the commissioning toolbox: bus monitor,
  register probe, discovery, SunSpec scan (see §13).
- **System → Settings** — the gateway's own settings, one tab each: *MQTT*,
  *InfluxDB* (with the heartbeat, §9), *OPC UA* (§11d), *Modbus* (the **Read
  preview budget**, §5.2), *CAN* (each CAN interface's mode, §5.5),
  *Backup & Restore* (snapshots, rollback, export — §15), *Security* (login,
  roles, passkeys, HTTPS, Modbus writes — §16), *Alerts* (§12), *General*
  (timezone, colors, and the **Gateway identity**, §8), *Site* (its
  location, its attributes and the privacy choices — §5c) and, when a
  companion service is set up, *Modules*.
- **Status** — the gateway's verdict, a summary per area, what needs
  attention, and tabs for devices, installations, outputs, automation, the
  gateway process and events (see §17). Its menu entry carries the sign of the
  whole gateway: the number of problems, red when one is critical; a crossed-out
  antenna when the gateway does not answer; `?` or a `+` after the number when a
  part of it did not answer.
- **Help** — this manual, inside the gateway: it works without the internet. Search it by what you want to do or by
  the message on the screen; **Step by step** has guides whose steps you tick, and *Show me where* opens the page and
  rings the button; **Something is wrong** lists the known problems and alarms. The **?** beside a page's title opens the
  help for that page at its side, and the page stays where it is.

When the gateway is updated while a page is open, a bar says so: **Reload**
loads the new version, **Later** hides the bar until the next update. The
page never reloads by itself — save what you are editing first.

---

## 5. Devices & device templates (multi-device)

One install reads **several sources**. Each device pairs a **connection**
with a **device template** (the register map of that equipment type) and its
**own data routing** (MQTT topic prefix, InfluxDB bucket + tag, output
toggles).

### 5.1 Discovery — find the device first

Devices → *Discover devices*:

- **Modbus TCP scan** — sweeps a private CIDR (max /24) on a port (default
  502) for devices that answer. Read-only; LAN-restricted.
- **Unit-ID sweep** — walks unit/slave IDs (default 1–32) on one TCP host or
  one RTU serial line.
- **SunSpec scan** — walks the SunSpec model chain (the `SunS` marker at
  40000/50000/0, then every declared model, identity block included). The
  natural first step for Fronius/SolarEdge/Huawei hardware.
- **ESPHome scan** — sweeps the LAN on the native-API port (6053) and asks
  each node for its identity (name, version; nodes with an encrypted API are
  still detected). Works from Docker — the scan is unicast, so it doesn't
  depend on mDNS/multicast, which doesn't cross the Docker bridge.
- **MQTT topic browse** — connects to a broker and shows its speaking topics
  with payload previews (retained topics appear instantly; a short listen
  window catches live publishers), so you pick a topic instead of typing it.
- **Fronius Solar API discover** — enumerates inverters/meters behind a
  DataManager, with the hint that the meter sits at Modbus unit 240.

*Use* on any result opens Add Device on its Check step, pre-filled.

### 5.2 Add a device

**Add Device** is one dialog in four steps: **What is it? · Connection ·
Check · Name & save**. Every way in opens it, at the step that fits:

| Way in | Opens at |
|---|---|
| Devices → **Add Device** (and, on a gateway with no device yet, the first-run offer) | What is it? |
| A bridge bus's **+ Device**, a bus scan's **Add** | Connection — the bus filled in, the next free address taken (the model too, when the scan recognised it) |
| *Use* on a discovery result, **Found (n)** → **Use** | Check — the model and the connection filled in (What is it? when the model is not known) |
| A meter's **Meters** editor → **Add equipment this meter measures…** | the measured path, that meter on its first row |
| A device's ⋯ → **Duplicate…** | Connection — the copy list below, the next free address |

Every answer is kept on **Back**, on the step rail and when you take another
way; **Esc**, ✕ and **Cancel** ask before dropping them.

1. **What is it?** — search by model, brand or type (English or Romanian
   words, synonyms, with or without diacritics), or narrow with the type
   chips; pick the model card (↑/↓ move, Space picks, Enter picks and goes
   on). A card shows the ports the model has and its marks: *Only listens*,
   *Needs setup writes*, *Has parts*, *Note* (its notes are shown under the
   list when you pick it). *Preview, untested* means made from published register
   maps, not yet tried on a device: it only reads; compare the first values, and
   the sign of power first, with the device's own display. The bundled maps are in
   [device-catalog.md](device-catalog.md); to write your own from the
   manufacturer's register list follow **[device-templates.md](device-templates.md)**.
   **Upload template**, **New template**, and for the model picked **Duplicate
   to edit** (a built-in) or **Edit**, and **Export**, are under the list
   ([csv-import.md](csv-import.md), [yaml-import.md](yaml-import.md)).
   Three other ways sit above the model cards: *I don't know the model — start from the
   connection* (the first two steps swapped; the model step then offers the
   models that speak what the connection chose), *It doesn't communicate —
   measured by other meters* (§5.4), *Many of the same on one bus*. **Found
   (n)** lists what the gateway already heard of without asking anything
   (devices announcing themselves on MQTT, bridges *Find on the LAN*
   answered); network searches never start from here. A type chip counts
   what its list shows now, after the search and the connection chosen.

2. **Connection** — the questions come in order, each answer narrowing the
   next: **port** (RS-485 · Ethernet · CAN · Web API · MQTT; a model with one
   port says it as a fact, with *Change model*) → **where the bus is** (a
   port on this host, a bridge's bus, an address) → **role on the bus:
   Master** (the gateway polls) **or Listen-only** (another master polls; the
   gateway is a passive monitor) → **protocol** → **line** → **address**.
   An option that cannot be taken stays listed, its reason beside it.
   - **Role.** On a bus nobody claims there is no default — say it. A bus
     another device of this gateway already polls or listens to pre-fills
     it, with its reason, and the other role is refused there (never two
     masters, never a poll on a listened bus). A model that only listens
     pre-fills Listen-only; Ethernet pre-selects Master, with its reason. A
     Seplos V2 role is never chosen for you, nor kept when you change the
     bus (§5.6).
   - **Line.** On a bus that already has devices the line is the bus's,
     inherited and locked ("set by the bus: deye reads it at 9600 8N1");
     change it for every device with **Edit bus line…**. On an empty bus the
     model's line is proposed, else 9600 8N1 (a common default — check the
     device). A converter keeps its own line.
   - **Address.** The model's default when free, else the next free one on
     that bus ("1 is deye; 2 is free").
   - **CAN.** The host's interfaces are listed; **listen-only on the
     interface is a hard gate** — Next waits, with the exact `ip link`
     command, until the interface is up and listen-only (§5.5).
   - **Web API.** Host and device id; the call's path is the model's.
   - **MQTT.** Broker, port, credentials/TLS, the subscribe topic, the topic
     variables; presets for zigbee2mqtt and Theengs/BTHome.
   - **Modbus TCP** at an address, or **through a Modbus TCP gateway** (a
     converter in *Modbus TCP to RTU* mode: only the unit is typed); **Over
     UDP** for the few devices whose manual says so. **Modbus RTU / ASCII**
     on a serial port of this host (picked from a list, below), a bridge's
     bus ([rtu-over-network.md](rtu-over-network.md)), or a converter's
     address. Several slaves on one bus are several devices with
     different addresses: they share one connection and take turns. Each bus
     on a bridge's card says how busy its wire was in the last minute.

   **The serial port picker.** A serial port of this host (Modbus RTU or
   ASCII, the listen-only tap, Seplos V2) is picked from a list, not typed:
   each port with its name, kind (USB, RS-485 HAT, board UART), model and
   state (*Free*, *Polled*, *Listened to*, *In use*, *Console*, *Unknown*, or not mapped). A port is
   stored by the path the container has it under: its `/dev/serial/by-id`
   link when the container sees one, else its node, else a mapped alias
   (`/dev/ttyMETER`). A USB port without a stable link says that its
   `ttyUSB` name can change on a replug, and to map its by-id link or a udev
   alias. A port that cannot be taken stays listed with why: polling a port
   another device only listens to, or listening on one another device polls,
   names that device; a port another program holds names the program; a
   port not mapped into the container shows the compose `devices:` line and
   the `docker run --device` flag to add. **Refresh** reads the list again;
   a path the list cannot see is typed under **Advanced**.

   **Test connection** asks the device once (for Modbus any protocol-level
   answer — even an exception — proves a live device; for HTTP the
   `json_path`s found; for MQTT a sample message). A tap has no Test: it
   never transmits. **Next** asks the gateway about the connection alone
   (`dry_run=true&only=connection`): a refusal is said at its field, and
   nothing is ever stored.

3. **Check** — a read preview on the server starts as you arrive: reads only
   (Modbus FC3/FC4), through the bus's own connection when a device of this
   gateway already polls it — with that bus's line and timeout, said so —
   within the budget of Settings → *Modbus* → **Read preview budget**
   (**Reads per preview**, default 4, 1–20; **Listen for (s)**, default 10,
   1–60; `preview:` in `config.yaml`).
   On a listened bus it joins the listener and says **heard n of m groups**.
   It shows the values with their unit and a quality pill (*ok · no answer ·
   illegal address · out of range · looks byte-swapped · no value
   (sentinel)*), what the device says it is (SunSpec, FC43) against the model
   chosen — on a mismatch **Use <the model it answers as>** goes back to
   What is it? with the connection kept —, what it holds inside (a GX's
   batteries and sensors: **ticked**, renamable, created with it in the same
   request), the bus load it would add, and, for a model with setup writes,
   why some values stay empty (a new device is write-locked). A refusal is
   said with what can be done: a converter nobody can vouch for (tick **Open
   the connection anyway**, audited, then **Run again**), a busy bus (try
   again), a listened bus (choose Listen-only). **Run again**, **Change
   model**. The check never blocks: when it failed or was skipped, Next says
   **Next — without a check**.

4. **Name & save** — one page:
   - **Name** and **id** (from the model and the address until you type;
     the id is **fixed after creation**: it names the topics and the
     history). **Type** (the model's, changeable, **+ Add type…**).
   - **Where it is**, **labels**, **description**; **Nameplate** (folded;
     pre-filled from what the check read, each value saying from where; the
     serial number is shown to signed-in users and published only when the
     privacy settings allow it); **Recommended for <type>** (folded,
     optional).
   - **Outputs** as chips that open in place: **MQTT** (on; the prefix the
     gateway's pattern gives, fixed after creation), **InfluxDB** (on; the
     bucket, created if missing, and the heartbeat "gateway: N s"),
     **Home Assistant** (on; only with MQTT), **OPC UA off** (a new device is
     not served until you turn it on: ⋯ → **Outputs…**).
   - **Writes**: *Created write-locked: nothing is written to the device
     until an admin unlocks it from its ⋯ → Unlock writes…*; a model's setup
     writes wait for that unlock too.
   - **Start reading now**.
   - **What will be created** — the review strip, from the gateway's dry
     run of the whole create: identity, the wire and the bus it joins (who
     is on it already), the model, what comes with it, outputs (prefix,
     bucket and tag, HA node, OPC UA), writes — each with **Change**.
     **Create** waits (aria-disabled) while the gateway refuses, the reason
     beside it.

   **Create** shows **Created · reading · write-locked**, with **Open it** ·
   **Add another like this (unit N)** · **Done**. **Create and add another
   like this** goes straight to the next one. *Create another* and ⋯
   **Duplicate** copy: the model, its type, the connection (the same bus, its
   line and role), the outputs, *Start reading now*, where it is, labels,
   manufacturer and model, recommended attributes. Not copied: name and id
   (the next ones are proposed), the address (the next free on the bus),
   description, serial, firmware, installed on, a meter's grid connection,
   components. A Seplos bus mode is copied only on the same bus. Nothing is
   ever unlocked.

**The measured path** (*It doesn't communicate*): what it is (its type,
**+ Add type…**) · the meters that measure it · Name & save (§5.4).

**Many of the same on one bus** (*Scan the bus, tick the units, add them in
one go*) has two steps, **Many of the same** and **Units** (a model picked
first is proposed for every unit; **Choose a model instead** goes back).
- **Many of the same** is the Connection step — how the bus is reached
  (RS-485 or a Modbus TCP gateway) and the role on it — with *Find the units
  on this bus* in its address question:
  - **Scan this bus** when the gateway is the master: it asks each address,
    reads only (FC3/FC4, and FC43 device identification), one address at a
    time through the bus's own connection, so the devices on it keep reading
    in between. **Addresses** 1–32 by default, up to 1–247; a silent address
    costs half a second. A scan is refused on a bus any device listens on.
    When armed rules read or drive a device on the bus, it asks first
    (*Slow down a bus that armed rules depend on?* — **Scan anyway**). Where
    nobody can say who else holds the port (a converter), it asks before it
    opens a connection (**Open it and scan**).
  - **Listen for addresses** when the gateway only listens: it joins the
    bus's listener for up to **Listen for (s)** of the read preview budget,
    lists the addresses heard, what the master asks them and how often, and
    transmits nothing. Seplos packs are never scanned with questions: listen
    while the master pack polls, or type each pack's DIP-switch address.
  - Each row: the unit, what it says it is, the suggested model, and
    *already: <device>* when a device of this gateway has that address (not
    asked). Tick the units (**Tick every free unit**), then **Add N
    selected**.
- **Units**: one row per unit — name, id (`<model>-u<unit>`, made unique,
  fixed after creation) and model — and one block *For every unit*: **Start
  reading now**, **Home Assistant discovery**, the **InfluxDB bucket**.
  **Create N devices** first checks every row with the gateway (a dry run);
  if one is refused, nothing is created and the row says why. Then the
  devices are created one by one, each row with its status (*creating…*,
  *created*, *failed*); a failed row keeps its reason, a created row is
  never sent again. Each is created write-locked.

**Changing it later:** on the device's page, ⋯ → **Edit connection…** (or
**E**) opens the same Connection step as the Edit device dialog's
*Connection* section, saved with the dialog's one **Save** (§4); *Setup*
shows it read-only. A Modbus device can move between Modbus TCP, UDP, RTU,
ASCII, over the network and listen-only, because its register map reads by
address either way; its id, topics and history stay. HTTP and MQTT maps read
by path, so going to or from them needs a new device. Save sends only what
you changed. **Preview** (the page's header, operator and up) reads the
device once through its own connection, as the Check step does; the Edit
dialog's Connection section has **Preview** too, for the connection as
edited, before Save — nothing is stored.

After creation the device polls immediately: curated templates auto-select
their recommended register subset (the Janitza map selects 58 of 4,126); an
uncurated template with more than 300 registers selects none, to avoid
flooding MQTT/InfluxDB with thousands of series in one click.

**A fresh install starts with no device**: the first-run offer opens **Add
Device**. An install from before 3.96 keeps its original meter as device #1
(the *primary*), with its routing identity locked — topics, bucket, tags and
HA entities stay byte-identical.

**A new device is write-locked.** Every device created — from Add Device,
the API, an MQTT announcement adopted, a new installation — is stored with
`write_locked: true`, whatever the request says. Nothing is written to it
(raw writes, commands, a model's setup writes) until an administrator
chooses ⋯ → **Unlock writes…** and confirms. **Lock writes** takes effect at
once. The device's header says *writes locked* / *writes allowed*. The
gateway-wide switch (Settings → Security → *Modbus writes*) must be on as
well (§14).

**Deleting a device** (⋯ → **Delete…**, administrator) is refused while
anything uses it — a rule that commands or reads it, a sequence step,
another device's calculated field, a device it measures, a virtual meter it
feeds, a template formula that names it. Its page lists them under **Used
by**; change those first, or **Disable** the device instead (every
reference stays intact). The dialog says what goes with it (its components,
its attributes, the bus it leaves). Its polling stops and it leaves the
configuration; its measurement selection stays on disk.

After a delete a toast offers **Undo** for 10 s (Undo takes the keyboard
focus; Esc dismisses the toast). Undo restores the device and reopens the
page it was deleted from. A restore brings the device back as it was except
for what a restore always sets safe, and the toast says it before you click:
a device that was unlocked comes back **write-locked**, command bindings
that were on come back **off**, and its components come back write-locked.
A REST push the device had starts again (the toast names the host).

Later, the ⋯ menu's closing line **Deleted devices: restore…** (on any
device's menu, on the page or the list) opens the **Deleted devices
(restorable)** dialog: every deleted device whose settings were kept, when it
was deleted, how many measurements it had and what it comes back as. A
device that cannot come back as it was says why before you click (*Cannot be
restored as it was: …*, the restore's own checks); fix what it names, or
delete what took its place, then open the list again. **Restore** per row; **Forget**
deletes the kept settings for good (it asks first).

### 5.3 How a unit is shown — the template decides

What the UI shows for a kind of device comes from its template's `display`
block, not from a list in the code: what a unit is called (*Battery pack*),
the columns of its row on the installation page, its values on the fleet,
the installation's headline, which fields are alarms, which dashboard
sections are a **grid** (a pack's cells as tiles, the weak one and the full
one marked, read to the millivolt) or show **only what is active** (34 alarm
flags at zero become *Nothing active*), and which values are **bitmasks**
(*Cell 3, Cell 7* instead of `68`). The block is read live: improve the
template and every unit shows it at once. Write your own in a template
([config-reference.md — `display:`](config-reference.md#display--how-a-unit-of-this-kind-is-shown));
without one, the device's role decides as before.

Labels, units, descriptions, categories and totals, on the other hand, are
**copied** into a unit when it is created. When a template improves them, the
installation page (and the devices list, with a *template update* badge)
says **The template has been updated** — only then. **Review and apply**
(admin) lists every change with its old and new value and how many units it
touches, plus the calculated fields the template gained (tick to add them),
and applies it to all units at once. It carries them
over to the rows the unit already has; your selection, flags, sinks,
thresholds and formulas stay as they are. The button is on the installation
page; a standalone device is refreshed through the API
(`POST /api/devices/{id}/refresh-from-template`).

### 5.4 Electricity measured by other devices — meters with roles

A heat pump, a boiler or a charger often has no meter of its own; a meter on
its supply measures it. A UPS or a converter has one meter on its input and
one on its output. The device's ⋯ → **Meters…** names those meters (its *Setup* lists them), each in a role:

| Role | When | What the device gets |
|---|---|---|
| **Consumption** | the one meter on its supply | `power_electric` (W, always positive) and `energy_electric` (the meter's counter, in its unit) |
| **Input** + **Output** | a meter on each side (a UPS, a charger, a converter) | `power_in`, `power_out` (W), `energy_in`, `energy_out` when the links name a counter, `power_loss` (W), `efficiency_pct` and `load_pct` (%, against the device's rated power, attribute `rating`) |

For each meter you pick the device, its power field and, optionally, its
energy counter; the picker lists only fields measured in W/kW (power) and
Wh/kWh (energy). **Sign**: *auto* reads the power as positive whichever way
the meter is wired; *as is* and *invert* say it explicitly. One meter can
serve several devices; a chain of meters cannot loop back to the device.

The values are computed when the meter reports, so a device with no
communication of its own is still measured. `power_loss`, `efficiency_pct`
and `load_pct` are published only when they can be trusted — both readings
fresh and taken close together, the input steady, the output not above the
input beyond the meters' error, the output above a minimum load. Otherwise
the value is left out (its MQTT topic is cleared) and the device's page says
why. Two settings under the meters adjust that: **Minimum load** (default
100 W) and **Meters’ tolerance** (default 2 %).

They are published and stored with the device like its own values. Its
**Energy** tab counts `energy_electric`, and its template can compute with
them: the Samsung MIM-B19N map derives `cop_estimated =
heat_output_estimated / power_electric`.

**A device with no connection at all** — a UPS without communication, a
load you only meter — is added with **Add Device → It doesn't communicate —
measured by other meters**: it reads nothing itself, and its meters are how it is measured.

A device that measures itself (an inverter, a heat pump with a built-in
meter) needs nothing here. Not available for an installation's units.
API: `GET /api/meter-roles` (the roles and settings), `PUT
/api/devices/{id}/meters` with `{meters: [{role, device, power, energy?,
sign?}], options?}`; `[]` removes every link. The earlier `PUT
/api/devices/{id}/energy-meter` still sets a single consumption meter.

### 5.5 CAN

The gateway reads a CAN bus by **listening**: frames arrive, the template's
signal rows decode them, and the values go to MQTT, InfluxDB, Home
Assistant, the UI and the rules like any other device's. A CAN **device**
never transmits: its driver has no transmit path, and it cannot be
written. The bundled map is `pylontech_can_inverter`, the Pylontech-protocol
link between a battery's BMS and its inverter (Seplos 0x370/0x371 frames
included).

The one thing in the gateway that transmits on CAN is a **Virtual BMS**
(§11e, experimental), and only while it is armed, on a port in *Transmit*
mode. Listen-only stays the default and the safe stance for every port
that only reads.

**What you need.** A CAN interface the gateway process can see — `can0` from
a USB adapter (gs_usb / candleLight) or a HAT (MCP2515), or `vcan0` for
tests — up, at the bus's bitrate, and listen-only for a bus you only read.
Set it up on the host:

```sh
ip link set can0 down && ip link set can0 type can bitrate 500000 listen-only on && ip link set can0 up
```

`listen-only on` makes the controller itself silent (no ACK, no error
frames). The gateway reads the flag from the kernel each time it opens the
interface and shows it (*listen-only* / *not listen-only*, with a warning).
Check it on the host with `ip -details link show can0`.

> **Docker.** In Docker, a container sees the host's CAN interfaces only with host
> networking (Compose: `network_mode: host`; `docker run --network host`). No
> capability is needed to read. Host networking means the container's ports are
> the host's ports: published `ports:` are ignored, and the UI, the virtual
> meters, :502 and OPC UA bind directly on the host — check for port clashes.
> The container stays on the host network for everything else too.

**Settings → CAN** lists the host's CAN interfaces: each one's mode
(*Transmit* / *listen-only*), up/down, bitrate and the devices that read
it, with **Switch to Transmit** / **Switch to Listen-only** (it asks first).
The same change is `POST /api/can-interfaces/{name}` (`mode`, `bitrate`,
`up`; [API.md](API.md)). The gateway only changes an interface when you
ask, and:

- it needs the `CAP_NET_ADMIN` capability, which the container does **not**
  have by default. Grant it on purpose, both parts together:

  ```yaml
  services:
    multi-bus-gateway:
      network_mode: host            # to see can0 at all
      cap_add: [NET_ADMIN]          # lets the process run `ip link set can0 …`
      environment:
        MBG_CAN_NET_ADMIN: "1"      # keep that one capability after the drop to the app user
  ```

  `MBG_CAN_NET_ADMIN=1` makes the entrypoint keep `CAP_NET_ADMIN` (and only
  that) as an ambient capability when it drops root; without it, or
  without `cap_add`, a switch answers *MBG cannot change CAN interfaces —
  it needs CAP_NET_ADMIN* and you set the interface on the host as above.
  `NET_ADMIN` with host networking lets the process change any of the
  host's network interfaces: grant it only where a Virtual BMS needs it.
- switching **to Transmit** needs `security.allow_writes` (a hardware
  write); switching to listen-only or down is never refused for that;
- a port that carries an armed Virtual BMS is refused (disarm it first);
- a new bitrate on a bus that devices read is refused unless confirmed
  (`force: true`): those devices would stop hearing it.

Any change takes the link down and up again (`ip` can only change the mode
and bitrate while it is down), so the readers on that bus miss a moment.

**Adding it.** Add Device → **CAN** port: the host's interfaces are listed
with up/down, bitrate and listen-only. **Listen-only is a hard gate**: an
interface that is down or can transmit cannot be picked, and the step shows
the exact command above to run on the host (or switch it under
Settings → CAN), then **Refresh**. The fields:
*Carrier* (SocketCAN; the serial-bridge carrier is listed, not yet
selectable), *Interface* (default `can0`), *Bitrate* (shown only — set by the
host; 10000–1000000, default 500000), *Stale after (s)* (1–3600; quiet this
long = stale; 30 s when the key is absent). Only templates whose transport is CAN are offered. **Test**
says whether the interface exists, is up and listen-only, and what it heard
in 2 s.

In `config.yaml`:

```yaml
devices:
  - id: bms-can
    template: pylontech_can_inverter
    connection:
      protocol: can
      carrier: socketcan
      channel: can0
      bitrate: 500000        # what the bus runs at — set by the host
      stale_after_s: 5
```

There is no polling: a value's time is when its frame arrived. The interface
may be missing at start, go down or be unplugged: the driver says so once,
retries every 3 s and resumes by itself. The device list, the Overview and
the Status page show the counters: frames, unknown frames and ids, decode
errors, error frames, listen-only. A row wholly past a shorter frame is
absent, not an error. Template rows for CAN: [device-templates.md](device-templates.md).
The full guide, with every counter and the bundled map's frames: [can.md](can.md).

### 5.6 Seplos V2 BMS

Seplos **V2** packs (the 10E / 16S generation) do not speak Modbus on their
RS-485 port; they speak the Seplos V2 ASCII protocol. The gateway reads it
with a driver of its own and lays every answer out as a fixed virtual
register map, which the template `seplos_bms_v2` reads like any map. Seplos
**V3** packs speak Modbus RTU: use `seplos_bms_v3_rtu_tap` ([rtu-serial.md](rtu-serial.md)).

- **Read-only.** The driver only encodes the read commands (telemetry,
  alarms, identity); nothing on a pack can be changed from the gateway.
- **Connection.** Protocol **Seplos V2** on a serial port of this host
  (`seplos_v2`), or through a transparent TCP ↔ RS-485 bridge
  (`seplos_v2-tcp`, its host and port). A Modbus TCP gateway does not work:
  it only forwards Modbus. Packs talk 9600 8N1 by default. The address
  (`unit_id`) is the pack's address, its DIP switch.
- **Role: a choice, never a default.** **Master** (`mode: poll`) only on a
  bus with no other master: a single pack's RS-485 port, or a port where
  nothing else asks. **Listen-only** (`mode: listen`) on a multi-pack bank's
  inter-pack bus, where the master pack already polls the others: two masters
  collide. A new device must say the role (the form pre-selects nothing; the
  API refuses a create or a Test without it); a stored device without one
  reads as poll.
- **Listening never drives the bus.** A listened port is opened with RTS and
  DTR low; one device per pack address (a second is refused, it never
  displaces the first). Values arrive as the master asks them.
- **A parallel bank.** A V2 master pack asks its slaves only for a short
  summary (once a second, 19200 Bd on the inter-pack bus). Read each slave
  with the template `seplos_bms_v2_tap` (Listen-only; saving it as Master is
  refused): cell and temperature extremes, current, pack voltage, remaining
  and full capacity, SOC, and calculated `battery_power`, `cell_delta`,
  `energy_remaining`, `energy_to_full`. The bank as a whole (the master
  included) comes from the battery's CAN link to the inverter (§5.5);
  bank totals across devices are calculated fields that read other devices
  (§7).

```yaml
devices:
  - id: bms-pack-1
    template: seplos_bms_v2
    connection:
      protocol: seplos_v2          # or seplos_v2-tcp with host + port
      serial_port: /dev/ttyBMS     # mapped into the container
      baudrate: 9600
      unit_id: 1                   # the pack's address (DIP switch)
      mode: listen                 # poll | listen — required for a new device
```

> The V2 telemetry, alarm and identity decode follows the published V2.0
> protocol and is not yet verified on hardware; each row of the bundled
> templates says whether it was checked. Verify against your pack before
> relying on a value.

The full guide — the protocol, the virtual register map, the modes, the
wiring and the inter-pack tap: [seplos-v2.md](seplos-v2.md).

### 5.7 Is it wired right? — the installation check

**Assets → Installation check** holds the values the gateway already has against each other. It asks no device anything and
changes nothing. Open it when a meter is new, **under load**: once at noon, once in the evening.

| What it holds together | What it finds |
|---|---|
| phase voltages, and the voltages between phases | a fuse of a voltage input, two inputs on one phase, a loose neutral |
| power against voltage × current, on each phase | more power than possible: a wrong scale or transformer ratio. Little power for much current, from 5 A up: a clamp on another phase than its voltage |
| the signs of the three phases (meters) | a clamp put on the wrong way round |
| the total against its phases | a wrong register or scale |
| the energy counters against the power, over the last 24 hours: meters, and inverters without a battery (needs InfluxDB) | import and export changed over, Wh taken for kWh, a counter that stands still |
| solar + grid − battery (as set on the dashboard) | a wrong sign, a meter missing or counted twice |

*Something is wrong* cannot be so on a healthy installation. *To look at* may be right: each line says when. *Fits* was
checked at this moment, not for ever. What it cannot see: a clamp on the wrong phase when nothing runs, and a scale that
is wrong in the same way for voltage, power and energy; for that, compare one value with the meter's own display.

### 5.8 The grid operator's order — DRM

The grid operator's equipment has a few outputs, usually four, that close one at a time. Instead of wiring them to every
inverter, wire them to **one** board with optically isolated inputs that the gateway reads: a KinCony KC868 (ESP32), flashed from the [ESP nodes](#11b-esp-nodes--a-separate-service) page, or a
Waveshare Modbus RTU Relay (D) over RS485. **Assets → DRM** says what each contact means; without such a board the page only says what to add.

1. The meter at the grid connection has its **largest export allowed**: the meter's page, *Attributes*, *Grid connection*. Every percent is of that number; the page shows what it comes to in kW, and follows when you change it.
2. **Add input** for each contact: the board, the input, and what it asks. Only boards with digital inputs are offered, and only those inputs, not relays or the values of an inverter.
   A board with a template of your own shows its inputs when they are in the category `inputs` and have two states, 0 and 1.

| It asks | Export allowed |
|---|---|
| *Reduce the export by* 25 % | 75 % of your connection limit |
| *Export at most* 25 % | 25 % of your connection limit |
| *Stop the plant* | the inverters go to zero, until you end it on the page |
| *Leave the grid* | the same, and half a minute later the contactor opens |

3. **Create the export rule**, watch it in shadow, then arm it. It keeps the connection limit when nothing is asked and the
   order when something is, with or without a battery. The two stops need [a rule each](rules.md#316-one-order-for-the-whole-plant-drm).

You can set up to 256 inputs: two receivers with four contacts give eight steps. When several are active, the smallest
limit holds. On a simulated plant the way from full power to a quarter took about two minutes. If the board goes silent or the gateway restarts, the last order stands, and an alert says so after two minutes.
If the **meter** goes silent during an order, the rule takes the inverters down to zero and an alarm says so; without an order they stay as they are.
While an input was never read, the page says that the order is *not known* and the rule does not raise the inverters.

**When you save,** the page asks first if the contacts, as they are now, would stop the plant or change the limit at once, or if somebody else changed the inputs since you opened it.

**While a stop stands,** a notice stays at the top of every page, for everybody and on a standby gateway too: which inputs asked, since when, and a link to
this page. An operator ends it there or here, once the contacts are released. The question names who asked and since when; if another stop came meanwhile, that one is not ended, it is asked about anew. It also counts on the dashboard, in Status and in the alarms, where
*Acknowledge* does not remove it. If the gateway stops answering, the notice stays and says how old it is. An order that only limits the export is one quiet line on the dashboard and in Status.

**If no armed rule carries out a stop, a disconnect or the limit that you set up,** this page says so before an order comes; while a stop stands the notice
says that nothing stops the plant, and to stop it by hand. A rule in shadow or switched off does not count. An input that disconnects needs both: a rule that stops the inverters and one that opens the contactor.
A rule counts when it reads `drm.stop`, `drm.disconnect` or the limit. The page lists those rules with what each writes to; only a test shows that every inverter obeys.

**This is not an emergency stop.** That one is a wired button that opens the contactor with no program between them.

---

## 5b. Installations — one datalogger, many units

A PV plant is one site behind one master device — a Fronius DataManager, a
Deye/Huawei logger, an RS-485 multi-drop bridge — fronting several
inverters, the meter at its grid connection, sometimes a battery. An
**installation** (the `endpoints:` block) declares that once: **groups** of
units (inverters, grid meter, site totals…), each read through one or more
ordered **sources** (Modbus TCP and/or a Solar-API-style HTTP call). Every
unit becomes an ordinary device with its own identity, history and Home
Assistant entry; you get per-source failover, group totals that never add
inverters to a meter, one write lock, and a page that reads top to bottom:
*is it producing — is every unit fine — how it is read — where it publishes*.

### 5b.1 Add one from the UI (the wizard)

Devices → **Add Installation**. Four steps; nothing is created before
*Create installation* on the last one. It makes new devices for what the
datalogger holds; devices you already have cannot be put in an installation
from the interface.

1. **Installation** — name (the id follows it, fixed after creation), **how
   the datalogger is reached** (*Solar API*, *Modbus TCP*, or *Both* —
   recommended: the fast one owns the fields it offers, Modbus fills in the
   rest), its address, and **Publishes under** (the topic root: `pv` →
   `pv/inverters/1/…`). **Test** probes what you ticked; with the Solar API
   the test *is* the discovery.
2. **What it holds** — what the datalogger reported, as ticks: *Inverters*,
   *Site totals* (generation · load · grid · autonomy), *Grid meter*
   (unticked on purpose: grid data is better read straight from the meter).
   *Add a group by hand* if the datalogger did not answer.
3. **How it is read** — labelled intervals per way (Solar API: power,
   voltages, currents every 2 s, counters every 30 s; Modbus: the complete
   reading every 20 s, counters and static data every 120 s), the measured
   floor when the datalogger is slow, and — with both ways — how long the
   Solar API stays authoritative before Modbus takes its fields back (30 s).
4. **Review** — groups, units, sources in precedence order, the real topics
   and the device ids that will be created.

Refused before anything is created: a malformed id, a group without units
or template, a group nothing can read, and a unit id claimed by two groups
(one address on the wire, two devices racing it).

### 5b.2 The same thing in `config.yaml`

```yaml
endpoints:
  - id: pv
    name: Fronius PV
    enabled: true
    mqtt:
      topic_prefix: pv/units/${unit_id}            # per-unit default; a group may override
      aggregate_prefix: pv/${group_id}/summary     # group totals (default mbg/endpoints/<id>/…)
    influxdb: { bucket: pv, device_tag: "${device_id}" }
    groups:
      - id: inverters
        role: inverter
        units: [1, 2, 3, 4]                        # devices pv-u1 … pv-u4
        mqtt: { topic_prefix: pv/inverters/${unit_id} }
        sources:                                   # ORDER IS PRECEDENCE
          - id: solar_api
            protocol: http
            url: "http://192.168.1.50/solar_api/v1/GetInverterRealtimeData.cgi?Scope=Device&DeviceId=${unit_id}&DataCollection=CommonInverterData"
            template: fronius_solar_api_inverter
            timeout: 5
            poll_groups: { realtime: { interval: 2 }, normal: { interval: 30 } }
            stale_after_s: 30                      # silent for 30 s → Modbus takes its fields
          - id: sunspec
            protocol: tcp
            host: 192.168.1.50
            port: 502
            timeout: 3
            template: fronius_sunspec_inverter
            poll_groups: { normal: { interval: 20 }, slow: { interval: 120 } }
            stale_after_s: 0                       # never yields — right for counters
        commands: [{ name: power_limit }, { name: restore }]   # §14b
      - id: grid                                 # another kind of unit: own template, own total
        role: meter
        units: [{ unit_id: 240, id: pv-meter-240, name: Grid meter }]
        sources: [{ id: sunspec, protocol: tcp, host: 192.168.1.50, port: 502,
                    template: fronius_sunspec_meter, poll_groups: { normal: { interval: 5 } } }]
    write_locked: false                            # one installation, one lock — every unit
```

`${unit_id}`, `${endpoint_id}` and `${device_id}` substitute per unit in
topic prefix, bucket, tag, name **and** connection (`url`, `host`). An
installation with no `groups:` is one implicit group holding its flat `units:` /
`sources:` / `connection:`, so older entries keep working unchanged. Every
field: [config-reference.md](config-reference.md).

### 5b.3 What you get

- **Devices**: one per unit (`<id>-u<unit>`; the wizard names site units
  `<id>-site`, discovered meters `<id>-meter-<unit>`), each with its own
  socket, per-source register selection, bucket and HA device, managed
  *through* the installation — device create/edit/delete refuses their ids.
- **The installation page**: status and census; *producing now / today /
  autonomy / self-consumption* (from the site group, else the inverters'
  sum, dashes otherwise); **Read via** — every source with protocol,
  interval, latency and failure rate over the last five minutes; then **one
  card per group**: its unit table (health as a word, last read, each
  source's verdict per unit), its total and topic, and the sources table
  with arrows, because **order is precedence**: the first source offering a
  field supplies it, a later one fills in only after the earlier has been
  silent past its *stale after*. **Test units** asks every unit over every
  source; units, sources and topics are edited on the group cards.
- **A unit's page**: its one line says how it is read (*read via sunspec (Modbus TCP
  5 s) + solarapi (HTTP 10 s)*); ⋯ → **Rename…** shows **Read via** and its name; **Measurements** shows a
  source picker when the unit is read more than one way (each source has
  its own map and ticks); **Commands** (§14b). A unit read two ways is `ok`
  only while every source is: one source down → `degraded` (*"read fine
  over HTTP, Modbus side down"*), none left → `down`, nothing selected →
  `idle`; transitions are events (`source_down` / `source_ok`) in its Logs.
- **Topics**: unit values under the unit's prefix plus the liveness leaves
  every device has (`availability`, `runtime/status`, `runtime/last_seen`,
  `runtime/read_errors`). **Group totals** every 10 s on the group's totals
  topic (default `mbg/endpoints/<id>/…`, later groups
  `mbg/endpoints/<id>/<group>/…`, or your `aggregate_prefix`): powers and
  currents summed, voltages/frequency/temperatures averaged, energy
  counters summed from *last-known* values and published only when every
  enabled unit has one, plus `units_online`, `units_total` and `status`
  (`online` / `partial` / `offline`) on **every** cycle. A group of one unit
  publishes no total. The same totals land in InfluxDB tagged
  `device=<installation id>, aggregate=endpoint`. `GET /api/endpoints/{id}`
  returns configuration and live state in one object.

### 5b.4 Safety notes

- **Routing identity is fixed after creation** (topic prefix, bucket, device
  tag) — changing it would orphan history and HA entities (the static tags,
  totals and extra outputs of §5b.5 stay editable); a unit's hand-written
  id survives regrouping for the same reason. **Write lock, HTTP output and
  REST push are declared once** and apply to every unit; writes go to the
  first source that can perform them — a Solar API source is read-only.
- **Edits do not punch holes in acquisition**: a settings-only edit (name,
  totals toggle, a unit's display name) keeps every poller running; a change
  to how units are read restarts only the units it changes. A disabled group
  stays visible and editable; it simply stops polling.
- **Stale data never becomes a value.** A field nobody offers is absent (at
  night the DataManager *omits* `PAC`/`UAC`… rather than sending zero; the
  template refuses to fabricate one); a stalled unit drops out of a power
  total but never out of an energy counter, so totals never walk backwards.
- **Gateway restart**: units come back from `config.yaml` with their saved
  selections and poll at once; retained topics hold the last values until
  then — gate consumers on `availability`, not on a value (§18c).
  **Datalogger reboot / night sleep**: sources go `down`, units `down`, the
  group `offline` (published even when nothing is fresh); on return the
  first source to answer takes its fields back in precedence order.
- **Deleting** keeps the units' register files on disk and is refused while
  anything uses the installation or one of its units (a rule, a virtual
  meter, a formula — listed under **Used by**); disable it instead. **The datalogger is shared and
  slow**: units on one `host:port` are serialized (`serialize_endpoint`),
  `endpoint_min_gap_s` adds breathing room, `max_connections` is a
  measurement (`scripts/calibrate_endpoint.py`); a missed turn is a
  `bus_busy` event, not a device failure.

### 5b.5 Your own totals, tags and InfluxDB outputs

How the totals are made and where they are written is yours to decide, on
the installation page — nothing about it is fixed in code:

- **How the totals are made** lists every total with its operation and the
  unit fields it is built from, marked *template* or *yours*. Edit one to
  change what feeds it (a battery bank's max temperature over the cell
  sensors *and* the ambient one), or **Add total** for a new one (`sum`,
  `avg`, `min`, `max`, `spread` over any fields the units carry, or `mode` —
  the majority value, text included). A total of
  yours replaces the template's total of the same name; **Back to the
  template** drops your version.
- **InfluxDB — tags on every unit's points**: static tags such as
  `battery_id = ${unit_id}`, substituted per unit and written on raw and
  calculated points. A tag is part of a series' identity — changing it
  starts a new series.
- **The totals are also written to**: extra InfluxDB outputs — a
  measurement, a bucket (empty = the installation's), when to write
  (on change or every cycle), static tags, and a field map
  *name ← total × scale*. This is how a dashboard or a report that reads a
  measurement of its own keeps working when the device behind it changes
  (e.g. `total_power ← pack_total_power`, `energy_remaining ←
  pack_energy_remaining × 0.001` for kWh).

Saving an output never restarts a unit; changing tags does. An edit to
how a group reads (a source's address, its interval) restarts only that
group's units — the other units of the installation keep reading — and the
save says which ones it restarted. Saving an installation unchanged
changes nothing. A malformed entry is refused with the field named. The same three live in
`config.yaml` (`totals:`, `influxdb.tags`, `influxdb.outputs` —
[config-reference.md](config-reference.md)).

### 5b.6 Troubleshooting

| Symptom | Check |
|---------|-------|
| The wizard refuses a group | no units, no template, or no way to be read — tick a way in step 1; or the same unit id sits in two groups |
| A Solar API source answers but the unit reads nothing | a hand-typed URL with a wrong query still returns 200 OK with an empty body — use the preset call (`…&DeviceId=${unit_id}&DataCollection=CommonInverterData`) |
| Units flap `ok ↔ degraded` all day | intervals too fast for the datalogger: Solar API ≥ 5 s per unit, SunSpec `normal` 20–60 s; the *failed (5 min)* column says which source |
| Modbus latency climbs, then reads fail in bursts | the datalogger collapses above ~26 transactions a minute: slow the Modbus groups, set `endpoint_min_gap_s` (0.3 s), read the fast fields over HTTP |
| `units_online` < `units_total` at night | expected: sleeping inverters are `down`; counters keep their last-known value, the total says `partial` / `offline` |
| A total never appears | the group has one unit (no total by design), or an energy counter is missing on one enabled unit — the sum is withheld rather than published short |
| A unit has no *Edit connection…* | correct: its connection lives on its sources — use ⋯ → *Rename…* (Read via) and the group card's source editor |

---

## 5c. Asset attributes — what the equipment is

Facts no measurement carries, for the systems that read the gateway (an EMS,
an HMI, a SCADA):
- **where the site is**: Settings → **Site**;
- **a meter is the grid connection** with its import and export limits: the
  device's ⋯ → **About (attributes)…** (shown in its *Setup*);
- **an inverter's PV inputs**: panels, kWp, facing, tilt, one row per
  orientation;
- **a battery's usable energy and limits**;
- **an inverter's rating**.

You press **+** and pick from the gateway's catalog; nothing is required.
Coordinates are shown coarse to anyone but an admin, and are left out of a
sanitised backup. An EMS can set them all through the API with an admin
service token. Full guide: [attributes.md](attributes.md).

**Identity.** Every device and installation also has an *identity*
category: **description** (up to 500 characters), **where it is** (where it
is mounted), **labels** (up to 16 short slugs, for filters and Find),
**manufacturer**, **model**, **serial number**, **firmware** and **installed
on** (a date). Add Device's *Name & save* asks them (the nameplate pre-filled
from what the Check read); later they are in the Edit device dialog's
*Identity* section, saved with its one **Save**. They are published in the
device's `meta` under `attributes.identity`. Two of them follow the privacy
choices on Settings → **Site** → *Privacy*: *where it is* is not published
while the coordinates choice is off, and the serial number goes out only with **Publish serial
numbers** on (off by default; it is always shown to signed-in users, and in
the audit log and the backup diff).

**Device types.** A device has a **type**, from one catalog for every list,
filter and menu. The built-in kinds — meter, inverter, battery, site, heat
pump, drive, UPS, charger, sensor, converter, other — carry behaviour (site
totals, meter-only devices, dashboards). Add your own under **Templates →
Device types** → **Add type**: an id (fixed later), its name in English and
Romanian, an icon, and what it **behaves like** (one of the built-in kinds:
what it counts as for site totals and on MQTT). **+ Add type…** wherever a
type is picked creates one in place. A type still used by a device, a
restorable deleted device, a template or an installation group cannot be
deleted (it names them). A template may list the types of your own it suits
(template editor: *Also suits these types*). The type is set in Add Device
and in the Edit device dialog (⋯ → **Type: <type>…**); the device list
filters by type and by label. A device stored with `kind:` keeps it as its
type, and the `kind` it publishes is unchanged.

---

## 6. Registers, poll groups & thresholds

The device workspace → **Measurements**:

- **All available** — the catalog from the device's template (browse/search;
  4,126 entries for the Janitza). Add a **custom register** by hand if the
  map misses one.
- **Selected** — what is actually polled. Per register: poll group, data
  type, scale (engineering value = raw ÷ scale), register type
  (holding FC3 / input FC4 / coil FC1 / discrete FC2), MQTT topic,
  InfluxDB measurement + tags, dashboard widget, and **thresholds**.

**Poll groups** (`realtime` / `normal` / `slow` by default) each poll at
their own interval — editable per device from 0.05 s to 24 h, applied live.
Registers in one group are merged into batch reads bridging gaps up to
`max_gap` (default 10); strict slaves that reject merged blocks with
*illegal data address* should set `max_gap: 0`.

**Thresholds** color-code a value (warningLow/High, dangerLow/High) on the
dashboard and gauges. They are per register — and the same limits can also
fire **alerts** on crossings: enable the built-in threshold engine
(`alerts.signals.threshold`, see §12).

Saving the selection hot-reloads only that device's pollers.

### 6.1 Canonical field names

So automations, dashboards and predictions stay predictable, a register's
**name** is drawn from a shared dictionary — the same physical quantity is named
the same on every device (`voltage_l1_n` everywhere, not `ull_0` on one meter
and `v_l1` on another). The name becomes the MQTT topic leaf, the InfluxDB
field, and the `name` tag; the MQTT topic is hierarchical (`voltage/l1_n`) while
the InfluxDB field is the flat canonical name. The full list is in
[`docs/canonical-fields.md`](canonical-fields.md) (56 fields). Convention:
`<quantity>_<position>` — `voltage_l1_n`, `current_l2`, `power_active_total`,
`energy_active_import`, `frequency`, …

- **In the register editor**, the *Name* field autocompletes from the
  dictionary, flags a non-canonical name with a "did you mean …?" hint, and
  auto-fills the MQTT topic, the InfluxDB measurement, the **unit** and the
  **category** when the name is canonical — each only while it is empty or
  still what the dictionary put there; what you typed stays.
- **In the template editor** (Templates → *New template* / *Edit*), each row's name
  is checked live, a "**N/M canonical**" summary is shown, and **Auto-canonicalize**
  infers canonical names for a cryptic imported map from each row's label/unit.
  It is deliberately conservative — anything it isn't sure about is left amber
  for you to set, never renamed to the wrong thing. Review the grid, then Save.
  Picking a canonical name (by hand or by Auto-canonicalize) fills the row's
  empty **Unit** from the dictionary (`voltage_l1_n` → V) and, on a row you
  just added, its **Category** (`voltage`); a unit or category you typed is
  never overwritten. An existing row keeps its category: the category is
  where the row's history is stored in InfluxDB, and renaming a row must
  not move it.
- A template promises canonical names with `"canonical": true`; non-canonical or
  duplicate names then show as a warning in the Template manager.

**The unit is part of the contract.** Each canonical field carries a
canonical unit (see the Unit column in
[`canonical-fields.md`](canonical-fields.md)); energy is the base **Wh
family** (Wh/varh/VAh). A meter whose native map is kWh converts in its
selection **scale** (`scale/1000`) — the value it publishes must already be
the canonical unit, or every cross-device dashboard, vmeter binding and
failover twin inherits a silent ×1000 error. Two guards enforce this:

- **In the template editor**, the *Unit* cell shows the canonical unit as a
  tooltip for canonical names and turns **amber live** when the typed unit
  differs, with the fix spelled out (adjust the scale, or rename the row).
  A **→ Wh** button beside it sets the canonical unit in one click — once
  the scale really delivers it (a native kWh needs `scale/1000` first).
- **At save time**, selecting a canonical name with a mismatched unit logs
  a warning (the save still goes through — the warning is the tripwire).

Vendor reference maps (e.g. the Janitza UMG512) predate this and keep their
native names — the scheme applies to the templates you build/import.

### 6.2 Polling & decode hygiene (opt-in)

Everything here is **off by default** — enable it globally, per device or per
register when the hardware needs it.

- **Startup jitter** — `polling.startup_jitter_s` (global default) or
  `startup_jitter_s` under a device's `connection:`. Each poll group waits a
  random delay in `[0, min(interval, jitter)]` before its **first** read, so
  several devices/groups don't fire in lock-step and hammer a shared transport
  (notably an RTU-over-network serial bridge) at boot. `0` = off.
- **Illegal-register skip-list** — `illegal_registers` under a device's
  `connection:`: addresses the slave answers with *illegal data address*
  (exception 02). Merged batch reads never bridge across one, and a selected
  register sitting on one is skipped — the fix for a hole *inside* a
  contiguous run, which `max_gap: 0` can't solve. Decimal or `0x…`.
- **All-zero frame gate** — `drop_all_zero: true` on a device: a sleepy device
  (an inverter at night) can answer with an ALL-ZERO frame instead of an
  error; published as-is that reads as real 0 V / 0 W. With the gate on, a
  poll group whose numeric values are all exactly zero (and there are ≥2 of
  them) is dropped and the cache keeps the last-good values until the device
  wakes.

```yaml
polling:
  startup_jitter_s: 2          # global default for all devices
devices:
  - id: inverter
    connection:
      host: 192.168.1.60
      startup_jitter_s: 5      # per-device override
      illegal_registers: [0x2100, 505]
      drop_all_zero: true      # sleeps at night
```

- **Per-register decode options** (register/template editor or template JSON):

| Key | Effect |
|---|---|
| `offset` | engineering value = `raw / scale + offset` — zero-point / unit shifts (e.g. Kelvin×10 → °C with `scale: 10, offset: -273.15`); skipped for enum/bitfield rows |
| `nan` | not-available sentinel: `true` = the data type's SunSpec value (`0x8000`/`0xFFFF`…), or an explicit raw value / list. A match reads as *missing*, never a garbage number (−32768 °C). Float NaN/Inf is always dropped |
| `monotonic: true` | cumulative counters (Wh/kWh/varh): an implausible step in **either direction** is dropped (the cache holds last-good) — a downward glitch, but also an upward jump >50% above the baseline (a corrupted high word would otherwise inject phantom GWh). A genuine sustained reset is adopted only after coherent confirming reads (within 5% of each other) and logs a WARNING with the new baseline |
| `enum` / `bits` (+ `mask`/`shift`) | decode a raw status word to text — `enum: {7: "Fault"}` (unmapped → `unknown (n)`), `bits: {0: "overvoltage"}` joins set-bit names; built visually via the **Decode states** button in the template editor. Bundled maps use it for identity registers too (e.g. the EM24 detection code 1651, the Fronius 65A model id 731) |

These options apply **identically on every transport** — Modbus, HTTP/JSON
and MQTT-in sources all run the same wire→value pipeline (sentinel →
enum/bits → scale+offset → monotonic), so an energy counter fed over MQTT
(Shelly, Zigbee2MQTT…) gets the same rollover protection as a Modbus one.
When a value is dropped, the reason is one of three visible stages:
`sentinel` (declared not-available), `decode_failed` (unmappable status,
edge-logged once) or `filter_drop` (monotonic rejection, debug-logged).

---

## 7. Calculated registers

Device workspace → **Calculated**: derive new measurements by formula from
live values. Examples:

| Goal | Expression |
|---|---|
| Power factor | `_G_P_SUM3 / _G_S_SUM3` |
| Phase sum | `p_l1 + p_l2 + p_l3` |
| Unit conversion | `energy_wh / 1000` |
| Current imbalance % | `(max(i1,i2,i3) - avg(i1,i2,i3)) / avg(i1,i2,i3) * 100` |
| Average power from an energy counter | `(E - prev(E)) / dt * 3600` |
| Cross-device | `grid.p_total + pv.p_total` (ids with hyphens work: `samsung-dvm.x`) |
| A meter, else an estimate | `first(power_electric, power_electric_estimated)` |
| Inverters answering | `count_fresh(pv-u1.power_active_total, pv-u2.power_active_total)` |
| How old a value is | `age(house_load)` (seconds, from its oldest input) |
| A value only when its inputs are fresh | `(a + b) if count_fresh(a, b) == 2 else absent()` |
| A step function | `steps(soc, 0, 15, 30, 25, 50, 40, 75, 60, 100)` |
| Smoothed (5-minute time constant) | `ema(house_load, 300)` |
| A threshold that does not flap | `hysteresis(ruuvi-cabinet.ambient_temp, 35, 40)` |
| An installation's total | `battery-bank.pack_average_soc` |

- The builder offers clickable measurement chips, a **function palette**
  that lists every function with its signature, a **live preview**, and
  presets — you can save your own formulas as reusable presets. The
  functions, by family:
  - arithmetic — `min max avg abs round sqrt pow floor ceil clamp popcount`,
    `pi e`, comparisons, `a if cond else b`;
  - values that may be missing — `first fresh count_fresh age absent`;
  - states decoded to text — `state_is(x, "State")`;
  - change over time — `prev dt ema hysteresis steps`;
  - the place and the clock — `sun_elevation sun_azimuth is_day`,
    `hour minute weekday day month between`;
  - what the gateway knows — `attr` (§5c) and an installation's totals by
    its id.
- `first(a, b, …)` takes the first argument that has a value — a meter
  when one is linked, an estimate otherwise; it is skipped only if none has.
- `fresh(x)`, `count_fresh(…)`, `age(x)`, `absent()` and `steps(…)` are
  explained, with examples, in
  [templates-advanced.md](templates-advanced.md#calculated-fields). A
  formula that skips a stale input with them is not marked old by it.
- A formula holds plain ASCII. A character from a copy/paste (`−`, a
  no-break space, curly quotes, an invisible character, a look-alike letter)
  is named under the field and refused on save, with what to type instead.
- `prev(x)` and `dt` make rate calculations possible; a stateful formula
  cannot be previewed one-shot (the UI says so) — it produces values from
  the second evaluation on.
- Expressions are validated against a safe whitelist before saving; at
  runtime a missing input skips that round (no partial or fabricated
  values), and an error can never kill the poller.
- A calculated value flows to **every** output (MQTT, InfluxDB, virtual
  meters, feeds) and shows up in Monitor/History like any measurement. Its
  poll group decides how often it recomputes.

---

## 8. MQTT & Home Assistant

Settings → **MQTT**: broker, port, credentials, QoS, retain, and TLS
(port 8883; CA certificate to verify the broker, optional client cert+key
for mutual TLS — put the files under `config/` and reference their
in-container paths; "skip verification" is for testing only).

- **Topics**: `<device prefix>/<register topic or derived name>`. Device #1
  keeps its historical prefix; new devices take `mqtt.default_topic_pattern`
  (empty = the identity scope's default, below); installation units use
  their group's prefix (§5b). A device's prefix is fixed once it is created,
  and a prefix that equals, sits inside or holds another device's,
  component's, installation's or the gateway's own is refused.
- **Gateway identity** (Settings → General → *Gateway identity*): the
  **Gateway id** (lowercase letters, digits and `-`, 2–32) and **How new
  devices are named**. *Per gateway* (`identity_scope: gateway`, a fresh
  install, with a generated id `mbg-xxxxxx`): topic `mbg/<gateway>/devices/<device>`,
  bucket `<gateway>-<device>`, Home Assistant ids `mbg_<gateway>_dev_<device>_…`
  — so two gateways can share one broker and one InfluxDB. *As before*
  (`legacy`, every install from before 3.97): `mbg/devices/<device>`,
  bucket `<device>`. `{gateway}` may be used in both default patterns.
  Either choice names **new devices only**: an existing device keeps its
  topic, bucket and Home Assistant entities (each device stores its HA node,
  `mqtt.ha_node`). A snapshot restore or a backup import keeps this
  gateway's id and scope.
- **Publish mode**: `changed` (default — only values that changed publish;
  the change cache confirms only after a successful publish, so a broker
  outage loses nothing) or `all` (every reading).
- **Heartbeat** — `mqtt.heartbeat_interval` (seconds, `0` = off, default): in
  `changed` mode, force a republish of an *unchanged* value after N seconds,
  so a steady reading keeps a fresh timestamp and Home Assistant doesn't grey
  the entity out during long steady states.
- **Availability**: a Last-Will marks `<prefix>/status` = `offline` if the
  gateway dies; `online` is retained on connect. **Every device publishes a
  retained availability topic, the primary included**, and the availability
  cache is cleared on reconnect so it is always re-asserted — a consumer
  never has to guess from silence. It is confirmed only after a successful
  publish, so a broker hiccup can't leave a stale `online` behind.
- **Retained commands are never obeyed** — a retained MQTT message sitting
  on a *command* topic (a stray `mosquitto_pub -r`, an HA `retain: true`)
  would otherwise re-actuate hardware on **every** reconnect. Retained
  deliveries on command topics are dropped and the retained copy is cleared
  at subscribe.
- **Home Assistant discovery**: on by default. Each device becomes an HA
  device with its selected registers as sensors (`unique_id`
  `mbg_dev_<device>_<addr>_<name>` for non-primary devices, or
  `mbg_<gateway>_dev_…` under the per-gateway scope), with sensible
  device/state classes from the units, plus a per-device **connectivity
  `binary_sensor`** (availability). Registers the template marks writable
  become HA **`number`/`select` entities** (bounds from the template,
  double-gated by `mqtt.allow_write_entities` + `security.allow_writes` —
  see §14); the write-aware discovery is registered at boot, so control
  survives a restart. Virtual meters publish their own diagnostic entities
  (serving state, request rate, errors, freshness…). Discovery is published
  for a device only while its MQTT output is on: turning MQTT or discovery
  off takes its entities back, once. Deleting a device clears its retained
  discovery so HA drops the entities.
- **Topic-prefix migrations** — `mqtt.compat_aliases` dual-publishes old
  topic names alongside the new ones so consumers can be flipped without a
  gap (see [config-reference.md](config-reference.md)); remove the aliases
  once every consumer has moved.

**Pitfall:** with `retain: true` (default) a consumer that subscribes late
still sees the last value — but after a broker restart without persistence,
values reappear only as they next publish; the gateway clears its change
cache on every reconnect and republishes the full state for exactly this
reason.

---

## 9. InfluxDB & Grafana

Settings → **InfluxDB**: URL, token, org, bucket. Per-device buckets are
auto-created and keep every point for **365 days** (*Keep every point for*);
older history stays as one row every 5 minutes. The list below the settings
says it for each bucket and changes those made earlier; details in
[operations.md](operations.md#the-history-and-the-other-volumes). Per-register measurement/tags are set in
the Measurements tab. Point Grafana at the same bucket. Both ship in the
default compose stack — InfluxDB self-configures on first boot and Grafana
listens on `:3000` (see §2); this page is only about wiring the gateway to
them (or to your own instances).

**Heartbeat.** In `changed` mode a value is written only when it changes; a
steady one would then leave a state timeline or a "last value" panel empty
for hours. **Rewrite an unchanged value every (s)** (`influxdb.heartbeat_interval`)
writes it again once it has not been written for that long: an ordinary
point with the reading's own timestamp, written on the next reading — a
device that stops reading stops writing. Whole seconds 0–86400; `0` turns it
off; `write_interval` stays the minimum gap; `all` mode is unchanged. A
`config.yaml` without the key gets `heartbeat_interval: 600` written into it
on its first load (one INFO line; like any save from the UI, that rewrite
drops the file's comments). A device, an installation or a group may set its
own (its Outputs → InfluxDB, which shows *gateway: N s* beside an empty
field); an installation's totals use the installation's value, else the
gateway's.

**Data guarantees.** Every point is stamped with the *read* time, not the
flush time. If InfluxDB becomes unreachable, points go to a
**store-and-forward buffer** (default **120 minutes / 200,000 points**,
~40 MB bounded — tune `influxdb.buffer_minutes` / `buffer_max_points`) and
are replayed with their original timestamps on reconnect, idempotently. The
window is **data-relative** (measured from the newest buffered point, not
the wall clock), so a delayed restart never throws a valid snapshot away.
With `influxdb.buffer_persist: true` (default) the buffer also survives a
restart during the outage (`config/influx_buffer.jsonl`). Batches the client
gives up on after its ~5 min of internal retries are recovered into the same
buffer. **Authentication failures are detected explicitly**: a 401/403/404
(rotated token, deleted bucket) sets an `influx_auth_failed` flag, raises an
operator alert and re-buffers instead of dropping — only genuinely
malformed points (400/422) are ever discarded, and `writes_confirmed` /
`last_confirm_age_s` prove data is actually landing (the old failure mode
was `connected: true` with 100 % loss). Outages longer than the window drop
the oldest points; for the Janitza's voltages the meter's onboard recording
can backfill those via `python -m multibus.vendors.backfill` — the backfill derives
its point schema (tags, fields, measurement) **from the live register
selection**, so repaired points land in byte-identical series, and a
deselected address is skipped rather than written with a guessed schema.
Watch `buffer_points` / `replayed_total` / `dropped_total` in `/api/status`
or `gateway_influx_buffer_points` in `/metrics`.

MQTT is deliberately **not** replayed: it is a live bus — on reconnect the
current state is republished instead.

Per-device **History** (aggregated lines with a min/max band) and **Energy**
(monthly totals from cumulative counters + daily breakdown, in the timezone
from §18; the Energy tab's counter selection is per device) read this data
back. A month known only in part says why under its figure: recorded from a later
day, a counter that started again (a replaced meter; both sides are counted), or
energy counted while nothing was recorded. **Day by day, as numbers** opens the
same days as a table; `*` marks a day known only in part.

**CSV** on both pages saves the figures as a file. For the history choose the days
(or leave them empty for the period on the chart), one row every how much, and
whether you want the average, the lowest and highest too, or the last value read.
For the energy choose the month day by day, or the year day by day or month by
month. *Spreadsheet* opens in Excel or LibreOffice with a double click; *For
programs* has ISO times. In the file, `source` says where a row comes from:
`points`, or `archive_5m`, the 5-minute archive: it is read for steps of 5 minutes
and more, and for what is older than the raw points, which has a row every 5 minutes. An empty cell means not known, never zero; a time with nothing
recorded has no row. A file holds up to 1,000,000 rows and 20 measurements.
A long one takes minutes, because measuring comes first; **Cancel** stops it. In the
energy file, `note` says what is known only in part, and what was counted in no day.

---

## 10. REST push & the HTTP/JSON feed

The device's ⋯ → **Outputs…** (the Edit device dialog's *Outputs*: set,
then **Save**) — two additional per-device sinks, both opt-in:

- **HTTP/JSON output** — serve the device's live values as read-only JSON at
  `GET /api/meters/<id>` (Solar-API style, keyed by register name, with a
  `stale` flag). Nothing to poll from the gateway side; any HTTP client
  pulls it. Note: when login is enabled the feed requires a session or the
  consumer's IP being covered by your access design.
- **REST push** — POST the device's values as JSON to an external URL on an
  interval (min 5 s): `{enabled, url, interval_s, headers, format, verify_tls,
  timeout}`. `format: native` sends `{name: {value, unit, ts}}`; `flat`
  sends `{name: value}`. Auth goes in `headers` (stored masked, preserved on
  save). Push targets *may* be external (unlike HTTP device inputs), but
  redirects are refused so your credentials can't be replayed elsewhere.
  Delivery is fire-and-forget; *Setup* shows the last status and **Test push**
  pushes once immediately.

---

## 11. Virtual Meters — step by step

Goal: let another system (Victron ESS, a Fronius inverter, any SunSpec
client) read this gateway as the meter *it* expects.

> ⚠️ A virtual meter can feed a control loop. Do steps 11.1→11.3 (validate
> in parallel) before you ever make it a consumer's only meter.

**11.0 — Publish the ports (once).** The compose file publishes
`1502–1512` (plus `502`). Pick instance ports inside the range; widen it via
`VMETER_PORT_START/END` + recreate the container if you need more.

**11.1 — Pick or create a template.** Virtual Meters → **Templates**.
Shipped: `em24_av53` (Carlo Gavazzi EM24 → Victron), `fronius_ts_native`
(Fronius Smart Meter TS → DataManager), `fronius_sunspec_meter` (SunSpec 213
float). A template row = address, type, scale, word order, and a **source**:
a live register (`name`, or `device.register` for another device), a
constant, or a `sum` of several sources. Import/export as YAML.

**11.2 — Add an instance.** On the **Meters** tab: template, a free port,
unit id, source device, staleness policy → **Add instance**. It starts
**disabled**.

**11.3 — Validate in parallel.** Enable it and point a *test* consumer — or
just watch the **Logs** tab — at `host:port`. The query log shows exactly
what the consumer reads, when, and what was answered (last 1024 requests).
Compare against the real meter. **Stats** shows rate, errors, most-read
registers; **Decode** interprets any address range back to its source
variables.

**11.4 — Choose the staleness policy** (`on_stale`) — what a stale/missing
row serves:

| Policy | Behavior | Use for |
|---|---|---|
| `legacy` (default) | classic single-source behavior: one freshness watchdog per instance; gaps keep last words | existing meters — untouched |
| `fail` | any read touching a stale row → **Modbus exception** (no partial truth) | control consumers (Victron, PLC) |
| `sentinel` | SunSpec N/A: float→NaN, int16→0x8000, uint16→0xFFFF… | sentinel-aware consumers |
| `hold` | last value up to `max_hold_s` (default 30 s), then like `fail` | tolerant displays |

Absence is **never** served as 0/false. Sums take the quality of their worst
member. In policy modes the server stays up while at least one source is
fresh; all dead → it stops responding so the consumer's own meter-loss
fail-safe engages.

Two per-row refinements:

- **A row whose source never resolved** (renamed register, deselect, a
  template typo) fails the freshness verdict outright and raises an
  `unresolved` event — distinct from *stale*. Before this rule the
  zero-seeded block would have served a plausible 0 W while the meter
  looked healthy; now the meter withholds loudly until the source resolves
  once.
- **Per-row freshness bound** — a register may carry its own
  `stale_after_s`, overriding the instance bound, so a 60-second BLE sensor
  can share a meter with 250-ms grid rows without false staleness; the
  effective bound also derives automatically from the producing poll
  group's cadence.

**11.5 — Optional in-band quality block.** If the consumer (PLC/SCADA) needs
to know the data quality on the same Modbus connection, enable *In-band
quality block* on the instance. It serves a read-only block at **61440**
(identical for every meter):

| Address | Type | Meaning |
|--------:|------|---------|
| 61440 | u16 | format version (1) |
| 61441 | u16 | 0 legacy · 1 ok · 2 degraded · 3 stale |
| 61442–61444 | u16 | fresh / stale / missing rows |
| 61445 | u16 | total data rows |
| 61446 | u32 | age of newest fresh value (s); 0xFFFFFFFF = never |

Typical consumer guard: *use the data only while 61441 == 1; alarm on 3*.
Full wire spec: [virtual-meter-spec.md](virtual-meter-spec.md).

**11.6 — Cut over.** Point the real consumer at the virtual meter. The
freshness watchdog is the safety net. The same map is also served as JSON at
`/api/virtual-meters/<id>/values` under the aggregator convention
(`value: null` + `quality` + `age_s`, `last_value` separate) — a SCADA can
read everything in one poll.

**11.7 — Redundant sources (failover).** A meter that feeds a control loop
shouldn't stop with one source outage. Two layers, driving the same engine:

- **Per register** — in the template editor the source-kind dropdown offers
  **Failover (live…)**: a comma-separated candidate list in priority order
  (`device.register` for a cross-device source). YAML:
  `source: { failover: ["_G_P_SUM3", "fronius.power_active_total"] }`
  (`combined` is an accepted alias). Each rebuild serves the **first fresh**
  candidate, skips missing/stale ones in order, and switches back the instant
  the primary is fresh again.
- **Per instance** — the Add/Edit instance modal's *Secondary source device
  (failover)* dropdown (`device_fallback:` on the instance) names a **twin
  device**. At start, every bare-name live register is rewritten into the
  pair `[name, <twin>.name]` — no template edits, because canonical field
  names are identical across devices. Const, sum, already-failover and
  explicit `device.register` rows stay as authored. **Cumulative energy
  counters are deliberately excluded**: a twin is a different physical
  meter, so its lifetime total would be a non-monotonic jump that corrupts
  downstream kWh statistics (a Fronius DataManager treats a backward-moving
  counter as a fault). Counter rows stay on the primary and, on an outage,
  **freeze at their last good value** in every policy — a frozen counter is
  a true statement ("energy delivered so far") — while the instantaneous
  rows fail over; when the primary returns, the counter resumes with a
  legitimate forward jump, like after any meter power-cycle. The fallback is validated
  at save (known device, different from the source) and re-checked at start
  (a bad value is ignored with a warning — it never blocks the meter). A
  configured-but-offline twin arms and engages the moment it publishes.

**Staleness interaction:** failover only ever serves a *fresh* candidate; if
none is fresh, the row degrades through the instance's `on_stale` policy
exactly like a single stale source (under `fail` the read is refused).
**Switch events:** every change of serving source lands in the event log and
the process log — `warn` on a drop to a lower-priority source, `info` on
recovery — and the meter card shows `✓ on primary` / `⇢ n/m on fallback`.

**Published state.** Each meter's retained MQTT state
(`<mqtt prefix>/vmeter/<id>/state`) carries the staleness policy and bounds
(`on_stale`, `stale_after_s`, `max_hold_s`), the last rebuild's quality
counts (fresh/stale/missing) and the live failover routing (per register:
candidates, active source, `on_primary`) — an external monitor sees *how* the
meter degrades and which source feeds it, not just that it went stale.

**Pitfalls:** the meter responds on any unit id (the configured one is
informational); reads outside the emulated map answer *illegal data
address* by design (consumers fingerprint meters by probing low addresses);
deleting a source device is blocked while a meter uses it.

---

## 11b. ESP nodes — a separate service

Flashing ESP32/ESP8266 boards and keeping track of them is not done inside
the gateway any more: it is the separate open project
[multi-bus-gateway-esphome](https://github.com/sm26449/multi-bus-gateway-esphome) (it replaced the
Device Builder).
From a browser on the computer the board is plugged into, it identifies the
chip over USB (Web Serial), writes a basic image, a full ESPHome
configuration or a firmware file of your own, sets the Wi-Fi over the same
cable, and lists the nodes that announce themselves over MQTT.

**To start it next to the gateway**, add `docker-compose.esp.yml`:
[install.md, section J](install.md#j-esp-nodes-boards-installed-from-the-browser) has
the steps, with an HTTPS proxy for whoever has none.

With a setup of your own, run it behind the same host name as the gateway (e.g. under `/nodes`) with
the reverse proxy asking `GET /api/auth/forward` before each request — the
gateway's login then covers it, with the same users and roles. Set
**Settings → Security → ESP nodes service** (`ui.nodes_url`, e.g.
`/nodes/`) and it is listed in **Settings → Modules**, with whether it
answers and an Open button (or declare it in `modules:`, with a description).

A node that publishes over MQTT is added here like any other MQTT device;
the **ESPHome scan** under Discover devices (above) still finds ESPHome
nodes on the LAN.

**From the grid to a generator and back.** The [ESP nodes project](https://github.com/sm26449/multi-bus-gateway-esphome) prepares an example, *generator-transfer*: a board that
opens the grid contactor, starts a generator and moves the load to it when the grid goes, and back. It decides on its own, without
the network and without this gateway. Here it is watched, and a test run asked for: **Add device**, template *Generator transfer
(ESP32)*, topic `generator/transfer/#`. **Preview: compiled and simulated, never run on a
panel. The two contactors must be interlocked mechanically and electrically.**

## 11c. Power Quality — the PQ event recorder (Janitza)

Janitza UMG-series analyzers (604/605/508/511/512) record power-quality
events on-device — voltage dips, swells, outages, rapid voltage changes
(RVC), frequency excursions — plus ~50 s half-wave-RMS waveforms around
each event. The catch: the meter keeps only a **32-entry event ring** (an
agitated grid day wraps it within hours) and Modbus exposes only lifetime
counters, not the records. The gateway reads the recorder through the
meter's web firmware and **archives everything permanently** to InfluxDB.

### What you need

1. A device whose template is in the Jasic family — the template declares
   the capability with a top-level `pq_recorder: "jasic"` key (bundled in
   `janitza_umg512_pro`; for another UMG model just add the key to your
   template — no code changes).
2. The device's **InfluxDB output enabled** (that's where history lives).
3. HTTP access from the gateway to the meter (port 80 — the Jasic web
   firmware endpoints, unauthenticated).

### Enabling (from the UI, ~30 seconds)

**Devices → open the device → Power Quality tab → "PQ event recorder" card** →
tick *Enable*, keep *Poll* at 60 s and *Archive event waveforms* on →
**Save**. The status line under the card confirms:
`✓ recorder running · last poll … · N events / M transients`.

`config.yaml` equivalent (primary = flat section; other devices inside
their `devices[]` entry):

```yaml
pq_recorder:
  enabled: true
  poll_s: 60               # keep it short — see "Limitations" below
  archive_waveforms: true
  base_url: ""             # default: http://<connection host>
```

### Using it

The **Power Quality** tab on the device page (shown only on devices whose
template declares the capability):

- **left** — the archived event history (not just the ring!), grouped by
  day with a severity dot: red = outage, amber = voltage/current/frequency
  excursion, teal = RVC. The range selector (24h/7d/30d/90d) filters it.
- **right** — the selected event's details (per-phase causes, duration,
  min/max/avg, trigger bound) and its recorded **waveform** (10 ms RMS);
  the channel selector picks the trace (UL1..UL4, IL1..IL4, L-L pairs).
  The newest event is auto-selected.

### Where the data goes

| Sink | What | When |
|---|---|---|
| InfluxDB `pq_events` | every event (cause+channel, duration, min/max/avg) | each poll, idempotent |
| InfluxDB `pq_counters` | the meter's lifetime counters | each poll |
| InfluxDB `pq_waveforms` | RMS traces of the implicated channels | on NEW events |
| MQTT `<prefix>/pq/event` | latest new event as JSON (retained) | on new events |
| Alerts (ch. 12) | outage → `critical`, excursion → `warning`, RVC → `info` | on new events, rate-limited per device |

### Limitations to know about (measured on real hardware)

- **The meter serves only its NEWEST capture window over HTTP.** Asking for
  an older window returns the newest window's data in the same shape, with
  no error — the gateway validates every trace and rejects foreign data,
  so nothing wrong is ever archived; the practical consequence is that an
  event's waveform can only be saved while it is still the meter's latest.
  Hence `poll_s: 60`; in an event burst within one minute, only the newest
  event keeps its trace.
- **During a mains outage the meter itself is usually dark** (aux-powered
  from the measured side): the outage's *onset* event may never be written,
  and polls fail while the grid is down (the recorder retries by itself;
  the first failure of a streak logs at info level). Want visibility
  *inside* outages? Put the meter's aux supply on a UPS.
- Events already in the ring **before** the recorder was enabled are
  archived as events (the first sync is silent — no alerts), but their
  waveforms are generally no longer recoverable — the UI shows an honest
  "No waveform available".

### Quick troubleshooting

| Symptom | Likely cause |
|---|---|
| No Power Quality tab | the device template doesn't declare `pq_recorder: "jasic"`, or the InfluxDB output is off |
| Empty event list | the recorder was just enabled (history builds from now on) or the selected range is too short |
| "No waveform available" | pre-recorder event, or an event burst — see Limitations |
| `last error` in the status line | the meter isn't answering HTTP (outage? changed IP? check `base_url`) |

Implementation details (endpoints, reason-bitmask decoding, measurement
schema, API) live in [pq-recorder.md](pq-recorder.md).

## 11d. OPC UA server — for SCADA and HMI panels

Settings → **OPC UA**: switch it on, check the port (4840), Save & Apply.
A new device is **not** served until you switch it on: its ⋯ → **Outputs…** →
**OPC UA**. Its values then appear as `Objects/MBG/Devices/<device>/<value>`,
read-only. Each value carries:
- its **quality**: Good; Uncertain when old; Uncertain-no-communication,
  still with the last value, when the device does not answer;
- the **time it was read** (SourceTimestamp).

Clients log in with the gateway's accounts. Encryption is required unless
you choose otherwise. The guide, with UaExpert, Weintek and Ignition, is
[opcua.md](opcua.md).

## 11e. Virtual BMS — experimental

> **Experimental.** The Virtual BMS is not yet validated on hardware. Do
> not arm it on an inverter in service: a wrong limit can stop or harm a
> battery. Pack alarm and protection flags are not forwarded to the
> inverter yet.

A Virtual BMS aggregates one or more battery packs the gateway already
reads (each a device of kind *battery*, not itself a bank aggregate) into
one logical BMS and speaks a battery CAN protocol to an inverter. The
bundled profile is `pylontech_can_inverter` (Pylontech low-voltage CAN,
500 kbit/s). It is the only part of the gateway that transmits on CAN.

**Assets → Virtual BMS** lists the instances. **Add Virtual BMS** asks:
*Id* (a slug), *Name*, *Protocol profile*, *CAN interface* (only ports no
other Virtual BMS publishes on; a port that devices read is shared and
marked *also used by*; a listen-only port can be saved but will not
transmit), *Source packs*, *Charge limit (A)* and *Discharge limit (A)* (the
ceilings an EMS may command), *Charge voltage (V)* and *Discharge voltage
(V)*, *Manufacturer*, *Inverter it feeds* (optional: a device id; the
preview then compares what is sent with what that inverter reports
receiving) and *Send optional detail frames* (off sends only the frames the
inverter needs: limits, SOC, V/I/T, enables). A save is refused when the
port's bitrate differs from the profile's, when a pack reads the CAN bus
the instance transmits on, or when another device on that bus already reads
a BMS on the profile's frame ids. An armed instance cannot be edited or
deleted: disarm it first.

A new or changed instance is always **disarmed**: nothing is sent and the
inverter sees no BMS. *Show aggregation* (`GET /api/vbms/{id}/preview`)
shows, before and after arming, each field's value, the packs it comes
from, the control fields and the frames that would be sent.

**What is sent.** Measured values come from the packs: mean voltage, summed
current, capacity-weighted SOC, cell and temperature extremes. The control
fields — charge/discharge current limit, charge/discharge voltage limit,
charge/discharge enable — are each the latest EMS command (clamped to the
configured `bounds`) or, with no command younger than `command_max_age_s`
(60 s), the configured `floor`. The UI form sets the current-limit and
enable floors to 0, so with no EMS the inverter is told it may neither
charge nor discharge. An EMS commands over MQTT on
`mbg/devices/<id>/cmd/<field>` (the base follows `mqtt.default_topic_pattern`;
a retained message is ignored; the same gates as every other write topic:
`security.allow_writes`, `mqtt.allow_write_entities` and a broker with a
login), and the instance publishes what it sends on
`mbg/devices/<id>/<field>`, armed or not. A field without finite `bounds`
cannot be commanded. Without a measured temperature from the batteries
nothing is sent as live: a missing one would read 0 °C on the inverter
(`temps_missing` in the status).

Each pack is read by the names of its own template, so packs of two models
can be in one bank; its own charge and discharge limits are read too, and a
pack that says 0 A is obeyed. A pack is **not counted** when its SOC, voltage,
temperatures or current are not read, when it reports that its sensors fail,
or when it is itself a bank of several modules beside other packs. Its "0 A" is
obeyed even then, for the whole bank, and a badge names it. **Show
aggregation** says why, and what else a pack does not give (*Not read from …*):
select that measurement on the pack or, for a template with other names, write
a `field_map` (pack field → bank field) in the instance.

**Arming.** **Arm…** (it asks first) needs, in this order of checks:

1. `security.allow_writes` on (arming is a hardware write);
2. the CAN port **out of listen-only and up**;
3. the port at the profile's **bitrate**.

Each unmet one answers with a guided dialog — *Enable it now* or *Later*
with where to find it (Settings → Security, Settings → CAN). Switching a
port from the gateway needs `CAP_NET_ADMIN` (§5.5). Arming is also refused
on a standby gateway and while a configuration import or restore runs.
**Disarm** is never refused: the transmitter closes and the inverter falls
to its own BMS-loss state. If writes are switched off or the gateway turns
standby while armed, it disarms itself and stays silent until armed again;
an import or restore disarms every instance.

**When packs go missing.** Only *admitted* packs count:

- a pack drops out the moment it stops reporting a SOC and a voltage;
- a pack that dropped comes back only after `recovery.return_after_s`
  (60 s) of reporting without a break; a pack first seen within that time
  after the instance started is admitted at once;
- a pack that dropped `recovery.flap_drops` times (3) within
  `recovery.flap_window_s` (600 s) is **held out** until an operator clears
  it (`POST /api/vbms/{id}/packs/{pack}/clear`); it then returns through
  the same delay. Drops and holds survive a restart (`vbms_admission.json`
  beside the config);
- the current limits are capped to what the admitted packs can carry: from
  each pack's own limit when known (`pack_limits`, or a per-pack `ccl`/`dcl`
  through `field_map`: `min(n × min Lᵢ × share_factor, Σ Lᵢ)`), otherwise the
  bank limit × admitted / configured packs. A limit mapped through `field_map`
  that a pack does not give counts as 0 A: that side stays at 0 and the page
  names the pack;
- after a few seconds in which nothing could be sent, the limits start from 0
  again when the bus is back;
- with fewer than `min_packs` admitted packs (default all but one) both
  limits and both enables are sent as 0 for `fallback.hold_s` (5 s), then
  nothing is sent until enough packs are back (*Armed · sending zero
  limits*, then *Armed · silent*);
- after every start, re-arm or return from such a failure the current
  limits **ramp up from 0** at `recovery.slew_a_per_s` (2 A/s); a decrease
  is immediate.

The configuration keys and their ranges: [config-reference.md](config-reference.md#virtual_bms--virtual-bms-instances-experimental);
the endpoints: [API.md](API.md#virtual-bms-experimental).

## 12. Alerts & notifications

**The alarm list** (Analysis → Alarms) shows what is wrong now and what happened that nobody has acknowledged
yet, also when no channel below is set up. *Acknowledge* says you have seen it, with your name and an optional
note; it switches nothing off and repairs nothing. An alarm leaves the list for *What was* when it is over **and**
acknowledged. The header counts what waits. The list survives a restart. A stop asked by the grid operator stays in the
list, acknowledged, until somebody ends it (§5.8).

**On a fresh install nobody is told**: sending alerts is off until you switch it
on in Settings → Alerts. The alarm list works either way. What each alarm means
and what to do is in [alarms.md](alarms.md).

The gateway **produces** alert events; it does not send SMS, chat or e-mail
itself. For notifications on any channel — SMS, Telegram, e-mail and
whatever else you route to — connect it to **[Klopot](https://klopot.dev)**,
a notification service: the gateway sends each event to Klopot as a
structured event, and Klopot routes it by type and severity, throttles,
retries and escalates. The MQTT topic and the generic webhook stay
available for your own automation.

The alert families:

- **Infrastructure health** — a device or sink goes down, read latency stays
  high, the InfluxDB buffer backs up, InfluxDB rejects the token or drops
  points.
- **Device alarms** — the alarm fields a device's template declares (an
  error code, a fault word, a calculated flag such as "discharge over
  100 °C") fire when they turn active and stay so for their `for_s`, again
  on a new value, and once more when they clear (`signals.alarm`, on by
  default).
- **Serial bus health** — line errors, a silent bus or repeated reconnects
  on a bus behind one of our serial bridges (`signals.bridge`, off by
  default; limits per bus).
- **Virtual meters** — a virtual meter not serving its consumers, serving
  held values, or no longer polled by its consumer (`signals.vmeter`, on by
  default; limits in `alerts.vmeter`, or per meter in `virtual_meters.yaml`).
- **Value thresholds** — the per-register warning/danger limits from §6
  become alert events through a built-in hysteresis engine (**off by
  default**, `signals.threshold`): five bands, fires only on band
  transitions, *fast to alarm, slow to clear* (deadband
  `threshold_deadband_pct`, default 2 %), suppressed on stale data so a comms
  loss can't fire a phantom crossing.

**Klopot (recommended).** Settings → Alerts, with alerting enabled →
*Send to the Klopot notification service*: the fire URL (in the bundled network typically
`http://klopot:5090/v1/fire`), its API key (stored masked) and a *Source*
name (default `multi-bus-gateway`). Applied live. Each **event** (a device
or sink down/up, an InfluxDB auth or drop, a template alarm, a bus-health
or virtual-meter alert, a configuration or gateway event) is posted once as
`{type, context, source}` — `type` such as `mbg_device`, `mbg_device_alarm`,
`mbg_bridge`, `mbg_vmeter`; `context` with the severity, message, key, host,
time and, where there is one, the device, field and value. A **paired**
alert — a device or sink down and back, a template alarm, a bus-health or
virtual-meter condition, the rules engine stopped — is a Klopot *episode*:
the recovery closes it and arrives as an info notice (`mbg_device_ok`, …),
and the gateway retries those posts until Klopot answers, across its own
restarts (they wait in `alertd_episodes.json` beside `config.yaml`). Other
events are posted once: Klopot's outbox owns delivery once it accepted the
event, and a failed post is written to the event log. **Conditions** (latency, buffer
backlog, value thresholds) are not posted: they stay on MQTT for Klopot
rules to evaluate. **Download Klopot config pack** (`GET
/api/alerts/alertd-pack`, a YAML file with no secrets) gives Klopot a
template and a route for each event type; import it into Klopot once. The
Status page's *Outputs* tab shows the destination and the last delivery.
In `config.yaml` this is the `alerts.alertd` block — the Klopot integration;
the key keeps its older name for compatibility.

**MQTT and webhook (custom integrations).** Every alert is also published
on `<topic_prefix>/alert` and, when `webhook_url` is set, POSTed as JSON to
it — for your own automation (Node-RED, Home Assistant, a script).

Configure under Settings → Alerts or the `alerts:` block:

```yaml
alerts:
  enabled: true
  mqtt: true                                   # publish to <topic_prefix>/alert
  alertd:                                      # the Klopot integration
    enabled: true
    url: "http://klopot:5090/v1/fire"
    api_key: "…"
    source: "multi-bus-gateway"
  webhook_url: ""                              # optional: your own receiver; empty = off
  min_interval_s: 300
  latency_ms: 1000
  buffer_points: 1000
  signals: { device: true, sink: true, latency: true, buffer: true,
             threshold: true, alarm: true,     # threshold defaults to false
             bridge: true, vmeter: true }      # bridge defaults to false
  vmeter: { not_serving_s: 30, held_s: 20, consumer_idle_s: 120 }
  bridge: { line_errors_per_min: 10, silent_s: 120, reconnects_per_10min: 6 }
  threshold_deadband_pct: 2.0
  threshold_alert_on_start: true
```

Alerts are rate-limited per key (`min_interval_s`), mirrored to the event
log and the Status page. The **Test** button (or `POST /api/alerts/test`)
fires a synthetic alert through every enabled channel (MQTT, webhook,
Klopot) and reports each result — it requires login or an API key and is
cooldown-throttled, because it drives real outbound traffic. Webhook
delivery is best-effort (no retry); neither the webhook nor the Klopot post
follows a redirect. Payloads and the threshold engine in detail:
[alerts-webhooks.md](alerts-webhooks.md).

---

## 13. Diagnostics

The commissioning toolbox (Diagnostics page). Everything here is read-only
on the bus.

- **Bus monitor** — frame-level capture of every Modbus transaction: TX/RX
  hex, decoded function/address/count, result
  (ok / exception / no-response / CRC error), latency — and **each retry as
  its own entry**, so you see exactly what a flaky link does. Runtime-only
  ring buffer (default 1000, up to 20000 frames): it boots disabled and
  never persists, so a forgotten session can't grow into the RAM of a box
  that's been up for a year.
- **Register probe** — one-shot read of any address (FC1–4, count 1–8) on
  any Modbus device, decoded **every plausible way**: a matrix of data type
  (uint16/int16, float/int32/uint32, double/int64/uint64) × word order
  (ABCD / CDAB / BADC / DCBA), plus raw hex and ASCII. This is the
  endianness workbench: when a value reads as garbage, the correct
  type+order combination is usually staring at you in the matrix. NaN is
  shown as a finding (SunSpec "not available"), not hidden.
- **Payload sample** — grab one full JSON payload from a saved HTTP or MQTT
  device (retained MQTT → instant) to drive the `json_path` picker.
- **Error taxonomy** — read failures are counted by kind: `timeout` (no
  answer), `exception_N` (the device answered with Modbus exception N —
  the link is fine, the request is wrong), `connection` (TCP/serial-level).
  Surfaced per device on Status and `/metrics`. Retry policy is owned by
  the gateway (`retry_attempts`/`retry_delay`), never doubled by the Modbus
  library, and a short or empty response counts as a failure, not a
  success. *Reachability* is a **link verdict**, not a per-batch one: a
  device is declared unreachable only after the consecutive-failure
  backstop trips (which also force-reopens a wedged-but-open link), so one
  chronically bad register batch can't flap `unreachable/recovered` events
  while the link is fine — per-batch loss stays visible as
  `batch_failures` + per-group `stale_groups` in the health surface.
- **Query now** returns both the **raw** wire value and, when the address
  is a selected register, an additive **`corrected`** field — the exact
  value the poll pipeline would publish (scale/offset/enum applied,
  stateless: a debug read never advances the monotonic filter). If the two
  differ unexpectedly, the register's scale/decode declaration is where to
  look.

**Bridge diagnostics (Assets → Devices).** Each serial bridge has a card on
the Devices page: its state, each bus with its busy meter, a **line-health
chip** and, for a tapped bus, the frames heard. While the list is shown the
cards are refreshed every 5 s in place (an open menu, the focus and the
filter stay); the polling stops when you leave the page or hide the tab.

The chip opens **Line health · bus :<port>**, from the gateway asking the
bridge every 30 s (the first numbers take about a minute):

- a **verdict** with one line of advice — *line healthy*, *RS-485 wiring,
  termination or baud*, *a slave does not answer*, *device off or
  disconnected*, *network between the gateway and the bridge*, *bridge
  host too busy*, *line errors, reads still fine*, *bridge not answering*;
  an adapter that does not count line errors lowers the confidence and
  says so;
- **The line** — the kernel counters on the bridge (frame, parity, UART and
  buffer overruns, breaks), total and per minute;
- **Connection and activity** — the client connected, connects in the last
  10 min, how long the bus has been silent, the last byte each way;
- **What the gateway saw on this bus (last 5 min)** — answered reads,
  timeouts, connection errors, exceptions and CRC errors. A Seplos V2 bus
  counts too: its checksum and frame errors as CRC errors, its timeouts and
  I/O errors, its error replies as exceptions; in listen mode the bus's bad
  frames are counted once for the bus;
- **The tapped bus** (a bus the gateway only listens on) — the shared
  reader's counters counted **once**, not once per listening device: valid
  frames, frames with no partner, exception responses, bytes skipped to
  realign, responses with no matching request, pairs across skipped bytes,
  the last skipped byte runs (in hex), then each listening device's own
  windows, values, implausible values dropped and the age of its last
  value;
- **Recent events on the bridge.**

The same alarms can reach you as the *Serial bus health* alert signal
(§12). Behind an installation's tap source, the source line carries the same
bus counters; `/metrics` has them as `gateway_bus_*_total`.

---

## 14. Modbus writes & dead-man leases

Writing to field hardware is guarded in depth. All of it is **off by
default**.

1. Enable `security.allow_writes: true` (Settings → Security).
2. Writes must be **authenticated** — enable login or set `API_KEY`
   (anonymous writes are refused even with the gate open).
3. The register must be declared **writable in the device template**, with
   optional `write_min` / `write_max` bounds; the encoding (data type,
   scale, and `offset` — inverted on write, `raw = (value − offset) ×
   scale`, including on the safety revert) always comes from the template
   row, never from the caller.
4. **Every new device is write-locked** (§5.2), and so is the primary by
   default (`security.primary_write_locked`). An administrator unlocks one
   on purpose: ⋯ → **Unlock writes…**, confirmed. HTTP/JSON devices, a
   device that only listens (a tap, Seplos V2 in listen mode, CAN) and
   input/discrete registers can't be written.
5. Per-IP rate limit (`security.write_rate_limit_per_s`, default 10/s).

`POST /api/devices/<id>/write` with `{"address": ..., "value": ...}` (the
device page's **Write…**) writes FC6/FC16 (holding) or FC5 (coil), verifies
by read-back, and logs every attempt to the audit trail. A raw write waits
its turn on the device's bus like a command (§14b.3): a newer value for the
same register replaces one still waiting, and a write that waited more than
30 s expires unwritten. **A register any command of the device writes is
never written raw** — not from the API, not from Home Assistant, not by an
admin: use the command, which writes the whole recipe.

**Dead-man leases.** Add `"lease_ms": 5000` and the write arms a lease: if
it is not renewed (by another leased write) within 5 s, the gateway reverts
the register to the template's declared `write_safe` value. Leases are
**crash-safe**: the active lease set persists to disk, so if the gateway
itself crashes, the registers revert to safe on the next boot. This is the
correct primitive for export-limit / power-setpoint control loops: a crashed
controller can't leave a dangerous setpoint standing. Active leases:
`GET /api/writes/leases`.

**A device that goes away is returned to safe first.** Deleting a device (or a
component, an installation, one of its units), switching it off, or giving it
another address or template first writes the safe value of its live leases. If
the device does not confirm, nothing is changed: 409, with the leases listed.
`?force=true` — the page asks a second time — goes on; the value then stays on
the device, and an alert says which one to set by hand. A restart of the device
keeps its lease. An import or a restore cannot be refused: it does the same as
with `force`.

---

## 14b. Commands — named writes from the template

A raw register write (§14) says *which address*. A **command** says *what*:
`power_limit = 60 %`, `restore`. The device's template carries the
**recipe** — which registers, in what order, in one frame, verified how —
so a controller (the UI, Node-RED, Home Assistant, a script) never
hard-codes addresses, and the gateway never decides *when* (that is a rule,
§14c, or your controller). Every face lands on one engine with one set of
gates, one audit record and one verdict vocabulary.

### 14b.1 Enable one from the UI

1. **Gates first** (§14): `security.allow_writes: true`, login enabled or
   `API_KEY` set, and the unit not write-locked (on an installation the lock
   covers every unit).
2. The template must declare the command. `fronius_sunspec_inverter` ships
   `power_limit` (SunSpec model 123: `value` 0–100 %, `revert_s` default
   600, `ramp_s`) and `restore` (an alias: `power_limit` 100 %, revert 0).
   A template without `commands` offers nothing.
3. **Tick it**: installation page → group card → *Edit group* → **Commands
   this group accepts** (applies to every unit). On a standalone device:
   ⋯ → **Commands & bindings…** (full screen) → **Enabled on this device**,
   then **Save**. Unticked = refused
   everywhere. **Test** (a dry run) works before you tick it: it reads the
   device and shows what would be written, without writing.
4. **Run it**: the group card's **Commands…** button — the command, its
   parameters (bounds, defaults and units come from the template), the
   scope (*every unit of the group* or one unit), then **Test** (a dry run:
   the guard's current readings and the exact registers that would be
   written — nothing on the wire) or **Run** (with a confirmation). The
   result is a word per unit. The unit page's **Commands** tab has the same
   Run / Test, the last result and the recent history.

### 14b.2 The same thing in YAML

The preset, in the template (the vendor's language):

```yaml
commands:
  power_limit:
    label: Active power limit
    params:
      value:    { unit: "%", min: 0, max: 100, required: true, aliases: [limit_pct] }
      revert_s: { unit: s, default: 600, min: 0, max: 65535 }
      ramp_s:   { unit: s, default: 0,   min: 0, max: 65535 }
    guard:                                    # must hold, or nothing is written
      - { read: controls_model_id, expect: 123 }
      - { read: wmaxlimpct_sf, in: [-2, -1, 0] }
    writes:                                   # consecutive holding registers → ONE FC16
      - { register: power_limit_pct,      value: "${value}" }
      - { register: power_limit_win_s,    value: 0 }
      - { register: power_limit_revert_s, value: "${revert_s}" }
      - { register: power_limit_ramp_s,   value: "${ramp_s}" }
      - { register: power_limit_enabled,  value: { if: "${value} < 100", then: 1, else: 0 } }
    settle_s: 1
    verify:
      - { read: power_limit_pct,     expect: "${value}", tolerance: 1 }
      - { read: power_limit_enabled, expect: { if: "${value} < 100", then: 1, else: 0 } }
    safe: { value: 100, revert_s: 0 }         # what a lease or a rule restores
    readback_group: controls                  # swept right after a run
  restore:
    alias: { command: power_limit, params: { value: 100, revert_s: 0 } }
```

The binding, on a group of an installation or on a device (what *you*
declare; `faces` default to all three, `lease_s > 0` arms the dead-man of
§14 with the command's `safe` parameters — the lease is armed as soon as a
frame went out, whatever the read-back said, and its revert runs the safe
recipe even if writes were disabled or the device locked in the meantime,
at expiry, at a clean shutdown, and after a crash at the next boot):

```yaml
commands:
  - { name: power_limit }
  - { name: restore, faces: { api: true, mqtt: true, ha: false }, confirm: true, lease_s: 0 }
  - { name: ess_setpoint, enabled: true, lease_s: 90, safe: { value: 0 } }   # a release value of the site's
channels:                     # this device's pace, over the template's channel settings
  ess_setpoint: { min_interval_s: 5 }
```

`safe` is checked against the command's bounds when it is saved; a `lease_s`
without any safe value never fires and is refused by
`PUT /api/devices/{id}/commands/{name}`. A channel override is keyed by a
channel's name or a command's name and may set `min_interval_s`, `min_on_s`,
`min_off_s`, `max_starts_per_h` and `max_age_s` (how long a command may wait
for its bus, 30 s by default); lower than the template is allowed — the
listing shows the template's value beside it. An installation's units take
both from their group.

A binding with its own `writes` is an inline recipe, validated like a
template's. Expressions are deliberately tiny — literals, `${param}`, one
`if`, one arithmetic operator; anything more is a controller's job. The
fields are in [device-templates.md](device-templates.md).

### 14b.3 What a run does, and what you see

Guard reads (decoded through the template; a failed guard is re-read once
before it is believed — dataloggers hand back buffer garbage) → encode
through the template (type, scale, live SunSpec scale factor, offset, byte
order, `write_min/max`) → frames (consecutive registers in one FC16, so a
half-written block never exists) → settle → verify reads. One verdict, the
same word on every face: **`success`** (read-back matched), **`mismatch`**
(written, the device holds another value), **`unverified`** (written, the
read-back did not answer), **`rejected`** (refused before the wire, with the
reason), **`error`** (a write failed; the result says how many frames went
out first).

After `success`/`mismatch` the verified values go into the live store and
the `readback_group` is swept; with `revert_s` set it is swept again at +5,
+20, +60 and +180 s past the device's own revert mark, so MQTT, InfluxDB, HA
and the rules see the inverter release the limit itself. Every run is
audited (`action: command`: who, face, unit, parameters, frames, before →
after, verdict), logged in the unit's Logs, and published on MQTT:
`<unit prefix>/cmd/result` (not retained) and the retained
`<unit prefix>/cmd/<name>/state` (what the device was last told — applied
results only — for a controller that restarts). A command that came over
MQTT gets an answer on `cmd/result` whatever happens to it: refused (with
`held: true` and `retry_after_s` when the channel's pace holds it),
`superseded` by a newer value of the same setting before it ran, `expired`
after waiting longer than `max_age_s` for its bus, `cancelled`, or run; put
an `id` in the payload to find yours; `queued_ms` says how long it waited.

**How commands wait for the bus.** Every write a device is told — REST,
MQTT, Home Assistant, OPC UA, a group, a sequence, a rule, a refresh, a
lease revert, a raw register write — goes through one dispatcher: a **lane**
per wire (a Modbus bus, an MQTT source), so a slow device delays only the
devices on its own bus, never the others. On a lane, a **slot** per device
and channel: a newer value of the same setting replaces one still waiting
(the replaced one is told `superseded`; an HA slider dragged across its range
writes the first value and the last), while another command or other
parameters queue in order. At most 8 wait per slot; the 9th is refused
(*queue full*, REST 429). `coalesce: false` in a template keeps every one (a
pulse). A command older than its channel's `max_age_s` (30 s) when its turn
comes is `expired`, never written late. Over REST a command may also answer
409 `superseded` / `expired` / `cancelled`, 503 on a standby or stopping
gateway, 504 when it is still running at the end of the wait. The Status
page warns of a lane whose oldest command is past half its `max_age_s`.

**A channel's pace.** A template may space writes on a setting (a GX keeps
its settings in flash): `min_interval_s`, and for a motor `min_on_s`,
`min_off_s`, `max_starts_per_h`. A write that comes too soon is refused with
`held: true` and `retry_after_s`. A device may set its own pace over the
template's (`channels:` above; in the UI, per channel in **Commands &
bindings…**: *Min interval*, with *Max age* and a motor's protections under
Advanced, the template's value beside each). A renewal that changes nothing
(the device already holds the value) is not held and writes nothing:
`already_set: true`. The Fronius read-back is published as
`<unit prefix>/controls/power_limit_pct`, `…/power_limit_enabled`,
`…/power_limit_revert_s`, `…/power_limit_ramp_s`, `…/connected` (the
`controls` group is hourly on purpose — every run sweeps it at once).

**The four faces** (the UI as above, and):

- **HTTP API** — `GET /api/devices/{id}/commands` (what the unit offers:
  params with bounds and defaults, faces, enabled, last result — discover
  this instead of hard-coding), `POST /api/devices/{id}/commands/{name}`
  `{"value": 60, "revert_s": 300}` (+ optional `lease_s`), `…/dry-run`,
  `POST /api/endpoints/{id}/groups/{gid}/commands/{name}` (every unit, one
  result each; a refusing unit does not stop the others, nothing is rolled
  back), `GET /api/commands/history?device=`. HTTP 200 for
  success/mismatch/unverified, 422 rejected, 502 error, 403 gates, 409 no
  Modbus source ([API.md](API.md)).
- **MQTT** — `<unit prefix>/cmd/<name>` and `<group prefix>/cmd/<name>`: a
  bare number (the `value` parameter) or an object of parameters; `source`
  names the caller in the audit; legacy aliases (`limit_pct`,
  `revert_timeout`, `ramp_time`) accepted. Needs `mqtt.allow_write_entities`
  **and** a broker login (`mqtt.username`) — with an anonymous broker a
  publish is a hardware write for anyone on the LAN, so it is refused.
  **Retained commands are never executed.**
- **Home Assistant** — the `number` entity of the register a command writes
  first (`power_limit_pct`) runs the *command*, never a bare register write
  (alone it would do nothing, or harm); same gates as MQTT.

### 14b.4 Safety notes

- **Gates, in order, on every face**: offered by the template → enabled by
  a binding → the face is allowed → not owned by an armed rule (§14c; pass
  `override_s` to pause it) → `security.allow_writes` → not write-locked →
  parameters parse, are within bounds and carry no unknown names (a typo is
  refused, never ignored) → a Modbus source is running (a Solar-API-only
  unit cannot write) → the per-face, per-unit rate limit → the channel's
  pace. Authentication (§14) is checked by the API route before any of this.
  One write runs at a time on a bus; a newer value of the same setting
  replaces one still waiting (`superseded`), anything else waits its turn. **Nothing
  is retried after a frame went out** (writes in a sequence are not safely
  idempotent); an unreachable device answers `error` with nothing written.
- **Device-side revert (`revert_s`)** is the inverter's own timer: a dead
  controller never leaves the plant throttled, with no help from the
  gateway; `restore` clears it. **Gateway-side lease (`lease_s`)** runs the
  `safe` parameters itself when not renewed; a run with the safe values
  clears the lease. Leases persist to disk, so a gateway that crashes
  reverts the register on its next boot (§14).
- **Gateway restart**: no command is re-sent; the retained
  `…/cmd/<name>/state` tells your controller what stood before, the
  `controls` sweep tells everyone what the device holds now. **Device
  reboot**: the inverter comes back at its own defaults and the next
  `controls` sweep publishes the truth; a rule (§14c) re-commands on that
  drift, a plain controller must watch `…/controls/*` itself.
- Every invocation is in the audit trail (§16.6) with `via` = `api` /
  `mqtt` / `ha` / `rule:<id>` / `lease-revert`.

### 14b.5 Troubleshooting

| Symptom | Check |
|---------|-------|
| 404 *offers no command* | the unit's Modbus source uses a template without `commands:`, or the name is misspelt — `GET /api/devices/{id}/commands` lists what exists |
| 403 *not enabled on …* / *does not accept the … face* | tick it under *Commands this group accepts*, or fix the binding's `faces` |
| 409 *owned by rule …* / *no Modbus or MQTT source is running* | an armed rule drives this target (pass `override_s`, or *Pause…* on the Rules page) / the unit is read over HTTP only — add a Modbus source to the group |
| MQTT device: `rejected: … not read by this device` | a row the command checks or writes is not selected on the device — select it |
| MQTT device: `unverified: published, but no read-back arrived` | the device did not answer on the row's topic within the settle time — is it listening on the write topic? (a GX needs "MQTT on LAN") |
| `rejected: guard: controls_model_id is …` | model 123 is not where the template expects it, or the datalogger returned garbage twice — **Test** shows the guard values |
| `…/controls/power_limit_enabled` is 0 while `power_limit_pct` still shows the limit | the inverter's own revert fired: it clears *enabled* and keeps the percentage — gate on `enabled`, not the percentage alone |
| MQTT command silently ignored | both write gates on? broker login set? payload a number or an object? a **retained** message is dropped by design — publish without `-r` |
| No `number` entity in HA | `mqtt.allow_write_entities` + `security.allow_writes` on, device not write-locked, discovery on; entities are (re)registered at boot |
| 429 | `security.write_rate_limit_per_s` — the controller is sending too often |

### 14b.6 Commands over MQTT (a Victron GX)

A device read over MQTT runs commands too, when its template gives the rows
a **write topic**. `victron_gx_mqtt` ships the ESS commands:
- `ess_setpoint` (the grid setpoint);
- `max_charge_current`, `max_charge_power`;
- `max_discharge_power`, `max_feed_in`;
- `min_soc`.

They are enabled, tested and run like any other (§14b.1–3). What differs:
- the run publishes and then waits for the value to come back on the row's
  topic: *success*, *mismatch* or *unverified*;
- **already set**: a value the device already holds is not published again;
- the GX keeps these settings in flash. Its template spaces two writes on
  the same setting by a minute (a channel with `min_interval_s`), for every
  writer;
- the commands carry **no release value**, because it depends on the site.
  Set one on the device's binding when a rule or a lease must put something
  back:

  ```yaml
  commands:
    - { name: ess_setpoint, safe: { value: 0 } }
  ```

- a device read over MQTT has no raw register write: Home Assistant shows a
  number entity only for a row that a command writes.

The GX side: turn on *Settings → Services → MQTT on LAN*. Give the device the
topic variables `portal` (the VRM portal id) and `vebus` (the
inverter/charger's instance). On 8883, set `tls_insecure: true` (*Accept its
own certificate* in the form) or `tls_ca`.

In an MQTT device's connection editor (⋯ → **Edit connection…**), the topic, the topic variables and the
password show as ••••, because the topic and its variables can carry the
GX's portal id. The eye next to each reveals it. Topic variables are
`name=value` pairs separated by commas; a value that itself contains a
comma followed by `name=` writes that comma as `\,`. The keepalive is
set there too: as the template says, its own (every 5–3600 s), or off.

**The GX's batteries and sensors are its components.** The template
declares two kinds, and a GX holds as many of each as it sees:

| Component | Reads |
|---|---|
| `battery` | a battery monitor (SmartShunt, BMV: SOC, consumed Ah, time to go, its history) or a BMS on VE.Can (Seplos, Pylontech…: SOH, cell extremes, charge limits, modules, alarms) |
| `temperature` | a temperature service: a RuuviTag or another BLE sensor (temperature, humidity, pressure, sensor battery) or a wired input |

On the GX's page, the **Components** card lists them.

- **Find on the device** asks the GX what it holds and lists every battery
  and sensor with its product and the name set on the GX. *Add* takes one.
  Nothing is written to the GX.
- **Adding by hand** takes the instance shown on the GX (*Settings →
  Devices*, or VRM's device list), for example 288 or 22.

Each component is a device of its own for its values, history, rules and
attributes. Its id is `<GX>-<type>-<instance>` (`victron-gx-battery-288`) and
it publishes under `mbg/devices/<id>/…`. It has no connection of its own: it
reads through the GX's, so a GX with five components is still one connection
and one republish. Its page shows what it is part of. It is renamed, switched
off or removed on the GX's card. Removing it keeps its measurement selection,
so adding the same instance again resumes it.

A field a model does not have never arrives. Components are read-only; a
battery's alarms count on its page and in alerts. Writing through a component,
and components on Modbus or HTTP devices, are not there yet.

---

## 14c. Rules — the declarative controller

A **rule** decides *when* a command (§14b) runs and with *what* parameters:
it watches a signal built from live registers, waits for it to settle, and
asks its target for what it wants — an over-voltage limit on an inverter, a
restore when the grid is gone. It is declarative on purpose (inputs → a
signal or a condition with time semantics → a command), never a scripting
host; anything beyond it stays in Node-RED, which speaks to the same
commands. Two things an external controller does not give you: the loop is
**closed** (the read-back is already in the store, so the rule re-commands
on drift, not on a heartbeat) and it **fails closed** (a stale signal never
relaxes a limit).

### 14c.1 Set one up from the UI

1. The target must offer an **enabled command** (§14b.1); only such targets
   are listed.
2. **Automations** → **New rule**. Kind first: *Steps* (thresholds → value),
   *Condition* (true / false) or *Trim* (nudge up / down until the signal
   sits in a band). Target: a unit, or a whole group (the
   command fans out per unit). Signal: an expression over live values
   written `device.register` — the calculated-register grammar (`min`,
   `max`, `avg`, `abs`, `+ - * /`; hyphenated ids are fine). Then the steps
   table (*signal at or above → ask for*, label, *Immediate* = the
   emergency path), *Normal again under* (the dead band), the valid signal
   range and *max step*, the stale and disable policies and the timing
   fields — each with its default and a one-line hint. **Preview now**
   shows what the rule would see and want this second, nothing kept.
   A *Steps* rule also has an **Advanced / tuning** section with five
   opt-in keys: `resume_on_boot`, `step_down_margin`,
   `timing.boot_wait_s`, `timing.urgent_retries` and
   `timing.step_down_hold_s` (the margin shows its live upper bound). An
   empty box leaves the key out; a typed 0 is kept; a value out of range is
   refused under its box. What each does and its range:
   [rules.md §3.1](rules.md#31-over-voltage-protection-on-one-inverter-steps).
3. **Save.** A new rule is saved in **shadow**: it evaluates, decides, logs
   and publishes — and writes nothing. Watch its card: state in words,
   signal, **want → actual** per unit with the actual's age, the last
   decision and its reason, **Decisions** (the log).
4. **Arm…** — a separate button with a confirmation that names the target.
   Arming needs `security.allow_writes` and an authenticated caller, and is
   audited. *To shadow* takes it back.

Also on the card: **Clamp…** (a ceiling on what the rule may ask, for a
stated number of hours), **Pause…** (an override, in minutes, so you or
another system can command the target), enable/disable, Edit, Delete.
While a rule is forced or paused, **End the force** / **End the pause** is the
first button on its page and is in the list too: one tap. When it is both, nothing is sent
and both buttons are there. A force or a pause that somebody else changed meanwhile is not ended: the page says what stands now. Right after it the page
says what is asked now, and in how many seconds the gateway acts on it.

### 14c.2 The same thing in `rules.yaml`

Rules live in `config/rules.yaml` (they span devices), written by the UI
and the API, included in snapshots and backups (§15).

```yaml
rules:
  - id: ov-inv1
    label: Over-voltage protection · inverter 1
    enabled: true
    mode: shadow                                 # shadow | armed
    target: { device: pv-u1, command: power_limit }   # or {endpoint: pv, group: inverters, command: …}
    kind: steps
    signal: "max(pv-u1.voltage_l1_n, pv-u1.voltage_l2_n, pv-u1.voltage_l3_n)"
    signal_valid: { min: 100, max: 350, max_step: 10 }
    stale_after_s: 60
    steps:                                       # ascending; the highest matching step wins
      - { at: 250.0, value: 80, label: Warning }
      - { at: 251.0, value: 70, label: Moderate }
      - { at: 252.5, value: 60, label: Severe }
      - { at: 253.0, value: 50, label: Emergency, fast: true }   # no debounce
    release_below: 248.0                         # normal only under this (dead band 248..250)
    normal: { value: 100 }
    params: { revert_s: 0, ramp_s: 10 }          # sent with every want
    timing: { every_s: 2, debounce: 3, min_interval_s: 30, reassert_s: 120 }
    on_stale: hold                               # hold | safe | a number (fail closed to it)
    on_disable: safe                             # safe | hold

  - id: grid-lost-restore                        # a condition: true → A, false → B (or nothing)
    target: { endpoint: pv, group: inverters, command: power_limit }
    kind: condition
    when: "pv-meter-240.frequency < 45 or pv-meter-240.voltage_ln_avg < 100"
    then: { params: { value: 100, revert_s: 0 } }
    else: null
    timing: { every_s: 2, debounce: 2, min_interval_s: 60 }
    stale_after_s: 30
```

**Moving rules.** **Export** (all, or one from its card) gives a YAML file
of definitions; **Import** checks every rule against this gateway
first (*new* / *replaces* / *already here* / *cannot import*, with the
reason) and then saves the valid ones. Imported rules always arrive in
shadow, and an armed rule is never replaced by an import. Recipes and the
workflow: **[rules.md](rules.md)**.

Defaults and bounds: `every_s` 2 (0.5–3600), `debounce` 3 (1–100 samples),
`min_interval_s` 30, `reassert_s` 120 (0 = never), `stale_after_s` 60,
`on_stale: hold`, `on_disable: safe`, `mode: shadow`. `release_below` must
sit at or under the first step; `normal` is required. The read-back
tolerance is the command's `verify` tolerance. More:
[rules.md](rules.md).

### 14c.3 How one evaluation goes, and what you see

Every `every_s` the runtime resolves the signal (its age is the **oldest**
input's), reads the target's read-back from the store, and asks for one
**decision**:

1. **Validity** — a sample outside `signal_valid.min/max` is *ignored*
   (counted). A change larger than `max_step` against the last accepted
   reading is *held* until the next sample confirms it: a one-sample
   artefact never reaches a step, not even a `fast` one; a real jump costs
   one poll interval. Age past `stale_after_s` → state **stale**: `hold`
   keeps the last want, `safe` asks for the command's `safe`, a number asks
   for that value.
2. **Desired** — `steps`: the highest step with `at <= signal`; none and
   signal under `release_below` → `normal`; in between → keep the current
   state. `condition`: `then` / `else`; with `release`, the answer is
   latched — once `when` held it stays `then` until `release` holds
   (hysteresis, see [rules.md §3.5](rules.md#35-a-heat-pump-buffer-thermostat-condition-with-a-release)).
   `trim`: over `above` → one `step` up (or `gain` × the distance past it,
   at most `step`), under `below` → one down, within `min`..`max` and
   `off_value` under `min`. It takes one adjustment at a time, each sent and its
   `min_interval_s` waited out before the next, starting from the
   read-back ([rules.md §3.6](rules.md#36-a-drive-that-soaks-up-the-solar-surplus-trim)).
   **Time and timers:** expressions also read the clock (`hour()`,
   `weekday()`, `between("10:00", "16:00")`, in `ui.timezone`) and the
   rules' counters (`run_today_h("id")`, `starts_today("id")`). The timers
   are `for_s`, `off_for_s` (the same wait, before switching off), `min_on_s`, `min_off_s`, `max_on_s` (with a rest) and
   `max_starts_per_h`. They hold a start or a stop, never the stale-safe
   path ([rules.md §1](rules.md#1-before-you-write-one)). *Do not stop while*
   (`keep_on_while`) holds a stop while a condition is true, 20 minutes at
   most unless you say otherwise: a heat pump finishes its defrost.
   `schedule`: the last entry `{days, at, value}` already reached (up to a
   week back), or `off_value` while its optional `when` is false
   ([rules.md §1](rules.md#1-before-you-write-one)). A **force** (`POST
   /api/rules/{id}/force`, the card's *Force…*, MQTT `{"force": …}`) asks
   for a value for up to 24 h whatever the signal, then the rule decides
   again.
   **Several rules on one target** (phase 3): each rule has a `layer`
   (safety 90, manual 70, schedule 50, optimize 30) or a `priority`; the
   target's channel combines by priority (the highest with an opinion
   wins), `min` or `max` (limits); a rule that loses *yields*. Safety rules
   are never paused from outside. The channel's protection (`min_off_s`,
   `max_starts_per_h`…) holds every writer
   ([rules.md §3.9](rules.md#39-several-rules-on-one-target-layers)).
   **Sequences** (Rules page, `config/sequences.yaml`): commands in order
   with `wait_s`, `wait_until` and `check`, undone by `on_abort` when a step
   fails or the run is cancelled; run from the card, the API or MQTT
   `mbg/sequences/<id>/run` ([rules.md §3.10](rules.md#310-sequences-commands-in-order)).
   Then the **clamp** folds in
   (`want = min(want, clamp)`; it never expires *into* a step). A value the
   rule already holds, or waits to send, keeps to a new clamp from the next
   evaluation on.
3. **Debounce** — a new desired needs `debounce` consecutive agreeing
   **samples** (distinct readings, not ticks); `fast` steps skip it.
4. **Send** — if the read-back already matches, nothing is sent; less than
   `min_interval_s` after the last command → *hold (rate limit)*. **Armed**:
   the command runs through the same path as every face (`via: rule:<id>`,
   same gates, audit and `…/cmd/result`). **Shadow**: *shadow (would run …)*.
   **Asked again at the bus.** Just before an armed rule's write goes out,
   under the bus lock, the gateway asks once more whether it still stands:
   **paused** since (an `override_s` writer or an operator), **capped** (over
   a clamp set meanwhile), **yielded**
   (another rule won the channel meanwhile — a force, a new want, a lower
   limit), or **held** (the channel was written since — a refresh, a
   dead-man revert, another rule — and its pace holds it). Such a write ends
   `cancelled` (`dropped: paused|capped|yielded|held`), is audited, counts as no
   failure, and the decision log reads *cancelled — held: …*; the rule sends
   it again when it may. Urgent wants are never yielded or held; a release
   write is never asked.
5. **Closed loop** — with nothing new to ask, the read-back is compared to
   the want: off by more than the tolerance for longer than `reassert_s` →
   *reassert*; read-back missing or older than 3 × its poll interval →
   *sweep* (polled now, at most once a minute) rather than a blind write.
   A reassert meets the channel's pace like any other write (§14b.3): the
   decision log reads *drift seen — <channel>: …*, the drift is kept, and the
   correction goes out the first tick the channel allows. **Emergency
   wants never wait for a pace** — a `fast` step, a stale `safe` or fixed
   value, a rest after `max_on_s`; the rule's own `min_interval_s` still
   applies. A `steps` rule with a `fast` step may not drive a paced channel:
   saving or arming it is refused (422), and so is giving that channel a
   pace while the rule is armed. A drift held more than 5 minutes shows as
   `drift_held_s` / `drift_held_long` in the rule's state and on the Status
   page.

Published: the retained **`mbg/rules/<id>/state`** `{mode, enabled, state,
signal, units: {<unit>: {state, want, clamp, paused_until, last_action,
ignored, guarded}}, decision, reason, ts}` on every change;
**`mbg/rules/<id>/event`** on transitions; the event log and Status page; a
**`rule_event`** point in the unit's InfluxDB bucket for every state or
want change and every command sent (tags `device`, `rule`, `state`,
`action`, `result`; fields `signal`, `want_value`, `actual`, `reason`) —
the history Grafana reads; the decision ring (200 per rule,
`GET /api/rules/{id}/decisions`). Three failed commands in a row raise an
alert (§12); the rule keeps trying at `min_interval_s`.

**`mbg/rules/<id>/set`** accepts `{"enabled": false}`, `{"clamp": {"max":
60, "expires_s": 7200}}` / `{"clamp": null}`, `{"override_s": 900}` and an
optional `source` (audited). Retained messages are dropped; anyone who can
publish on your broker can do these, so keep the broker authenticated.
**Arming is not available over MQTT** — only the UI and the API.

### 14c.4 Safety notes

- **New rules are shadow.** Arming is a separate, confirmed, audited act
  that needs `security.allow_writes` and login or an API key. Use the
  shadow period: want vs actual on the card is the evidence.
- **One owner per target + command.** An armed rule owns its target: a
  command from the API, MQTT or HA answers `409 rejected: owned by rule
  <id>` unless it passes `override_s`, which pauses the rule (audited,
  visible on the card). Two armed rules share a target only as layers of
  its channel (§14c.3): the highest layer with an opinion wins. In shadow
  the target stays with external callers, so an existing controller keeps
  working during the trial.
- **Fail closed.** Stale never relaxes: `hold` keeps a curtailment that is
  already on; a number (`on_stale: 80`) is the choice when blind should mean
  throttled — but where phase voltages read 0 V once the inverters sleep, a
  fixed value would be written to sleeping inverters every evening, hence
  `hold` by default. **Leaving a limit standing is refused**: disabling,
  un-arming or deleting an armed rule that moved its target away from the
  command's `safe` values runs `safe` first (`on_disable: safe`).
- **Gateway restart**: `rules.yaml` is reloaded; only clamps and pauses
  survive (`rules_state.json`, with a second copy for when it is damaged; with
  neither readable, a motor that has a shortest stop waits that long before it
  may start). State is rebuilt from live values, debounced
  as usual; a want the device already holds is not sent, so a restart never
  produces a surprise write. A rule whose target or signal no longer
  resolves shows *cannot run* and does nothing. **Device reboot**: the
  read-back drifts from the want and after `reassert_s` the rule
  re-commands — unless the read-back is too old, in which case it sweeps
  first. With writes off globally an armed rule's decisions are recorded as
  `rejected` and the alert fires after three.
- **Group targets** fan out per unit — per-unit want, actual and decisions;
  the rule's state is the worst unit's; a refusing unit does not stop the
  others.

### 14c.5 Troubleshooting

| Symptom | Check |
|---------|-------|
| The card says *cannot run* | the target does not offer the command (not enabled on the group), or the signal names a register that does not resolve — the error is spelled out on the card |
| State stuck at *stale* | the oldest input is older than `stale_after_s`: a source down, a wrong device id in the signal, or a value polled slower than the timeout (a 60 s poll group under `stale_after_s: 60` goes stale between reads) |
| Many *ignored* / *guarded* on the state topic | the signal leaves `signal_valid` (0 V at night is normal) or jumps more than `max_step` — a lone artefact was held; if it repeats, the max step is too tight for that source |
| The rule wants a step but nothing is sent | shadow (*would run*), rate limit (*N s to go*), debounce (*2/3 towards Warning*), or the read-back already matches |
| Node-RED / HA commands now return 409 | an armed rule owns the target — pass `override_s`, use *Pause…*, or put the rule back in shadow |
| Arm is refused | `security.allow_writes` off, no login / `API_KEY`, or the rule cannot run (the reason is on its card) |
| *reassert* every couple of minutes | the device does not hold the want (its own revert timer, a second writer) — read `…/cmd/result` and the Decisions log |
| Decisions read *cancelled — held / yielded / capped / paused* | the write was asked again at the bus and no longer stood (§14c.3 step 4); the rule sends it again when it may — nothing to fix unless it repeats |
| *drift seen — <channel>: …* and the correction waits | the channel's pace (`min_interval_s`, `min_off_s`, starts per hour) holds it; the Status page names a rule held over 5 minutes |
| Alert *rule … cannot apply …* | three failures in a row: writes off, unit write-locked, guard failing (model 123 / scale factor), no Modbus source — run the command by hand from the unit's Commands tab to see the reason |

---

## 15. Config safety: snapshots, rollback, backup

Settings → **Backup & Restore**.

- **Automatic snapshots** — every successful config change (devices,
  registers, templates, virtual meters, settings) takes a snapshot of the
  whole config bundle (2 s debounce coalesces bursts). 50 kept; manual
  snapshots with a note anytime.
- **Semantic diff** — any snapshot diffs against the live config or another
  snapshot **key by key** (not line noise): *what would a rollback undo*.
  Secret values are masked.
- **Rollback** — restore replaces every file the restore point holds, after
  taking a `pre-restore` snapshot, so a rollback is itself reversible. Rules,
  sequences and virtual meters the restore point does not have at all are kept
  as they are, and the result names them. A restore cut short by a power loss
  is completed at the next start.
- **A restore or an import locks writes by default.** Before it applies,
  the dialog says what the bundle would re-enable — devices, components and
  installation units with writes unlocked, enabled command bindings on them
  and, for a snapshot restore, armed rules — and offers **Lock all writes
  (recommended)**, the default, or **Keep the backup's own write states**.
  With the lock, every write path is locked as the configuration loads,
  before any device is re-bound or started, so nothing the bundle armed can
  write until you unlock it deliberately. Locking writes also **suspends
  the rules that write** (an over-voltage rule included) until you unlock;
  keep that in mind on a site that relies on one. In the API:
  `dry_run=true` (only the disclosure, `would_unlock`) and `lock_writes`
  (default `true`; the answer carries `write_locked_forced`). Every armed
  Virtual BMS is disarmed by an import or a restore.
- **Devices after an import or a restore** — devices the bundle adds are
  started and devices it removes are stopped, without a restart (unless
  `apply=false`, which only stops removed ones). A device whose connection
  the bundle moved (another host, port, bus, broker or CAN channel) keeps
  its old connection and **refuses writes until the gateway is
  restarted**. A change of the primary device (`primary_device`) needs a
  restart too. The answer's `restart_required` is `true` whenever the
  configuration holds any device other than the primary — a conservative
  flag; a restart is needed only for the two cases above and for a device
  that stays but reads other registers now (it keeps the old list until then).
- **Last-known-good (LKG) boot seatbelt** — after ~5 minutes of healthy
  uptime the bundle is marked LKG. If `config.yaml` fails to parse at boot
  (bad manual edit, torn write), the gateway restores LKG automatically and
  boots — an unattended box comes back up. A corrupt file also blocks saves
  (a copy is kept as `config.yaml.bad`) so defaults can never overwrite your
  real config.
- **Config self-healing (`config.yaml.good`)** — independently of snapshots,
  every good load keeps a `config.yaml.good` copy; a later corrupt edit falls
  back to that **last-known-good** file (never bare defaults), so the primary
  keeps polling the right host through a bad edit. The condition surfaces as
  `config.healthy` in `/api/status` and is raised as an alert; saves stay
  disabled until the file is repaired. The heal also catches the sneaky
  case of a file that still *parses* but is a truncated husk (empty file,
  bare scalar, cut before the sections every save writes): a plausibility
  gate routes it through the same `.bad` + heal path, and a snapshot that
  would *lose devices* is never promoted over the existing `.good` (an
  intentional device removal refreshes `.good` via the save itself). The
  register selections get the same contract: `selected_registers.json` —
  the primary's **and every device's** — keeps its own `.good`/`.bad`
  pair, so a truncated selection heals instead of silently emptying every
  poller.
- **Backup export/import (ZIP)** — for portability between hosts. The
  export **strips secrets** (MQTT/Influx credentials, password hashes,
  webhook/REST-push headers) and host identity by default;
  `include_secrets=true` requires the admin role (the API key stands in
  only while login is off) and is audit-logged. Import (raw ZIP body, ≤25 MB) **merges** over the live
  config so stripped secrets survive, and takes a `pre-import` snapshot
  first. Snapshots, by contrast, are full-fidelity local restore points —
  downloading one is gated like a with-secrets export.

**What goes into a backup/snapshot:** `config.yaml`, each device's selected
registers, the user's device templates, `virtual_meters.yaml` + the
virtual-meter templates under `config/templates/`, calculated-register
presets, the MQTT finder's own rules, the rules (`rules.yaml`) and the
sequences (`sequences.yaml`). In a backup every rule is stored **in shadow**; a
snapshot keeps it as it is. The passkey registry
(`passkeys.json`) goes **only** into the with-secrets backup
(`include_secrets=true`) and into snapshots — otherwise a restore would
unlock authentication.

**What does NOT go in (and how to save it separately):**
- `audit.jsonl` / `events.jsonl` — operational history, self-rotating; copy
  them manually if you need them for analysis.
- `write_leases.json` — ephemeral by design (leases rebuild themselves).
- `service_tokens.json` — the tokens of other programs open this gateway: make
  new ones after a move.
- `.env` (the stack's four passwords) and the history in InfluxDB. The whole
  table, with the commands: [operations.md](operations.md#what-to-back-up).

**What an import does with rules and sequences.** They are added to the ones
that are here. A rule arrives **in shadow**, whatever it was: look at its
preview and arm it. A rule that is armed here is not replaced, one that a save
would refuse is left out, and the page names both. A backup of an older version
holds no rules: the page says so, and yours stay.

**Pitfall:** snapshots live under `config/snapshots/` inside the config
volume — they protect against bad edits, not against losing the volume.
Keep an exported ZIP somewhere else too.

**Disaster recovery (lost host / lost volume), start to finish:**

1. On the new host, install as in [§2](#2-install-docker). Have the old `.env`?
   Copy it instead of making a new one: the passwords of the broker and the
   database stay the same. The fresh gateway boots with first-run credentials
   (printed once in the log).
2. Log in, go to Settings → **Backup & Restore** → **Restore backup**, upload your
   exported ZIP (a with-secrets export restores passkeys and device
   credentials too; a sanitized one asks you to re-enter secrets). With a new
   `.env`, paste the new InfluxDB token in Settings → InfluxDB.
3. The import applies config, devices, register selections, virtual meters
   calculated presets, rules and sequences in one shot, with every write path **locked**
   (the default): unlock each device deliberately once it reads right. A
   device the backup moved to another connection keeps refusing writes
   until a restart — when in doubt, restart the container
   (`docker compose restart multi-bus-gateway`) so every poller starts from
   the restored definitions.
4. Read each rule's preview and arm it again; make new service tokens. Put the
   history back if you have its archive
   ([operations.md](operations.md#the-history-and-the-other-volumes)).
5. Re-check: `/health` says `ok`, Status shows every device polling,
   and your ESS/consumers reconnect to the virtual-meter ports on their own.

---

## 16. Security

**Login is ON from the first run** — a fresh install generates an admin
password (printed once to the log) and enables authentication. The remaining
layers (IP allowlist, API key, TLS, canonical URL) are opt-in — turn them on
from **Settings → Security** as exposure grows. Defense in depth: each layer
applies independently.

> **The bundled stack has its own doors.** The default compose also exposes
> the broker (`1883`/`9001`, authenticated since 3.81.0 with
> `MQTT_USERNAME`/`MQTT_PASSWORD` from `.env`), MQTT Explorer (`4000`, an
> unauthenticated viewer — off unless `--profile debug`, host-local when on),
> InfluxDB (`8086`) and Grafana (`3000`,
> login `admin` / `GF_SECURITY_ADMIN_PASSWORD` from `.env`). On anything
> beyond a trusted LAN, set the four required secrets in `.env` (the
> broker refuses the example placeholder), keep `STACK_BIND=127.0.0.1`,
> and drop the port mappings you don't need.

### 16.1 Login & roles

One **admin** account, plus optional **operator** and **viewer** accounts:

| Role | Can | Cannot |
|---|---|---|
| `viewer` | see everything (GET), run the on-demand register queries | change anything |
| `operator` | live actions: diagnostics, bus trace, discovery, device and installation tests, payload samples, **Modbus writes** and commands (within template bounds), sequence runs, alert test, register reload, own passkeys | anything that lands in a config file (devices, registers, templates, vmeters, settings, snapshots), audit trail |
| `admin` | everything | — |

Passwords are hashed (PBKDF2-SHA256, 600k iterations); leave a password
field blank on save to keep the current one. **Enabling login with a blank
or default `admin` password is refused at every entry point** — the UI
route, a hand-edited `config.yaml`, a config import and a snapshot restore
all hit the same guard, so no path yields a gateway that *looks* locked
but accepts `admin/admin`. Failed logins are locked
out per IP (`lockout_threshold` / `lockout_minutes`, defaults 5 / 5 min).
Sessions are HttpOnly cookies, 7-day sliding with a 30-day absolute cap
(3.80.0: the cookie is re-issued as the session slides, so a tab used
daily stays logged in until the cap), persisted as SHA-256 token hashes in
`config/sessions.json` — a container restart keeps you logged in.
Rotating any password revokes **every** session (an old cookie can't outlive
the rotation) — except the author's: the security save re-issues your own
session, so changing passwords never logs *you* out mid-task. The same holds
when a backup import or a snapshot restore changes credentials (3.84.0): all
sessions are revoked, the restoring admin's is re-issued, the passkey
registry is reloaded from the restored file, and passkeys of accounts that no
longer exist are pruned. The audit trail is admin-only.

### 16.2 Passkeys (WebAuthn)

Passwordless login with a platform authenticator or security key. Enroll
from the user menu (each account manages its own; admin sees all).
Requirements and pitfalls:

- Browsers run WebAuthn only in a **secure context**: open the UI via
  `localhost` (on the box) or via a **hostname over HTTPS** (e.g.
  `gateway.lan` behind Traefik). A raw IP address is rejected — the RP ID
  must be a hostname.
- A passkey is bound to the hostname it was enrolled on; a different name =
  enroll again.
- Passkey login shares the password lockout, and you can enroll **before**
  enabling login, so you're never locked out mid-migration.

### 16.3 HTTPS & reverse proxy (Traefik)

- **Built-in TLS**: point Settings → Security at a cert + key under
  `config/`, or leave blank to auto-generate a self-signed pair
  (**restart to apply**; browsers will warn on self-signed). Generated
  private keys are created mode `0600`.
- **Behind a reverse proxy** (recommended for real certificates): terminate
  TLS in Traefik/nginx/Caddy and set `ui.trusted_proxies` to the proxy's IP
  (e.g. the Traefik container's address). Only then are `X-Forwarded-For` /
  `X-Forwarded-Proto` honored — otherwise the IP allowlist, login lockout
  and audit trail would all see the proxy instead of the real client, and
  session cookies wouldn't be marked Secure. Empty (default) = trust
  nobody. Minimal Traefik idea: route `gateway.example.com` → `:8080`, and
  add the gateway container's network IP to `trusted_proxies`.
- **Canonical address** (`ui.canonical_url`): once the box is reachable by a
  proper hostname over HTTPS, set this (e.g. `https://gateway.lan`). The UI
  then injects a tiny client-side redirect that steers any visitor who opened
  it by raw IP or plain HTTP onto the canonical origin — so cookies, passkeys
  and HSTS all bind to the one hostname. It's a browser-side steer, not a
  server redirect, so the IP is never *blocked*: append **`?local`** to the URL
  to stay on the IP (it sets a sticky `mbg-stay-local` flag in that browser),
  which is the escape hatch when DNS/the proxy is down and you must reach the
  box directly.

### 16.4 IP allowlist

`security.allowlist` — one IP/CIDR per line (e.g. `192.168.1.0/24`); empty
= open. Loopback is always allowed; it also guards `/ws` and `/health`.
`/metrics` has its own rule (§17): a scraper outside loopback must be in
`security.metrics_allowlist` (or admitted by a set `allowlist`). The card shows *your current IP* so you don't lock yourself
out. **Docker note:** behind the default bridge network, clients often
appear as the docker gateway IP — check "your current IP" and allowlist
what you actually see, or use host/macvlan networking for true per-client
filtering. Locked out anyway? Edit `security.allowlist` in
`config/config.yaml` and restart.

### 16.5 API key

Set `API_KEY` in the environment to require `X-API-Key` on every
state-changing request, independent of login — useful for scripts and CI.
Read-only GETs and the on-demand query POSTs stay open.

### 16.5b Browser hardening

State-changing requests from a **different site** are rejected outright
(`Sec-Fetch-Site` / `Origin` checks — a drive-by page in the operator's
browser cannot fire configuration changes), on `/ws` too. Standard security
headers are applied, including on the login shell; the Content Security
Policy allows no inline script (`script-src 'self'` — the UI has no inline
event handlers, every action is a `data-action` attribute), so a value that
slips through output escaping still cannot execute. The canonical-URL value
is output-escaped against stored-XSS. Secrets never round-trip to the
browser: exports, env listings and logs redact tokens and password hashes.

### 16.6 Audit trail

Append-only JSONL under `config/audit.jsonl` (2 MB per file, the current
file + 5 rotated):
logins (including failures and lockouts), passkey events, **every Modbus
write**, config exports/imports, snapshot restores — with user, IP, action,
target, status; secret values in payloads are redacted before they are
written. View/filter it on the Status page (admin), or export CSV via
`GET /api/audit/export.csv`.

---

## 17. Observability: Status, /metrics, events

- **Status page** — top to bottom:
  - the **verdict**: *all working*, or the count of errors and warnings,
    with the version, the uptime and the gateway's role (a standby says
    that the active gateway polls);
  - **summary cards** — *Devices* and *Installations* (online / total,
    asleep), *Outputs* (connected / enabled), *Automation* (rules) and
    *Gateway* (CPU), each marked ✖ or ▲ when it holds a problem; a card
    opens its tab;
  - **Needs attention** — one line per problem, worst first, each a link
    to where it is; *Show all N issues* when there are more;
  - tabs: **Devices** (per-device health — connected, poll rate, error
    taxonomy, staleness, latency — with search and *All / Problems /
    Disabled*), **Installations**, **Outputs** (MQTT, InfluxDB, the alert
    channels with **Test**, the Klopot destination and its last delivery,
    where data goes), **Automation** (rules, sequences, command lanes),
    **Gateway** (CPU, memory, threads, file descriptors, connections, buses,
    and the **clock** against an NTP server's when one is set in Settings →
    General: amber over 2 s, or after an hour without an answer; one time server
    for all devices: [install.md](install.md#i-the-same-clock-on-every-device-ntp);
    the **versions**: what runs and, with *Say when a new version is out* on in
    Settings → General, the latest release. A new one is also said above the
    tabs, until you update or press **Not now**)
    and **Events** (the event log, searchable, by source and severity).
  Values that stopped updating are marked as such; a failed refresh says
  so in words and keeps polling.
- **`/metrics`** — Prometheus text format, no login required (a scraper
  can't log in); counters and health only, never config. **Who may read
  it:** loopback always; a peer inside `security.metrics_allowlist`; and,
  when `security.allowlist` is set, the peers it admits. With both lists
  empty only loopback gets an answer — any other scraper gets **403**. Add
  the scraper's IP or subnet to `security.metrics_allowlist` in
  `config.yaml` (or `POST /api/config/security`; the Security tab does not
  show it yet); that list opens `/metrics` only, not the UI or the API. Series: `gateway_device_up/poll_rate/reads_total/
  errors_total/read_latency_ms/staleness_seconds/health`,
  `gateway_mqtt_connected/published_total`,
  `gateway_influx_connected/written_total/buffer_points/dropped_total`,
  `gateway_vmeter_up/requests_total/request_rate/errors_total/connections/
  quality`, the gateway's own `process_resident_memory_bytes` and
  `process_cpu_seconds_total`, and a listen-only bus's counters once per bus as
  `gateway_bus_*_total`; with an NTP server set, `gateway_clock_offset_seconds` and
  `gateway_clock_answer_age_seconds`. `gateway_device_up` is 1 while the device gives
  data (or sleeps with the sun), 0 once it is silent, even with the
  connection still open. Scrape example:

  ```yaml
  scrape_configs:
    - job_name: multi-bus-gateway
      static_configs: [{ targets: ["gateway:8080"] }]
  ```
- **`/health`** — container probe. Returns HTTP 503 **only** when an
  enabled virtual meter is genuinely down (something a restart may fix); a
  device that is down makes the body say `degraded` (`down` when all of them
  are), with counts in `devices`, but stays HTTP 200 —
  restarting the container can't fix your wiring, and the vmeter watchdog
  already fail-safes consumers.
- **Event log** — persisted ring (`config/events.jsonl`, up to 30 000
  entries or 8 MB: a month and more at a normal rate): read failures, sink connect/disconnect, vmeter lifecycle, rollbacks, alerts.

---

## 18. Languages & timezone

- **Languages** — the UI ships English and Romanian; the selector is in the
  title bar, on a phone in the menu. Languages are plain files: copy `ui/languages/en.json` to
  `<code>.json`, translate, and it appears in the selector — no rebuild.
  A count uses the language's plural forms (`key.one`, `key.few`,
  `key.other`…); `python tools/i18n_check.py` lists what a translation still
  misses. See `ui/languages/README.md`.
- **Timezone** — Settings → General. An IANA zone (validated) that drives the
  monthly-energy calendar boundaries; applied live. Default
  `Europe/Bucharest`.

---


## 18b. Running on constrained hardware (Raspberry Pi)

Multi-Bus Gateway runs comfortably on a Raspberry Pi 3/4/5 or a low-power
Intel box. It is frugal by design — at a typical single-meter install it uses
~90 MB RAM and a few percent CPU, with bounded buffers and no leaks.

**The one thing that matters on a Pi: the realtime poll interval.** Everything
the gateway does per value (read, parse, publish, buffer) happens under one
Python GIL, so total CPU scales with *polls per second*, and a Cortex-A53 core
is ~8–10x slower than a desktop Intel core. RAM and thread count are never the
wall — the CPU at a fast cadence is.

**Capacity envelope (measured + projected):**

| Setup | RSS | Threads | RPi 3 CPU @ realtime 1 s | RPi 3 @ 250 ms |
|-------|-----|---------|--------------------------|----------------|
| 1 device | 65–80 MB | ~14 | 3–5 % | 10–18 % |
| 5 devices + 3 vmeters | 90–110 MB | ~30 | 15–20 % | 55–75 % |
| 10 devices + 10 vmeters | 130–160 MB | ~58 | 35–50 % | saturates a core |

**Recommended settings on a Pi 3:**

- Keep **realtime at 1 s** for general monitoring. Reserve sub-second polling
  (e.g. 250 ms) for the *one* register that drives a real-time control loop —
  a grid meter feeding an inverter export limit — not for the whole map.
- Use **normal (5 s)** and **slow (60 s)** poll groups for everything that is
  not control-critical (energy counters, temperatures, diagnostics).
- The interval floor is 50 ms; `0` is refused (it would flood the bus).
- A Pi 4/5 has ~2–3x the headroom of a Pi 3 — the 250 ms cadence is fine there
  for a small map.

**Rule of thumb:** an RPi 3 comfortably runs **~4–5 devices + ~3 virtual
meters** with realtime ≥ 1 s. Beyond that, scale *out* (a second Pi / host per
bus), not *up* — the GIL can't be scaled away inside one process.


## 18c. What consumers see when a source is lost

The gateway's core promise: **it never reports absence as a plausible value.**
When a device stops responding, a read fails, or a connection drops, no output
ever receives an invented `0`/`false`/last-guess. Absence stays absence — but
it *looks* different on each output, so a downstream system (Node-RED, Home
Assistant, a PLC, Grafana) must read the right signal.

### Per-output behaviour

| Output | On source loss | How the consumer detects it |
|--------|----------------|-----------------------------|
| **MQTT** | value topics stop updating; the retained topic holds the LAST value | subscribe to `<prefix>/status` (retained) + the LWT — `offline` means stale; do NOT trust a value topic alone |
| **InfluxDB** | no write → a **gap** in the series (never a flat-line of the old value) | `last()` + timestamp age, or a "no data" alert |
| **Virtual meter** | your chosen policy: `legacy` holds last words · `fail` returns a Modbus exception · `sentinel` serves SunSpec NA (NaN / 0x8000 / 0xFFFF) · `hold` holds up to a cap then fails. If ALL sources are stale the server stops (connection refused, like an unplugged meter). | the exception / refused connection, and the in-band **quality block at 61440** (state + age) |
| **HTTP push / output** | no new push (the last payload is not re-sent as fresh) | absence of an update; NaN/inf are rejected, never emitted as invalid JSON |

### The one thing to configure downstream

On **MQTT**, the retained *value* carries no per-value freshness stamp — the
freshness signal lives on the `<prefix>/status` topic and the Last-Will. A
consumer that reads only the value and ignores status can act on stale data.
This is why a control loop should gate on freshness (e.g. Node-RED's
`armed ∧ leader ∧ fresh-telemetry`), not merely on "I have a value". If you
need in-band freshness **without** MQTT, give the virtual meter the `fail`
policy and read the quality block at 61440.

### How this compares to other equipment

This behaviour follows the established standards rather than inventing its own:

- **SunSpec** (the de-facto solar/meter model) defines the exact "not
  accessible" sentinels — NaN for float, `0x8000`/`0xFFFF` for integers — that
  the `sentinel` policy emits, so a SunSpec-aware consumer understands it
  natively.
- **Home Assistant / MQTT**: the `<prefix>/status` availability topic + Last
  Will is the standard availability pattern the whole ecosystem consumes.
- **Time-series (InfluxDB / Prometheus)**: a gap (no write) is the idiomatic,
  correct representation of missing data — you never backfill a stale value.

Where common industrial Modbus gateways default to silently *holding the last
value with no staleness signal* — the dangerous footgun — this gateway offers
that (`hold`) only as an explicit choice, alongside the safer `fail` (a
meter-loss exception) and the in-band quality block. In short: nothing risky is
reinvented; where the industry has a footgun, the correct alternative is
provided.

## 19. Troubleshooting

| Symptom | Check |
|---------|-------|
| Modbus dot red | host/port/unit id correct? Modbus TCP enabled on the device? firewall? Use Diagnostics → probe: an exception answer still means the device is alive |
| Values look like garbage | wrong data type or word order — run the register probe and read the type×order matrix |
| A merged read fails with *illegal data address* | strict/gapped slave — set the device's `max_gap: 0` |
| UI shows an old version after update | a page open across the update shows *The gateway was updated* — press **Reload**; if the old page comes back, hard-refresh (a proxy may cache) |
| Virtual meter "stale / starting" | the source isn't fresh — check the device connection; the watchdog refuses to serve stale data by design |
| Consumer can't reach a virtual meter | port inside the published compose range? reachable from the consumer's network? watch the Logs tab for incoming reads |
| MQTT entities missing in HA | broker reachable? discovery enabled? check `docker compose logs` |
| InfluxDB write-retry warnings | URL/token/bucket correct? The client retries ~5 min, then the batch is recovered into the buffer and replayed — watch `replayed_total`/`dropped_total` |
| Login refuses to enable | set a new admin password first — the default `admin` cannot be used |
| Locked out (login) | wait `lockout_minutes`, or restart the container (the lockout counter is in-memory; sessions survive the restart) |
| Locked out (IP allowlist) | edit `security.allowlist` in `config/config.yaml`, restart |
| Passkey enrollment fails | you're on an IP URL or plain HTTP — use `localhost` or a hostname over HTTPS |
| Config broke after an edit | boot restores last-known-good automatically; the broken file is kept as `config.yaml.bad`; or roll back a snapshot from Settings → Backup & Restore |
| Writes return 403 | `security.allow_writes` off, no credential (login/API key), register not declared writable, or value outside `write_min`/`write_max` |
| A new device writes nothing / its setup values stay empty | it is write-locked, as every new device is — ⋯ → **Unlock writes…** (§5.2) |
| *This device was changed elsewhere since you opened it* (412) | another tab or an API client saved it meanwhile — **Reload the device** keeps what you typed and marks what differs; the Edit dialog re-applies your edits by itself and waits for **Save** |
| A serial port shows *not mapped* | the port is not in the gateway's container: add the `devices:` line (or `--device`) it shows, then recreate the container; for a USB adapter map its `/dev/serial/by-id/…` link |
| Add Device refuses Master on a bus | another device of this gateway only listens there (or the reverse): never two masters, never a poll on a listened bus — choose Listen-only, or disable the listener first |
| CAN interface cannot be picked | it is down or not listen-only — run the `ip link … listen-only on` command the step shows on the host, then **Refresh** (§5.5) |
| Check says *busy* or *409* | another preview or scan runs on that bus, or the bus is starting — **Run again** after a moment; at most 4 previews run at once (429) |
| A deleted device is missing from *Deleted devices* | its settings could not be kept at delete time (the toast said so), or it was **Forget**-ed |

Still stuck? Open an issue — include `docker compose logs` and your
(redacted) config.
