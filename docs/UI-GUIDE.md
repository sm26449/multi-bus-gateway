# Visual guide to the interface — Multi-Bus Gateway

> In English, for version 3.120.0 (December 2026). The same guide in Romanian:
> [GHID-UI.md](GHID-UI.md). The full reference is [MANUAL.md](MANUAL.md)
> (English) / [MANUAL.ro.md](MANUAL.ro.md) (Romanian).

A tour in pictures of the pages of the web interface. The pictures come from a
**demo gateway** with simulated devices, on a documentation network
(`192.0.2.0/24`), with no real address, name or plant. The demo site is set in
New York, so that the inverters have sun while the pictures are taken. The demo
has:

- a **Janitza UMG 512-PRO** grid meter (Modbus TCP);
- a rooftop **Installation** ("Roof PV") with three Fronius inverters and their
  totals, read through the Solar API (HTTP);
- one more inverter ("Inverter barn", SunSpec over Modbus TCP), which takes a
  power limit;
- a battery bank ("Battery bank") with two Seplos packs, only listened to
  (**Listen-only**, `rtu_tap`);
- a UPS ("Server room UPS") with no connection of its own, measured by two
  **Eastron SDM630** meters, one on its input and one on its output;
- a pool pump ("Pool pump") on a **Delta VFD-EL** drive, with commands and two
  quick actions;
- an RS-485 bridge ("Workshop RS-485") with two meters on its bus;
- a **Victron GX** read over MQTT, with its battery and a sensor as components;
- a board with four digital inputs ("Operator contacts"), the contacts of a
  simulated grid operator, and **DRM** set up on them;
- an EM24 **virtual meter** served from the grid meter;
- a rule for the pump, in **shadow**, and the export rule, **armed** on the
  simulated inverter;
