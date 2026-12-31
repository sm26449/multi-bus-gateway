# Writing a device template

A **device template** is the map of one kind of equipment: which values it
has, where each one sits, how to decode it and what to call it. Write it once
from the manufacturer's register list, and every device of that kind reads
the same way: same names, same MQTT topics, same InfluxDB fields.

This guide takes you from a page of the manual to live, correct values. It
covers Modbus TCP/RTU, HTTP/JSON and MQTT. You need no JSON unless you want
the advanced extras at the end.

- [1. What you need from the manual](#1-what-you-need-from-the-manual)
- [2. Three ideas that make or break a map](#2-three-ideas-that-make-or-break-a-map)
- [3. Three ways to write it](#3-three-ways-to-write-it)
- [4. Example: a Modbus meter from its manual (CSV)](#4-example-a-modbus-meter-from-its-manual-csv)
- [5. Example: HTTP/JSON and MQTT devices](#5-example-httpjson-and-mqtt-devices)
- [6. Test it on the real device](#6-test-it-on-the-real-device)
- [7. Changing a template later](#7-changing-a-template-later)
- [8. Sharing a template](#8-sharing-a-template)
- [9. Advanced: calculated fields, commands, display, scan recognition](#9-advanced-calculated-fields-commands-display-scan-recognition)
- [10. Troubleshooting](#10-troubleshooting)
- [11. Reference: every field of a register row](#11-reference-every-field-of-a-register-row)

---

## 1. What you need from the manual

For a **Modbus** device, find the register table (usually titled *Modbus
map*, *Register list*, or *Communication protocol*). For each value you want:

| You need | Manual says it as | Example |
|---|---|---|
| **Address** | Address, Register, Offset, Hex address | `0x0000`, `40001`, `30013` |
| **Function code** | Holding / input register, FC03 / FC04, Read Holding | holding = FC3 |
| **Data type** | Float, Int32, UINT16, U32, "2 registers" | float = 32-bit IEEE |
| **Scale** | ×0.1, /10, Resolution 0.01, Unit 0.1 V | ×0.1 → scale 10 |
| **Unit** | V, A, kWh, Wh, % | V |

You also need, once per device: the **word order** of 32-bit values (§2.2),
the default **unit (slave) ID**, and for RTU the **baud rate, parity and stop
bits**.

For an **HTTP/JSON** device: one sample response of the URL, so you can point
at each value. For **MQTT**: the topic(s) and one sample payload.

## 2. Three ideas that make or break a map

### 2.1 Addresses: protocol address, not "register number"

The gateway uses the **protocol address**, which counts from 0. Many manuals
print the older 1-based **register number** instead, with the table built into
the first digit:

| Manual says | Means | Write in the template |
|---|---|---|
| `40001` | holding register, first one | address `0`, FC3 |
| `40101` | holding register | address `100`, FC3 |
| `30001` | input register, first one | address `0`, FC4 |
| `00001` | coil, first one | address `0`, FC1 |
| `10001` | discrete input, first one | address `0`, FC2 |
| `0x0000`, `0` | already a protocol address | address `0` |

Each function code reads its own table. **Coil 0, discrete input 0, holding
register 0 and input register 0 are four different things**, and a template
can hold all four, each with its own row and name.

If **every** address of a CSV import lies between 40001 and 49999 (or 30001
and 39999), the import warns you. If the manual numbers its registers from 1
without the 4/3 prefix ("register 1 = voltage"), subtract 1.

> When values come out shifted (the voltage shows in the current's place, or
> everything reads 0), the base is usually off by one.

### 2.2 Word order: the most common reason for nonsense values

A Modbus register holds 16 bits, so a 32-bit value (float, int32) spans **two
registers**. Devices disagree about which one comes first. Take 230.5 V as a
float, whose four bytes are `43 66 80 00`:

| Order | Registers on the wire | Used by |
|---|---|---|
| **ABCD** (big) | `4366` `8000` | the Modbus convention; most meters |
| **CDAB** (little, word-swapped) | `8000` `4366` | many meters, PLCs and inverters ("LSW first") |
| **BADC** | `6643` `0080` | rare |
| **DCBA** | `0080` `6643` | rare |

Read with the wrong order, 230.5 V becomes something like `-4.2e-39` or
`2.2e+12`. **The order belongs to the template, not to each row:** set it once
under *How the device is read → Word / byte order* (or in the CSV/YAML import
form).

**Not sure?** Pick ABCD, add the device, then open **Diagnostics → Probe**,
enter the address of a value you know (the mains voltage is ideal), and read
it. The probe shows the value decoded all four ways, side by side. Press the
button of the column that shows 230 V, and the template is corrected. Devices
reading with it restart and pick it up within seconds.

### 2.3 Scale and offset

The value the device sends is often an integer you must divide:

```
engineering value = raw ÷ scale + offset
```

| Manual says | Raw on the wire | scale | Result |
|---|---|---|---|
| Voltage, unit 0.1 V | 2305 | `10` | 230.5 V |
| Power, ×0.01 kW | 150 | `0.1` | 1500 W, if you want W |
| Temperature, offset −40 | 65 | `1`, offset `-40` | 25 °C |
| Energy, Wh | 123456 | `1` | 123456 Wh |

Scale is a **divisor**. To turn kWh into Wh (the gateway's standard for energy
fields) use `scale: 0.001`.

## 3. Three ways to write it

| Way | Best for | Where |
|---|---|---|
| **Visual editor** | small maps, fixing or extending one | Templates → **New**, or a user template → **Edit** |
| **CSV import** | a register table copied from a PDF/spreadsheet | Templates → **Import CSV** |
| **YAML import** | community maps (Home Assistant, evcc, mbmd…), maps with states/bit fields | Templates → **Import YAML** |
| **JSON upload** | a template exported from another gateway; the full format | Templates → **Upload** |

Built-in templates are read-only. **Duplicate** one to start from it.

### The visual editor

1. **Id, Name, Vendor, Model.** The id (`a-z 0-9 - _`) is permanent; the rest
   is for people.
   - **Kind of equipment** (`kind`): one of the built-in kinds — meter,
     inverter, battery, site, heat_pump, drive, ups, charger, sensor,
     converter, other (`other` for a generic map). Every device made from
     the map is filed under it, and a device type of that kind lists the map
     (`GET /api/device-templates?type=…`). Every bundled map declares one.
   - **Also suits these types of yours** (`types`): the user device types
     (Templates → Device types) the map fits besides its kind, e.g. a heat
     meter map for a type `chiller` that behaves like a heat pump. A list of
     type ids; a type unknown on another gateway is kept and simply matches
     nothing there.
2. **How the device is read:**
   - **Ways to reach it:** tick Modbus TCP and/or RTU, RTU listen-only, HTTP,
     MQTT. Ticking HTTP or MQTT adds the **json_path** (and **topic**)
     columns to the rows.
   - **Word / byte order** (§2.2).
   - **Default unit ID** and **Max registers per read**. Lower it to 40 or so
     if the device rejects long reads with an *illegal data address*
     exception.
   - **Pause between writes (s)** (`min_write_gap_s`): for an interface that
     relays writes slowly and stalls on a burst. The Samsung MIM-B19N waits
     for gaps on its own bus, so its map asks for 2 s. Two writes to the
     device are then at least that far apart.
   - **Single-register writes only (FC6)** (`single_register_writes`): for
     a device that refuses FC16. Every write to holding registers, from a
     command, a setup step or a raw write, goes out as one FC6 per
     register, in order, and stops at the first refusal. The Delta VFD-EL
     answers only FC3, FC6 and FC8 ([delta-vfd-el.md](delta-vfd-el.md)).
   - **FC16 writes only (never FC6)** (`fc16_only`): the opposite, for a
     device that hangs on FC6 or has no FC6 (Deye). Every write to holding
     registers goes out as FC16, one register included, whoever asks: a
     command, a rule, a setup step, a raw write or a lease that ends. A raw
     write with `prefer_fc6` is refused (422). A template cannot have both
     this and `single_register_writes`.
   - **Pause after connecting (s)** (`connect_settle_s`, Raw JSON only, in
     `protocol`): for a gateway that ignores the first seconds after a TCP
     connect, such as a Huawei SDongle or some serial bridges. Every new
     connection waits this long before its first request, once per
     (re)connect and never per read. The connection's own
     `connect_settle_s` overrides it, and an explicit `0` turns it off.
     Range 0..30. See [config-reference.md](config-reference.md).
   - **Heard only** (`listen_only: true`, Raw JSON only, in `protocol`): for
     a virtual-map bus whose mode each device chooses (`seplos_v2`,
     `seplos_v2-tcp`), a map whose rows are only ever heard on a bus another
     master polls. Saving a device from it with `connection.mode: poll` is
     refused ("choose listen"). The Seplos V2 inter-pack tap
     (`seplos_bms_v2_tap`, [seplos-v2.md §8](seplos-v2.md#8-a-parallel-bank-the-inter-pack-tap))
     carries it. `rtu_tap` and `can` listen by themselves and do not take it.
   - **Serial line** (`line`, Raw JSON only, in `protocol`): the vendor's
     default line, `{"baudrate": 9600, "parity": "N", "bytesize": 8,
     "stopbits": 1}` (each key optional; one left out is the gateway's
     default: 9600, N, 8, 1). The Add form offers it for a new bus; a bus
     that already has devices keeps its own line. Write it only from the
     manual or a device you checked: `deye_hybrid_1p` (9600 8N1) and
     `samsung_mim_b19n` (9600 8E1) carry it. Checked on save: baudrate
     300..4000000, parity N/E/O, bytesize 5..8, stopbits 1..2.
   - **Web API path** (`http.path`, Raw JSON only, in `protocol`): for an
     HTTP/JSON map, the path and query of the call on the device's host,
     starting with `/`, no spaces; `${unit_id}` stands for the device id
     behind the host, `${device_id}` for the gateway's id of the device (no other
     `${…}`). The installation wizard builds its Fronius URLs from it. The form then asks for the host and the id only. The
     Fronius Solar API maps carry it, e.g.
     `/solar_api/v1/GetMeterRealtimeData.cgi?Scope=Device&DeviceId=${unit_id}`.
   - **Who usually polls it** (`master_hint`, Raw JSON only, in
     `protocol`): one sentence, at most 300 characters, shown beside the
     **Role on the bus: Master / Listen-only** question when a device is
     added. The Eastron meters carry one: they are often an inverter's grid
     meter, polled by it.
   - **SunSpec map** (`sunspec: true`, Raw JSON only, in `protocol`): the
     map is read in SunSpec layout, so a bus scan recognises the device by
     the SunS marker at 40000 even though the rows start further on. The
     Fronius SunSpec maps carry it.
   - **Sleeps with the sun** (`sleeps_with_sun: true`, Raw JSON only, in
     `protocol`): the device is read through a datalogger that switches off
     at night (a Fronius DataManager). Going quiet in the dark is then
     *asleep*, not down, on every page and in the energy overview (where a
     sleeping solar source is 0 W): no "down" alert, and a short night wake of the
     datalogger neither ends nor reopens an outage alert raised by day. It
     uses the same sun rule as the installation totals (below 5°, having gone
     quiet with the sun already that low, or night below −1°), so it needs a
     location (Site attributes). The Fronius Solar API and SunSpec maps carry
     it; a meter on its own RS485 line does not. A datalogger that stays on
     at night (a hybrid's own) should not: save a copy of the template
     without the key.
   - The template list (`GET /api/device-templates`) also says, from the
     template, what connecting to it takes: the protocol it speaks, whether
     it only listens, the ports it fits, its default unit, its setup writes
     and whether a bus scan can recognise it (see [API.md](API.md)).
   - **Poll groups:** how often each group is read, in seconds. Rows say which
     group they are in. Use the fast group for power, the slow one for energy
     counters and identity.
3. **The rows:** address, name, label, unit, type, scale, offset, function
   code (FC3 holding, FC4 input, FC1 coil, FC2 discrete input), category,
   poll group, and for writable registers the bounds and a safe value.
   - The **states** button at the end of a row decodes a code into words
     (`{0: Off, 1: Running, 7: Fault}`) or a status word into named **bits**.
   - A name outside the canonical dictionary (below) is flagged, with a
     *did you mean…?* hint; **Auto-canonicalize** suggests standard names
     from labels and units.
   - The **sliders** button opens the row's **details**: description,
     "not available" marker, growing / day counter, a scale factor from
     another register, totals of an installation, Home Assistant typing
     ([templates-advanced.md — Row details](templates-advanced.md#row-details)).
4. **Advanced** (the section under *How the device is read*): calculated
   fields, commands, display, scan recognition, details and categories, and
   the raw JSON (§9).
5. **Save.** Errors come back per row. Example: *registers[12]: duplicate
   address 40 in the holding table*.

### Names: use the canonical dictionary

A register's **name** becomes its MQTT topic leaf and its InfluxDB field.
Standard names (`voltage_l1_n`, `power_active_total`, `energy_active_import`,
`soc`…) make every device of the same quantity look alike to Grafana, Node-RED,
the dashboards and virtual meters. Each one also comes with a **unit
contract**: an `energy_*` name promises Wh, and the editor flags a mismatch
in amber, with a **→ Wh** button. Picking a canonical name fills the row's
empty Unit and Category (`voltage_l1_n` → V, `voltage`); what you typed
stays — a native kWh is fixed in the scale, not just in the label. The list covers the grid, PV, batteries, the environment,
water/gas/heat metering, EV charging and tanks:
[canonical-fields.md](canonical-fields.md).

**A quantity the list does not have?** Add it on **Templates → Canonical
fields** (name, category = InfluxDB measurement, unit, MQTT topic,
counter or not). It becomes canonical like the built-in ones, and a
template you export carries its definition to the next gateway.

## 4. Example: a Modbus meter from its manual (CSV)

Say the manual of a three-phase meter lists:

| Parameter | Address (hex) | Type | Unit | Notes |
|---|---|---|---|---|
| Phase 1 voltage | 0x0000 | Float | V | low word first |
| Phase 2 voltage | 0x0002 | Float | V | |
| Phase 3 voltage | 0x0004 | Float | V | |
| Total active power | 0x0034 | Float | W | |
| Frequency | 0x0046 | Float | Hz | |
| Import active energy | 0x0048 | Float | kWh | |
| Relay 1 state | 0x0000 | coil | — | FC01 |

*"Low word first"* means **CDAB**. Write the CSV. Column names are
flexible: `addr`, `type`, `fc`… are recognized too.

```csv
address,name,label,unit,type,scale,fc,category,poll_group
0x0000,voltage_l1_n,Phase 1 voltage,V,float,1,fc3,voltage,realtime
0x0002,voltage_l2_n,Phase 2 voltage,V,float,1,fc3,voltage,realtime
0x0004,voltage_l3_n,Phase 3 voltage,V,float,1,fc3,voltage,realtime
0x0034,power_active_total,Total active power,W,float,1,fc3,power,realtime
0x0046,frequency,Frequency,Hz,float,1,fc3,frequency,normal
0x0048,energy_active_import,Import active energy,Wh,float,0.001,fc3,energy,slow
0x0000,relay_1,Relay 1 state,,uint16,1,coil,status,normal
```

Notes on the rows:
- **Energy:** the manual gives kWh; `scale 0.001` (÷0.001 = ×1000) delivers
  canonical Wh.
- **The coil:** it keeps its own address, `0x0000`, next to the phase 1
  voltage at `0x0000`. Coils, discrete inputs, holding and input registers
  are four separate tables, so one address can appear once in each. Only a
  repeat within one table is refused.

In **Templates → Import CSV**: paste it, fill **Id** (`acme_em3`) and
**Name**, choose **Read over: Modbus** and **Word order: CDAB · low word
first**, press **Check**. Then:
1. Review the count, the warnings and the canonical check.
2. Press **Import to library**.
3. Open it in the editor if you want to adjust poll intervals.

The same map in **YAML** carries the order in its own header:

```yaml
id: acme_em3
name: ACME EM3 three-phase meter
byte_order: CDAB            # or big / little / badc / dcba
transports: [tcp, rtu]
registers:
  - { address: 0x0000, name: voltage_l1_n, label: Phase 1 voltage, unit: V, data_type: float }
  - { address: 0x0034, name: power_active_total, unit: W, data_type: float }
  - { address: 0x0048, name: energy_active_import, unit: Wh, data_type: float, scale: 0.001 }
  - address: 0x0060
    name: operating_state
    data_type: uint16
    enum: { 0: Off, 1: Running, 7: Fault }
```

More on both formats: [csv-import.md](csv-import.md),
[yaml-import.md](yaml-import.md).

## 5. Example: HTTP/JSON and MQTT devices

### HTTP/JSON

The URL returns, for example:

```json
{ "Body": { "Data": { "PAC": { "Value": 1500, "Unit": "W" }, "UAC": { "Value": 231.2 } } } }
```

Each row points at a value with a **json_path**: dots between keys, `[0]` for
list items. No address is needed; one is assigned for you.

```csv
name,label,unit,json_path
power_active_total,AC power,W,Body.Data.PAC.Value
voltage_ln_avg,AC voltage,V,Body.Data.UAC.Value
```

Import with **Read over: HTTP/JSON**. When adding the device, give the URL.
For safety it must point at a private LAN address, unless
`security.allow_nonlan_http_devices` is set. **Test connection** reports
how many of the template's paths resolved in the live answer.

### MQTT

Values arrive on topics, as JSON or as a bare number:

| Payload on `home/meter/state` | Row |
|---|---|
| `{"p": 800, "soc": 55.5}` | `json_path: p` |
| `{"data": {"soc": 55.5}}` | `json_path: data.soc` |
| `55.5` (bare) | no json_path: the payload is the number |

A row may read its **own topic**: `topic: home/meter/soc`. A topic written as
`~/soc` is **relative** to the device's topic, so one template serves many
units (`battery/1/#`, `battery/2/#`…). Topics may use `+` and `#`.

```yaml
id: acme_bms_mqtt
name: ACME BMS over MQTT
transports: [mqtt]
registers:
  - { name: soc, unit: "%", topic: "~/soc" }                  # bare number
  - { name: power, unit: W, topic: "~/state", json_path: p }  # JSON field
```

When adding the device, give the broker, port, credentials and the
**subscribe topic** (e.g. `battery/1/#`). **Discover → MQTT topic browse**
shows what a broker is publishing, so you can pick rather than type.

**Is the device alive?** A device that publishes only when something
changes (an ESPHome node, a Shelly, a Zigbee contact) can be silent for
hours and still be fine. If it has a **birth and last will** (a topic that
says `online`, and `offline` when it drops off the broker), declare it once
in the template, and the gateway believes that instead of the age of the
last message:

```json
"protocol": {"transports": ["mqtt"],
             "availability": {"topic": "~/status", "online": "online", "offline": "offline"}}
```

- **online:** the device is healthy however old its values, and the broker's
  retained values are its current state (taken at once after a restart);
- **offline:** the device is down at once, and its retained values are
  dropped;
- **nothing said yet:** retained values wait for the first word (the last
  one per topic).

Without it, a device is **down** when nothing arrived for `stale_after_s`
seconds (connection, default 30). A device's connection may set its own
`availability`, which wins over the template's.

**Topic variables:** a row's topic may contain `{name}`, filled per device from its connection's `vars`:
`{stat}/POWER` with `vars: {stat: stat/plug1}`. One template then serves devices whose topics differ before the
device's name (Tasmota). A value is never a wildcard ([mqtt-discovery.md](mqtt-discovery.md#topic-variables-any-mqtt-device)).

**Asked to keep publishing (keepalive).** Some devices publish only while
someone asks. A Victron GX sends nothing until it gets
`R/<portal>/keepalive`. The template declares the request once:

```json
"protocol": {"transports": ["mqtt"],
             "keepalive": {"topic": "R/{portal}/keepalive", "first_payload": "",
                           "payload": "{\"keepalive-options\": [\"suppress-republish\"]}",
                           "every_s": 30}}
```

- `first_payload` goes out on connect. For a GX, empty means "send me
  everything".
- `payload` goes out every `every_s` seconds (5–3600) after that.
- A device's connection may set its own `keepalive`, or `keepalive: false`
  to turn it off (when something else already asks). In the device's
  connection editor (⋯ → **Edit connection…**): *Keepalive*: as the template says, its own (every 5–3600 s),
  or off.
- A standby gateway sends it too: it is a read request.

**Written over MQTT.** A row with a `write_topic` can be written by a
command; its `write_payload` shapes the text. See
[Commands over MQTT](templates-advanced.md#commands-over-mqtt).

**TLS to a device with its own certificate** (a GX on 8883): the connection
takes `tls_ca` (a CA file) or `tls_insecure: true` (encrypted, but the
certificate is not checked).

**The gateway's own broker:** a device on the broker the gateway publishes
to can use `broker: "@gateway"`. It then takes the gateway's host, port,
credentials and TLS, so no copy of the password sits in the device.

## 6. Test it on the real device

1. **Devices → Add Device.** On **What is it?** search for your template and
   pick it. On **Connection** answer the questions in order (port, where the
   bus is, role on the bus, protocol, line, address).
   - TCP: host, port, unit ID.
   - RTU: a serial port of this host (picked from the list) or a bridge's
     bus; the line (baud, parity, stop bits) and the address.

   **Test connection** proves the device answers. For Modbus, any protocol
   answer counts, even an exception.
2. **Check** reads the template's rows once, read-only, before anything is
   saved: each value with its unit and a quality pill (*ok*, *no answer*,
   *illegal address*, *out of range*, *looks byte-swapped*, *no value
   (sentinel)*). *illegal address* points at the address base (§2.1),
   *looks byte-swapped* at the word order (§2.2). Fix the template and
   **Run again**. Then **Name & save** → **Create**; the suggested selection
   is kept.
3. Open the device. **Overview** shows every value with its age. Compare
   two or three with the device's own display.
4. Wrong values? Read §10. The usual suspects, in order:
   - word order (§2.2);
   - address base (§2.1);
   - scale (§2.3);
   - FC3 vs FC4.
5. **Diagnostics → Bus monitor** shows every request and answer on the wire,
   exceptions included. **Probe** reads any address and decodes it every way.

## 7. Changing a template later

- **How the device is read** (word order, max read size): save, and every
  device reading with that template restarts and uses it at once. The save
  message lists them.
- **Labels, units, descriptions, sections, totals, new calculated fields:**
  units made from the template keep their *copy* until you bring the change
  in. The installation page (and a standalone device's page) announces
  **The template has been updated** only when there is something to apply.
  **Review and apply** shows every change before writing it. What you
  decided on a unit (which values are read, outputs, thresholds, formulas)
  stays yours. See [MANUAL §5.3](MANUAL.md#53-how-a-unit-is-shown--the-template-decides).
- **Rows you add to a template** do not appear on existing devices by
  themselves. Add them on the device: *Measurements → Available*.

The **Templates** page shows, per template, which devices use it and where an
update is waiting. A template that is in use cannot be deleted. If a device's
template disappears (renamed, failed to load), its page says **Template not
available** and it keeps reading with its own copy.

## 8. Sharing a template

**Export** downloads the template as JSON. **Upload** on another gateway
imports it: it is validated row by row, and an existing id asks before
overwriting. A template is a plain file, safe to share. It holds no
addresses of your devices, no credentials, no values.

### Preview, untested

`"maturity": "preview"` in the header says that nobody has tried the map on a device yet. The gateway
shows it wherever the template is offered, and *Templates* can filter by it. Such a map only reads: it has
no commands. Its first note says what to compare. When somebody with the device has compared the values
with its own display (the sign of power first), the word is removed and the version becomes 1.0.0. To say
how one went, use the *Device template report* form on GitHub; leave out serial numbers, addresses and
where the installation is. The editor has the same choice under *Details*.

## 9. Advanced: calculated fields, commands, display, scan recognition

Everything a template carries beyond its rows is edited in the editor's
**Advanced** section and each row's **details** dialog. No external editor
is needed. Each tab explains what the block is for, shows an example, and is
checked as you type. The guide, with the logic and examples of each part, is
**[templates-advanced.md](templates-advanced.md)**. The JSON format, field by
field, is in [config-reference.md](config-reference.md#template-only-extras).

| Block | What it does | Where in the editor | Guide |
|---|---|---|---|

| `calculated` | formulas shipped with the map (a decoded status, total power) — every unit gets them | Advanced → Calculated | [Calculated fields](templates-advanced.md#calculated-fields) |
| `aggregates` | how an installation of many units totals a field (sum, average, min, max, spread, most common) | a row's details; a calculated field's More | [Totals](templates-advanced.md#totals-of-an-installation) |
| `commands` | named, guarded writes (a power limit) | Advanced → Commands | [Commands](templates-advanced.md#commands) |
| `display` | how a unit is shown: words, columns, headline, alarms, cell grids, bitmasks | Advanced → Display | [Display](templates-advanced.md#display) |
| `identify` | how a bus scan recognises the device | Advanced → Scan recognition | [Scan recognition](templates-advanced.md#scan-recognition-identify) |
| `scale_from`, `nan`, `monotonic`, `daily`, HA typing | reading a row right | a row's details | [Row details](templates-advanced.md#row-details) |
| version, author, source, categories | provenance and grouping | Advanced → Details & categories | [Details](templates-advanced.md#details-and-categories) |

**Raw JSON** (Advanced → Raw JSON) shows the whole template as text, to
check and apply in place. **Export** and **Upload** still move a template
between gateways.

A minimal complete template:

```json
{
  "device_template": {
    "schema_version": 1,
    "id": "acme_em3",
    "name": "ACME EM3 three-phase meter",
    "vendor": "ACME", "model": "EM3", "version": "1.0.0",
    "kind": "meter", "types": ["sub_meter_cabinet"],
    "protocol": { "transports": ["tcp", "rtu"], "byte_order": "little",
                  "default_unit_id": 1, "max_registers_per_read": 60 },
    "poll_groups": { "realtime": { "interval": 1 }, "normal": { "interval": 5 },
                     "slow": { "interval": 60 } },
    "categories": { "voltage": { "label": "Voltage", "order": 1 },
                    "power":   { "label": "Power",   "order": 2 } },
    "registers": [
      { "address": 0, "name": "voltage_l1_n", "label": "Phase 1 voltage", "unit": "V",
        "data_type": "float", "category": "voltage", "poll_group": "realtime" },
      { "address": 52, "name": "power_active_total", "label": "Total active power",
        "unit": "W", "data_type": "float", "category": "power", "poll_group": "realtime" }
    ],
    "calculated": [
      { "name": "power_kw", "label": "Power (kW)", "unit": "kW",
        "expr": "power_active_total / 1000", "decimals": 2 }
    ]
  }
}
```

## 10. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Floats read as `-4.2e-39`, `2.2e+12` | word order | Diagnostics → Probe, press the sane column (§2.2) |
| Every value is shifted by one quantity | 1-based addresses | subtract 40001 / 30001 (§2.1) |
| Values are 10× or 1000× off | scale | §2.3; for energy, canonical names promise Wh |
| *Illegal data address* in the bus monitor | address does not exist, or the read is too long | check the address; lower *Max registers per read* |
| *Illegal function* | wrong function code | FC3 ↔ FC4 |
| Coil/discrete value missing | row on FC3 | set FC1/FC2 on the row |
| HTTP device: nothing reads | json_path does not match | Test connection shows how many paths resolved; check the sample |
| MQTT device: nothing reads | topic mismatch | the device's subscribe topic must cover each row's topic; use `~/leaf` |
| Value right, name flagged | non-canonical name | Auto-canonicalize, or pick from the list |
| Save refused: *duplicate address N in the holding table* | two rows with one address in one table | each address once per table (the same address in another FC is fine) |
| Change saved but a unit still shows the old label | units keep their copy | the page offers **Review and apply** (§7) |

## 11. Reference: every field of a register row

| Field | Default | Meaning |
|---|---|---|
| `address` | — | protocol address 0–65535 (§2.1); omit for HTTP/MQTT rows |
| `name` | — | canonical name, becomes the MQTT leaf and InfluxDB field |
| `label` | name | what people see |
| `unit` | `""` | V, A, W, Wh, %, °C… |
| `data_type` | `float` | `float`, `double`, `int16`, `uint16`, `int32`, `uint32`, `int64`, `uint64`, `sm16`, `sm32` (sign-magnitude), `string:N` (N registers of ASCII) |
| `register_type` | `holding` | `holding` (FC3), `input` (FC4), `coil` (FC1), `discrete` (FC2) |
| `scale` / `offset` | 1 / 0 | engineering = raw ÷ scale + offset |
| `category` | — | section it is shown under |
| `poll_group` | `normal` | which read rate |
| `enum` / `bits` | — | decode a code into a word, or a status word into named bits |
| `format` | — | `hhmm`: a register that holds hour × 100 + minute is shown as a time of day, `555` → `05:55`, `2400` → `24:00`; what is no time (`1290`) is shown as the number. Text in the pages, the API and MQTT; formulas, rules, thresholds and InfluxDB keep the number. A write takes `555` and `05:55`. `valid_min` / `valid_max` are checked on the number. Not together with `enum`, `bits`, `scale`, `offset` or the counter flags |
| `valid_min` / `valid_max` | — | plausibility range of the engineering value (after scale/offset), inclusive: a value outside it is dropped as missing, never published or stored. On a listen-only tap a window where most guarded rows are out of range is discarded whole (a mis-paired frame). Counted per device as `implausible` / `implausible_windows` |
| `part_of` | — | `{total: <name>, others: [<names>]}`: this counter is one part of a total. A device that answers the total here is not believed, the last good value stays. Needs `monotonic: true`; Modbus only |
| `writable`, `write_min`, `write_max`, `write_allowed`, `write_safe` | — | the write envelope ([MANUAL §14](MANUAL.md#14-modbus-writes--dead-man-leases)) |
| `json_path` | — | HTTP/MQTT: where the value is in the payload |
| `topic` | — | MQTT: the row's own topic; `~/leaf` is relative to the device's |
| `write_topic` | — | MQTT: where a command publishes the row's new value ([Commands over MQTT](templates-advanced.md#commands-over-mqtt)) |
| `write_payload` | `${value}` | MQTT: the text published; `${value}`, `${label}`, or a fixed text |
| `description` | — | free text, shown as a tooltip |
| `can_id`, `can_id_extended`, `start_bit`, `bit_length`, `byte_order` | — | CAN: the frame and the signal's bits, DBC semantics (`little` = Intel, `big` = Motorola); `address` stays synthetic (see *CAN rows* below) |

### CAN rows

A CAN row is an ordinary row with five more fields, in DBC's words:

| Field | Meaning |
|---|---|
| `can_id` | the frame: `849` or `"0x351"`; several rows per id is normal |
| `can_id_extended` | `true` for a 29-bit id (required for ids ≥ 0x800) |
| `start_bit` | DBC start bit: Intel (`little`) the signal's LSB; Motorola (`big`) its MSB in DBC's numbering |
| `bit_length` | 1..64 |
| `byte_order` | `little` (DBC Intel, `@1`) or `big` (DBC Motorola, `@0`); required over 8 bits |

The rest is what every row has. `data_type` gives the signedness and the
container: `uint16` holds up to 16 bits, `int16`/`int32`/`int64` are
sign-extended at `bit_length`, `float32`/`double` need exactly 32/64 bits,
`string:N` is N×2 ASCII bytes in wire order (strings are little-endian only;
`start_bit` names their first byte × 8). `scale` divides (DBC's `factor` is
`1/scale`), `offset` is added after; `enum`, `bits` and `mask` decode as
usual. `address` stays synthetic, as on MQTT rows, and keys the value store.

The template declares `protocol.transports: [can]` (and may give
`protocol.bitrate`). Saving checks that the bits fit in 8 bytes, that an id
over 0x7FF says it is extended, that the type can hold the length, that every
row of a CAN template names its frame, and that a Modbus or MQTT template has
no CAN fields. Two rows on the same bits of one frame are a load **warning**,
not an error: some protocols overlap on purpose. Not supported: CAN FD (over
8 bytes), multiplexed signals, signals across two frames. The template
editor has no CAN columns: edit the raw JSON or import. A CAN device only
listens ([can.md](can.md)).

Template-level fields (`protocol`, `poll_groups`, `categories`, …) and the
advanced blocks are in [config-reference.md](config-reference.md#per-register-options).