- a **Virtual BMS** over the two Seplos packs, disarmed;
- InfluxDB for the history, and a made-up SunSpec inverter ("Demo Solar
  DS-8000-3P") for the SunSpec scan.

The top bar is the same everywhere: **Dashboard** · **Actions** · **Analysis ▾**
(Energy, History, Alarms) · **Assets ▾** (Devices, Virtual Meters, Virtual BMS
*Experimental*, DRM, Point list, Installation check, Templates) ·
**Automations** · **System ▾** (Diagnostics, Settings) · **Status** · **?**
(Help). A group opens a small menu. The language and the theme (light / dark)
are on the right. On a narrow screen the row folds into one button, **Navigation menu**.
On a phone the header is one row: that button, with the name of the page you are
on, and the state sign. Its menu fills the screen: Dashboard, Actions, Alarms,
Automations and Status first, then the other pages under the title of their group,
then the language, the theme and, apart from them, the sign-out.
The bar at the bottom shows whether the page is connected to the gateway, the
reading rates (Realtime / Normal / Slow), the time of the last update and the
version.

The **Status** entry carries the only state sign: nothing when all is well, a
yellow or red number when something needs attention (the same number as on the
Status page), a crossed-out antenna when the gateway does not answer. On a phone
the sign stays beside that button.

The **?** beside a page's title opens the help for that page at its side (§28).

The address in the browser says what is on the screen: the device, the tab in
Settings or in Status. Back, a reload and a link sent to somebody else open the
same view. **Ctrl+K** opens the search from any page.

**Analysis → Alarms** shows what is wrong now and what has passed without being
seen. The name of the source leads to its page (device, bridge, rule, virtual
meter, Settings), and **Acknowledge** says that you have seen it. **Assets →
Point list** puts the values of all devices in one table, each with its address
and quality, and exports them as CSV or as an acceptance report.

When the grid operator asks for a stop (**Assets → DRM**), a notice stays at the
top of every page until somebody ends it.

---

## 1. Dashboard

![Dashboard](img/guide-en/01-dashboard.png)

At the top, the **energy overview**: Solar, Grid, Battery and Consumption now,
today's energy where there are counters for it, then two bands, **Comes from**
and **Goes to**. The button in the corner of the panel chooses the measurements
it is worked out from.

Below it are the quick actions that have **Show on the dashboard too** ticked
(§25). While an action is active it appears here with the time left and
**Stop**, even when it is not ticked.

Then come one card per **Installation** (here "Roof PV" and "Battery bank", with
the power now and how many units are online) and the **pinned** devices, pinned
with the pin on their row. On a pinned card you choose which value it shows, its
label and its place. A click on a card opens the installation or the device.

Underneath, **Live Values**: one row per device, with its state and its first
values. Those with problems are at the top, under **Needs attention** (here
"Battery bank unit 3", with a warning). The search and the **Only problems**
filter shorten the list; on the right it says how many devices there are and how
many need attention. A click on a row opens the device's values.

---

## 2. Live monitor (Assets → Devices → unit → Diagnose → Monitor)

![Monitor](img/guide-en/02-monitor.png)

The monitor draws, in real time, the values picked from the list on the left
(with a search, grouped by category). Here they are the active powers L1, L2 and
L3 of the meter on the input of the UPS. The chart has zoom, **Clear** and
**Pause**; under it is the table of the values you follow.

A device's page shows and operates; it does not edit. The header describes the
device in one technical line (protocol · address · unit · role · reading rate),
with the write lock and the outputs that are on or off. **Test** makes a trial
read, and **used by 1** shows what depends on it (here the UPS it measures).

The tabs are in four groups: **Live** (Overview, History, Energy, Power
Quality), **Data** (Measurements, Calculated, Commands), **Setup** (what the
device is told, read-only, for every role) and **Diagnose** (Monitor, Logs).
Each device shows only the tabs that fit it.

Editing opens from the **⋯** menu or with the **E** key; see §20.

---

## 3. History (Assets → Devices → unit → Live → History)

![History](img/guide-en/03-history.png)

Charts from the data kept in InfluxDB. You pick the measurements from the list
on the left (grouped by category, with their unit), the interval (from one hour
to 3 years) and the step. **CSV** saves what is on the chart, **Clear** empties
the selection, **Refresh** reads again. In the picture the history is short,
because the demo had only just been started.

The same page is under **Analysis → History**, with the choice of device at the
top.

---

## 4. Assets → Devices

![Devices](img/guide-en/04-devices.png)

All the sources, each with its state. At the top are the search and the filters:
**Type** (Meter, Inverter, Battery / BMS, System / GX, Drive (VFD), UPS, Sensor
and your own types), **Label**, **State** and **Protocol**. **Tree / List**
changes how they are laid out. Each row shows the protocol, the address, the
unit, the role, the reading rate, the template and the number of measurements.
The **used by N** badge says how many things depend on it (a virtual meter, a
rule, the UPS). Installations ("Roof PV") group their units underneath.

The buttons at the top: **Discover devices**, **Add bridge**, **Add
Installation** and **Add Device** (the dialog of §18). On each row: **Test**,
**Open** (§19, §20) and the **⋯** menu, the same as on the device's page. Its
last line, **Deleted devices: restore…**, opens the list of the deleted ones.
After a deletion, a message offers **Undo** for 10 s.

**Bridges** are the boxes through which a serial bus is reached. Each has a card
with its state and its buses: the line (here `9600 8N1`), how **busy** it is and
the devices on it. A bus has **Scan**, **+ Device**, **Check mode** and
**Monitor**. Above them: **Export**, **Import** and **Find on the LAN**.

A bridge that counts its own errors (the gateway's serial bridge) also has a
**Line health** tag on each bus. It opens a verdict with advice (*line healthy*,
*RS-485 wiring, termination or baud*, *a slave does not answer*…), the counters
of the line and what the gateway saw in the last 5 minutes. On a bus that is
only listened to, the section **The tapped bus** has its counters, counted once
for all the devices that listen. The bridge in the picture is a plain converter
and does not have them.

---

## 5. Assets → Templates

![Templates](img/guide-en/05-templates.png)

A template tells the gateway how a model of equipment is read and controlled.
Four tabs:

- **Device templates**: how a real device is read (addresses, function code,
  byte order);
- **Meter emulations**: what a virtual meter can serve;
- **Canonical fields**: the standard names, each with its unit, category and
  topic; an administrator can add fields of their own;
- **Device types**: the built-in types and your own, with **Add type**.

The search looks in the name, vendor, measurement and address. The filters are
Type, Vendor, Protocol and **Tried on a device**: *preview, untested* means that
the template was made from the documentation and has not been tried on a device
yet. **Cards / List** changes how they are shown.

Each card shows the id, the vendor, the protocol, how many measurements it has,
the version and **Used by** (here "Roof PV"), with **View**, **Duplicate** and a
download. At the top are **New template** and **Import**, which takes three
kinds: CSV, YAML and JSON.

---

## 6. Status

![Status](img/guide-en/06-status.png)

The state of the system in one place. At the top is the verdict (here one
warning; when there is nothing, *All systems operational*), the version and how
long the gateway has been running. The cards sum up Devices, Installations,
Outputs, Automation (here 1 armed, 1 in shadow) and Gateway. **Needs attention**
lists each problem, with an **Open** button.

Below are the tabs Devices, Installations, Outputs, Automation, Gateway and
Events. The table of devices shows the state, the protocol, the reads, the
latency, the last read and the failed reads (for `rtu_tap`: CRC errors, frames
without a pair, exception replies). The filter has **All**, **Problems** and
**Disabled**. When something does not work, start here: you see which part is to
blame.

---

## 7. Assets → Virtual Meters

![Virtual Meters](img/guide-en/07-vmeters.png)

The values of a device passed on as a standard Modbus meter, for another system
to read directly. Here it is an EM24 fed from the Janitza meter, on port 1502.
The **LISTENING** badge says that it answers, and the row shows its connections,
its requests and their rate. The switch turns it on or off. **Add instance**
makes a new one, and the **Templates** tab has the meters that can be imitated.

A control system relies on these values. First run the virtual meter in parallel
with the real one, and compare them.

The row unfolds: **Overview** (where the values come from and what it does when
the source is silent; a missing value is never sent as 0), **Live values**,
**Logs** and **Stats & Debug**, plus **Edit** and **Delete**.

---

## 8. System → Diagnostics — Bus monitor

![Bus Monitor](img/guide-en/08-diagnostics-busmonitor.png)

What passes on the wire, one row per transaction, every retry included: the
time, the device, the unit, the function code, the address × the number of
registers, the result (OK, exception, no answer, CRC), the latency and the
protocol. **Start capture** / **Stop capture**, **Pause view** and **Clear** are
at the top, with filters by device and by bus. A click on a row shows the bytes.

The capture lives only in memory and stops when the gateway restarts. It is the
first thing to open when you commission a new bus.

---

## 9. System → Diagnostics — Register probe (byte order)

![Register Probe](img/guide-en/09-diagnostics-probe.png)

A single read from a Modbus device (here the Janitza, register 19000, FC3, 2
words), with **every interpretation side by side**: data type × byte order (ABCD
/ CDAB / BADC / DCBA), plus hex and ASCII. The column that gives a natural value
is the right one: here `float` ABCD shows a voltage of about 230 V. The buttons
underneath put the chosen order in the device's template. The probe only reads;
with the capture running, its frames appear in the monitor above.

---

## 10. System → Diagnostics — SunSpec scan

![SunSpec Scan](img/guide-en/10-diagnostics-sunspec.png)

Finds the SunSpec models of a device: first the SunS marker (at 40000, 50000 or
0), then each model it declares. Here, at `192.0.2.10`, port 1502, unit 20, the
made-up inverter "Demo Solar DS-8000-3P" answers, with its firmware, serial
number and the models 1 (identity), 103 (three-phase inverter), 120 (nameplate
ratings) and 123 (immediate controls), each with its address and length. It only
reads. The addresses it finds are for a new template.

---

## 11. System → Settings — MQTT

![MQTT settings](img/guide-en/11-settings-mqtt.png)

The tabs of Settings: MQTT, InfluxDB, OPC UA, Modbus, CAN (§23), Backup &
Restore, Security, Alerts, General and Site (§29). The Modules tab appears only
when a companion service is set up.

Here you set the broker (address, port, username, password), **Default topic
prefix for new devices** (empty = the one that the gateway identity gives,
`mbg/<gateway>/devices/{device}` or `mbg/devices/{device}`, see §17; a device
that exists keeps its prefix), **Publish Mode** (*On Change* or at every read),
QoS, **Retain Messages**, **Home Assistant Discovery** (turned on for each
device, in ⋯ → Outputs…) and TLS. **Save & Apply** reconnects at once, with no
restart.

---

## 12. System → Settings — InfluxDB

![InfluxDB settings](img/guide-en/12-settings-influxdb.png)

The connection to InfluxDB (URL, token, organization), **Default bucket for new
devices**, the write interval, the publish mode and **Rewrite an unchanged value
every (s)**: a constant value is written again, so that the charts do not stay
empty.

**Keep every point for (days)** says how long all the readings are kept (365
days by default), and **Keep older history at 5 minutes** then keeps one row
every 5 minutes, without expiry. The card **How long the history is kept** shows
each bucket that exists.

If InfluxDB does not answer, the points wait in the gateway and are written with
their own time when it comes back.

---

## 13. System → Settings — Backup & Restore and snapshots

![Backup & Restore](img/guide-en/13-settings-backup-snapshots.png)

At the top: **Export backup** / **Restore backup**. The ZIP file has the
devices, the measurements, the templates, the virtual meters, the rules, the
sequences and the settings. It never has the gateway's own address and port, the
coordinates, the certificates, the tokens of other programs or the logs. The
MQTT password and the InfluxDB token go in only when **Include secrets** is
ticked.

Below, **Snapshots & Rollback**: a copy of the configuration is made by itself
at every change (the **Trigger** column says which), and **Snapshot now** makes
one on request. On each row: what has changed since, **Restore**, download and
delete. A rollback first saves the state of now, so you can go back.

Before a restore, the dialog says what would start again (unlocked writes,
enabled commands, rules) and proposes **Lock all writes (recommended)**. The
rules in the file come in shadow, and an armed one is never replaced.

**LKG** (last known good) is the last configuration the gateway started well
with. It is put back by itself when the current one can no longer be loaded.

---

## 14. System → Settings — Security

![Security settings](img/guide-en/14-settings-security.png)

At the top, the verdict and five cards: **Login**, **HTTPS**, **Network**,
**Writes** and **Passkeys & tokens**. On the demo the login is off, HTTPS too,
and every IP has access, so the page warns that anyone who reaches the gateway
can change its configuration. Modbus writes are on (**armed**), because a rule
drives the simulated inverter; on a new gateway they are off.

The tabs:

- **Network**: **IP allowlist**, who may read `/metrics`, HTTPS and **Canonical
  address** (with `?local` you stay on the local address);
- **Accounts**: the login and the roles *admin*, *operator* and *viewer*;
- **Passkeys & tokens**;
- **Writes**: **Allow Modbus writes**, the general switch, and **Allow writes
  over MQTT**;
- **Audit Trail** (§15).

Turn the login on before the gateway can be reached from outside a network you
trust.

---

## 15. System → Settings — Security: Audit Trail

![Audit Trail](img/guide-en/15-settings-security-audit.png)

Every change of configuration, sign-in, device write and export of secrets: who,
from which IP, when and what, with the secrets hidden. The filters are a text,
the user, the source (**People and configuration**, **Commands and writes** or
all) and the result (All / OK / Failed / Denied; the picture shows **OK**). The
list can be saved as CSV. With the login on, only an administrator reads the
audit trail.

---

## 16. System → Settings — Alerts

![Alerts settings](img/guide-en/16-settings-alerts.png)

What the gateway announces by itself, and where the message goes. **Enable
alerting** is the general switch.

**Signals**: a device goes down or recovers, an output disconnects or
reconnects, high read latency, points piling up for InfluxDB, device alarms
(those of the template), value thresholds and **Serial bus health**. The minimum
interval between messages and the limits are here too.

**Channels**:

- **Publish to MQTT** (`<prefix>/alert`);
- a webhook, with a URL, headers and a message body, where you put fields such
  as `{severity}`, `{source}` and `{message}`;
- **[Klopot](https://klopot.dev)**, a separate service that passes messages on
  by SMS, Telegram or e-mail: the URL, the API key, the source and **Download
  Klopot config pack**, which is imported once in Klopot. The latency, the
  InfluxDB buffer and the value thresholds do not go to Klopot.

**Test** sends a trial alert on each active channel.

---

## 17. System → Settings — General

![General settings](img/guide-en/17-settings-general.png)

**Report timezone** (here `America/New_York`) decides when a day and a month
begin on the Energy page. It applies without a restart. Beside it are the NTP
server used to check the clock and **Say when a new version is out**.

**Default widget colors**: the colors of the phases L1, L2, L3 and of the
categories (temperature, humidity, power, energy). They apply only to new
widgets.

**Gateway identity**: its id and how new devices are named. *Per gateway* means
`mbg/<gateway>/devices/<device>`, *As before* means `mbg/devices/<device>`. A
change touches only the devices created after it.

---

## 18. Add Device — What is it? · Connection · Check · Name & save

![Add Device: What is it?](img/guide-en/18-wizard-step1-connection.png)

One dialog, to which every way leads: the **Add Device** button, **+ Device** on
the bus of a bridge, **Use** from the discovery and from **Found (n)**, ⋯ →
**Duplicate…**.

**What is it?** You search for the model (brand, model or type) and pick it. A
model marked *preview, untested* has not been tried on a device yet. There are
three other ways: *I don't know the model — start from the connection*, *It
doesn't communicate — measured by other meters* and *Many of the same on one
bus* (you scan the bus, tick the units and add them in one go). While you search,
the models found are right under the field and the types with none are hidden.

![Connection: the port, the role, the protocol, the line](img/guide-en/23-add-device-connection.png)

**Connection.** The port or the address, the **role on the bus: Master /
Listen-only**, the protocol, the line and the unit (the next free one is
proposed). On a bus that already has devices the line is inherited and locked;
you change it for all of them with **Edit bus line…**. An option that cannot be
chosen stays on the screen, with the reason.

![Check: the trial read](img/guide-en/24-add-device-check.png)

**Check.** A trial read: the values with their quality, what the device says
about itself and how much it loads the bus. It writes nothing and does not stop
you: you can go on with *Next — without a check*.

![Name & save: the identity, the outputs, the locked writes](img/guide-en/25-add-device-save.png)

**Name & save.** The name, the id (it does not change after creation), the type,
the nameplate, the outputs and **Writes**: the new device is created with its
writes locked. **What will be created** shows the topic and the bucket
beforehand. After **Create device** you have **Open it** and **Add another like
this (unit N)**.

---

## 19. The page of an installation

![The page of an installation](img/guide-en/19-installation.png)

An **Installation** is one source with several units. Here "Roof PV": three
inverters and their totals. The card at the top shows how many units answer, the
production now, today's energy, the autonomy and the self-consumption. **Read
via** lists each way (here `solar_api`, over HTTP), with its rate, latency and
failed reads in the last 5 minutes. **Publishes to** says where the data goes.

Under **What it holds**, each group has the table of its units, the **Group
total** (published on `mbg/endpoints/roof/…`) and **How it is read**. At the top
are **Test units**, **Edit** and **Delete**. When something uses it, **Disable
instead** appears too. **Add group** makes a new group.

---

## 20. The page of a unit

![The page of a unit](img/guide-en/20-unit-overview.png)

Each unit has its own page (here "Inverter east", `roof-u1`). The **Overview**
tab shows the state, the main values, **Read via** (the source, the rate, the
latency), where it publishes (the MQTT topic and the InfluxDB bucket), then
**Live values** by category, each with its canonical name. The tabs are those of
§2.

The header has only operating buttons: **Test**, **Preview** and, where they
exist, **Run command…** and **Write…**. All that changes the device is in the
**⋯** menu, in groups that keep their place: operating, editing, data, the
device, safety, danger. An item that cannot run now stays in the menu and says
why. The **E** key opens the editor of what is on the screen.

![The ⋯ menu: the items that cannot run say why](img/guide-en/26-device-menu.png)

**Edit device…** opens one dialog, with the sections *Model*, *Connection*,
*Polling*, *Identity* and *Outputs*. At the bottom, a line says beforehand what
saving will do: *applies live* or *restarts acquisition*; in the second case the
button becomes **Save & restart acquisition**. **Show changes** lists what was
and what will be. A change of role, bus or template and an output turned off ask
for a confirmation.

![Edit device: Connection](img/guide-en/27-device-edit.png)

**Measurements…** and **Commands & bindings…** open on the whole screen and ask
before you lose what you have not saved.

![Measurements on the whole screen, with one Save](img/guide-en/28-measurements-editor.png)

**Deleted devices: restore…** brings back a deleted device. The details are in
MANUAL.md §4.

![Deleted devices that can be restored](img/guide-en/29-restore-dialog.png)

---

## 21. Commands (Data → Commands)

![Commands](img/guide-en/21-unit-outputs-commands.png)

The commands of the pool pump (Delta VFD-EL). The line at the top opens the
notes of the template; read them before the first command.

**Writes** can be locked on each device: here they are locked, as on every new
device. ⋯ → **Unlock writes…** asks first, ⋯ → **Lock writes** stops them at
once. The general switch in Settings → Security → Writes has to be on too.

**Who drives it** shows, for each thing that can be controlled, who has it now:
a rule, or the commands from here, the API or MQTT. Each command has its card:
what it writes, what it checks afterwards, its parameters and its MQTT topic.
One that is **not enabled on this unit** cannot be run until you tick **Enabled
on this device** in ⋯ → **Commands & bindings…**; until then **Test** only shows
what it would write.

The same commands work from MQTT and from Home Assistant. Every run goes into
the audit trail.

---

## 22. Automations

![Automations: Rules](img/guide-en/22-rules.png)

A rule watches live values and asks a device for what it wants. Here "Pool pump
on the solar surplus" would run the pump at 42 Hz when more than 1500 W are
exported to the grid, and would stop it otherwise. A new rule starts in
**shadow**: it decides and says what it would do, but writes nothing until you
**arm** it. The other rule, "Export limit, with the grid operator's order", is
armed: it keeps the limit of the DRM page (§30).

The list has one row per rule, grouped by device and command: **Mode**, **Asks
for**, **Device has** and **Why**. The rules in shadow and those turned off are
folded under their group; in the picture the group is open. Above are the search
and the filters (All, Armed, In shadow, To check). A rule that reads a field the
device does not have is marked, and its page proposes the right name. **New
rule** is at the top; import and export are in **⋯**.

![The page of a rule](img/guide-en/37-rule-page.png)

A click opens the page of the rule:

- **Now**: what it asks for, what the device has, the watched value against its
  threshold, each condition with its value, the last decisions and who else
  commands the same thing;
- **History**: the chart of the values and the decisions, over 6 hours, 24 hours
  or 7 days;
- **Logic**: the rule in words and in YAML;
- **Versions**: what changed, when and by whom; **Go back to this** shows the
  differences and asks for a confirmation.

At the top are **Edit** and, depending on the state of the rule, **Arm…** (in
shadow) or **Pause…** (armed). While the rule is forced or paused, the first
button is **End the force** or **End the pause**, also in the list; when it is both,
both are there and nothing is sent. **Force…**, **Clamp…**, disabling, copying,
exporting and deleting are in **⋯**. A rule in steps also has the section
**Advanced / tuning** in the editor, with its times for starting and stepping
down.

The second tab, **Sequences**: commands in order, with waits and checks, undone
in reverse order when a step fails.

---

## 23. System → Settings — CAN

![CAN settings](img/guide-en/30-settings-can.png)

Each CAN interface of the host: whether it is up, its mode (**Transmit** or
**Listen-only**), its bitrate and **Reads here**, the devices that read the bus.
**Switch to Listen-only** and **Switch to Transmit** ask for a confirmation and
go into the audit trail. Going to Transmit needs writes to be allowed. A port
with an armed Virtual BMS cannot be changed, and a new bitrate on a bus that is
being read asks for a confirmation.

Switching needs the `CAP_NET_ADMIN` right given to the container (`--cap-add
NET_ADMIN` and `MBG_CAN_NET_ADMIN=1`, see MANUAL.md §5.5). Without it, the
interface is set on the host.

---

## 24. Assets → Virtual BMS (experimental)

![Virtual BMS](img/guide-en/31-vbms.png)

A Virtual BMS brings one or more battery packs together into one BMS and shows
it to an inverter over CAN. **Experimental:** it is not yet validated on
hardware. Do not arm it on an inverter in service: a wrong limit can stop or
harm a battery.

The card shows the state (**Disarmed** = it transmits nothing, the inverter sees
no BMS), the CAN interface and the source packs. **Show aggregation** opens the
table: each field, the value from each pack and, in the column **Would send**,
what would reach the inverter (the capacity and the current are added up; the
current limits are the ones set in it, or lower when a pack asks for less). A
pack that does not give a value the inverter needs, for example the temperature,
is left out, and the page says why.

**Arm…** first checks the conditions (writes allowed, the port on Transmit, the
bitrate) and says what is missing, with **Enable it now**. **Edit** and
**Delete** work only while it is disarmed. When packs are missing, the limits go
down to what the remaining ones can carry. A pack comes back only after 60 s,
and after every start the limits rise step by step from 0 (details: MANUAL.md
§11e).

---

## 25. Actions

![Actions](img/guide-en/32-actions.png)

What you ask of the plant most often, one press away. There are two kinds:

- a **button**: it runs a command or a sequence. With a duration, it ends by
  itself with the safe value of the command. Here "Run the pool filter" runs the
  pump at 35 Hz for 2 hours;
- an **on / off switch**: it shows the state read from the device and changes
  it. Here "Pool pump".

When you press, a message says what is written, where, for how long and what
comes next; **Send now** confirms. While it is active, the action shows the time
left, what the device has, and **Stop**. For ten minutes after that the tile says
how it ended: "Stopped at 21:32, the device has 0 Hz", or that the device did not
confirm. If a rule holds the device and the action does not pause it, the message
says so and **Send now** is off.

An administrator makes them with **Add action** (only from enabled commands, see
§21) and changes their order, edits or deletes them from **Manage**. **Show on
the dashboard too** puts the action there as well. An operator can press them, a
viewer only sees them. On a phone you can put the page `#/actions` on the home
screen.

---

## 26. Analysis → Energy

![Energy](img/guide-en/33-energy.png)

The energy of a device over a month. At the top you choose the device and the
month. The cards show the month's total for each energy counter, the chart shows
each day, and under it is the table **Day by day, as numbers**. **Fields**
chooses the counters, **CSV** saves the figures.

The totals are worked out from InfluxDB, in the timezone of Settings → General.
When the history begins in the middle of the month, the card says since when:
*recorded from…*. The total is then only for the days that were recorded. The
same page is in the **Energy** tab of a device.

---

## 27. Assets → Installation check

![Installation check](img/guide-en/34-check.png)

Says whether the values that are read fit each other. It finds current clamps
put on another phase or turned round, voltages connected wrongly, wrong scales
and signs, and energy counters that do not follow the power. It uses the values
the gateway already has: it asks no device anything and changes nothing.

**The place as a whole** compares solar, grid and battery. Under it is one row
per device, which unfolds:

- **something is wrong**: cannot be so on a correct connection;
- **to look at**: it may be right, and the line says when;
- **fits**: in order now, not for ever;
- **not judged**: there are not enough values to compare.

Open it after a meter was fitted, with loads running, once at noon and once in
the evening. **Check again** works it out anew. The energy counters need three
hours of history. What it cannot find is written in MANUAL.md §5.7.

---

## 28. Help

![Help](img/guide-en/35-help.png)

The manual, inside the gateway. It works without the internet too. You write
what you want to do, or the message on the screen. **Step by step** has guides
with steps that you tick, and **Show me where** opens the page and rings the
button. **Something is wrong** gathers the known problems and alarms, with what
to do. On the left is the whole manual, by area; this guide is the last of them,
**Pages of the interface**.

![The help of a page, opened at its side](img/guide-en/38-help-panel.png)

The **?** beside a page's title opens only the help of that page, at its side:
what it does in short, and the guides and problems that belong to it. The page
stays where it was.

---

## 29. System → Settings — Site

![Site settings](img/guide-en/36-settings-plant.png)

Where the plant is. **Location** has the latitude, the longitude and the
altitude, with **Edit**. The sun in the formulas and the night of the inverters
are worked out from it: without a location the gateway does not know that it is
night, and inverters that sleep appear offline.

**Privacy** decides how viewers see the coordinates and how they are published:
**Coarse** (about 1 km), **Exact** or **Not at all**. **Publish serial numbers**
is off at first: the serial number then does not leave on MQTT or OPC UA. An
admin always sees the exact coordinates.

---

## 30. Assets → DRM

![DRM](img/guide-en/39-drm.png)

The grid operator can ask a plant to feed in less. Its equipment closes
contacts; one board with isolated inputs brings them into the gateway, and this
page says what each one means. The gateway makes **one** export limit of them,
for the whole plant.

> ⚠️ **Tried on a simulated plant only**, the one in the picture, not yet on a
> real one. It is **not an emergency stop**: that is a wired button, with no
> program in between. It is **not a certified plant controller**: where the
> rules or your connection contract ask for one, you need that one.

At the top is what holds now: **Export allowed now**, **Connection limit**,
**Exported now** and **Order**. The connection limit is the one **you** set, in
the attributes of the meter at the grid connection (*Grid connection*, the
largest export allowed). The kilowatts in the picture are those of the demo
plant.

**What each input asks** has one row per contact: the board, the input, a name,
whether it asks when it is closed or open, and what it asks:

- **Reduce the export by** a percent, or **Export at most** a percent, always of
  the connection limit; beside it is what that comes to in kW;
- **Stop the plant** or **Leave the grid**: these stay until a person presses
  **End the stop** on this page, also after the contact is released.

The circle in front shows the contact now, and is filled while it asks. **Add
input** adds another, up to 256, from one board or several. When several are
active, the smallest limit holds.

The page itself writes to no device. **The rules that read the order** names
them, what each writes to, and whether they are armed; only a test shows that every
inverter obeys. While there is none, the button
**Create the export rule, in shadow** makes it; watch it, then arm it from its
page (§22). Until one is armed, the page says at the top that nothing keeps the
limit. The two stops need a rule each (MANUAL.md §5.8).

**What was asked** is the log: when, what, the limit, how much was exported then
and, under **Under the limit after**, how many seconds it took. In the picture
contact 3 asks for at most 50 %, and the export came down in 152 s. The rule
goes down in steps, so count on a few minutes, not on an instant. The time is
that of the first reading taken after the order that was at or under the limit,
with nothing added to it. *not seen* means that there was none yet.

Without a board that has digital inputs, the page only says which one to add.

---

## Notes

- **Roles**: a *viewer* sees the pages, without changing anything. An *operator*
  can also test, run commands and write to devices, but does not change the
  configuration. An *admin* can do everything, the audit trail and the security
  included.
- **Theme**: the sun / moon button at the top right (on a phone: in the menu). The first time, the theme
  of the system is used.
- **Language**: Romanian and English, at the top right (on a phone: in the menu). Another one is added by copying a file
  from `ui/languages/`.
- **Further reading**: [MANUAL.md](MANUAL.md), [API.md](API.md),
  [rules.md](rules.md), [opcua.md](opcua.md), and this guide in Romanian,
  [GHID-UI.md](GHID-UI.md).

*Pictures taken on version 3.120.0, on a demo gateway with simulated devices and
documentation addresses (1440 pixels wide, light theme, the interface in
English).*
