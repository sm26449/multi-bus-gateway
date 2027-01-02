# Changelog

## 3.120.1

Repairs, most of them in the control logic, found by an outside audit of 3.120.0. Nothing new to set up.

**Upgrade notes** (each one with what was before: upgrade guide, *From 3.120.0 to 3.120.1*):
- **MQTT:** `override_s` and `force` on a rule of the `safety` layer are refused, with an alert. From the page and the API they work as before.
- **Sequences:** after a command that the device did not confirm, the next command waits for a `wait_until` or a `check` on that device to come
  true, or the sequence aborts and undoes. A step may say `unverified: continue`.
- **DRM:** make the export rule again from the DRM page, or put `drm.room_pct` in it as the recipe says: it follows the sign of the meter and is
  safe when the meter goes silent. `export_limit_w` can be `null` in the API and over MQTT while an input was never read.
- **Writes with a lease** are refused (503) when the disk cannot keep the lease. Stops and safe values still go out.
- **Pump on PV surplus:** if you copied the recipe of §3.6 or §3.8 from the rules guide, take the new one. In a simulation the old one kept
  swinging on pumps from about 2 kW (§3.6) or 7.5 kW (§3.8).
- **`config.yaml` edited by hand:** leave `has_end_mark` and the last line `end_of_file: true` where they are, or take both out. With only the
  last one missing the file counts as cut short, and the last good copy is used.
- **Going back to 3.120.0:** first put a rule that reads `drm.room_pct` in shadow; the older version does not know it.

**Fixed**
- **Rules:** a write that waits for the bus is dropped when its rule asks for something else meanwhile; the longest run of a motor holds under a
  force too; a limit counts as held only when its enable flag says so; a reading refused as implausible no longer makes the data look fresh.
- **Motors and leases:** a stop whose answer was lost still holds the next start, also after a restart of the gateway. A lease ends only when the
  device reads the safe value, and is on disk before its write.
- **Numbers written:** rounding never goes past a minimum or a maximum; large and fractional values keep their digits.
- **DRM:** a damaged file, an old reading or a change of role lifts no order and no stop; a save that would act at once asks first.
- **Virtual BMS** (experimental): a pack that says 0 A is obeyed even when it is not counted; limits are rounded to the safe side.
- **Import:** a CSV map keeps the register table (`04`, `FC04`) and the word order it gives; what it does not know is said, not guessed.
- **Energy page:** a device named by itself and by its installation counts once.
- **Interface:** history, dashboard, calculated values, virtual meters and rules say how old a number is, whose it is and in which unit; measurements
  no longer selected can still be charted; the audit tells a preview from a change; a restore names the devices that need a restart.
- **Romanian:** the measurements, notes and descriptions of the bundled templates are in Romanian on a Romanian page. MQTT topics, InfluxDB and exports do not change.
- **DRM stop in sight:** while a stop or a disconnect stands, every page says who asked for it and since when, until it is ended; the pages also say when no armed rule
  carries an order out. A rule counts when it reads the order: whether it reaches every inverter is for you to test.
- **Force, pause, actions:** ending a force or a pause is one tap; a rule says when it is evaluated next, an action says what the device was read to have.
- **Two people at once:** ending a stop, a force or a pause ends only the one your page showed; if somebody set a newer one, the page says so first.
- **Nothing moves under your hand:** a slow answer no longer changes the page after you opened another device, picked another tab or started to edit.
- **On a phone:** one header row, and a menu with the daily pages first and the language, the theme and sign-out in it; the bus scan shows the unit; the
  device list asks again by itself after a lost connection.
- **Documentation:** going back to an older version, step by step, with its own `config` directory; the ESP nodes with the published images.

## 3.120.0

The grid operator's orders for the whole plant, the manual inside the gateway, an installation check, and 49 more device
templates. It gathers 3.106.0 to 3.120.0.

**Upgrade notes:**
- **Before you update:** copy the whole `config` directory and keep the image you run now. **Going back to 3.105.1 with rules made in
  3.120.0 is not safe:** the older version does not know *Do not stop while…* and runs the rule without it. Put the old directory
  back first. The steps are in the upgrade guide, *From 3.105.1 to 3.120.0*.
- **MQTT commands:** an empty message starts nothing any more. A sequence starts only on a JSON object: `{}`, or `{"params": {…}}`; a word
  such as `START` is ignored. A command takes `{}`, its value (`70`) or its parameters (`{"value": 70}`), as before.
- **A device with several sources:** its first enabled Modbus source is the one that writes, with its own map (without one, the first
  enabled MQTT source). A command known only from a switched-off source is gone, and when the writing source does not run the write is
  refused (409).
- **Backup:** the file has two more parts, `quick_actions.yaml` and `drm.yaml`. An older gateway restores such a backup without them.
- **Templates:** some bundled templates are newer. Your devices keep the measurements they have until you press *Review and apply* on them. The
  commands of a template, their limits and the way its protocol is spoken are those of the new version at once, and so is one repair: the energy of one string of a Fronius inverter is checked against the total.
- **Virtual BMS** (experimental): it starts disarmed, as before. Look at its preview before you arm it: a pack without a current is left
  out when the protocol sends one, and the state of charge is a plain average when a pack does not say its capacity.
- **Time of day:** after *Review and apply*, the slot times of a Deye inverter are `05:55` and no longer 555, in MQTT and Home Assistant
  too; the API has the number beside it (`num`).
- **Home Assistant:** discovery switched off while the gateway runs now takes its entities away.
- **Menus:** *Templates* is under *Assets*; rules and sequences are under *Automations*.
- **Scripts:** `GET /api/contract` says which part of the API is promised, and a program can pin its number with the header `MBG-API`. For a rule
  whose command writes a coded value, `actual` is now the value of the command and not the raw register, and it can be a text. A
  rule armed, enabled or forced with an old `If-Match` answers 412.

**New**
- **feat(drm):** *Assets → DRM*: what each contact of the grid operator's equipment means for the whole plant: reduce the export by a
  percentage, export at most a percentage, stop, or leave the grid. Any number of inputs on any number of boards; one rule keeps
  the limit, with or without a battery; a stop stays until a person ends it. **Tested on a simulated plant, not yet with an
  operator's receiver. It is not an emergency stop and not a certified plant controller.**
- **feat(ui):** the whole manual is inside the gateway, in English and Romanian, without the internet: search, step-by-step guides,
  80 known problems, and a *?* beside each page's title that opens the chapter about it.
- **feat(ui):** *Installation check*: clamps turned round or on the wrong phase, wrong scales and signs, counters that do not
  follow the power, and a solar, grid and battery that do not add up.
- **feat(ui):** every rule has a page: what it asks for and why now, its history, its logic in words, its earlier versions and the
  way back. The list is short, grouped by what the rules drive.
- **feat(ui):** *Actions*: large buttons and on / off switches for commands and sequences, for a time or until stopped, also over
  MQTT and in Home Assistant.
- **feat(templates):** 49 templates from published register maps: Sungrow, Solis, Growatt, GoodWe, FoxESS, Kostal, SMA, SolarEdge,
  Eastron, Chint, Siemens, Socomec, KEBA, Alfen, NIBE, Daikin and others. Read only and marked **preview, untested**. The search finds
  what is inside a template: a measurement, a command, an address.
- **feat(templates):** `protocol.fc16_only` for a device that hangs on FC6, and `format: hhmm` for a time of day; both on the Deye map.
- **feat(templates):** *Generator transfer (ESP32)*. Preview: compiled and simulated, not run on a panel; the interlock must be
  mechanical and electrical.
- **feat(history):** History and Energy as CSV, from the page and from the API.
- **feat(rules):** *Do not stop while…*: a stop waits while a condition holds, so a heat pump finishes its defrost.
- **feat(status):** one status sign with the number of problems; new versions are said if you ask for it (off by default); how far the
  gateway's clock is from an NTP server.
- **feat(ui):** a new palette in both themes, larger targets on phones, forms that fit a phone.

**Fixed**
- **fix(counters):** the energy of one string of a Fronius inverter no longer jumps to the inverter's total at dawn and dusk,
  when all the strings are read.
- **fix(energy):** a restart in the evening no longer lowers a day's total when
  the history in InfluxDB can be read; an inverter that sleeps keeps the energy of its day.
- **fix(night):** an inverter in standby is asleep, not a fault.
- **fix(commands):** the return to the safe value of a command with a lease survives a crash, also when the
  command has no safe value any more. Do not delete the command's register while one is held.
- **fix(rules):** a command that takes only listed values is never asked for another.
- **fix(mqtt):** a device, rule or action removed while the broker is connected leaves no state or entity behind on
  it.
- **fix(vbms):** a Virtual BMS (experimental) reads Seplos V2 and V3 packs by their own names and says why a pack is left out.
- **fix(ui):** the menus open with the system's animations switched off, on a double click, and while the gateway is slow.

**Pro** is high availability (in testing), an MCP server (coming), support and installation. Everything else is here, free.

## 3.105.1

History that lasts, an alarm list, and a full audit of the gateway with its findings fixed. It gathers 3.103.0 to
3.105.1; **anyone on 3.99.0 to 3.102.1 should update: Restore did not work in those versions.**

**Upgrade notes:**
- **Limits raise alerts now.** A measurement over its limit was red on the page and silent. Look at the limits of your devices
  first: a wrong one speaks from the first minute.
- **CSV and YAML maps:** a column named multiplier, gain or factor now multiplies; it divided, like `scale`. Maps imported before
  are not changed: compare the values of those made from such a column with the device's display.
- **InfluxDB:** new buckets keep every point for 365 days (`influxdb.raw_days`; it was 90). Existing buckets are not changed. Beside each
  one the gateway makes `<bucket>_5m`, one row every five minutes, kept for ever; `influxdb.archive: false` turns it off. The first
  fill takes hours to days, at low priority. The token must be allowed to create buckets.
- **Your own compose file:** `DOCKER_INFLUXDB_INIT_RETENTION` is 365d in ours; it only acts on a new database.
- **`serial_port`** takes device paths only; a `socket://` or `rfc2217://` address is refused. Use a serial bridge or Modbus TCP.
- **Virtual BMS commands over MQTT** need `mqtt.allow_write_entities`, `security.allow_writes` and a broker with a login.
- **Scripts:** `/api/query` refuses an unknown table or data type (422); `/api/events` gives a repeated event once, with `count`;
  a write that was sent and not answered says `maybe_applied`; a total is absent while one of its members was never read;
  a save of PQ, REST push or OPC UA output keeps what it does not name; `/api/history` averages over time.
- **`/metrics`:** `gateway_device_up` and `gateway_device_health` follow the device's state, not its socket.

**New**
- **feat(history):** every point for a year, then one row every five minutes (mean over time, lowest, highest, last). Settings →
  InfluxDB shows how long each bucket keeps its points and changes it; shorter only once the archive is complete.
  Ranges of 90 days, a year and three years.
- **feat(alarms):** an alarm list (Analysis → Alarms): what is wrong now and what happened that nobody has acknowledged, with
  Acknowledge, notes and history. `GET /api/alarms`, `POST /api/alarms/ack`.
- **feat(points):** the point list of the whole installation: source, address, name on every output, value and quality; as CSV,
  and as an acceptance report to print and sign. A doubtful or held value is never called good.
- **feat(templates):** Waveshare 8-relay boards (also with 8 inputs), go-e Charger and ABB Terra AC. From the makers' documents, not
  yet checked on devices.
- **feat(rules):** `timing.off_for_s`: a separate wait before switching off. The question before a rule is armed says what holds when the
  signal or the gateway is lost.
- **feat(devices):** another model on a device brings its own measurements at once, and the review names what stays and goes. A device
  that does not answer says why and what to check.
- **feat(backup):** the backup holds the rules and the sequences. After an import every rule is in shadow.
- **feat(status):** a full or read-only disk is said, and a save answers in words.
- **feat(ui):** Ctrl+K finds devices, measurements, rules and settings from every page; a bus scan can be stopped; a deleted
  installation can be brought back; two people changing one rule or template are told.

**Fixed**
- **fix(ui):** Restore works again; every question after it was taken as "cancelled" until the page was reloaded.
- **fix(alerts):** a limit raises an alert; the broker and InfluxDB alarms say why.
- **fix(ui):** a command starts with nothing chosen and shows the present state; a value that is not the present one is grey with its
  age, also while a device sleeps or reconnects. "Restore full power" of the Fronius SunSpec inverter asks first. Status lists every active alarm with its start.
- **fix(energy):** net energy is drawn on both sides of zero, a day without data is a gap; a month is the sum of the steps between
  its readings, so a replaced or reset counter no longer gives negative use.
- **fix(history):** the mean is over time, not over points.
- **fix(calculated):** a value read two ways is always the newest one; a consumption could stop until a restart.
- **fix(installations):** the lifetime energy of a site is the sum of its inverters' own counters; it fell when an inverter slept.
- **fix(control):** a write without an answer counts as possibly applied and keeps its time limit; switching writes off also stops
  what is queued; a time limit no longer overrides a safety rule; a rule's release is tried again until it works, also
  after a restart.
- **fix(rules):** a limit that is written but not enabled on the device is no longer taken for "already holds it"; a device that stopped
  by itself waits like any other start; a formula that starts reading a text field is refused at save.
- **fix(commands):** a command on a coil is checked by reading that coil.
- **fix(vbms):** a missing battery temperature is never sent as 0 °C; arming uses the profile as it is saved.
- **fix(acquisition):** a listen-only port opens with RTS and DTR low; a device is "ok" only when its values arrive.
- **fix(outputs):** a total of energy counters is whole or absent; nothing of a deleted meter stays on MQTT; one bad line no longer
  blocks a recovered InfluxDB batch; an OPC UA value the device no longer has turns Uncertain, then bad.
- **fix(devices):** a port that is not a whole number is refused; it became 502.
- **fix(diagnostics):** the register probe says the exception a device answered with; it said "no response".
- **fix(events):** the event log keeps a month; it kept hours.
- **fix(config):** `"false"` in quotes is off; a broken file comes back from its good copy; a restore cut by a power failure is
  completed at the next start.
- **fix(security):** a viewer no longer sees alert secrets or starts connections; the sign-in lockout holds under parallel attempts.
- **fix(health):** `/health` says `degraded` or `down` when devices are down. The HTTP code is as before.
- **docs:** the commands for install, update, rollback, backup and recovery were run and corrected. New pages in English and
  Romanian: what each alarm means, a full disk, replacing a device, handing over.

## 3.102.1

The dashboard opens on energy, and a long audit of the gateway is worked in: what it shows,
stores, deletes and writes to devices.

**Upgrade notes:**
- **Your own compose file:** add `stop_grace_period: 60s` to the gateway, so that a stop has the
  time to return write leases and to write the buffered points.
- **Changing a device that holds a write lease** (delete, switch off, new address or template) first
  returns it to its safe value. If the device does not confirm, the API answers 409 with the list;
  `?force=true` goes on. Scripts that delete devices should expect it.
- **`POST /api/config/alerts`** answers 422 for numbers sent as text, blank or out of range.
- **The energy overview is empty until an administrator sets it up** (Dashboard, *Set up*). It needs
  InfluxDB for the energy of today; the live powers do not.

**New**
- **feat(ui):** the dashboard opens with an energy overview: solar, grid, battery and
  consumption now, where the power comes from and where it goes, and the energy of today.
  An administrator chooses which device or installation answers each one and what its sign
  means (a first guess is offered). A figure that is not whole says so (partial, since, until),
  and a consumption is calculated only from whole ones. Energy and History are in the menu,
  under Analysis.
- **feat(templates):** Samsung MIM 1.6.5 derives the refrigerant-side numbers: suction and
  discharge superheat, the lift between condensing and evaporating saturation, and the
  evaporator approach (K), from the registers it already reads.

**Writes and rules**
- **fix(writes):** a device that is deleted, switched off, moved to another address or given
  another template is first returned to the safe value of its write leases, while it can still be
  reached; the same for a bridge given another host, framing or port. An installation edit that
  only restarts a unit no longer loses its lease.
- **fix(commands):** a lease revert still unconfirmed after a minute raises an alert (and its
  recovery).
- **fix(rules):** a timed on/off rule that loses its signal no longer starts its target at once:
  the start waits for the minimum stop time, a rest and the starts per hour, and `max_on_s` holds
  while the signal is lost (a stop still goes out at once). A stale rule sends its want again when
  a fresh read-back shows the device dropped it. A want queued behind another command to the
  same device goes out as soon as the device is free. Rules sharing a channel meet the strictest
  on/off timers of the rules of their rank or above; saving warns where that cannot work.
- **fix(rules):** a rule's card no longer keeps "read-back ≠ want, watching" after the device
  obeyed; a rule yielding to one that asks the same value says so.
- **fix(rules, calculated):** a value without a measurement time is stale in `first()`,
  `fresh()`, `count_fresh()` and in a rule's signal, and the rule editor says so. A constant has no
  age; `fresh(x)` is as old as its last evaluation.
- **fix(vbms):** a battery pack whose own current limit is mapped (`field_map`) and stops coming holds
  that side at 0 instead of lifting it to the configured limit; after a few seconds in which nothing
  could be sent, the limits start from 0 again; a profile's 29-bit frames go out as 29-bit. A
  `field_map` with an unknown or doubled bank field, or without `soc` and `voltage`, is refused. The
  page and MQTT (`transmitting`) say when the frames do not go out.
- **fix(devices):** template setup writes can no longer freeze a bus against the recovery after an
  outage, and they obey a write lock set later. A device edited or deleted while its connection
  was still being made no longer leaves a second reader polling it.

**Data**
- **fix(mqtt):** a device, unit or row deleted while the broker is away no longer leaves its
  retained values there for ever: they are deleted at the next connection, also after a restart.
  A value the broker refused under the rate limit is sent again, the newest first. A move to
  another broker or prefix no longer writes "offline" under the new name on the old broker.
- **fix(influxdb):** power-quality events, counters and waveforms buffered while the database was
  away are replayed at their own time; they were sent as if from 1970 and lost.
- **fix(influxdb):** a stop of the gateway ends in seconds. It could wait minutes for the InfluxDB
  client, longer than Docker allows, and the points not written yet were lost. They are now kept in
  the buffer file (with `influxdb.buffer_persist` on) and written after the restart.
- **fix(vmeters):** a sum with a member of unknown age is no longer served as fresh; a legacy meter
  stops when one of its rows has had no value for longer than its freshness bound; whole numbers
  (64-bit counters) are added exactly.
- **fix(calculated):** saving a device's calculated fields keeps each one's category, endpoint
  aggregates and dashboard card; bad values are refused.
- **fix(backfill):** every interior hole is healed, at most three per run; a repair writes only
  inside the gap, a hole the meter has no recording for is not retried every ten minutes, and
  `--dry-run` says how many points it would write.
- **fix(templates):** Schneider iEM3000 1.1.1 reads at most 11 registers at a time (a field iEM3150
  behind an RS485-TCP gateway refused 12), and a counter the model does not keep is missing, not a
  huge negative number.

**Configuration and security**
- **fix(snapshots):** a snapshot and the download backup hold the register selection of every source
  of a device. Two snapshots never share an id; a damaged list of snapshots is rebuilt from the
  archives.
- **fix(config):** a save read before a snapshot restore or an import and sent after it is refused,
  now also for rules, sequences, virtual meters, templates, passkeys, MQTT discovery and
  attributes. A rule can still be disarmed or disabled during a restore.
- **fix(templates):** "update from template" no longer writes over a selection saved at the same
  moment, and tells apart two registers with one name by their address (Janitza UMG 512).
- **fix(security):** a session ended while the disk is full does not come back after a restart. An
  open data stream ends with its session, and an open page no longer keeps one alive. An import
  error no longer repeats the credentials of an address.
- **fix(ui):** a settings section that could not be loaded cannot be saved with the blanks it showed.
  A typed decimal comma is a decimal point in every number field (`1,5` was saved as 15 in most
  browsers). A number is saved as typed or refused with the field and range named.
- **fix(release):** the images are scanned on both architectures before they get their tag.

**What the pages say**
- **fix(ui):** the page says when it does not know: a device list the server refuses is an error with
  "Try again", not "No devices configured."; a gateway that freezes is "not answering" within
  about 20 s; the Status page counts the devices' value alarms; an inverter asleep at night no
  longer shows alarms from its last values; a time in epoch seconds is shown as a date.
- **fix(health):** a Modbus device that was unreachable when the gateway started reads connected once
  it answers; a listen-only device that hears nothing is offline and alerts; a device, broker or
  database already down at start is alerted after two minutes (a solar datalogger asleep at night
  stays quiet).
- **fix(ui):** History opened after looking at another device no longer keeps that device's
  measurements; calculated values are grouped under the section they declare.
- **fix(core):** `docker stop` always returns leases and writes the buffered points, also under an
  init process.

## 3.101.0

The 3.101 line is final: everything in 3.101.0-rc3 below, plus what follows.

**Upgrade notes (from rc3):**
- **Import the new Klopot pack before upgrading** (paired episodes, see below).
- **Command runs, raw writes and companion alerts are audited in their own
  file**, `audit-machine.jsonl` beside `audit.jsonl`. `GET /api/audit` and the
  CSV now show people's changes by default; pass `stream=machine` or
  `stream=all` for the rest. A script reading `audit.jsonl` directly reads
  only people from now on.
- **During a configuration import or snapshot restore** every other
  configuration save answers 409; retry after it ends.

- **fix(security):** the sanitized configuration export no longer carries the
  alerting API key or the serial-bridge tokens: it strips every secret-named
  field of the whole document; a merge-import keeps the live ones. Installation
  reads hide connection passwords and REST-push header values, and show URLs
  with credentials redacted to everyone but the admin; saving what was read keeps
  the stored secrets, and a URL still holding a hidden value is refused. An
  import does not carry a stored password or token to a new host, and an
  operator testing a device connection against another host must type the
  password (the stored one is used only for the same host, or for the admin).
- **fix(config):** every configuration change leaves a restore point (rules,
  installations, bridges, sequences, Virtual BMS, OPC UA, PQ, MQTT discovery,
  the preview budget — not only devices), and an id named `test` or `preview`
  is audited like any other. An automatic snapshot that would change nothing is
  skipped, so no-op saves no longer push real restore points out.
- **fix(config):** a configuration import or snapshot restore can no longer be
  undone by a save that lands while it runs: device edits wait for it, every
  other configuration save answers 409 "try again" at once.
- **fix(audit):** command runs, raw writes and companion alerts have their own
  audit file, so they no longer rotate people's configuration changes out. The
  audit page and its CSV show people by default; a source selector shows
  commands or everything (`GET /api/audit?stream=people|machine|all`).
- **fix(security):** service tokens not used for 30 days are flagged in
  Settings → Security, with the admin-level ones counted. The `ha` token role is
  described as what it is: admin-equivalent, for the partner gateway of a
  high-availability pair only.
- **fix(rules):** an on/off rule sends its change: with no declared read-back
  tolerance on the command, a rule binds half the smallest gap between its own
  values (0.5 for power 0/1) instead of 1.0, which read 1 as 0 and never sent
  the off. Commands with a declared tolerance and trim rules are unchanged.
- **feat(templates):** Eastron SDM120 and Schneider iEM3000 carry their full
  register maps; a new device still starts with the same core rows (the rest are
  opt-in; configuration registers are read-only).
- **feat(rules):** the rule editor has two views, **Form** and **YAML
  (advanced)**. The YAML view shows every key a rule holds; **Check** runs the
  save's own checks and the live preview; Save goes through the same checks,
  armed confirmation and audit as the form. The form is tidied (sections,
  auto-growing formula boxes, the valid signal range for trim rules).
- **fix(rules):** no editor sends `mode`/`enabled` any more — a stale page could
  disarm or re-arm a rule; a save changing only a description is stored without
  a state reset; rule YAML typed by people is read with YAML 1.2 scalars
  (`22:00` stays a time, `on` a word).
- **refactor:** the Virtual BMS lives in `multibus/vbms/` and the alert modules
  in `multibus/outputs/alerting/`; the old import paths keep working. Log lines
  name the new modules.

- **fix(config):** running a device command (and its dry run, the legacy
  `…/actions/…` route, a raw write) no longer takes a configuration snapshot —
  each run took a full one and, with 50 kept, a busy UI or EMS pushed every
  real restore point out. A device's write lock (lock/unlock) is now
  snapshotted, like every other configuration change.
- **feat(ui):** one device state on every page (ADR-0054). A device is **Not
  responding**, **Partly answering**, **Slow**, **Reconnecting**, **Stale data**,
  **Asleep**, **Standby**, **Disabled**, **Nothing to read** or **Reading** — each
  with its own colour level *and* shape, the same on Status, Dashboard, Devices,
  Find, Installations, Bridges and the device page (seven private colour maps
  gone; a tap or CAN device with stale data is no longer grey like an idle one).
  Status → Needs attention is grouped **Critical / Warning**, each row naming its
  kind, its state and the time of its last read; a rule that cannot act because
  a device is not responding is drawn under that device. The dashboard banner
  names the device, for how long and its last read, with a button to open it;
  the titlebar counts the devices not responding; the fleet's Needs attention
  shows the communication state and the value alarms as two chips and no longer
  lists units asleep at night.
- **feat(api):** `/api/status`, `/api/devices`, `/api/fleet` and the installation
  units carry `health_cause` (`reconnecting` / `partial` / `slow`, for a
  `degraded` device) and `health_reason` (the driver's own text); `/api/fleet`
  gates `health` on the connection like every other page and marks units
  `asleep`; `/api/rules` carries `reads` (the device ids its formulas read).
- **fix(alerts):** a device read through a PV datalogger that sleeps at night
  (the Fronius Solar API and SunSpec-through-DataManager templates now declare
  `protocol.sleeps_with_sun: true`) going quiet after sunset is **asleep**, not
  down: no "down" alert and no Klopot episode; a night wake of the datalogger
  neither resolves nor reopens an episode opened by day (while the sun is below
  5° a recovery needs 5 min live). Same sun rule as the installation totals;
  needs a location. Other devices alert at night as before.
- **fix(rules):** the rules watchdog also alerts when the very first tick
  hangs after a start (it had only counted from a completed tick).
- **fix(alerts):** a companion service's alert (`POST /api/alerts/fire`, key
  `svc:<x>:down`) is typed as a gateway event in Klopot, not as a device.
- **fix(bridges):** a bridge port the bridge stops reporting (adapter unplugged,
  status not ok) for three answers in a row is dropped: its bus-health alerts
  and Klopot episode close, it leaves the Bridges page and its retained
  `bridges/<id>/<port>/health` is cleared. An unreachable bridge keeps its ports.
- **feat(alerts):** paired alerts are Klopot **episodes** (ADR-0053). A device or
  sink down/up, a template alarm (one episode per code), a bus-health or
  virtual-meter condition and the rules-engine stall (new type
  `mbg_rules_engine`) post an `idempotency_key` and a `resolved_type`; the
  recovery closes the episode and arrives as an **info** notice
  (`mbg_*_ok`, six new types) instead of at the failure's severity. The
  open/close posts are kept in `alertd_episodes.json` beside `config.yaml` and
  retried in order until Klopot answers, across Klopot and gateway restarts;
  an episode is closed with its reason when its object leaves the
  configuration or is disabled, its signal is switched off, or the gateway
  becomes standby. The paired types lose Klopot's per-type cooldown (a second
  device down within 15 min was never announced). MQTT and webhook alerts are
  unchanged. **Import the new pack into Klopot before upgrading**; after a
  downgrade, resolve the open `mbg:…` episodes in Klopot.

## 3.101.0-rc3

A release candidate (rc1 and rc2 were withdrawn before any image was
built: the release build stopped on its own lint and on tests of
development-only tools; rc3 is the same gateway code). Everything since 3.98.2. Read the upgrade notes first
(and [docs/upgrade-guide.md](docs/upgrade-guide.md), "3.98 → 3.101"):
nothing in `config.yaml` is renamed, but `/metrics` is closed to remote
scrapers until you allow them, and a restore or an import now locks writes.

**Upgrade notes:**
- **`/metrics` answers loopback only** unless the scraper is admitted: add
  its IP or subnet to the new `security.metrics_allowlist` (it opens
  `/metrics` and nothing else), or admit it with `security.allowlist`. A
  remote Prometheus gets 403 until then.
- **A restore or an import locks every write path by default.** The dialog
  shows what the backup would re-enable and offers *Lock all writes
  (recommended)* or *Keep the backup's own write states*; the API has
  `lock_writes` (default `true`) and `dry_run`. Locking also suspends the
  rules that write until you unlock.
- **InfluxDB:** enum and bits fields keep their text in the string field
  they always had, and gain a numeric companion `<field>_code` (float).
- **The navigation is regrouped** (below); page addresses are unchanged.
- **Passkey and password logins share one lockout per IP**; a locked-out IP
  gets 429 from the passkey login too, and a malformed passkey assertion
  counts as a failure.
- **Virtual-meter alerts are on by default** (`alerts.signals.vmeter`).
- A **reload is a clean load**: a section removed from `config.yaml` returns
  to its default on the next reload.

**Navigation and pages**
- One row: **Dashboard** · **Assets** (Devices, Virtual Meters, Virtual
  BMS) · **Configuration** (Rules, Templates) · **System** (Diagnostics,
  Settings) · **Status**. On a phone it folds into one *Navigation* button.
  Links are real links (`aria-current`), and a device's dashboard view is
  its own address, `#/dashboard/<device>`: Back, Forward, a reload and a
  bookmark land on it.
- **Status page redesigned:** a verdict, summary cards for devices,
  installations, outputs, automation and the gateway, a *Needs attention*
  list that names each problem (a device's alarms included), and tabs —
  Devices, Installations, Outputs, Automation, Gateway, Events. A failed
  refresh is said in words.
- **Templates** has a **Canonical fields** tab: the gateway's dictionary of
  standard names, and your own fields.
- UI audit: an honest *Save & Apply* result, last-known values marked as
  stale, an armed rule whose input is missing says so, the device overview
  leads with its state and values, the device name stays visible on a phone,
  a rule's overrides sit in one menu, *Show all N issues*, raw keys shown as
  readable labels, the device list updated in place without losing focus.
- Accessibility: the green pills meet 4.5:1 contrast in both themes, the
  settings title follows the open tab, a bridge row no longer nests its
  menu inside a button, the mobile navigation keeps accessible names.

**New**
- **Virtual BMS (experimental — not yet validated on hardware; do not arm
  it on an inverter in service).** Assets → Virtual BMS aggregates battery
  packs into one logical BMS and serves it to an inverter over CAN
  (Pylontech LV): add, edit and delete instances from the UI, a port picker
  that offers only free CAN interfaces, a live *Show aggregation* preview,
  an optional cross-check against the inverter it feeds, and arm / disarm
  with a confirmation. Safety: every instance starts disarmed and is
  disarmed by an import, a restore, writes switched off or a standby role;
  an EMS commands its limits over MQTT only within configured bounds; with
  too few packs the limits go to 0 and then it goes silent; the current
  limits follow the packs actually admitted, a pack that dropped returns
  only after `return_after_s` (60 s), a flapping pack is held out until
  cleared, and the limits ramp up from 0 after every start. A save is
  refused when the port's bitrate does not match the profile, a pack reads
  the bus it transmits on, or another device already reads a BMS on its
  frame ids. Pack alarm flags are not forwarded yet.
- **Settings → CAN** and the gateway managing a CAN interface: each
  interface's mode (Transmit / listen-only), bitrate and readers, switched
  in one click (`POST /api/can-interfaces/{name}`). Opt-in: needs
  `--cap-add NET_ADMIN` and `MBG_CAN_NET_ADMIN=1`; Transmit needs writes
  enabled; refused on a port with an armed Virtual BMS, and a bitrate
  change on a bus devices read needs a confirmation. Listen-only stays the
  default.
- **Guided setup:** an action that needs a setting that is off — arming a
  Virtual BMS needs writes enabled and its CAN port in Transmit mode at the
  right bitrate — says so and offers *Enable now* or *Later* with where to
  find it, instead of failing silently (409 with `prerequisites` in the
  API).
- **Klopot notifications.** The gateway sends its event alerts (device and
  sink down/up, InfluxDB auth or dropped points, template alarms, bus
  health, virtual meters, configuration and gateway events) to
  [Klopot](https://klopot.dev) as structured events (`{type, context,
  source}`), and Klopot delivers them on SMS, Telegram, e-mail or any
  channel set up in it. Settings → Alerts: URL, API key, source; a
  downloadable Klopot config pack with a template and a route for each
  event type; the Status page shows the last delivery. Off by default
  (`alerts.alertd` in `config.yaml`).
- **Virtual-meter alerts:** a meter not serving, serving held values, or
  whose consumer stopped polling; limits in `alerts.vmeter`, or per meter
  (`alerts:` in `virtual_meters.yaml`), e.g. none for a consumer that
  sleeps at night.
- **Bridge diagnostics:** the bridge cards on the Devices page refresh every
  5 s in place. **Line health** gains a *tapped bus* section — the shared
  reader's counters once for the bus, the last skipped byte runs in hex,
  and each listening device's own windows, values and implausible drops —
  and counts a Seplos V2 bus's checksum, frame and timeout errors.
- **Plausibility bounds:** optional `valid_min` / `valid_max` per template
  or selection row; a value outside is dropped and counted as
  `implausible`, and a listen-only window that is mostly implausible is
  discarded whole. Seplos V3 tap template 1.10.0 uses them.
- **MQTT rate limits (opt-in):** `mqtt.min_interval_s`, `mqtt.deadband_pct`
  and `mqtt.throttle_poll_groups` for device and calculated value topics.
- **Rules:** the steps-rule editor's *Advanced / tuning* section edits
  `resume_on_boot`, `step_down_margin`, `timing.boot_wait_s`,
  `timing.urgent_retries` and the new `timing.step_down_hold_s`;
  `step_down_margin` and `step_down_hold_s` damp flapping between steps.
- **Add Device:** the Connection step asks the role on the bus (Master or
  Listen-only) before the protocol, explains each answer, and offers only
  the protocols that fit it.
- `/metrics`: a listen-only bus's counters once per bus
  (`gateway_bus_*_total`).

**Changed**
- **Import and restore** start added devices and stop removed ones without
  a restart; the configuration is loaded atomically (no half-loaded state
  is ever seen) and a file that cannot be read is refused, keeping the
  running configuration. A device whose connection the bundle moved keeps
  its old connection and refuses writes until a restart.
- A rule's "the read-back already matches" needs a read-back taken after
  its last write.
- A small counter step back is held, not taken as a reset (a lasting one
  is adopted after 1 h); installation voltage and frequency averages skip
  asleep and zero units; UMG 512 template 1.1.0 marks its counters.
- A unit counts as online only while its fastest values are fresh.
- InfluxDB dropped points are counted by cause (schema rejection or full
  buffer), and the alert names it.
- Logs and audit: successful commands at INFO, repeated no-op commands and
  refused logins coalesced, the audit at 2 MB per file, successful probe
  requests out of the access log, the overrun warning less chatty.

**Fixed**
- **Virtual BMS topics** follow a gateway-scoped topic pattern
  (`mbg/{gateway}/devices/{device}`); before, its command and telemetry
  topics failed on such an install.
- **Home Assistant:** a disabled device announces nothing (its retained
  discovery is cleared once); a virtual meter's discovery is no longer
  republished every few minutes; a non-numeric value for a command-backed
  number answers `rejected` on `cmd/result`.
- A restore or import that brings back a write lock binds the running
  devices at once; an import is all or nothing on disk; a merge import
  keeps a stored URL secret instead of its masked form; `restart_required`
  is reported for a lone non-primary device.
- Listen-only taps: a response pairs only with the last complete request
  within 0.3 s; the bus counters are no longer multiplied by the number of
  devices on the bus.
- Power quality: the waveform archive no longer stalls the realtime poll.
- Enabling MQTT or InfluxDB through *apply* re-points rules and sequences
  to the new output.
- The installation page fits a phone; each row's ⋯ menu is fully visible.

## 3.101.0-rc2

Withdrawn — no images were built. Use 3.101.0-rc3.

## 3.101.0-rc1

Withdrawn — no images were built. Use 3.101.0-rc3.

## 3.98.2

A fix release for 3.98.1, whose release images were not published either:
the release build's test run never ended.

- **OPC UA:** stopping the server while it was still starting did nothing, so
  it came up afterwards and kept serving with no owner. It now stops.
- **Shutdown:** a DNS lookup stuck on a slow or unreachable resolver kept the
  gateway's process alive at exit until the resolver gave up. Lookups still
  time out as before, and no longer hold the exit.
- **Build:** the test suite stops each app's background threads after every
  test, so a run ends in any test order.

## 3.98.1

A packaging fix for 3.98.0, whose release images were not published: the
release build stopped at its lint step. No change in behaviour.

- **Security:** `pyasn1` 0.6.4 → 0.6.5 (CVE-2026-119194 … 119197, through the
  passkey (WebAuthn) login's dependencies).
- **Build:** three test files named imported pytest fixtures as parameters,
  which the lint gate reads as redefinitions; marked so the gate passes.

## 3.98.0

Everything since 3.92.1. Read the upgrade notes first: nothing in an existing
`config.yaml` is renamed or migrated, but several API calls are checked more
strictly, two settings are written into the file on the first start, and new
devices start write-locked.

**Upgrade notes:**
- **Two settings are written into `config.yaml` on the first start**, each
  with one INFO log line: `influxdb.heartbeat_interval: 600` and a `preview:`
  section (`max_requests: 4`, `listen_s: 10`). Nothing else in the file
  changes, but it is written like a save from the UI: comments and YAML
  anchors are dropped. `config.example.yaml` already has both. In a
  high-availability pair, run the same version on both nodes.
- **Existing installs keep every name.** A `config.yaml` without
  `identity_scope` is `legacy`: every topic, bucket and Home Assistant
  `unique_id` stays as it is, and the next save writes `identity_scope:
  legacy` (and `gateway.id` when one is set). A **fresh** install is
  `gateway`: new devices are `mbg/<gateway>/devices/<id>`, bucket
  `<gateway>-<id>`. Changing the id or the scope later names new devices
  only.
- **A fresh install starts with no device** (no default Janitza UMG 512).
  An existing install keeps its device #1 with its names; the next save
  writes the new top-level `primary_device:` key. A fresh install's neutral
  defaults are `mqtt.topic_prefix: mbg/gateway` and an empty Home Assistant
  device name.
- **New devices are write-locked.** A device created from the UI or the API,
  one adopted from MQTT discovery, a new installation and a restored device
  are stored with `write_locked: true` whatever the payload says (a restored
  one also with every command binding off). Unlock deliberately. Devices
  already in `config.yaml` keep their value.
- **A bus a device only listens on is never transmitted on.** While an
  enabled device listens on a bus (`rtu_tap`, Seplos V2 in listen mode, a
  listen-only template), Test, the unit sweeps, the SunSpec walk, a bridge's
  bus scan and check mode answer **409** naming the listener; a save that
  would poll such a bus, or listen on one another device polls, is refused
  at its field.
- **`PATCH /api/devices/{id}`** (new) requires `If-Match`: **428** without
  it, **412** when stale. Every other device write now honours `If-Match`
  too (write lock, outputs, publishing, REST push, poll groups, calculated
  values, type, meters, command bindings, channels, components, restore, the
  PQ recorder, the measurement selection and the Energy fields); without the
  header nothing changes. An ETag is per process: one held across a restart
  is stale.
- **Stricter checks on save (422 at the field):** the advanced connection
  keys (`retry_attempts`, `retry_delay`, `stale_after_s`, `max_gap`,
  `illegal_registers`, `startup_jitter_s`, `max_connections`,
  `endpoint_wait_s`, `endpoint_min_gap_s`, `connect_settle_s` and the
  switches) have ranges; the primary meter's `retries` is a whole number
  0..10 (a stored fraction is healed at load); `POST /api/pq/config` needs
  `poll_s` of at least 30; a REST push header renamed and sent with its
  masked value is refused instead of storing the mask; a topic prefix that
  is empty, has an empty level or a leading or trailing `/`, contains `+` or
  `#`, or overlaps another device's, component's, installation's or the
  gateway's own is refused (stored ones are logged and kept). A value
  already stored is not judged again until a save changes it.
- **A device keeps its protocol class** (Modbus, Seplos V2, CAN, HTTP/JSON,
  MQTT); reach and framing may change within it. A Modbus device without a
  template can no longer be moved to HTTP or MQTT with `PUT`: create a new
  device.
- **Installation roles are type ids.** A new or changed group role, or a
  flat installation's `role`, must be a built-in kind other than `other` or
  one of your device types. A role already stored is kept.
- **`POST /api/devices/{id}/write` refuses in a new order:** what can never
  be written (an HTTP device, a read-only bus such as a tap) is refused with
  **400** before the write lock (**403**); a locked tap now answers 400
  read-only.
- **What a command writes is never written raw.** A register that any
  command of the device writes (on the same slave, an overlapping word range
  included) is refused for raw writes from Home Assistant and REST,
  `unguarded` and admin too, and Home Assistant no longer offers such an
  entity — use the command. `write-info` says `through_command` and
  `channel`.
- **Raw register writes queue per device** like commands. REST answers as
  before plus `queued_ms`, and may now answer 409 (`superseded`, `expired`,
  `cancelled`), 429, 503 or 504, always as `{"detail": {"errors": [...]}}`.
- **MQTT commands complete asynchronously:** read the outcome on
  `<prefix>/cmd/result` (every outcome, refusals included, with your
  optional `id` echoed). The retained `cmd/<name>/state` is now only what was
  applied; a refusal or an error no longer overwrites it. A command that is
  not enabled has no MQTT topic.
- **Home Assistant discovery follows the MQTT output:** turning a device's
  MQTT output or its discovery off takes its entities back, once.
- **The device page's tabs are Live · Data · Setup · Diagnose.** Connection,
  Outputs, Attributes and Meters are no longer tabs; their old links
  (`#/devices/<id>/connection`, `…/outputs`, `…/attributes`, `…/meters`)
  open Setup at that section. Editing is in the **Edit** dialog (⋯ → Edit…,
  or the **E** key).
- `rules.recheck` and `commands.raw_lanes` (and `MBG_RULES_RECHECK`,
  `MBG_RAW_LANES`) are not settings: what they switched is always on. A file
  that holds either key loads as before, logs one INFO line, and the next
  save drops it.

**Add a device**
- **One Add Device, in steps:** *What is it?* (search by model, brand or
  type in English or Romanian, type chips, model cards with their notes) or
  *start from the connection*, then **Connection**, **Check** and **Name &
  save**. Every way in opens it: the Add button, a bridge bus's *+ Device*, a
  scan row, discovery's *Use* and *Found (n)*, a meter's *Add equipment this
  meter measures…*, and ⋯ *Duplicate…*.
- **The connection, asked in order:** port (RS-485, Ethernet, CAN, Web API,
  MQTT) → where the bus is → **Master / Listen-only** → protocol → line →
  address. The choices come from what the server allows; one that cannot be
  taken stays visible with its reason. On a bus with other devices the line
  is the bus's; the address offered is the next free one.
- **Serial ports are picked from a list**, not typed: every port of the host
  (USB, RS-485 HAT, board UART) with its model and state (free, polled,
  listened, busy, not mapped), stored by its stable `/dev/serial/by-id` path
  when the container sees one; a port not mapped into the container shows
  the compose line to add.
- **Check — a read preview before saving:** the values with their unit and
  quality (ok, no answer, illegal address, out of range, byte swap suspect,
  sentinel), the identity the device reports against the model chosen (a
  mismatch offers the right one), the components found and the load it adds
  to the bus. Reads only: every Modbus request passes a guard that refuses
  anything but FC3/FC4, a listened bus is only listened to, one preview per
  bus, within a budget (Settings → Modbus). It never blocks: *Next — without
  a check*. The device page has **Preview** for an edited connection before
  Save.
- **Name & save on one page:** name and id, type, where it is, labels,
  description, the nameplate (pre-filled from SunSpec / FC43), outputs, the
  write lock, and *What will be created* before Create. **Create and add
  another like this** goes straight on.
- **Many of the same on one bus:** `POST /api/bus-scan` scans a serial line,
  a bridge port or a TCP gateway (units 1–32 by default, up to 247),
  identifies each unit and names the device that already has its address;
  **Listen for addresses** lists the units a master polls, without
  transmitting. Tick the units, name them, create them in one batch (each
  checked by a dry run first).
- **Device types:** one catalog of built-in kinds (meter, inverter, battery,
  site, heat pump, drive, UPS, charger, sensor, converter, other) and your
  own types (Templates → Device types). A device has a type, templates say
  which types they suit, and the device list filters by type and label.
- **Identity attributes** for a device or an installation: description,
  where it is mounted, labels, manufacturer, model, serial number,
  firmware, installed on. The serial number is published only with
  *publishing serial numbers* on (Settings → Privacy).
- **Gateway identity** (Settings → General): `gateway.id` and
  `identity_scope`, so two gateways can share a broker and an InfluxDB.

**The device page**
- **One technical line** says how the device is reached (e.g.
  `Modbus RTU · /dev/ttySC1 · 9600 8E1 · unit 1 · Master · 2 s/10 s`), with
  the write lock and each output in words; the device list and the bridge
  cards say the same line.
- **One ⋯ menu** on the page, each list row and each bridge card, for every
  role: an action that is not available says why (writes off, no
  credential, locked, listen-only…) instead of disappearing. A component's
  Rename, Disable and Remove work from the list and the bridge cards too.
  On a phone the menu is a bottom sheet. The header's Test, Preview, Run a
  command… and Write… are held with their reason, never hidden; an output
  pill is green only while it publishes. `GET /api/status` says
  `writes: {enabled, credential}` and each device `writable_registers`, so a
  client knows before a form whether a write can go through.
- **One Edit dialog with one Save** for every kind of device — Model,
  Connection, Polling, Identity, Outputs. A dry run says what Save will do
  (*applies live* or *restarts acquisition*), **Show changes** lists before
  → after, and a review is asked for what matters on a bus (Master ↔
  Listen-only, another bus, a template change, an output going off). A
  device changed elsewhere meanwhile is not overwritten: your edits are put
  back over what is stored now, each conflict marked. The gateway's own
  meter is edited the same way.
- **Measurements and Commands & bindings** open full screen, staged, with
  one Save; leaving with unsaved edits always asks.
- **Edit bus line…** sets one line for every device on a serial bus (and on
  our serial bridge's port) in one operation.
- **Undo and Restore:** a delete ends with **Undo** for 10 s; *Deleted
  devices: restore…* opens a Restore dialog that says beforehand what cannot
  come back as it was.
- Two tabs on one device no longer overwrite each other: the page sends
  `If-Match`, and a refusal shows what changed.

**Buses and protocols**
- **CAN, listen-only** (`protocol: can`): SocketCAN through Python's
  standard library, template rows with DBC semantics (`can_id`,
  `start_bit`, `bit_length`, `byte_order`…). There is no transmit path; the
  interface's own listen-only flag is read from the kernel, shown, and
  required by Add Device (with the `ip link` command to copy). Test says
  whether the interface exists, is up and listen-only, and what it hears in
  2 s. `GET /api/can-interfaces` lists the host's interfaces. Template
  `pylontech_can_inverter` (the BMS → inverter link).
- **Seplos V2 BMS** (`seplos_v2`, or `seplos_v2-tcp` through a bridge): the
  RS485 ASCII protocol, read-only by construction (only the read commands
  can be encoded), `mode: poll` or `mode: listen`. Templates `seplos_bms_v2`
  (one pack) and `seplos_bms_v2_tap` (a parallel bank's inter-pack summary,
  heard, never asked).
- **`connect_settle_s`:** a pause after connecting, from the template or the
  connection (the Huawei templates use 3 s).
- **Serial bridge:** board UARTs (a HAT's `ttySC*`, the SoC's UARTs opt-in)
  listed beside USB adapters with a status and a stable id; per-port line
  health measured on the bridge and turned into a diagnosis (network,
  wiring, device silent, host overrun) on the bus and in InfluxDB. A device
  refuses to read a bus whose adapter moved; *Follow the adapters* re-binds.
- `GET /api/buses` (every bus with who polls, who listens, the units in use,
  the line, the load) and `GET /api/protocols` with the invalid combinations
  and every advanced key's default.

**Commands and rules**
- **One lane per wire** for every write a device is told (REST, groups,
  MQTT / Home Assistant, OPC UA, sequences, refreshes, the dead-man revert):
  a slow device delays only its own bus. A newer value of the same setting
  replaces one still waiting (`superseded`); a command older than its
  channel's `max_age_s` when its turn comes is `expired`, never written
  late. `/api/status` lists a lane falling behind.
- **A channel's pace per device:** `devices[].channels` (and
  `groups[].channels` for an installation) override the template's
  `min_interval_s`, `min_on_s`, `min_off_s`, `max_starts_per_h` and
  `max_age_s`; a command's binding (`enabled`, `lease_s`, `safe`, `faces`,
  `confirm`) is edited per device. The Commands editor groups commands by
  channel.
- **A rule's write is checked again just before it reaches the bus:** a
  rule paused, outranked by another or held by the channel's pace since it
  decided is `cancelled`, not written stale. A rule's correction after a
  drift waits for the channel's pace; emergency wants never wait. A `steps`
  rule with a `fast` step may not drive a paced channel (422 on save).
- A rule's write never arms an outside controller's lease, and ends one left
  on that command, so the lease's revert cannot write over the rule.
- **A clean shutdown never writes a revert late** and never hangs on a busy
  bus; an unfinished lease stays on disk for the next start.

**Outputs**
- **InfluxDB heartbeat:** in `changed` mode an unchanged value is written
  again once it has not been written for `heartbeat_interval` seconds
  (default 600, `0` off), so a steady value no longer disappears from a
  dashboard. It can be set per device, installation or group; an
  installation's totals get it too.
- **OPC UA:** a server still starting reads `starting`, not failed.

**Templates** — 31 bundled. New: `deye_hybrid_1p` (Deye single-phase hybrid,
read-only, with the GEN port and the BMS block as the inverter sees it),
`huawei_sun2000`, `huawei_dtsu666_via_sun2000`, `huawei_luna2000`,
`seplos_bms_v2`, `seplos_bms_v2_tap` and `pylontech_can_inverter`. A template
may declare `protocol.line`, `protocol.http.path`, `protocol.master_hint`,
`protocol.sunspec` and `protocol.listen_only`; every bundled template
declares its kind.

**Fixes**
- **A section of `config.yaml` in the wrong shape** no longer fails the whole
  load: a gateway-level `mqtt.ha_discovery: true` is read as
  `{enabled: true}`, and most other sections fall back to their defaults
  with one warning naming the key. `modbus`, `mqtt`, `influxdb`, `ui` and
  `security` in the wrong shape still refuse the load (the last good copy
  runs), now naming the key, and a save then answers 409 with what to
  repair.
- **Test on a serial port that does not exist** says so, with the compose
  line when the host has it but the container does not.
- A tty, its `/dev/serial/by-id` link and a udev alias are one bus, not
  three; an alias no longer opens the tty a second time.
- A tap on a bridge stays a tap whatever the bridge's type; a template
  written for listening cannot be put on a polling device.
- A refused live-data WebSocket is one log line per client per minute
  instead of two every 3 s, and the UI backs off (3 s up to 60 s) instead of
  retrying forever.
- `NaN` and infinity are refused for `write_interval` and
  `heartbeat_interval`.
- A GET then PUT of an MQTT device no longer restarts it.
- Write protection, the listened-bus hints and the identity and privacy
  settings say what they do; publishing serial numbers is a switch.
- A device measured by meters shows their values in the fleet list; the
  History chart's unit no longer sits on its top value; the Monitor names
  its value groups.

## 3.92.1

**Upgrade notes:**
- **Every yes/no field of a request is a JSON `true` or `false`** — the
  write-lock, imports (`apply`, `replace`, `overwrite`), alerts, discovery
  and the bus trace too, not only `enabled`. A string such as `"false"` is
  refused with 422 and names the field.
- **A group command takes `lease_s`** as one device does, checked before any
  write.

**Fixes**
- **InfluxDB:** a device added while InfluxDB was down never got its bucket,
  and its refused writes held every other device's points behind them. The
  gateway now makes a missing bucket when it first writes to it.
- **Listen-only serial (`rtu_tap`):** a port missing at start (a USB adapter
  plugged in later) or pulled out and back is opened again on its own, and
  the device shows connected as soon as it is.
- **rules.yaml:** nothing is written over a file that cannot be read (a save
  from the UI no longer erases a hand-edited file); disarming still works.
  A rule gone from the file as read holds its target and raises an alert —
  only a delete from the UI or the API releases it. A broken rule keeps its
  saved clamp until it is repaired.
- The example selection is in English throughout.

**Docs:** the visual guide (`docs/GHID-UI.md`) on the 3.92 UI, every picture
retaken.

## 3.92.0

**Upgrade notes:**
- **The Device Builder is gone (breaking).** ESP flashing, ESPHome builds
  and the node list moved out of the gateway; they are available in
  **MBG Pro**. `/api/builder/*`, the USB flasher, the `ESPHOME_*` variables and
  the bundled `esphome` compose service are removed; an `esphome:` block in
  `config.yaml` is ignored and dropped by the next save. ESPHome LAN
  discovery stays.
- **InfluxDB measurement of unclassified fields.** A field the gateway
  cannot classify used to land in measurement `janitza` on every device; it
  now lands in its row's **category**, or `other`. Bucket and field names
  do not change. A Flux query of your own that filters
  `_measurement == "janitza"` on a device other than the UMG needs the new
  name.
- **Saving through the API keeps what it was not told.** A `PUT` that leaves
  a key out keeps the stored value; `null` clears it; an unchanged save
  writes nothing and restarts nothing. A client that relied on a missing key
  meaning "back to the default" must now send `null`.
- **Deleting is refused while something uses the object** (409 with what
  uses it): a device, an installation or a template that a rule, a sequence,
  a formula, a virtual meter or another device's meter link names. Disable
  it instead, or change those first.
- **Yes/no fields take only JSON `true` or `false`.** `enabled` and the
  other switches (the write master switch, raw writes, anonymous OPC UA, a
  rule's `enabled`) now refuse strings and numbers such as `"true"`,
  `"false"`, `1` or `"on"` with 422 and name the field. Before, any
  non-empty string, `"false"` too, counted as true. Turning a rule or a
  command on or off needs `enabled` in the body. A command's `lease_s` is a
  whole number from 0 to 86400, and a bad one is refused before anything is
  written.

**Control**
- **Rules:** a `schedule` kind, timers on every kind (`for_s`, minimum on/off
  time, maximum starts per hour), forcing a rule for a while, time and
  per-rule counters in expressions, several rules on one target as layers
  (safety, manual, schedule, optimize), and **sequences** — commands in order
  across devices, undone on failure. A new rule runs in **shadow** until
  armed; disarming or disabling an armed rule puts its target back to its
  safe values first (unless the rule says `on_disable: hold`). One rule
  that cannot be read in `rules.yaml` no longer stops the others: it is
  shown in error, alerts, and can be fixed or deleted. Opt-in per-rule
  keys wait for the read-back after a restart, resume the step the device
  holds and resend an urgent want sooner. A rule that leaves armed never
  sends a write it still had queued, and a command's lease reverts to safe
  even after the command was turned off.
- **Commands over MQTT** — a device read over MQTT runs its template's
  commands; a new **Victron GX** template brings the ESS commands.
- **Meters with roles** — a device measured by other meters: consumption, or
  input and output (a UPS, a charger), with power, energy, loss, efficiency
  and load published only when the readings can be trusted. A device with no
  connection of its own can be added, measured by its meters alone.

**Devices and templates**
- **Components** — the batteries and sensors a Victron GX holds, each its
  own device on the GX's single connection, found on the device.
- **Asset attributes** — location, grid connection limits, PV inputs,
  ratings, battery limits, from the gateway's catalog; the sun's position and
  `attr()` in formulas and rules.
- **Formulas:** `fresh`, `count_fresh`, `age`, `absent`, `steps`, `ema`,
  `hysteresis`; a copy/paste character is named before saving.
- **Templates:** notes for users, setup words written at connect, rule
  examples, pauses between writes, single-register writes; new maps for a
  Samsung heat pump, a Delta VFD-EL drive and the Victron GX.
- **Devices found over MQTT** can be adopted from Devices; topic variables
  per device; TLS to a device with its own certificate.

**Outputs**
- **OPC UA server** for SCADA and HMI panels: every device and value with its
  quality and read time, logins with the gateway's accounts, encryption on by
  default, chosen per device; tested with FUXA ([guide](docs/opcua.md)).
- A device may publish on its own rhythm; a device's Outputs tab lists every
  output with its state.

**Pages**
- **Devices:** kinds, search and filters; the device page in three groups
  (Live, Configure, Diagnose); one connection form for adding and editing;
  *Used by* and *Disable* instead of a refused delete.
- **Bridges** say how busy each bus really was in the last minute.
- **Installations:** a save restarts only the units it changes.
- **A page left open across an update** says so and offers Reload.
- **The whole UI in English and Romanian**, in one vocabulary, with the
  language's plural forms and dates.

**Operations**
- **High-availability hooks:** the gateway's role (active / standby), state
  and configuration mirroring for a standby, behind a load balancer.
- **Service tokens** for programs (`Authorization: Bearer …`), with a role.
- Device alarms declared by a template become alerts.
- **Dependencies:** certifi 2026.10.19 (PYSEC-2026-4320); `asyncua` for the
  OPC UA server.

## 3.91.0

**Upgrade notes:**
- In `/api/values` and on the WebSocket, values of **input, coil and
  discrete** registers are now keyed by their address in their table:
  - input: +100000;
  - coil: +200000;
  - discrete: +300000.

  Holding registers keep their bare address. Each entry carries its
  `address` and `register_type`; register lists give each register's `key`.
  MQTT topics, InfluxDB series, Home Assistant entities and virtual meters
  are unchanged, since they go by name. A fleet-page pin on an input register
  may need picking again.
- Saving a template now checks more (row extras, Home Assistant fields,
  totals, commands against the map). A template file already on disk still
  loads; the log names what the next save will ask to fix.

### 2026-10-08 — everything a template holds, from the UI; one address in each table; Modbus ASCII and UDP

**Templates: nothing needs an external editor any more.**
- The template editor gains an **Advanced** section. Each tab explains what
  its block is for, shows an example, and links the new guide
  [templates-advanced.md](docs/templates-advanced.md):
  - **Calculated**: formulas built from chips of the template's own
    registers, checked against the map as you type (a misspelt register is
    named).
  - **Commands**: parameters with bounds, a guard, ordered writes, verify,
    settle time, re-read group, safe values, shortcuts.
  - **Display**: unit words and icon, row and fleet fields, installation
    headline, alarms, tile sections, bitmasks.
  - **Scan recognition**: registers that must read given values and FC43
    patterns, with **Test** against a running device.
  - **Details & categories**: version, author, source document,
    description; categories renamed on their rows.
  - **Raw JSON**: check and apply in place.
- Each row has a **details** dialog:
  - description and access;
  - scale factor from another register;
  - "not available" marker;
  - growing and day counters;
  - allowed write values;
  - totals of an installation;
  - Home Assistant typing.
- The whole template is checked a moment after each change. A save names the
  mistakes that used to pass unchecked.
- **Fixed:** saving a template dropped its rows' `aggregates`, so a
  re-saved user template lost its installation totals.

**One address in each table.** Coil 0, discrete input 0, holding register 0
and input register 0 are four registers, and one template can now hold all
four. The live store, the dashboard, the monitor, the measurements page and
write rules keep them apart. The CSV example in the guide no longer has to
move a coil to a fake address.
- **Fixed:** listening to a bus decoded every row from any window. FC3 now
  feeds holding rows, FC4 input rows, FC1 coils and FC2 discrete inputs.
  When the master reads in the other table than the map says, **Test** on
  the device says so.
- **Fixed:** Home Assistant write limits were looked up by bare address. A
  coil could pick up a holding register's limits.

**Modbus ASCII and Modbus over UDP.**
- **ASCII on a serial port:** Direct serial → **Framing: ASCII**.
- **ASCII through a converter:** a bridge kind with `"framing": "ascii"`.
- **UDP:** Modbus TCP → **Over UDP**.
- All read through the same connection code as RTU and TCP, and are
  validated like them: one framing per line, one unit per bus.
- The bus monitor decodes ASCII frames and checks the LRC.
- **Test connection** on a bus a running device already reads (a serial
  port or a bridge's port) asks through that device's connection.

**Smaller things that stopped a new user:**
- A slave behind a **Modbus TCP gateway** is added under **Modbus TCP →
  Reached: through the gateway**. "+ Device" on a gateway's bus opens there;
  the RTU picker lists only bridges that carry RTU.
- A Modbus device can **change its transport** when edited: TCP, UDP, RTU,
  ASCII, over the network, listen-only. Its id, topics and history stay.
- Virtual Meters: a disabled **Add instance** says why. The source picker
  says which device a bare name follows.
- An empty Templates page says what to do.

**Fixed:**
- The **Copy** button on a device page copied nothing: a method of the same
  name in the bridges code overrode it. A test now refuses any method
  defined twice across the UI files.
- Changing a device's template from its measurements page rebuilt the
  connection as plain TCP, losing a bridge, RTU-over-TCP or a tap.

## 3.90.0

**Upgrade notes:** nothing to do. The bridge kinds gained a `lan_discovery`
block. If you keep your own kind in `bridge_types/`, add one so **Find on
the LAN** looks for it.

### 2026-10-08 — bridges: listening through a bridge, finding bridges, one bus's diagnostics

- **Listen-only through a bridge.** A bus another master polls (a BMS
  master pack, a datalogger) can now be heard through a transparent
  converter or our serial bridge on another host, not only through a serial
  port next to the gateway. In **Add Device → Modbus RTU → Listen only**,
  *Where the bus is* offers the transparent bridges' buses. Several listening
  devices share one connection to the bridge, and the gateway never writes
  a byte to it.
  - A Modbus TCP gateway is refused: it only answers questions.
  - A bus is polled or tapped, never both, as on a serial port.
  - A tapped bus shows *listening · N frames · M CRC errors*, or *link lost*
    while the bridge is away. The gateway reconnects on its own.
  - **Scan** and **Check mode** are refused there: they would transmit.
- **Find bridges on the LAN.** **Add bridge → Find bridges on the LAN** (or
  **Find on the LAN** above the bridges) looks through a range for the
  ports each kind declares.
  - Our bridge is named by its `/health`, with its version.
  - A converter is told transparent or gateway by asking one register both
    ways.
  - **Add bridge** on a find fills in the kind, the IP and the port.
  - Bridges already added are not knocked on.
- **One bus's diagnostics.**
  - **Monitor** on a bus opens *Diagnostics* with the bus monitor filtered
    to that bus. A new *bus* filter there lists every bus by its bridge's
    name.
  - The **register probe** takes a **unit**: it asks any slave on a device's
    bus, through that device's own connection, taking turns.
- **Fixed:** on a bus several devices share, the bus monitor put every
  transaction under the name of the device that happened to open the
  connection. Each now carries the device that asked, and its bus.
- **Guide:** [rtu-over-network.md](docs/rtu-over-network.md) §5 (Monitor,
  probe), §5.1 (listening through a bridge), §5.2 (finding bridges), and new
  troubleshooting rows.

## 3.89.0

**Upgrade notes:** nothing to do for existing devices. To use the serial
bridge on another host, pull the new `multi-bus-gateway-serial-bridge` image
there. A bridge started with `BRIDGE_TOKEN` answers its control API only
with the token, so the bridge next to the gateway needs
`SERIAL_BRIDGE_TOKEN` set to the same value if you give it one.

### 2026-10-08 — bridges: RS-485 buses over the network, several slaves on a bus

"Over network" meant one bridge container next to the gateway, one adapter
per device, and nothing said how to run it. Now:

- **Bridges on the Devices page.** A bridge is the box a bus is reached
  through. Each one shows its state, its buses and the devices on each bus.
  Three kinds, described by data (`bridge_types/*.json`), so a new kind is a
  new file:
  - **MBG serial bridge:** our container, on a Raspberry Pi or any Linux
    host. It finds its own buses, and the gateway sets their baud and
    parity.
  - **Transparent converter:** Waveshare, USR, Elfin… passing raw RTU.
  - **Modbus TCP gateway:** a converter in "Modbus TCP to RTU" mode,
    reached with as many connections as it accepts.

  A device names its bridge and bus; host, port and protocol come from the
  bridge. Move a Pi to another IP and its devices follow.
- **Several slaves on one bus.** Several devices with different unit IDs on
  one bridge port, or one directly attached serial port, share ONE
  connection and take turns. The old "one device per line" rule is gone; a
  unit ID used twice on a bus is refused, with the device that has it.
  **Test connection** on a busy bus asks through that shared connection
  instead of refusing.
- **Check mode** on a bus asks a slave one register as RTU and as Modbus
  TCP, and says whether the box is transparent or a gateway, whether it
  matches the bridge's type, or what is likely wrong (serial settings, unit
  ID, 0x0B).
- **Set-up** gives the exact `docker run` for our bridge on its host, token
  included (shown only to an admin when login or an API key is on), and,
  for every kind, what to set on the box.
- **Add Device → Modbus RTU → Over network** picks a bridge and a bus,
  proposes a free unit ID and lists the slaves already on that bus.
- **Serial bridge image:**
  - a control-API token (`BRIDGE_TOKEN`);
  - per-bus serial settings (`POST /adapters/<key>/serial`, applied to that
    port only);
  - the host name and version it reports;
  - `serial-bridge/docker-compose.bridge.yml` for a remote host, which
    refuses to start without a token and publishes the data ports for the
    LAN, with the firewall advice in it.
- **Find the slaves:** **Scan** on a bus asks unit IDs 1–247 through the
  bus's own connection, with the devices still reading in between. For each
  slave that answers it shows what it probably is, and **Add** opens the
  wizard on that bus and unit with the recognised template selected. The
  recognition comes from a template's new `identify` block (registers that
  must read given values, an FC43 pattern), from the device's FC43
  identification, or from the SunSpec marker. The Fronius Smart Meter 65A
  map identifies itself.
- **How busy a bus is:** each bus shows the measured share of the wire its
  devices use, per device on hover. Amber from 70%, red at 100%, with what
  to do.
- **Move a device** to another bus or bridge (⇄); its topics and history
  stay. **Export / import bridges** as YAML, checked before written.
- **Guide:** [rtu-over-network.md](docs/rtu-over-network.md) — which kind
  of bridge when, a Pi step by step, Waveshare/USR/Elfin settings, several
  slaves on a bus, security, troubleshooting. The bridge API is in
  [serial-bridge-api.md](docs/serial-bridge-api.md).

## 3.88.0

Nothing to do when upgrading.

### 2026-10-08 — canonical names beyond the grid, and your own

The canonical dictionary — the names that give a quantity the same MQTT
topic, InfluxDB measurement and unit on every device — covered only grid
and PV quantities: a battery, a water meter or a weather station had none.

- **95 new built-in names** across six domains:
  - **battery:** `soc`, `soh`, `cycles`, `pack_voltage`, `battery_current`
    and `battery_power` (positive while charging), capacities, energy
    stored/to full, charge limits, `cell_1`…`cell_32`, cell temperatures
    and their min/max/avg;
  - **environment:** temperature, humidity, irradiance, module
    temperature, wind, pressure, CO₂;
  - **water and gas:** volume and flow;
  - **heat:** energy, power, flow, supply/return temperature;
  - **EV charging:** power, session and lifetime energy, current limit,
    state;
  - **tank levels.**

  Names BMS maps already used are kept, so the bundled Seplos map is
  canonical as it is.
- **Counters are declared, not guessed:** the battery's `energy_remaining`
  and `energy_to_full` are not counters although they start with `energy_`;
  a water or gas volume is one.
- **Your own canonical fields** on Templates → **Canonical fields**: name,
  category (InfluxDB measurement), unit, MQTT topic leaf, counter or not.
  They are canonical everywhere a built-in one is (topic, measurement, unit
  contract, editor guidance). Built-in names cannot be redefined; once a
  device reads a field, its category and topic stay put. A template that
  names them carries their definitions when exported and creates them on
  the gateway it is uploaded to.
- **InfluxDB:** a battery unit's `energy_remaining` / `energy_to_full`
  are now written under the `battery` measurement instead of
  `energy_active`, where the unit heuristic had filed them. Nothing else
  moves: rows with an explicit measurement keep it, and MQTT topics of
  existing devices do not change (a stored topic, or the flat name). New
  devices get the hierarchical topics.

### 2026-10-08 — a device template anyone can write, rules that travel

Writing a template for a new device needed JSON for the things that matter
most, and a few traps cost values silently. Now the whole path is in the UI
and documented:

- **Template editor — How the device is read:** the ways to reach it
  (Modbus TCP/RTU, RTU listen-only, HTTP, MQTT), the **word order** of
  32/64-bit values (ABCD / CDAB / BADC / DCBA, explained), the default unit
  ID, the read size, and every poll group's interval. Rows take **FC1 coils
  and FC2 discrete inputs**, any data type (`string:N`, sign-magnitude…),
  and a **json_path** / **topic** column when HTTP or MQTT is ticked.
- **A changed word order takes effect at once.** It used to be read only
  when a device's client was made — a corrected template kept the device
  reading garbage until the container restarted. Saving a template whose
  `protocol` changed restarts the devices reading with it (and says which).
- **Diagnostics → Probe** decodes a register all four ways side by side;
  each column now has a button that **writes that order into the device's
  template**.
- **CSV / YAML import** take *Read over* and *Word order* (a YAML file may
  declare `byte_order`/`transports` itself, and a re-imported template keeps
  its whole `protocol` block — it used to be dropped); CSV takes FC1/FC2
  aliases (`coil`, `DO`, `DI`…); an import whose addresses all look like the
  1-based 40001/30001 notation **warns** instead of reading every value
  from the wrong place.
- **Rules export and import.** Rules → Export (all, or one from its card)
  as YAML; Import checks each rule against this installation first —
  *new*, *replaces*, *already here*, *cannot import* with the reason — then
  saves the valid ones. Imported rules **always arrive in shadow**, and an
  armed rule is never replaced by an import.
- A viewer no longer sees the rule controls it cannot use (arm, clamp,
  pause, edit, delete).
- Found by walking the whole path as a new user (a new end-to-end test with
  simulated Modbus TCP, RTU, HTTP and MQTT devices and a virtual meter):
  - Add Device → Modbus RTU over the network: *Test connection* wrote its
    result into a hidden field — nothing appeared.
  - Diagnostics → Probe did not list RTU-over-network devices.
  - Clicking the **Devices** tab with a device open stayed on that device;
    it returns to the list now.
  - The editor showed no interval for rows without a poll group (they read
    on `normal`); an HTTP/MQTT map no longer carries Modbus settings.
  - Refusing an HTTP device URL said "SSRF guard"; it now says why:
    *127.0.0.1 is the gateway itself (inside Docker, the container)* or
    *not on your local network*.
  - Virtual Meters, first visit: it said "use Add instance" while that
    button was disabled — it now says to make a template first, with a link.
- **New guides:** [device-templates.md](docs/device-templates.md) — from a
  manual's register table to live values: addresses, word order with a worked
  float, scale, the editor, CSV/YAML/JSON, HTTP and MQTT examples, testing,
  changing and sharing, troubleshooting, every field.
  [rules.md](docs/rules.md) — the safe way to bring a rule in, five recipes
  (over-voltage, over-frequency, battery full and exporting, grid lost, a
  value from another system), import/export, what each card state means.

## 3.87.0

**Upgrade notes**: the dashboard no longer colours a current or a power
by itself. Its implicit 90/100 "percent" defaults were compared with raw
amps and VA (any load above 100 VA showed red), and the threshold editor
filled them in — check thresholds saved that way (warning 90 / danger 100
on a power or a current) and set real ones or switch them off. For a bank
on `seplos_bms_v3_rtu_tap`, the installation page announces the template
update — review and apply it with the new calculated fields ticked (the new
`warning_count`); until then the bank's warnings are not counted.

### 2026-10-07 — a template update is announced, reviewed, then applied

The *Update from template* button was always there and said nothing about
what it would do — an operator could not tell whether to press it. Now:

- The installation page shows **The template has been updated** only when
  the template has something the units lack (the devices list carries a
  *template update* badge); otherwise there is nothing to press.
- **Review and apply** opens a review computed with the very rule the apply
  uses: every change with its old and new value and on how many units, the
  calculated fields the template gained (tick to add them), what stays as
  you set it — then applies it to every unit at once.
- The **Templates** page says where an update from each map is waiting
  (*Update waiting in: Battery bank*, with the review a click away), and
  counts a map as in use by the units that reach it through a source too.
- A unit whose template is **missing** (deleted, renamed, failed to load)
  says so — *Template not available* on its page, a *template missing*
  badge in the list — instead of quietly never being updatable; it keeps
  reading with its own copy.
- `GET /api/endpoints/{id}/template-changes` (and `/api/devices/{id}/…`)
  return that review without writing anything; `/api/endpoints` carries a
  short `template_update` summary.
- A unit created from a template now starts identical to it (its rows carry
  the template's descriptions and sections), so a new installation is never
  "out of date"; filling a section or a description an older unit never had
  is done with the next update but announces nothing (the page reads them
  from the template anyway); the log says how many rows changed and fields
  were added.

### 2026-10-07 — thresholds that know when they apply

- **`onlyWhen`** on a register's thresholds: judge them only while another
  field of the same device is above a value — a current's THD at
  near-zero load is noise, so `{field: current_l1, above: 2}`. Set in the
  threshold editor (*Only judge while … is above …*); applied alike on the
  dashboard, the fleet's alarm count and value alerts, and an alarm it was
  in clears with an event.
- **No implicit current/power limits**: a limit for those is a share of a
  rating (a breaker, an inverter) the gateway cannot know. Voltage,
  frequency, power factor and THD keep their grid defaults.
- **Update from template can add what the template gained** (ticked in
  the review, or `?add_new=true`): the template's calculated fields a unit
  lacks; existing rows and formulas stay as they are.
- `seplos_bms_v3_rtu_tap` 1.9.0: `warning_count` (the alarm flags without
  the protections) is the declared warning, so one protection event is one
  danger, not a warning and a danger.
- `fronius_solar_api_site`: the load reads *Load seen by Fronius
  (− consuming)* — the datalogger's figure is negative while consuming and
  leaves out a battery or an inverter behind the meter it does not know.

## 3.86.1

Fixes from the post-release audit of 3.86.0; nothing to do when upgrading.

### 2026-10-07 — audit fixes

- **Home Assistant**: *Update from template* withdrew an installation's HA
  entities (stopping the units does) and never published them again until
  the next broker reconnect. It republishes them now, and a device refresh
  pushes its new labels to HA.
- **Alarms** count the same everywhere: the fleet now ignores a value gone
  stale, as the installation page did (a silent pack no longer alarms in
  the fleet forever); a field the template declares as an alarm is not
  counted a second time through a threshold on it; `"0.0"`, `NaN` and `—`
  read as nothing active, on the server as in the browser.
- **History of a grouped installation**: a total's chart mixed the points of
  every group that has a total of that name. `/api/history` reads the first
  group by default and takes `group=` for the others.
- **Update from template** keeps a row's unit when the operator changed its
  scale or offset (a W register read as kW stays kW).
- **Cell grid**: an unused or unread slot (0 V) is no longer marked as the
  weakest cell; the marking is also announced to screen readers. A bitmask
  read from a signed register lists its real bits; masks up to 53 bits.
- The dashboard rebuilds its sections when the template's labels, categories
  or `display` block change (after an *Update from template*, or switching
  between two devices whose registers share addresses).
- A `tiles` pattern must be plain syntax both Python and the browser read —
  `(?i)` or `(?P<…>)` are refused at load instead of failing silently.
- Hardening: a template's category name and a total's unit are escaped
  where they reach the page.
- A viewer no longer sees *Test*, *Test push*, *Delete source* or a
  command's *Run* / *Test* (the server already refused them).
- The alarm pill says what it means to a screen reader on a phone; two
  section names missing from the translations added; a validation error from
  *Update from template* reads as text, not `[object Object]`.
- `GET /api/endpoints` keeps `aggregate_fields` for a one-unit installation
  (empty since 3.86.0).

## 3.86.0

**Upgrade notes** (no config change needed): an installation total is no
longer computed twice — a field whose template says how it combines is not
also combined by the name rules. For a bank on the bundled
`seplos_bms_v3_rtu_tap` map, `energy_remaining` (same as
`pack_energy_remaining`) stops at once; `power_active_total` (same as
`pack_total_power`) stops after **Update from template** on the
installation, since an existing unit keeps the totals its rows were seeded
with. Their last retained MQTT message stays on the broker until you clear
it; read the `pack_*` names. The serial-bridge image now takes Debian security updates at build
time (the scan flagged perl-base and libpcre2).

### 2026-10-07 — the template decides how a unit is shown

An audit of a real battery bank, through a viewer account, found the UI
choosing what to show from lists hardcoded by role and by name. A battery
fit neither: its units showed "—" for power, its totals were raw names
without units, its headline read "Producing now", its cells read "3.29 V"
sixteen times, and 34 alarm flags at zero filled a section. What a unit of
a kind shows now comes from its template's **`display`** block — read live,
so improving a template improves every unit at once:

- **Names and columns**: `unit_label`, `icon`, `glance` (the columns of a
  unit row: power and SOC for a pack), `hero` (its fleet row), `headline`
  (the installation's top line, from its totals, with a hint such as the
  sign of a battery's power).
- **Alarms** (`alarms: [{field, severity}]`): fields whose non-zero value
  *is* an alarm — a BMS's alarm, protection and failure counts. The fleet
  counts them (a pack in alarm no longer shows 0), each installation unit
  carries `alarms`, the installation `units_alarming`; the unit row gets a
  pill, the unit page lists what is active.
- **Sections** (`sections: {category: {widget}}`): `grid` turns a
  section into tiles with the lowest and highest marked — a pack's weak
  cell at a glance — with `tiles` (which fields) and `decimals` (read to the
  millivolt, summaries included); `active_only` shows only what is active,
  or *Nothing active*.
- **Bitmasks** (`bitmasks: {field: "Cell {n}"}`): a mask reads as what is
  set — *Cell 3, Cell 7*, `—` when clear.

It is validated at load: the fields it names against the template's own
(`headline` names totals, so only its shape), section keys against the
template's categories. Without a block, the role decides as before. Reference:
config-reference `display:`, MANUAL §5.3.

- **Totals speak**: each inherits its source field's label and unit
  (*SOC (average) %*); a total pooled over several fields is named after
  itself; the grid lists the headline first, then the template's order,
  folds after 12, and reads percentages and temperatures to one decimal.
  New operation `mode` — the majority value, text included: a bank's
  one-word status (text, so it has no history series).
- **Template categories** reach the register list, so the dashboard and
  the unit page group a vendor's fields as its template files them.
- **Update from template** (admin, on the installation page; a standalone
  device through the API): carries
  improved labels, units, descriptions, categories and totals over to the
  rows a unit already has; the selection, flags, sinks, thresholds and
  formulas stay yours.
- A **viewer** sees no control it cannot use; the unit table fits a phone;
  the tap's wire health (frames, CRC errors, resyncs) shows under *How it
  is read*.

`seplos_bms_v3_rtu_tap` 1.8.1 declares all of the above, with clear labels
for the BMS current limits and the signs of power and current, and a bank
`pack_status`.

Fixed along the way:
- Formulas loaded at boot only: a device or installation created or edited
  at runtime ran no calculated field until the next restart.
- An installation's history charts were always empty: its totals are
  written as fields named after the total, and the history query looked for
  a `name` tag. It now reads them as they are written, and the picker offers
  them.
- The login no longer says "Session expired" on a first visit; a unit page
  no longer shows "No values yet" over live values.

## 3.85.0

**Upgrade notes** (nothing to do for most installs; no config, MQTT or
InfluxDB shape changes): `GET /api/registers/selected` now also returns a
device's calculated registers as read-only rows (`calculated: true`, a
synthetic address) — a script that POSTs the list back is unaffected, the
POST drops them. The dashboard's grid/table toggle is gone and the gateway's
own pipeline counters moved to the Status page. The bundled
`seplos_bms_bank_mqtt` map declares its two energies in Wh (scale 0.001)
instead of kWh — the UI shows the same kWh; an InfluxDB series written by
that map changes unit.

### 2026-10-07 — the installation decides its totals and where they are written

How an installation's totals are made and where they land is the
operator's now, in the open on the installation page — nothing about it is
vendor-specific code:

- **Totals** (`totals:`): every total shows its operation and the unit
  fields it is built from, marked *template* or *yours*. Override one (a
  battery bank's max temperature over the cell sensors *and* the ambient
  one) or add your own (`sum` / `avg` / `min` / `max` / `spread` over any
  fields the units carry); yours replaces the template's total of the same
  name.
- **Static InfluxDB tags** (`influxdb.tags`, device or installation,
  `${unit_id}` substituted per unit) ride every raw and calculated point —
  `battery_id = ${unit_id}` keeps a migrated series continuous. They never
  displace the identity tags or a tag a register declares.
- **Extra InfluxDB outputs** (`influxdb.outputs`): the totals can also be
  written under a measurement, bucket, tags and field names of your
  choosing — one point per cycle, `name ← total × scale`. This is how a
  dashboard or a report that reads its own schema keeps working when the
  device behind it changes. Saving an output never restarts a unit.

All three are validated with the offending field named, kept by forms
that do not send them, and documented in config-reference and MANUAL §5b.5.

### 2026-10-07 — listen-only RTU from the UI

- **Add Device → Modbus RTU → Listen only (tap)**: serial port, baud,
  parity, unit ID. *Test* on a saved tap reports what it has HEARD and
  names the silent layer — port not open, port open but no valid frame,
  bus live but nothing for this unit, or *hearing unit N*. The device
  editor knows taps too; installations offer `rtu_tap` as a protocol.
- Line rules enforced on save: a serial line is either polled or tapped,
  never both; taps sharing a port must agree on baud and parity (one
  reader opens it once).
- Fixed along the way: a tap whose first open failed kept reporting
  "down" after the port opened and data flowed; an idle shared reader
  kept the line settings of devices that were gone; editing an `rtu-tcp`
  device silently dropped host/port changes.

### 2026-10-07 — dashboard fixes (review batch)

- Switching devices quickly no longer puts the previous device's labels on
  the new one's values, and a value pushed over the socket while the
  snapshot was loading is no longer overwritten by the older snapshot.
- A value's history comes from the device on screen (it came from the
  primary's bucket for every secondary device).
- Cards and section rows open their history from the keyboard (Enter /
  Space), with a focus ring.
- A device whose data is stale or down gets its own banner with the age of
  its last update — its frozen values no longer pass for live.
- A remembered dashboard device that was deleted is dropped instead of
  restored; the empty state goes to the device on screen; gauge colours and
  ranges are escaped; the primary's id comes from the server.

### 2026-10-04…07 — the listen-only tap, and a battery bank that moved onto it

- **`protocol: rtu_tap`** — a silent observer for a Modbus RTU bus that
  already has a master (a BMS master pack, a vendor datalogger): never
  transmits a byte, reassembles frames by CRC (the serial layer's 20–50 ms
  chunks make timing useless), pairs requests with responses, decodes
  FC 01/03/04 reads and FC 06/16 writes, and learns which address an
  unsolicited block of a given shape belongs to — a bus master answers no
  requests, it emits. One shared reader per port, a ~200-frame debug ring,
  CRC/orphan/exception counters. docs/rtu-serial.md §7.
- **New built-in `seplos_bms_v3_rtu_tap`**: one Seplos V3 pack as seen on
  the inter-pack bus — telemetry (PIA/PIB), the PIC alarm/status block as
  coils, and the derived layer (power, cell delta, alarm/protection/failure
  counts, energy remaining/to full) with the whole bank fan-out declared.
  It replaced a dedicated collector in production; the migration, the
  consumers it surprised and how each was fixed are in
  docs/seplos-migration-plan.md.
- **Templates declare how fields combine across units**:
  `aggregates: {output: op}` per register and per calculated field, so one
  field fans out to several totals (`soc` → average / min / max / spread).
  Expressions gain `popcount(x[, mask])`, and their length cap rises to
  2000 characters.
- Calculated registers run on every acquisition path (they ran only for
  MQTT-fed devices besides Modbus polling — tap devices never computed),
  and they appear on the dashboard (sections, hero cards, site-card
  metrics).
- An installation's settings-only save no longer rebuilds the entry from
  the form: the serial port, the totals topic and flat unit lists survive.
- An installation unit read through several sources lists the union of
  its sources' registers (it showed "no measurements").

### 2026-10-04 — fleet-first dashboard

The dashboard tells the plant's story instead of the gateway's: with two or
more devices it opens on a **fleet view** — one row per device with health,
alarm counts and hero values, grouped by installation, worst first, with
search and an *only problems* filter (`/api/fleet` serves it in one call).
A **site strip** on top carries one card per installation plus devices you
pin, each card personalizable (metric, label, order). The **per-device
view** shows up to 12 hero widgets above collapsible sections that group
every value by measurement; a searchable **device switcher** replaces the
chips row.

## 3.84.2

### 2026-10-03 — direct serial that works, MQTT input that speaks BMS

- **Direct serial mode could never open its port**: the documented mode
  (docs/rtu-serial.md §1) maps `/dev/ttyUSBx` into the container, whose
  node keeps the host's root:dialout 660 — and the `mbg` user had no
  dialout membership, while the entrypoint's `setpriv --init-groups`
  drops any docker `group_add`. The image user joins dialout; the doc
  gains a tip for stable `/dev/serial/by-id` mappings. Found moving a
  Fronius Smart Meter 65A-3 from the serial-bridge to direct mode.
- **The MQTT input ingests what BMS collectors actually publish**: an
  enum register accepts its LABELS (`ON`, `Standby`) via reverse lookup
  — symmetric with the HA write face — and a `string:N` register carries
  free text (bounded) into the store; unknown labels drop. Register
  source topics support a relative `~/leaf` form resolved against the
  device's base topic, which is what lets ONE template serve N units.
- **New built-in template `seplos_bms_mqtt`**: the full 58-field map of
  one [seplos-bms-mqtt](https://github.com/sm2669/seplos-bms-mqtt)
  battery pack (battery / cells / temperature / alarms / diagnostics),
  register topics relative — set the device's input topic to
  `seplos/battery_N/#` and seed from the template. Per-register defaults
  keep MQTT/Influx re-publish off: the collector stays the writer, the
  gateway adds per-pack health, dashboards and thresholds.
- The register span-overlap warning (a Modbus concept) no longer fires
  for topic/json_path registers — synthetic consecutive addresses are
  the norm there, and a Seplos pack printed 57 bogus lines per boot.

## 3.84.1

### 2026-10-02 — urllib3 2.8.0 (release gate caught PYSEC-2026-4175/76/77)

The v3.84.0 images were never published: between the audit work and the
tag, three urllib3 2.7.0 advisories landed (chunk-size buffering DoS,
a Deflate-stream infinite loop, and HTTPS-proxy TLS-context mix-ups) and
the release workflow's pip-audit/Trivy gate refused the build — exactly
what it exists for. 3.84.1 is 3.84.0 plus urllib3 2.8.0 in the lock.

## 3.84.0

### 2026-10-02 — dead code: the audit's pruning list

Everything below was grep-verified unreferenced (including from tests,
the UI's fetch calls and the docs) before deletion:

- Python: `MQTTPublisher.publish_status`, `InfluxDBPublisher.write_single`
  (+ its `_get_measurement`/`_get_tags` delegation shims — the one test
  using them now calls the module-level function),
  `RegisterParser.parse_registers`, `Config.get_registers_by_poll_group`,
  `RegisterEncoder.register_count` (call sites read `REGISTER_COUNTS`
  directly), `EsphomeClient.unarchive`. The test-seam trio
  (`_EndpointArbiter.turn`, `PqRecorder.ring`, the `_should_publish`/
  `_confirm_publish` lock-wrappers) stays — tests exercise them.
- JS: `removeRegister` (the live path is `removeRegisterFromTable`), the
  query-history feature remnant (`renderQueryHistory`, its unbounded
  state and its vanished `#queryHistory` element), `renderStatusDetails`
  (~70 lines re-rendered into a container deleted long ago, on every
  status poll while on Settings), `updateSettingsStatusDots`, and the
  null-guarded writes to the departed `#registerCount`, `#dropzoneHint`
  and `#monitorTableEmpty` elements.
- CSS: 39 rule blocks whose classes appear nowhere in the HTML/JS — the
  old config-page layout (`config-form*`, `connection-*`, `danger-zone*`,
  `poll-group-*`, `json-preview`, `apply-config-banner`), `threshold-grid*`,
  `widget-badge/tall`, `status-card*`, `btn-success/warning`,
  `text-accent/success/warning` and friends (−237 lines). `chart-area`
  stays: `chart-${...}` class names are composed dynamically.
- i18n: 63 keys no code references anymore, removed from en and ro
  together (1496 keys, parity intact).
- `datetime.utcnow()` (deprecated) → `datetime.now(timezone.utc)` in the
  self-signed-cert validity window.

### 2026-10-02 — i18n: the hardcoded-English sweep

- `t()` learned `{name}` interpolation, so the three sentences that were
  glued from fragments (lockout minutes, scan-result counts, rule
  confirmations) are single translatable keys with placeholders — word
  order is the translator's again.
- 73 new keys cover what rendered in English even in Romanian: the
  statusbar, the enum-builder modal, the virtual-meter page and its
  instance/delete modals, the raw-config and customize-dashboard modals,
  the History page's hints/axis notes/empty states, the Monitor and
  Dashboard empty states, and the register editor's header and footer.
- The phase-convention options carried Romanian wording in the ENGLISH
  base ("maro / negru / gri"); the English labels are English now and the
  Romanian wording lives in ro.json, where it belongs. Option values are
  untouched, so saved configs read back identically.
- en.json and ro.json remain in full key parity (1559 keys).

### 2026-10-02 — infra: the serial-bridge joins CI, pins, teardown

- **The serial-bridge image is built and Trivy-scanned in CI** — it never
  was: a broken Dockerfile or a debian CVE surfaced first on release day.
  Same HIGH/CRITICAL gate as the gateway image.
- Grafana and ESPHome are **pinned** in docker-compose.yml (13.0.2 /
  2026.5.3) instead of `:latest` — a bad upstream release no longer lands
  on every `compose pull`; Dependabot's new `docker-compose` ecosystem
  keeps the pins moving (the `docker` ecosystem only watches Dockerfiles).
- The gateway's entrypoint chowns the config volume **only when it arrived
  with foreign ownership** (a recursive chown over snapshots and buffer
  files on every start is slow and wears SD cards) and tolerates a
  read-only config mount instead of failing the boot; the serial-bridge
  entrypoint gets `--no-new-privs` for standalone `docker run` parity;
  `init: true` on the gateway service reaps would-be zombies.
- **Leaked rules threads are stopped between tests**: the 9162777 flake's
  root cause was an earlier test's rules thread still sweeping its units
  under random ordering — that fix immunized one victim; an autouse
  teardown now stops every live runtime after each test.
- `--timeout=120` moved into pytest.ini addopts (a bare local `pytest`
  could hang forever); requirements.txt caps the next MAJOR of
  fastapi/uvicorn/pydantic for bare-metal installs (the image ships the
  hash-pinned lock regardless); rtu-serial.md states the control-API
  binding precisely (host-local publish, not an in-container bind).

### 2026-10-02 — UI: correctness and accessibility

The audit's frontend findings — first the bugs, then the access gaps:

- **One visit to the Status page froze the titlebar for the session.** The
  page's 2 s refresh reused the app-wide `_statusTimer` handle, so leaving
  the page cleared the global 5 s status loop: health dots, the
  devices-online count and the connection-lost detection all stopped. The
  page has its own timer now; its refresh also got the last-wins sequence
  guard History/PQ already had, and it preserves keyboard focus across the
  re-render (the embedded Test button was unreachable — focus dropped
  every 2 s).
- **Settings → Alerts "Test" looked dead.** Its result span shared an id
  with the Status banner's, so the outcome rendered into a hidden element.
  The handler resolves the span next to the button now.
- **Modal keyboard traps.** Escape closed TWO stacked modals (the trap
  didn't stop propagation, and the global fallback closed the first modal
  in DOM order — now the top-most). Enter with focus on Cancel or ✕
  SAVED the edit in three modals; it now confirms only from a text field.
- Stale shown as live: on a WebSocket loss the dashboard kept its last
  numbers looking live — it dims now, with a "values as of HH:MM" badge.
- Rapid dashboard device switching could land a slow `/api/values`
  response in the wrong device's store (sequence guard); `localStorage`
  access can throw in private windows — boot survives it now; the status
  banner double-escaped device names (`A&B` showed as `A&amp;B`);
  `setButtonLoading` hard-coded "Saving..." in English and stripped the
  button's icon on restore.
- **Accessibility:** the History measurement picker and its category
  headers are keyboard-operable (role, tabindex, Enter/Space — they were
  mouse-only, a keyboard user could not chart anything); the dashboard
  customize list gained move up/down buttons (reorder was drag-only) and
  its checkboxes/selects accessible names; status dots carry their state
  as text (title + aria-label) everywhere, not color alone; warning/danger
  TEXT uses the theme's `--warning-text`/`--danger-text` tokens (the
  hard-coded ambers were ≈2.2:1 on the light theme); focus rings restored
  where `outline:none` had no replacement, and the theme toggle got one
  plus an accessible name; 12 form labels got their `for`; duplicate
  `aria-label` attributes, a nested `<label>` and an empty spacer label
  fixed; secondary tab bars expose tablist semantics with
  `aria-selected`; JS-built tables set `scope="col"`; and a new
  `data-i18n-aria` pass translates aria-labels with the rest of the UI.

### 2026-10-02 — rules: clocks, stale semantics, threshold clears

The audit's remaining rules-layer findings, fixed with regression tests:

- **Rule timing runs on the monotonic clock now.** The rate-limit,
  reassert and staleness windows were measured on the wall clock: a chrony
  step backward (the 2026-07-28 +138 s jump class) froze them — including
  the reassert that restores a Fronius limit after RvrtTms — and a step
  forward prematurely expired overrides and clamps. `evaluate()` takes the
  interval clock plus a separate `wall` for Decision timestamps and the
  wall-persisted absolutes (`paused_until`, clamp expiry), which the UI
  shows as dates and which must survive restarts as wall time.
- **Threshold clears are delivered.** Alarm and "back to normal" share a
  rate-limit key, so within `min_interval_s` the clear was swallowed and
  alarm→normal→alarm delivered only the first alarm. Band *transitions*
  (edge-triggered by design) now bypass the per-key limit; and a
  danger-only threshold (no warning bound) gets the same clear-side
  deadband every other band has, instead of flapping on every harvest.
- **Rules persistence is crash-safe.** `rules_state.json` (operator clamps
  — setpoint ceilings! — and overrides) was written non-atomically and a
  torn file silently loaded as empty; `rules.yaml` was replaced without
  fsync, so a power loss could leave it empty — and an unreadable
  rules.yaml silently disabled EVERY rule with only a log line. Both files
  write temp+fsync+replace now, an unreadable rules.yaml raises an alert,
  a corrupt state file warns that clamps were lost, and a hand-edited
  duplicate rule id says which copy wins.
- Recovering from STALE straight into the dead band restored the pre-stale
  state only AFTER the desired-state computation had already produced a
  synthetic 'stale' state (severity 99, duplicate warn events,
  ping-ponging with the restore every tick); the restore runs first now.
- The operator clamp caps `on_stale` fixed/safe wants too (they used to
  bypass it); a `fast` (emergency) step and a stale safe want no longer
  sit out the `min_interval_s` window a routine step opened moments
  earlier.
- A command verify/guard rule against a non-numeric read-back (an enum
  decoded to text) answers a `rejected` verdict instead of raising a 500
  out of the face; the alert rate-limit memo is bounded (it grew one entry
  per key forever).

### 2026-10-02 — data path: the audit's correctness findings

The same audit's data-path findings, fixed with regression tests:

- **The vmeter supervisor's restart backoff never engaged — or never let
  go.** Bind errors surface on the server thread, so `_start_server()`
  rarely raises: `restart_fails` stayed 0 and a meter whose port was taken
  restarted every second, spamming the event ring — exactly what F-32
  claimed to fix; and with the tick counter frozen while the server was
  down, three sync failures could lock the `tick % 30` gate shut forever.
  A start whose server never comes up now counts as a failed attempt, and
  retries follow a monotonic deadline (every tick ×3, then ~30 s).
- **A fast-growing energy counter froze forever.** The upward-jump guard's
  ±5 % spread test can never be satisfied by steady growth >5 %/read and
  only accepted values advanced the baseline — a freshly reset counter (or
  an EV session counter near zero) was held indefinitely, serving a stale
  value to HA's total_increasing and the vmeters. Ascending continuation
  now confirms; a lone flipped-word spike is still dropped.
- **`connect()` swapped the shared transport's client without the lock**
  the class comment promised: on a multi-unit endpoint one unit's
  reconnect could close the client a sibling was mid-transaction on.
- **Endpoint aggregates were dropped during an InfluxDB outage** instead
  of buffered: the `connected` gate bypassed the replay buffer that exists
  precisely for this, so every outage left a permanent hole in the
  installation's totals while the units' series replayed fine.
- **A `*_SF` register in a different poll group silently killed its
  dependents.** The SunSpec refs/last-good memo lived per poll group; the
  dependents' group never saw the exponent and dropped every read as
  sf_missing, with only a DEBUG line. The memo is device-wide now.
- **MQTT-input parity**: `scale_from` registers on an MQTT source were
  unconditionally dropped (corrections ran without `siblings`) and
  `daily: true` was ignored on this transport; both now run the full
  poller pipeline, and topics removed by a register swap are unsubscribed
  instead of delivering into nothing forever.
- A `poll_now()` kick racing a real `stop()` could erase the stop (the
  kick path cleared the shared stop event) and leave an unkillable poller
  double-polling after a register reload; the cadence wait sleeps on its
  own wake event now and the stop event is never cleared.
- The endpoint arbiter's `min_gap` cooldown could be cut short by any
  peer's release/timeout notify; it is strict now. A vmeter's `req_rate`
  anchors its window on *now*, so a vanished consumer decays to 0 instead
  of showing its last rate forever.

### 2026-10-02 — SECURITY: third-pass audit — sessions survive restore, MQTT write parity, lease shutdown revert

A combined pass: a full six-dimension internal audit plus the verification
of two further external audits. Every confirmed finding is fixed here, each
with a regression test. Two of them sit exactly on the arm-the-rules path,
so upgrade before arming a protection rule.

- **High — a clean shutdown never wrote the lease's safe value.** `stop()`
  handed each revert an *un-expired* lease, the `is_current()` gate inside
  every production revert skipped the write, and the lease file was emptied
  anyway — the inverter stayed at its limit with nothing left for boot
  recovery, while the log claimed "reverted at shutdown". Leases are now
  force-expired under the lock before the revert fires, and only a revert
  that actually ran removes the lease from disk (a renewal that lands
  mid-revert wins and survives).
- **High — the rules debounce and max_step guard counted ticks, not
  samples.** The sample identity was reconstructed as `now − age`, which
  jitters by the walk time between two clock reads, so every tick looked
  like a new sample: the debounce was satisfied by one reading held in the
  store, and the plausibility guard confirmed a one-sample artefact (the
  2026-09-18 273 V class) against itself on the next tick. The raw
  monotonic stamp of the oldest input now travels to the rule state
  unchanged.
- **High — import/restore rotated identity without revoking sessions.**
  The ui-security card revokes every session on a password rotation
  (F-16); backup import and snapshot restore reached `auth_state.reload()`
  directly and skipped it, so a stolen cookie survived "I restored last
  week's snapshot to kick the attacker" for up to 30 days. Both paths now
  revoke on any identity change and re-issue the calling admin's session.
- **High — passkeys were a second identity plane that restore missed.**
  Passkey login minted the role frozen in the credential blob at
  enrollment, without checking that the account still exists; a snapshot
  restore rewrote `passkeys.json` without reloading the live store (the
  next sign-count update would overwrite the restored file with the stale
  list); an import that renamed an account left its passkeys able to mint
  sessions. Login now resolves the LIVE account (constant-time, 401 when
  it is gone), the store reloads on import/restore, and credentials of
  vanished accounts are pruned, mirroring the ui-security path.
- **Medium — MQTT/HA writes bypassed two HTTP validations.** The HA
  command handler enforced `write_min`/`write_max` but not the
  `write_allowed` exact set, and let the encoder silently CLAMP an
  out-of-range word onto the wire; a `scale_from` register with no
  enabled HA-faced command fell through to a raw write with the static
  scale — the same bug class the HTTP route was cured of in 3.83.0. The
  MQTT face now runs the full HTTP envelope (allowed set, encoded-range
  refusal, scale_from/command-fronted refusal), raw writes on both faces
  take the command lock (no write can land inside a command's
  guard-read → write → verify sequence), and discovery no longer
  advertises a number the handler would refuse.
- **Medium — rules: a signal of unknown age was fresh forever.** A value
  without a monotonic stamp (an unstamped calc input) set
  `last_valid_ts = now`, freezing an armed rule in its current want
  instead of going stale — the documented fail-closed, implemented
  fail-open. Unknown age now ages out after `stale_after_s` like any dead
  signal.
- **Medium — operator could not curtail a command-fronted inverter.**
  `/write` on WMaxLimPct answers 422 "use the command" and the command
  answered 403 to the operator — the role's headline job needed admin (or
  broker credentials). Template commands, their dry-runs and the
  power_limit device alias are the operator's now (`normalize_params`
  bounds every parameter, so they are as enveloped as `/write`); the
  group fan-out stays admin.
- **Low — secret-bearing config GETs trusted `role=None`.**
  `/api/config`, `/api/config/influxdb` and `/api/config/alerts` redacted
  URL-embedded secrets for viewer/operator but handed them to ANY caller
  on an auth-off + API_KEY box (the key guards only writes). They now use
  the with-secrets export gate — proven admin, or the API key presented —
  and a settings save that round-trips the redacted form keeps the stored
  secret instead of overwriting it.
- **Low — a hand-edited calculated expression dodged the whitelist.**
  `calc_engine.load()` discarded the validation verdict and compiled with
  a bare `ast.parse`, so a registers file edited on disk (or imported)
  could evaluate `'A' * 10**8` every poll — a memory DoS, no RCE. Invalid
  entries now keep their slot (index addressing is preserved) but never
  evaluate, and the evaluator itself refuses non-numeric constants.
- Mosquitto: the stale "anonymous access" header that contradicted the
  active `allow_anonymous false` is gone, and the ACL scaffold the
  hardening checklist §4 asked for ships as `mosquitto/config/acl.example`
  (read-only telemetry account + named control accounts).
- Docs: `auth.py`/`auth_routes.py` no longer claim login is "off by
  default" (first run generates a password and enables it);
  `docs/API.md` command rows reflect the operator role.

## 3.83.1

### 2026-09-24 — the shared modal's Save button was dead under the strict CSP

- The installation, group, source and command editors share one modal
  whose Save/Run button was repointed from script with a handler
  attribute. The `script-src 'self'` policy of 3.82.0 refuses such a
  handler exactly like a static one, so since 3.82.0 saving an
  installation, a group or a source, and running a command from its
  dialog, did nothing (the console said why; the page did not). The button
  is repointed through the delegated `data-action` now, and the CSP guard
  test also catches handlers set with `setAttribute`. Found by the
  commands end-to-end script during the 3.83.0 verification.
- A command-API test shared a class-level list between fake drivers and
  was polluted by another test's rules thread under random ordering; the
  release gate caught it on its first run. The list is per instance now.

## 3.83.0

### 2026-09-24 — SECURITY: findings of an independent second-pass audit

An independent audit of the public repository (Copilot, 2026-09-24) found
what ours had missed. Every Critical and High finding is fixed here, each
with a regression test that fails on 3.82.1. Upgrade before running a
command with a lease on a production inverter.

- **Critical — a crashed gateway un-curtailed a plant to 1 %.** A dead-man
  lease taken by a *command* (`power_limit` with `lease_s`) was persisted
  with a raw envelope; after a crash, boot recovery wrote the bare word
  `100` into WMaxLimPct, which a SunSpec scale factor of −2 turns into a
  1 % limit with the enable bit still set and no device-side timeout.
  Recovery now runs the command's own `safe` recipe, exactly as the live
  revert does.
- **High — raw `/write` on a scale-factored register.** The declared write
  path took the template's `scale` but not `scale_from`, so writing
  `power_limit_pct = 60` sent the word 60 (0.6 %) and the read-back
  "verified" it through the same wrong scale. A register with a live scale
  factor, or one a command writes first, is refused with 422 and pointed
  at the command — the Home Assistant face has always done this.
- **High — a lease was not armed when the frames went out but the
  read-back failed.** An `unverified` or `mismatch` command left the limit
  on the device with no revert timer. The lease is armed whenever at least
  one frame was sent.
- **High — the API key doubled as the admin role.** With `API_KEY` set,
  every operator must present the key on every write, and the key alone
  unlocked raw (`unguarded`) writes, secret exports and full snapshot
  downloads. With login on those are admin-only now; the key stands in
  only on a box without login. `docs/API.md`, `SECURITY.md` and the
  hardening checklist say so.
- **High — the "sanitized" export leaked nested credentials.** Only
  `connection.*` and `rest_push.*` were stripped; a device's `http.headers`
  and `mqtt_in.password`, the credentials of multi-source devices and of
  installation sources went out in clear in a backup any viewer could
  download. Redaction now walks the whole `devices[]` and `endpoints[]`
  trees (secret-named fields dropped, every URL redacted) and the
  merge-import restores the live values for all of them.
- **High — an infinite value froze a virtual meter with its fail-safe
  disarmed.** `OverflowError` and `struct.error` escaped the row guard,
  aborting the block rebuild; an MQTT publisher could trigger it. They are
  caught, and a non-finite source value is treated as missing rather than
  served as a float32 infinity.
- **High — a device whose template did not load polled anyway with
  `byte_order: big`.** A little-endian meter would have published
  word-swapped garbage as if it were fine. The source stays idle and the
  log says which template is missing.
- **High — `round(x, -10**8)` hung the poller or the rules thread.**
  CPython computes 10**|n| for it. The second argument of `round()` is
  bounded (±15) at save time and at evaluation time, and a result that is
  not finite or wider than 64 bits never leaves the expression engine.

Medium findings fixed in the same release:

- `override_s` (the seconds a controller may pause the rule that owns a
  command) is bounded to 24 h and must be a finite number; the rule is
  paused only once the command has passed every gate, so a rejected
  command no longer silences a safety rule (F-09).
- The Home Assistant number/select `set` path honours the device write
  lock, like the HTTP and command faces (F-13).
- Every `/api/` write body is capped at 8 MB before it is read (import
  keeps its own 25 MB cap); a chunked body without a length is refused
  (F-19).
- The bundled broker refuses to start with the `.env.example` placeholder
  secret or with a `mosquitto.conf` that still allows anonymous clients;
  `.env.example` ships the four required secrets commented out instead of
  with placeholder values (F-22, F-23).
- `GET /api/commands/history` is admin-only while login is on, as
  documented — it is the audit log filtered (F-33).
- Documentation: the primary device is write-locked by default, not
  "always read-only" (F-34); the Romanian manual's stack paragraph
  described the pre-3.81.0 anonymous broker and an always-on MQTT
  Explorer (F-35).

More Medium findings fixed in the same release:

- Command guard and verify reads use each register's own function code —
  a guard on an input register was read with FC3 and could never hold
  (F-14).
- Renaming or removing an account revokes every session and deletes the
  old name's passkeys (F-16); a passkey credential id belongs to one
  account — re-registering it under another is refused with 409 instead of
  replacing the owner's passkey (F-17).
- `validate_template` rejects boolean addresses, non-finite scales,
  offsets and write bounds, string registers longer than 125 words, and a
  `write_safe` outside its own envelope (F-21).
- The boot last-known-good seatbelt restores only when the config cannot
  be parsed or validated; an OSError, ImportError or any other failure is
  re-raised instead of rolling credentials and settings back (F-26).
- The session store keeps at most 256 live sessions, oldest first (F-27).
- A clean shutdown reverts every live dead-man lease before the devices
  disconnect; a revert that fails stays on disk for boot recovery (F-28).
- Rule definitions reject NaN and ±inf in `on_stale`, step values and
  thresholds (F-30).
- A source stamp up to one second ahead of the virtual meter's rebuild is a
  thread race, not a corrupted stamp: it no longer causes a one-tick
  meter stop (F-31). A virtual meter whose server cannot start (port in
  use, bad interface) retries with backoff and logs on the first and every
  tenth failure instead of flooding the event ring every tick; `bind` must
  be an IP address (F-32).
- VENDOR-DATA.md says what the bundled maps actually carry — the register's
  short functional label, not the manual's prose (F-36).
- The import route's disk and Modbus work runs off the event loop (F-38);
  the `.good`/`.bad` self-heal copies of register selections are written
  0600 and atomically (F-39).
- A rule's release-to-safe reports the command's verdict: a safe recipe
  that did not write or verify is logged and shown as FAILED, not as
  "released to safe" (F-10).
- Dead-man reverts are consistent on both paths: a revert runs even if
  writes were disabled or the device locked after the limit was placed
  (otherwise the limit would stay forever), and the raw-register revert is
  audited like every other write (F-11).
- Commands meet the written registers' own `write_*` envelope, refuse to
  write input or discrete registers, and refuse a value the encoder would
  have to clamp; the raw `/write` route refuses the clamp case too and its
  audit record carries the words that went out (F-12, F-15).
- A backup import or snapshot restore is checked with the live routes'
  rules before a byte is written: allowlist and trusted-proxy entries must
  parse, the webhook must be http(s), write flags must be booleans, HTTP
  sources must be on the LAN unless allowed, rules must validate. A live
  allowlist entry that does not parse now denies every client until fixed
  instead of silently admitting everyone (F-18).
- Saving a user template removes any other file carrying the same id, and
  deleting one removes every file carrying it, so a hand-copied twin can no
  longer shadow a tightened envelope or resurrect a deleted template (F-20).
- The release workflow runs the test suite, lint, the vendor checksum and
  pip-audit on the tagged commit before it builds, and publishes a
  Sigstore-signed build provenance for both images, verifiable with
  `gh attestation verify` (F-25).

Low and informational findings fixed in the same release:

- The serial-bridge container gets the gateway's privilege model
  (`cap_drop: ALL` + the entrypoint's five capabilities, no-new-privileges,
  digest-pinned base image) and its unauthenticated RS-485 endpoints sit
  on a private internal network shared only with the gateway (F-24).
- Virtual meters cap client connections per meter (`transport.
  max_connections`, default 16; the surplus is closed) so a peer holding
  sockets open cannot exhaust file descriptors (F-60); `transport.
  strict_unit_id: true` makes a meter answer only its configured unit id
  (F-61, opt-in — the default still answers any id, as before); the
  `hold` window counts from the moment a row went stale, not from the
  value's own timestamp, so rows whose freshness bound exceeded the hold
  time hold at last (F-62).
- MQTT-in sources cap the payload at 64 KB, survive a deliberately deep
  document, and skip one hostile field instead of dropping the whole
  message (F-63).
- The last-known-good timer, unit freshness in installation aggregates
  and the MQTT heartbeat use the monotonic clock, so an NTP step no longer
  marks every unit offline or short-circuits the LKG deadline (F-58).
- A failing lease revert logs one ERROR, then retries at debug level and
  logs its recovery, instead of twenty ERROR lines a minute (F-59).
- `mbg/rules/<id>/set` may disable a rule but never enable one (enabling
  an armed rule is arming it, which stays with the API); a clamp must be a
  finite non-negative number with an expiry of at most a week (F-74).
- Command leases and raw-write leases live in separate namespaces, so a
  raw leased write can never replace a command's recipe revert (F-75).
- `/api/query/batch` is capped at 64 registers (F-70); the three account
  names must differ (the resolver takes the last match, so a viewer named
  like the admin silently demoted the admin) (F-68); the audit CSV and
  snapshot downloads are plain links — the `_navigate` helper that let
  markup send the browser anywhere is gone (F-66).
- A bare `pytest` collects the suite like `python -m pytest` does
  (`pythonpath = .` in pytest.ini) (F-45).
- Every UI source, stylesheet, template, entrypoint and test carries the
  AGPL header with an SPDX identifier; the image carries the OCI
  `licenses` label; NOTICE credits the libraries bundled inside the
  vendored esp-web-tools (F-37, F-78).
- Documentation: route roles for `/api/endpoints/{id}/test` and
  `/api/rules/validate`, the exempt POST list, the 30-day session cap,
  the write-lock and write-info routes, the compose knobs (`STACK_BIND`,
  `MBG_VERSION`, host ports), `.env` secrets marked required, the status
  key name, the bridge image tags, MQTT Explorer behind its profile,
  the `mbg/devices/<id>` prefix, "Verified against" footers, and the
  0600/QoS claims in the reliability page now match the code; the example
  config carries the code's InfluxDB defaults; `MODBUS_STALE_AFTER_S` and
  `ESPHOME_*` appear in the environment-override listing (F-77).

## 3.82.1

### 2026-09-24 — documentation for the public release

- README (English and Romanian): the opening says what the gateway is and
  where it runs — the author's own PV site since the 3.0.0 release, with
  the hardware named and the less-exercised parts called out — and the
  Janitza ancestry moved to a History section at the end.
- Device catalog regenerated: it had been generated before the three
  Fronius Solar API maps existed, so it listed 13 of the 16 bundled
  templates; the READMEs quoted 11. One number everywhere now.
- Screenshots recaptured from the current UI (installations, unit
  workspace, commands, rules); the visual guide gained sections for the
  pages that did not exist when it was written, and the capture script
  (`tools/e2e/capture_docs_screenshots.mjs`) is in the repository so the
  images can be regenerated consistently.
- The plant-wizard e2e script selected a button by its former inline
  handler; it uses the `data-action` attribute now.
- The Templates page showed an amber "non-canonical field names" warning
  for the bundled Fronius SunSpec inverter map: three scale-factor
  registers that no hardware in the field implements are deliberately
  left out of the curated set, and the lint mistook "not curated" for
  "routed". Registers without defaults are skipped by the lint now.

## 3.82.0

### 2026-09-23 — the browser runs no inline script

- **Content Security Policy `script-src 'self'`.** The UI carried 187 inline
  event handlers (`onclick="app.x('…')"`) built from template literals, and
  the CSP had to allow `'unsafe-inline'` for them. An escaping slip in any
  of those handlers — a device id, a template command name, a snapshot id
  in JavaScript-string context — was one step from script execution. Every
  handler is now a `data-action` attribute (arguments JSON-encoded in
  `data-args`, `data-on="change|input"` for form events) dispatched by one
  listener in app-core.js; the canonical-host redirect moved to a static
  `ui/js/canonical.js` that reads its target from a `<meta>` tag. With no
  inline code left the policy forbids it, so an injected string can no
  longer run whatever else goes wrong. `tests/test_ui_csp.py` keeps the
  page inline-free and checks every `data-action` names a real method;
  `tools/e2e/csp_smoke.mjs` exercises the dispatch in a browser.
- Six rendering sites that interpolated template or API values without
  escaping (command parameter forms and guards, the rule summary line, the
  language selector, the register query error, the threshold "detected"
  line) are escaped.
- Template packs: command and parameter names are validated as identifiers
  (`a-z 0-9 - _`), like template ids — they travel into MQTT topics, Home
  Assistant discovery and element ids.

## 3.81.1

### 2026-09-23 — bundled broker: second start no longer fails

- Documentation: English is the front page (`README.md`; Romanian moved to
  `README.ro.md`), the quick start shows the published-image and the
  from-source paths side by side, and the Romanian manual and UI guide
  point at the English reference for the chapters they do not yet carry.
  The repository history was rewritten before publication (author
  identity, private notes and real addresses removed).

- The mosquitto start command created the password file with
  `mosquitto_passwd -c`, which refuses an existing file — the broker came up
  once and crash-looped on every restart. It now updates the `.env` user in
  the existing file (and creates it only the first time), so extra users
  added with `mosquitto_passwd` also survive restarts.

## 3.81.0

### 2026-09-23 — BREAKING: the bundled stack requires credentials

Only installs running the bundled `docker-compose.yml` stack are affected;
a gateway pointed at your own broker and InfluxDB is not. Migration steps:
`docs/upgrade-guide.md`, "3.81.0".

- **Mosquitto refuses anonymous clients.** `MQTT_USERNAME`/`MQTT_PASSWORD`
  in `.env` are required (`docker compose up` refuses to start the broker
  without them); the password file is regenerated from them on the data
  volume at every start; the gateway logs in with the same pair (they are
  passed through as its config overrides). Every other client of the
  broker — Home Assistant, Node-RED, Telegraf — needs the credentials.
- **No built-in secrets.** `DOCKER_INFLUXDB_INIT_PASSWORD`,
  `DOCKER_INFLUXDB_INIT_ADMIN_TOKEN` and `GF_SECURITY_ADMIN_PASSWORD` lost
  their `multibus-change-me` defaults; they must be set in `.env`.
- **MQTT Explorer** (a viewer with no login) starts only with
  `--profile debug`, listens on `127.0.0.1`, and is tag-pinned
  (`browser-1.0.3`) instead of `latest`.
- **`STACK_BIND`** (default `0.0.0.0`) prefixes the broker, InfluxDB and
  Grafana port mappings; `STACK_BIND=127.0.0.1` keeps them host-local. The
  mosquitto config directory is mounted read-only.

Why: the gateway refused blank and default passwords from its first release,
while the stack around it shipped an anonymous broker and literal default
credentials — and with `mqtt.allow_write_entities` on, an anonymous broker
publish was a hardware write for anyone on the LAN (the gateway refuses that
combination since 3.80.0; this closes the default that produced it).

## 3.80.2

### 2026-09-23 — first findings of the new scanners, and the rules' MQTT set gate

- Dependencies with published advisories bumped in the hashed lock:
  `anyio` 4.14.1 → 4.15.1 (CVE-2026-63374 critical, CVE-2026-63349),
  `cryptography` 49.0.0 → 50.0.1 (CVE-2026-69247) with `pyOpenSSL` 26.4.0,
  `pyasn1` 0.6.3 → 0.6.4 (three DoS advisories). `setuptools` and `wheel`
  leave the runtime image — nothing needs them there and their vendored
  copies carried two more flagged CVEs.
- `mbg/rules/<id>/set` (enable, clamp, pause a rule from the broker) is now
  behind the same gate as the command faces: refused while the broker
  session is anonymous. `docs/API.md` and the design note had described a
  gate that was not in the code.
- The serial-bridge image is also tagged with its minor line, so
  `MBG_VERSION=3.80` pulls both images; the four remaining mentions of the
  old overlay filename point at `docker-compose.external-network.yml`.

## 3.80.1

### 2026-09-23 — supply chain: hash-pinned installs, pinned actions, scanners in CI

- `requirements.lock` carries the hashes of every published file of each
  pinned version; the image and CI install with `--require-hashes`, so a
  substituted package is refused. Regeneration is documented in the file.
- The base image is pinned by digest (tag kept for humans); Dependabot
  refreshes it.
- Every GitHub Action is pinned by commit SHA. CI runs with a read-only
  token, gains `workflow_dispatch`, a `pip-audit` job over the lock and a
  Trivy scan of the built image (HIGH/CRITICAL, fixed-only, fails the run),
  and verifies the vendored UI assets against `ui/vendor/SHA256SUMS`.
- Release images carry SLSA provenance and an SBOM; `latest` no longer
  moves on a pre-release tag.

## 3.80.0

### 2026-09-23 — security fixes from the pre-publication review

- **Writes over MQTT need an authenticated broker session.** With
  `mqtt.allow_write_entities` on, a broker publish is a hardware write and
  carries no identity beyond the broker's ACLs; the command topics and HA
  write entities are now refused (logged once per attempt) while
  `mqtt.username` is empty.
- **Raw writes are an admin act.** `unguarded: true` on `/api/devices/{id}/write`
  bypasses the template envelope; the operator role no longer can.
- **Sessions**: 30-day absolute cap on top of the 7-day slide; the cookie
  is re-issued (hourly at most) as the session slides — a tab in daily use
  was logged out at exactly 7 days because the cookie's expiry was fixed
  at login. A stored password hash that declares fewer than 100 000 PBKDF2
  iterations is refused. Login and the passkey login POSTs no longer sit
  behind the `API_KEY` gate (API key + login was a dead end).
- **Headers on every response**: the security-headers middleware is the
  outermost one, so the guards' own 401/403 answers carry CSP, nosniff and
  frame protection too.
- **Egress**: `/api/devices/test` validates a caller-chosen broker host like
  every other probe; the ESPHome dashboard client refuses redirects (the
  session cookie could have followed a 3xx to another host).
- **Files**: `config.yaml.good`/`.bad` copies and `write_leases.json` are
  created 0600; the InfluxDB URL is redacted in the two log lines that
  printed it raw.
- **Login off the event loop**: the password and security-settings handlers
  run on the threadpool, so a 0.5-s PBKDF2 no longer stalls every other
  request and the WebSocket broadcast.
- **UI**: the stored API key is sent only to this origin and is removed on
  logout.
- **Container**: `setpriv --no-new-privs`; the compose service drops every
  capability except the five the entrypoint's root phase needs and sets
  `no-new-privileges`.
- **Audit** entries are mirrored as `AUDIT` lines in the process log.

## 3.79.0

### 2026-09-23 — release plumbing for the public repository

- `docker-compose.yml` names the published image
  (`ghcr.io/sm26449/multi-bus-gateway:${MBG_VERSION:-latest}`) next to
  `build:`, so `docker compose pull && up -d` runs a release without a local
  build and `docker compose build` still works; the RTU bridge does the same
  with `ghcr.io/sm26449/multi-bus-gateway-serial-bridge`. Its container is
  now `mbg-serial-bridge` (was `pv-stack-serial-bridge`) — the gateway's
  default `SERIAL_BRIDGE_URL` follows; set the env if you kept the old name.
- `docker-compose.pv-stack.yml` is `docker-compose.external-network.yml`:
  the overlay that joins an existing Docker network, named for what it does.
- `config/rules.yaml` is part of every snapshot/backup bundle (it was the one
  runtime file the bundle did not carry) and is ignored by git like the rest
  of the runtime state.
- `.dockerignore` excludes the whole `config/` tree except the shipped
  examples and templates (`sessions.json`, PQ state and the `.good/.bad`
  config copies could reach an image built from a tree the app had run in),
  and keeps `docs/` out of the build context except `modbus_data.json`.
- New `docs/releasing.md`: version bump, changelog entry, tag, the release
  workflow, verifying the multi-arch image. `docs/upgrade-guide.md` covers
  image consumers: pin a tag, roll back by tag.
- Changelog file: the title is the first line again (3.75–3.78 had been
  prepended above it) and the stray "Unreleased" heading is gone.

## 3.78.2

### 2026-09-19 — the rule state says how many samples were ignored or guarded (3.78.1 only had them in the API's live view)

- `mbg/rules/<id>/state` carries `ignored` (outside the valid range) and
  `guarded` (held by the plausibility guard) per unit, so a real OV day
  shows at a glance whether the guard held anything.

## 3.78.0

### 2026-09-19 — rules: a plausibility guard on the signal, debounce by sample

- `signal_valid.max_step`: a reading that differs from the last accepted one
  by more than the step is held until the next sample confirms it; a
  one-sample artefact never reaches a step, not even a `fast` one, and a
  real jump costs one poll interval. Seen live on 2026-09-18: one Solar API
  reading of 273/270/270 V on all three phases of an inverter (grid meter at
  241 V, the other inverters at 245 V) put the Emergency step on in shadow —
  armed, it would have cut to 50 % on an artefact. Reason in the decision
  (`implausible jump +27 against 246 (max step 10) — waiting for the next
  sample`), count in the state (`guarded`), field in the rule editor.
- The debounce counts distinct samples, not ticks: with `every_s: 2` over a
  5-s signal, three ticks over the same reading were three votes and
  `debounce: 3` was satisfied by one reading.

## 3.77.4

### 2026-09-19 — counter hygiene comes from the template

- `monotonic` and `daily` were added to the bundled templates after most
  device register sets had been written to disk, and a selection made
  before a flag existed kept it off forever: the 3.77.0 hold of
  `Site.E_Day` never ran in production (the site's `selected_registers.json`
  predates it), so the day counter still fell at sunset after the
  Datamanager's first evening outage (2026-09-18: 432.96 → 201.18 kWh at
  22:00) and Home Assistant read every drop as a meter reset. At load a flag
  the template sets is applied to the matching selected register (same
  name, else same address); a flag the selection sets itself is kept; the
  log says which registers it touched.

## 3.77.3

### 2026-09-16 — a dead session logs the page out

- When the session ended behind an open page (expired, revoked by a
  security save, or gone after a restart), the UI kept polling
  `/api/status` into 401s and re-dialling the WebSocket every 3 s into
  403s until the operator happened to click (281 rejects in 10 minutes
  from one idle tab on 2026-09-15). Every 401 on an API call and every
  refused WebSocket handshake now checks `/api/auth/status`; with login
  enabled and no role, the page stops its status poll and its WebSocket
  and shows the login screen with "Session expired" — the same end state
  as an explicit logout. A network outage still reconnects as before.

## 3.77.2

### 2026-09-15 — one read-back series per command, not one per send

- The read-back series after a command's revert timer (3.75.2) was armed
  for every command and never cancelled. Node-RED's OV re-sends the
  limit every 30–60 s while a step holds, so on the first real
  over-voltage day 514 commands stacked 1681 extra `controls` sweeps on
  the Datamanager in 3.5 h — ~50 Solar API ok→degraded flaps an hour and
  latency alerts even at 2500 ms. A new command restarts the inverter's
  own revert timer, so only the latest series matters: it replaces the
  pending one for the same device and command, and a callback of a
  superseded series sweeps nothing.

## 3.77.1

### 2026-09-15 — a device's "down" alert waits 45 s

- The Fronius Datamanager stalls for a few seconds several times a day
  (it also serves the Cerbo); the single-source site unit went down and
  back within one harvest and fired an error alert each time (three
  "PV installation: down — not responding" this morning, each recovered
  5 s later). The transition is still logged at once; the alert fires
  only if the device is still down after 45 s, and the recovery alert
  only after a down alert was sent.

## 3.77.0

### 2026-09-15 — the morning audit: a day counter that holds, HA availability per device

- `daily: true` on a register: a day counter the source recomputes from
  whatever is awake (Solar API `Site.E_Day` is the sum over the inverters
  still answering — it falls step by step at
  sunset, and Home Assistant's `total_increasing` statistics read every
  drop as a meter reset). `DailyCounterFilter` serves the day's maximum
  through such dips and adopts only the midnight reset (below 10 % of the
  held maximum). Wired on both pollers behind `apply_corrections`; the
  Solar API site template declares it on `energy_today`.
- HA discovery: a device's value entities now carry the DEVICE's own
  availability topic (`<prefix>/availability`, what
  `publish_device_availability` writes), not the gateway's primary status
  — every MBG entity used to follow the Janitza, so sleeping inverters
  showed as available all night.
- Production: `alerts.latency_ms` 1000 → 2500. The Datamanager is also
  polled by the Cerbo (~1 request/s per inverter); 1–3 s answers are its
  normal, and 75 latency alerts in two hours were noise.

## 3.76.0

### 2026-09-14 — rules: a fail-closed stale policy and a history in InfluxDB

- `on_stale` accepts a number: the value to ask for while the signal is
  stale (Node-RED's OV failed closed to 80 % when blind; `hold` only keeps
  a curtailment that is already on). The UI offers it as "ask for a fixed
  value (fail closed)".
  Production keeps `hold`: on this plant the phase voltages read 0 V once
  the inverters sleep, so a fixed value would be written to sleeping
  inverters every evening.
- Every notable decision (a state or want change, every command sent) is
  written to the unit's bucket as `rule_event` — tags device, rule, state,
  action, result; fields signal, want_value, actual, reason. This is the OV
  history pv-stack-ui's panels read once the rules own the limit (what
  Node-RED's `ov_event` rows were).

## 3.75.2

### 2026-09-14 — the post-revert read-back is a short series

- Measured with the controls block polled every 15 s: the Symo clears
  `power_limit_enabled` 114–127 s after a write with `revert_s` = 120, and a
  single read 5 s past the mark still saw it enabled once (its timer ticks
  coarsely). The read-back after the revert is now a series at +5, +20, +60
  and +180 s past the mark (`REVERT_REREAD_AT_S`), each sweep arming the next.

## 3.75.1

### 2026-09-14 — a command's revert timer is followed by a read-back

- A power limit sent with `revert_s` reverts on the inverter when that timer
  fires, with no write from the gateway — and the group that carries the
  limit (`controls`) is swept once an hour on purpose. Seen live on the 95 %
  test: the inverter was back at 100 % at 14:22:36, the gateway still
  published 95 % / enabled at 14:23:54, and would have for up to an hour.
  The command runner now arms a timer at `revert_s` + 3 s that sweeps the
  read-back group through the unit's Modbus part, so MQTT, InfluxDB, HA and
  the rules see the revert within seconds. Nothing is armed without a revert.

## 3.75.0

### 2026-09-14 — the per-phase AC block over the Solar API; SunSpec slows down

- New template `fronius_solar_api_inverter_3p`: one HTTP request per inverter
  (`DataCollection=3PInverterData`) for the three L–N voltages and phase
  currents, poll group `realtime` at 5 s. Its registers carry the SunSpec
  addresses of the same points, so the HA unique_ids and the Influx `address`
  tag do not change with the source that owns the field.
- Why: the over-voltage protection (Node-RED OV, the over-voltage rules, alertd's
  ANRE rules) keys on max(L1, L2, L3). Four inverters on one datalogger could
  not sweep the SunSpec `normal` block under ~25 s (21–33 s at a 20 s
  interval; sources ok↔degraded ~50 times per unit per 3 h; read latency
  alerts at 1.6–3.9 s). The Solar API answers from the web server's cache in
  ~54 ms without touching the Modbus side.
- Production: the `pv` endpoint's inverters declare `solar_api` (5 s — it was
  2 s; the web server's cache refreshes every ~2.6 s and at 2 s × 4 units
  the HTTP side itself flapped ok↔degraded), `solar_api_3p` (5 s) and then
  `sunspec`, whose `normal` group moved from
  20 s to 60 s (it still owns PF, VA/var, event flags, temperatures, the
  operating state and the MPPT block). Modbus traffic on the datalogger drops
  from ~12 to ~6 transactions a minute.

## 3.74.2

### 2026-09-14 — derived measurements are HA entities

- A device's calculated registers (the Fronius `status/text`, `status/alarm`,
  `status/active`) are published in HA discovery like its read registers,
  and cleared with them when the device is deleted.

## 3.74.1

### 2026-09-14 — HA discovery for units read through sources

- `Config.unit_registers(device)`: everything a unit reads across its
  sources, one entry per register name (the first source that declares it
  wins). HA discovery, the delete-time discovery clear and the device entry
  use it — a unit read through Solar API + SunSpec published only its
  connectivity sensor before, because the device-level file is empty.


## 3.74.0

### 2026-09-14 — rules: the declarative controller

The gateway can now decide *when* a command runs — narrowly, declaratively,
never through scripts. Design in [docs/rules-design.md](docs/rules-design.md).

- **Inputs are registers.** A rule reads `device.register` like a calculated
  register does (same safe grammar, hyphenated device ids allowed); a remote
  system enters through an `mqtt` device on its own broker. The oldest input's
  age is the signal's age.
- **Two kinds.** `steps` — ascending thresholds → a value, with a release
  threshold under the first step (the dead band), an optional immediate step
  (the emergency path), a valid signal range; `condition` — a boolean → run
  A / run B.
- **Time semantics, fixed fields.** Debounce, minimum interval between
  commands, re-command only when the read-back drifts from the want for
  `reassert_s` (closed loop, never a heartbeat), a missing or old read-back
  asks for a sweep instead of a blind write.
- **Fail closed.** A stale signal holds the last want (or asks for the
  command's `safe`); disabling, un-arming or deleting an armed rule that moved
  its target restores the safe values first. A want the device already holds
  is not sent.
- **Shadow and armed.** New rules are shadow: they decide, log and publish,
  write nothing. Arming needs `security.allow_writes` and authentication and
  is audited. An armed rule owns its target: other faces are refused with
  `owned by rule` unless `override_s` pauses it. Two armed rules cannot share
  a target.
- **Clamp and override.** A ceiling on the want with an expiry that never
  expires into a step; a pause for a stated time. Both over API and
  `mbg/rules/<id>/set` (with `mqtt.allow_write_entities`).
- **Faces.** `GET/POST/PUT/DELETE /api/rules`, `/validate` (what it would
  decide now), `/mode`, `/enable`, `/clamp`, `/override`, `/decisions`;
  retained `mbg/rules/<id>/state`, `…/event`. Every command a rule runs is
  audited as `via: rule:<id>`; three failures in a row raise an alert.
- **UI.** A *Rules* page: one card per rule with state in words, signal,
  want → actual per unit, last decision and its reason, Arm / To shadow,
  Clamp…, Pause…, Decisions, Edit, Delete; an editor built from the rule's
  parts with *Preview now*. English and Romanian.
- Storage: `rules.yaml` and `rules_state.json` next to `config.yaml`.


## 3.73.0

### 2026-09-13 — commands: the universal write path

The hard-wired power limit of 3.72.0 becomes the first *command preset*. A
controller says **what** it wants (`power_limit = 60 %`); the device's
template says **how** that is said to this device; the gateway applies it
safely, verifies and consigns it — and never decides *when*. Design in
[docs/commands-design.md](docs/commands-design.md).

- **Engine** (`multibus/commands.py`, vendor-blind). A command declares its
  parameters (bounds, defaults, units, legacy aliases), a guard (the recipe
  applies only when e.g. `controls_model_id == 123` and the scale factor is
  plausible), the registers it writes with tiny expressions
  (`${value}`, `if ${value} < 100 then 1 else 0`), a settle time, the
  read-back it verifies, its `safe` parameters, and the poll group to sweep
  after. Consecutive holding registers travel in one FC16 frame; the scale
  factor is read, never assumed. Verdicts: `success`, `mismatch`,
  `unverified`, `rejected`, `error`, `dry_run`. Unknown parameter names are
  refused, never ignored.
- **Templates and bindings.** `fronius_sunspec_inverter` ships
  `commands.power_limit` and `commands.restore` (an alias: `power_limit`
  100 %, revert 0). A preset is *offered* by the template and *enabled* by a
  binding on the group or device (`commands: [{name: power_limit}]`, with
  optional `faces`, `confirm`, `lease_s`); an inline recipe with `writes` is
  validated like a template's. Nothing unbound runs.
- **Faces.** API: `GET /api/devices/{id}/commands`, `POST …/commands/{name}`,
  `…/dry-run`, the group route, `GET /api/commands/history`. MQTT:
  `<unit|group prefix>/cmd/<name>` (a number or an object; `source` names the
  caller), `…/cmd/result`, and the retained `…/cmd/<name>/state`. Home
  Assistant: the number entity of a register a command writes first runs
  the command. The 3.72.0 routes and topics keep working as aliases
  (`limit_pct` → `value`). One gate set everywhere: `allow_writes`,
  write-lock, authentication, rate limit, `mqtt.allow_write_entities` for
  the broker; every run audited as `action: command` with parameters, frames,
  before/after and the face it came through.
- **Lease.** `lease_s` arms the gateway's dead-man: when it expires
  unrenewed, the command's `safe` parameters are run (100 %, enable cleared).
  A write of the safe value clears the lease.
- **UI.** The inverter card's *Limit…* becomes *Commands…*: one dialog built
  from the command's declared parameters, a scope (group or one unit), *Test*
  (dry run: the exact registers, nothing written) and *Run* with
  confirmation, verdicts in words per unit. The group editor gains *Commands
  this group accepts*. The unit page gains a *Commands* tab: each command
  with its parameters, Run / Test, the last result, and the recent history.
- **Removed.** `multibus/power_limit.py`; `tests/test_power_limit*.py`
  became `tests/test_commands.py` / `tests/test_commands_api.py` /
  `tests/test_poller_kick.py`.


## 3.72.0

### 2026-09-13 — the active power limit (SunSpec model 123)

The gateway now applies a power limit safely and consigns it. It never
decides to limit on its own: that is a controller's policy (over-voltage
protection, a schedule) — Node-RED keeps it, and speaks to the gateway.

- **Read back.** The `fronius_sunspec_inverter` template gains the model-123
  block — `power_limit_pct`, `power_limit_enabled`, `power_limit_revert_s`,
  `power_limit_ramp_s`, `controls_connected` — in its own poll group
  `controls` (one read, 40231..40250, once an hour — every power-limit write
  sweeps it at once, so the read-back reaches MQTT in seconds; every
  transaction on this datalogger is dear), published as `…/controls/*`. The installation page shows the limit
  per inverter.
- **The action.** `POST /api/devices/{id}/actions/power_limit`
  `{limit_pct, revert_s=600, ramp_s=0, lease_s=0}` and
  `POST /api/endpoints/{id}/groups/{gid}/actions/power_limit` (every unit,
  one result each): verifies model 123 and the scale factor (only {-2,-1,0},
  and the same as last time), writes WMaxLimPct…WMaxLim_Ena in ONE frame,
  clears the enable bit at 100 %, settles, reads back, and answers `success`
  / `mismatch` / `unverified` / `rejected` / `error` with before → after.
  `revert_s` is the inverter's own revert (default 600 s — a dead controller
  never leaves the plant throttled); `lease_s` is the gateway's dead-man that
  restores 100 % itself.
- **Every channel, one path, one audit.** MQTT `<unit>/cmd/power_limit`
  (a number or `{limit_pct, revert_s, ramp_s, source}`; the legacy
  `revert_timeout`/`ramp_time` are accepted), `<unit>/cmd/restore`, the
  group-wide `<group>/cmd/power_limit`, results on `<unit>/cmd/result`; the
  HA number entity for `power_limit_pct` is the action too, never a bare
  register write. Each write lands in the audit log (who, channel, unit,
  before → after, verdict) and in the unit's Logs.
- **UI.** *Limit…* on the inverter card: limit, reverts after, ramp, scope
  (the group or one unit), a confirmation, and the result in words per unit.
- Gates unchanged: `security.allow_writes`, `write_locked` per unit, login
  or API key, the rate limit; MQTT/HA additionally need
  `mqtt.allow_write_entities`.

Tests: `tests/test_power_limit.py` (the sequence), `tests/test_power_limit_api.py`
(every channel); e2e `tools/e2e/power_limit_e2e.mjs`.

## 3.71.0

### 2026-09-13 — the last three audit findings

- **Source and group dialogs in plain words.** *Read over* with protocol
  names (Modbus TCP, Solar API / HTTP JSON…) instead of `tcp`/`http`; only the
  address fields of the chosen way (the rows the page hid were shown anyway —
  `display:flex` beat `[hidden]`); the template list follows the kind of unit
  and the way it is read (every map of the transport when none is known for
  the kind); intervals as three labelled numbers — power/voltages/currents,
  energy counters, static data — instead of `normal=20, slow=120`; *Stale
  after* instead of *Yields after*; *Holds* with names (Inverters, Site
  totals, Grid meter…) instead of `Role —`; *Read this group / Read through
  this source*.
- **Dashboard chips grouped by installation**: standalone devices first, then
  each installation's units together under its name, each chip carrying only
  what distinguishes the unit.
- **`sources[].last_success_ts`** is set for HTTP and MQTT sources too (it was
  `null` while `successful_reads` climbed).

With this every finding of the installations UI audit (operator notes) is closed.

## 3.70.0

### 2026-09-13 — the Add Installation wizard asks what the operator knows

Fifth step of the audit. The wizard forced a Modbus host on a Solar-API-only
installation and tested Modbus alone; step 2 offered all fifteen templates to
an inverter group and asked for unit ids the datalogger knows; step 3 took
intervals as `normal=20, slow=120`; the review named `mbg/endpoints/…` while
the groups would publish elsewhere.

- **Step 1 — the installation.** Name (the id follows it), **how the
  datalogger is reached** — Solar API, Modbus TCP, or both (recommended) — its
  address, the Modbus port only when Modbus is in play, and **where it
  publishes** (`pv` → `pv/inverters/N/…`, `pv/site/…`). **Test** checks exactly
  what was ticked and says so in words; the Solar API check *is* the
  discovery.
- **Step 2 — what it holds.** What the datalogger reported, as ticks:
  Inverters (n, with their ids), Site totals, Grid meter (unticked on purpose —
  grid data is better read from the meter itself). Templates follow from role
  × transport; a group added by hand sees only templates for its kind and its
  way of being read. Manual fallback when the datalogger does not answer.
- **Step 3 — how often.** Labelled numbers per way of reading: Solar API
  `power, voltages, currents every 2 s · energy counters every 30 s`; Modbus
  `the complete reading every 20 s · counters and static data every 120 s`;
  the measured floor beside it when the datalogger is slow; one field for how
  long Solar API stays authoritative before Modbus takes its fields back.
- **Step 4 — review.** Group, units (ids), read via (source and interval),
  the real topics and the totals topic, the device ids; create lands on the
  installation page.
- A group nothing can read is not created; a bundled template is used only
  when the gateway has it; no Modbus fallback host is invented for a
  Solar-API-only installation.

`GET /api/fronius/discover` honours `security.allow_nonlan_http_devices`, so a
lab stand-in on loopback can be discovered (tools/e2e/fake_solar_api.mjs).

Tests: e2e `tools/e2e/plant_wizard_e2e.mjs` rewritten against the stand-in
(26 checks).

## 3.69.0

### 2026-09-13 — the Measurements tab: what is read, where, how often

Fourth step of the audit. The picker filed every Solar API field under
"other" while the Monitor grouped the same fields as `Power_active / Dc`,
showed invented numeric addresses for JSON paths, a dash in every VALUE cell
of a unit that was live, MONITORED/REALTIME badges, a delete cross on rows
that came from the template, and five buttons in a row.

- **One classification.** The category of a measurement comes from its
  canonical name on the server (`power`, `voltage`, `current`, `energy`,
  `frequency`, `dc`, `quality`, `site`, `temperature`, `status`), falling back
  to the unit, then `other`. The catalog groups by it; the selection carries
  it; the filter and the Selected tabs use the same labels.
- **Selected first**, then **All available** — the same columns in both:
  tick · Measurement (label + canonical name) · **Where** (the JSON path, the
  topic, or `40071 · uint16 · ×0.1`) · **Value** (live, joined by *name*, with
  its age) · **Interval** (the source's poll group in words: `every 2 s`) ·
  actions. Rows are grouped under category headers.
- **Ticking in place saves at once** in both views; every view of the
  selection follows (counts, picker census, Selected list). Template rows
  carry a lock — untick, don't delete; custom rows keep their delete.
- **Read from** picker: `solar_api · HTTP · every 2 s · 6/7 ticked`, one button
  per source with `aria-pressed`; the first source's map loads at once (it
  used to show an empty Selected list under a picker that said 3/7 ticked).
- **One menu** (`⋯ More`, `aria-haspopup`, arrow keys, Escape) for Import CSV,
  Upload map, Download map, Raw JSON and Write — Write only where the map
  declares something writable and the device is not locked; Query only for
  Modbus sources.

API: `/api/registers/all` files canonical fields under their category with a
label; `/api/registers/selected` registers carry `category`, and `sources[]`
carry `selected`, `catalog` and `interval_s`.

Tests: `tests/test_register_categories.py`; e2e `tools/e2e/measurements_e2e.mjs`
(24 checks); `source_registers_e2e` still green.

## 3.68.0

### 2026-09-13 — the unit page tells how the unit is read

Third step of the audit. A unit of an installation opened on an **Edit** tab
that described a Modbus connection nobody declared — empty host, `:502`,
timeout 3, `(no template)`, template intervals — for a unit read over HTTP
every two seconds. *Save intervals* was a silent no-op (the source's intervals
are the last word) and *Test connection* probed the imaginary host. Its back
arrow lost the installation.

- **Breadcrumb** `Devices › PV installation › Invertor 1`, every level a link;
  the back arrow returns to the installation; an **Open installation** button.
- **Overview**: health as a word, the unit's glance values by what it is
  (power, AC and DC voltage for an inverter), last read, then **Read via** —
  every source with protocol, address (with the unit id), interval, latency,
  five-minute failure rate and the fields it supplies right now — and where the
  unit publishes. **Live values** are grouped by what they measure, each with
  the source it came from when the unit is read more than one way.
- **Read via** tab replaces Edit on a unit: the sources table (order, protocol,
  address, template, interval, stale-after, fields provided / selected, live
  verdict) and the one thing that is the unit's own — its **name**. No
  connection form, no *Save intervals*, no *Test connection*. A standalone
  device keeps its Edit tab untouched.
- **Outputs** point to the installation, not to a dialog.
- **Devices list**: a unit row says `solar_api HTTP 2 s · sunspec Modbus TCP
  20 s · 50 measurements`; an installation row says what it holds and how it
  is read, with power now and units answering. A unit's measurement count is
  the union of its sources' selections.
- **Status → Polling & threads**: protocol is the sources' (`http + tcp`), and
  latency is coloured against the source's own timeout, not a fixed Modbus bar.
- **Footer** on a unit page: `read every 2 s (solar_api) · 20 s (sunspec)`;
  the gateway's groups everywhere else.
- A flat rename (`units: [{unit_id, id, name}]`) on a grouped installation now
  lands on the unit inside its group instead of being discarded with the flat
  list — the rename from both pages depends on it.

API: `GET /api/devices` entries of installation units gain `endpoint_name`,
`group_id`, `role`, `live`, `fields` and `read_via[]` (`id`, `protocol`,
`address`, `template`, `interval_s`, `timeout_s`, `stale_after_s`,
`registers`, `provides`, `status`, `latency_ms`, `reads_5m`, `failed_5m`,
`fail_pct_5m`); `/api/status` device rows gain `read_via` (`id`, `protocol`,
`timeout_s`).

Tests: `tests/test_endpoint_page_model.py`, `tests/test_endpoint_edit_guard.py`;
e2e `tools/e2e/unit_page_e2e.mjs` (23 checks).

## 3.67.0

### 2026-09-13 — the installation page, in the operator's order

The audit's second step. The page used to open with the fallback connection
(`TCP :502`, `Template —`, "no transactions measured yet") and a total summed
across groups; what an operator wants first was below the fold. It now reads
top to bottom: **is it producing** — **is every unit fine** — **how it is
read** — **where it publishes**.

- **Header**: status + census, then four numbers — producing now, today,
  autonomy, self-consumption — from the site group when the datalogger gives
  one, else the inverters' sum and a dash for the rest; nothing invented. Then
  **Read via**: every way the installation is read, each with its protocol,
  interval, latency, **failure rate over the last five minutes** (not a counter
  since boot) and units answering. Then the real per-group topics it publishes
  on.
- **Group cards** named by what they hold (Inverters, Grid meter, Site totals),
  with the unit table showing what matters for that kind of unit — power, AC
  and DC voltage for an inverter; power, imported, exported for a meter — plus
  health as a word, last read, and each source's verdict for that unit ("read
  fine over HTTP, Modbus side down" in one row). The group total sits under
  the table with its topic. **How it is read** (the sources table, the bus
  telemetry) is folded and stays open across the live tick.
- **Gone**: the cross-group "Endpoint output" total (inverter generation plus
  a meter's import describes nothing), the fallback-connection header, the
  endpoint default topic no group used, `rank / primary / owns / yields after`
  (now `#1`, `provides`, `stale after`). A group of ONE unit publishes no total
  — it was that unit republished under another name (`pv/site/summary`
  duplicated `pv/site`).
- Every icon button carries an `aria-label`; status dots are decorative next to
  their word; tables scroll inside their card on a phone.

API: `GET /api/endpoints/{id}` gains `headline`, `read_via`, `fields`,
`units[].live`, `units[].sources`, `groups[].outputs`, `groups[].aggregate_fields`;
per-source `reads_5m` / `failed_5m` / `fail_pct_5m` / `interval_s`; a grouped
installation's `aggregates` is empty. Romanian strings for the whole page.

Tests: `tests/test_endpoint_page_model.py`; e2e suites adjusted
(`endpoint_page`, `plant_groups`, `plant_wizard`), all green.

## 3.66.0

### 2026-09-13 — the installation page cannot lie or destroy

The installations UI audit (operator notes) found three things on the
installation page that were worse than confusing. This release closes them
before any of the page is redesigned.

**Edit → Save flattened the installation.** The Edit dialog sent the flat
shape it was born with — `units`, `connection`, no `groups` — and the server
took it literally: groups collapsed to one Modbus group, every source vanished,
the site unit was reborn as `pv-u0`. Two guards now: the server keeps the
stored `groups` and `sources` whenever an edit does not mention them (an edit
that sends them still replaces them), and the dialog of a grouped installation
edits only what it shows — the name and the output switches. Units, sources and
topics stay on the group cards where they are edited.

**Test units probed a Modbus host nobody declared.** It used the endpoint's
top-level connection, which a grouped installation does not have, and answered
"blocked: host required" for units that were being read fine over HTTP. It now
asks every unit over every source it is read through — the Solar API by URL
(judged by how many of the unit's paths the document carries), Modbus by one
read on the source's own connection; a pushed input says "not probed" rather
than pretending. The result appears under the header where the button is, one
block per source, and every verdict is a word ("answered", "no answer") with
the colour as a second cue, so it reads the same to a screen reader.

**A unit with nothing to read was green.** `data_health()` answered `ok` when
no register was selected. It is `idle` now — grey, named so, and not counted
online — in every driver; a source with nothing selected does not vote on its
unit's verdict. A unit that HAS a selection but whose poller never started
stays on the degraded path, as before: not idle, not green.

`GET /api/endpoints/{id}` unit health may now read `idle`; `POST
/api/endpoints/{id}/test` rows carry `source`, `protocol`, `where` and a
per-source `sources[]` census (`answered`/`probed`/`total`).

Tests: `tests/test_endpoint_edit_guard.py`, `tests/test_endpoint_test_probe.py`,
idle cases in `test_liveness.py`/`test_new_features.py`;
`tools/e2e/installation_safety_e2e.mjs` (22 checks).

## 3.65.0

### 2026-09-13 — ticking fields per source

A unit reached two ways has two maps: the SunSpec view reads holding registers,
the Solar API view reads JSON paths. They share no address, no shape and no
intervals. Editing them as one list made neither editable.

The Measurements tab now shows a **source picker** — and only when there is a
choice, so a single-source device looks exactly as it always did. Switching
source switches the catalog, the selected list and the poll groups together, and
a save lands in that source's file alone.

`/api/registers/all` and `/api/registers/selected` both take `?source=`, and the
selection response carries the unit's sources so the editor needs no second
call.

**Three defects found by building it, all silent:**

- `MultiSourceClient` had no `update_registers`, so saving a register selection
  from the UI would have raised on **every** device since 3.58.0. It now takes a
  `source_id`, applies to that source alone, and with several sources refuses an
  unaddressed update rather than pushing one source's map into all of them —
  each would then poll addresses that mean nothing to it. A source whose map
  changes also forgets what it owned, so fields it no longer reads fall to
  whoever else offers them.
- The register CATALOG resolved its template from the device, which is empty
  when the templates live on the sources. The picker came up blank with nothing
  to say why. It now resolves from the source being edited.
- Switching source loaded the new map but did not redraw the visible lists, so
  the operator kept looking at the previous source's fields — the most
  misleading thing that screen could do, since ticking a box then edits the
  wrong map.

Verified in a real browser, 11 checks: the picker appears only with a choice,
the selected list genuinely redraws (2045 characters of SunSpec fields against
196 of Solar API), and a per-source save moved one map from 6 fields to 3 while
the other stayed at 34.

## 3.64.0

### 2026-09-13 — the installation itself is a source, and topics have a root

**Measured first, on the production DataManager in daylight.** How fast a value
can honestly be read is a property of the source, so it was measured before
anything was designed:

| data | refreshes at source | useful poll |
|---|---|---|
| inverter power (per unit and site) | 2.5 – 3.3 s | 2 s |
| grid meter, all 37 fields | 1.1 s | 1 s |

Sampling twice a second for 40 s returned 62 samples and 17 distinct values: the
datalogger polls its own RS-485 side on its own rhythm and we cannot outrun it.
So a 1 s poll is real for the meter and **not** for the inverters — asking for it
there returns the same number two or three times.

**`fronius_solar_api_site`** reads `GetPowerFlowRealtimeData.fcgi`, one 89 ms
call describing the whole installation: PV generation, house load, grid flow,
battery, autonomy, self-consumption and the day/year/lifetime counters. House
load, autonomy and self-consumption are **not derivable** from the inverters —
nothing in an inverter's register map knows what the house consumed — so this is
data MBG simply could not produce before.

Its curated defaults say what a user should tick. Grid and battery power ship
UNTICKED: a meter wired at the grid connection reports the same flow first-hand
and faster (1.1 s against 2.5 s), so taking it from the site view would be a
slower second copy. Sign convention follows the source — grid negative while
exporting — because flipping it would make our number disagree with the
inverter's own display.

**Nine site concepts joined the canonical dictionary** (`power_pv`,
`power_grid`, `power_load`, `power_battery`, `energy_today/year/lifetime`,
`autonomy`, `self_consumption`) rather than being invented inside one template,
so any vendor's site view lands on the same names.

**Topics have a configurable root.** `mqtt.aggregate_prefix` on an installation,
with `${endpoint_id}` and `${group_id}`, so a tree can read `pv/inverters/summary`
instead of `mbg/endpoints/fronius/inverters` — and two sites on one gateway no
longer collide. The default is byte-identical to what exists today.

Two defects found by building it, both silent failures:

- A ratio matched no aggregation rule, so `autonomy` and `self_consumption` were
  dropped from the totals with nothing said. They are averaged now: two
  installations that are each 100 % autonomous are not 200 % autonomous.
- A topic pattern placing `${group_id}` mid-path collapsed to `pv//summary` for
  the first group, which is a DIFFERENT topic to a broker — subscribers to
  `pv/summary` would never have seen it.

## 3.63.0

### 2026-09-12 — Solar API is a way of reading, not an afterthought

The wizard treated HTTP as an add-on to Modbus: you could bolt a Solar API
source onto a Modbus group, but you could not build an installation read ONLY
that way. On a Fronius that is backwards — the Solar API answers in a 54 ms
median against 1945-2376 ms for Modbus on the same box, so for power, energy,
frequency and U/I it is simply the better resolution.

Step 3 now offers **two independent choices per group**, `Read over Modbus` and
`Read over HTTP / Solar API`, with at least one required. Either alone is a
complete installation; both together put the faster one first, so it owns every
field it offers and the other fills in the rest. With Modbus beside it the HTTP
source yields after 30 s of silence, which is automatic failover; alone it never
yields, because there is nothing to yield to.

**Presets fill the exact call.** Typing a Solar API URL by hand is how a plant
ends up silently reading nothing: one wrong query parameter still returns 200 OK
with an empty body. One click writes
`GetInverterRealtimeData.cgi?Scope=Device&DeviceId=${unit_id}&DataCollection=CommonInverterData`
or the meter equivalent, with `${unit_id}` in place and the matching template
selected.

The source is named `solar_api` rather than `http`, because that is what it is.

**Verified in a real browser, 26 checks**, including that a group with no way to
be read is refused before anything is created, that the preset fills the call
and picks the template, and that the created installation carries both sources
in precedence order. Separately confirmed against the live DataManager that an
installation declaring ONLY a Solar API source materializes with no Modbus
anywhere.

## 3.62.0

### 2026-09-12 — the Add Installation wizard

Adding a device asked three questions; adding a whole installation asked one.
That was backwards, and the old single form could not express what an
installation actually is. It is replaced — not sat beside — by a four-step
wizard, so there is one way to do this rather than two that differ.

1. **Installation** — id, name, and the master device's address, with a Test
   button that probes it before you go further.
2. **What it holds** — a card per group. It opens on the group nearly every
   plant has (inverters), and choosing a role names the group for you. Add the
   meter at the grid connection, a battery, sensors.
3. **How it is read** — intervals and timeout per group, and a checkbox to add a
   second, faster HTTP source. When ticked it is placed FIRST, so it owns every
   field it offers and Modbus fills in the rest; if it goes quiet for 30 s the
   fields fall back on their own.
4. **Review** — every group with its units, template, sources in precedence
   order and the topic it will publish on, plus the exact device ids that will
   be created.

The refusals happen BEFORE anything is created: a malformed id, a group without
units or template, and — the one that matters — a unit id claimed by two groups,
which is one address on the wire and would be two devices racing it.

`Add Endpoint` is now `Add Installation` in both languages, because "endpoint"
is our word, not the operator's.

**Verified in a real browser, 23 checks** (`tools/e2e/plant_wizard_e2e.mjs`),
which walk the wizard and then compare what was created against what the review
promised. The plant-groups suite is at 25/25 and the device-logs suite at 10/10;
one brittle assertion in the groups suite was made relative rather than
absolute, since an arrow raises a source by one place regardless of what else
the group holds.

## 3.61.0

### 2026-09-12 — the plant page: group cards, per-group sources, and the editors

The endpoint page now renders **one card per group**, each carrying its own
sources, its own units and its own totals topic. A card states what the group
IS (inverter, meter, battery), whether it polls, and where it publishes; the
first group is marked `primary` because it owns the endpoint's headline topic
and its untagged InfluxDB series.

Everything an operator does to a plant is now a click:

- **add / edit / delete a group**, with role, template and unit ids — a unit's
  hand-written id and name survive editing the id list, so editing a group never
  renames its devices or orphans their history
- **enable or disable a group on its own** — its units stay visible and
  editable, they simply stop polling
- **add / edit / delete a source within a group**, and **reorder it with
  arrows**, because order is the precedence
- the last source of a group, and the last group of an endpoint, cannot be
  removed: a unit needs a way to be read

The API grew `groups[]` on `/api/endpoints/{id}`, each with its units, sources,
aggregates and topic, and validation to match: a group needs units and a real
template, and **two groups may not claim the same unit id** — that is one
address on the wire, and two devices would race it.

Fixed while testing: an endpoint that declares groups no longer demands a
top-level `connection.host`. With groups the address belongs to each group, and
the top-level connection is only the shorthand for a single implicit one.

**Verified in a real browser, 25 checks** (`tools/e2e/plant_groups_e2e.mjs`)
walking that entire path, plus the two existing suites updated to the group
layout and passing at 22/22 and 10/10.

## 3.60.0

### 2026-09-12 — a plant is an installation, not one kind of device (P8, step 4)

A PV plant holds inverters AND the meter at its grid connection. Modelling that
as two endpoints was the same duplication we removed at the source level, one
level up: two aggregates, two pages, two things to keep in step, for one
physical installation.

An endpoint now holds **groups** — zero, one or many — each with its own role,
template, connection and sources:

```yaml
endpoints:
  - id: fronius
    name: Fronius PV
    groups:
      - { id: inverters, role: inverter, template: …, units: [1,2,3,4], sources: [...] }
      - { id: grid, role: meter, template: …, units: [{unit_id: 240, id: fronius-meter-240}] }
```

A plant may have no meter, one, or several, and a meter group reaches its units
over Modbus or the Solar API like any other — a group is just "these units, this
way, this map".

**Groups aggregate separately, and that is the point.** Inverters measure
generation; the meter at the grid connection measures import and export and is
negative while exporting. One sum over both is not a smaller truth, it is a
wrong number. A test pins it: 3000 W + 2000 W of generation stays 5000, the
meter's -4500 W stays on its own, and the meaningless 500 is never produced.

**Nothing existing moves.** An endpoint that declares no groups is one implicit
group holding its flat units, so every endpoint written before today keeps its
device ids, its topics and its totals to the digit. The FIRST group keeps the
bare `mbg/endpoints/<id>/…` path and its untagged InfluxDB series; later groups
publish under `mbg/endpoints/<id>/<group>/…` and carry a `group` tag. A tag
changes series identity, so adding one to the first group would have orphaned
its history — it does not get one.

A unit's hand-written id survives being grouped, so moving `fronius-meter-240`
into the plant keeps its topic, its tag and its history. A group can be disabled
on its own: its units stay visible and editable, they simply stop polling.

## 3.59.0

### 2026-09-12 — health on two levels, and the Sources card (P8, step 3)

**A unit read two ways is `ok` only when EVERY source is.** When the Modbus side
of an inverter dies we still get power and frequency over HTTP, but we have
silently stopped collecting power factor, reactive power, the event flags and
the MPPT strings. A green light there would be a lie, so the unit goes
`degraded` — `down` only when nothing is left. A single-source device judges
exactly as it always did: its one source's verdict IS the unit's.

Every source transition is recorded as an event (`source_down`, `source_ok`),
edge-triggered so a source that stays down is one entry rather than a stream,
and the message names what still reads: *"source sunspec ok -> down; still
reading through solar_api"*. Those reach the device Logs tab and from there the
alert harvester. A driver with no health verdict of its own is judged by its
socket rather than skipped — skipping would let a broken source hide behind a
healthy sibling, which is the one failure this scheme exists to prevent.

**The endpoint page gains a Sources card**: each source with its rank, protocol,
address, template, intervals, yield window, live census, latency, failed reads,
and how many fields it is currently authoritative for. That last number is the
one that tells an operator whether a source earns its place. Arrows reorder,
because order IS the precedence, and a reorder writes straight through. Add,
edit, enable and remove are there too; the last remaining source cannot be
removed, since a unit needs a way to be read.

`GET /api/endpoints/{id}` now carries `sources` as flat JSON — configuration and
live state in one object, because "which source is this value from" and "is that
source still alive" are the same question. Readable by a Node-RED http-request
node without unwrapping.

**Recorded in the Solar API template, measured at 19:31:** when an inverter
stops producing, the DataManager OMITS `PAC`, `FAC`, `UAC` and `IAC` from the
response entirely rather than returning zero, and the call still succeeds. Under
the source model this needs no handling at all — a field nobody offers falls to
whichever source still does, and a SunSpec source beside it supplies them all
night. The template says explicitly not to "fix" the absence by defaulting to
zero: a fabricated zero is indistinguishable from a real one.

## 3.58.0

### 2026-09-12 — the runtime reads a unit several ways at once (P8, step 2)

A device now starts one driver per SOURCE, all feeding one store under one
identity. Verified against the production DataManager with two sources on one
inverter:

| source | rank | latency | owns |
|---|---|---|---|
| `solar_api` (HTTP, 5 s) | 0 | 236 ms | 6 fields — power, frequency, AC/DC voltage and current |
| `sunspec` (Modbus, 20 s) | 1 | 794 ms | 31 fields — per-phase, energy, event flags, scale factors |

Zero handovers: each owns what it is best at. Declaring them the other way round
correctly gives the contested fields to Modbus instead — the order is the
operator's lever, and it is the only lever needed.

- **`FieldArbiter`** (`source_arbiter.py`) decides ownership per canonical field
  name, never per address: the two sources read `power_active_total` at Modbus
  40083 and at JSON address 1, so by address they would never collide and both
  would write it unopposed. A losing source is suppressed BEFORE the store, MQTT
  and InfluxDB, so it leaves no shadow value behind, and every stored value
  carries the `source` that produced it.
- **`MultiSourceClient`** presents exactly the surface a single driver does
  (`connect`, `start_polling`, `disconnect`, `get_stats`, `data_health`,
  `write_value`, `connection`), so the registry, the API, the alert harvester
  and the virtual meters are untouched. Counters sum, the freshest success wins,
  health is the best source's, and writes go to the first source that can
  perform them — a Solar API is read-only, a setpoint belongs on SunSpec.
- **One builder for boot and runtime.** There were two device constructors and
  they drifted invisibly until a restart brought a device back decoding with a
  different byte order. A test used to pin the copies together;
  `device_runtime.build_device_client` removes the second copy instead. Every
  device goes through `MultiSourceClient`, single-source ones included, so
  production never runs a rarely-exercised branch.
- **Per-source registers and seeding.** A source has its own template and
  address space, so it seeds into its own file under
  `devices/<device>/sources/<source>/`. A device that never declared sources has
  no such directory and falls back to its device-level file, so nothing existing
  moves. A source polls only the groups it declares.
- **`GET /api/devices/{id}/events`** now returns `sources` and `provenance` as
  flat JSON: how each source is doing, and which source owns each field right
  now. "Why does it say 1404 W" has an answer, and a Node-RED http-request node
  can read it without unwrapping anything.

## 3.57.0

### 2026-09-12 — an endpoint declares SOURCES, not a connection (P8, step 1)

A master device offers the same slave over several protocols. The Fronius
DataManager speaks Modbus TCP (complete, 1945-2376 ms a read) and a Solar API
over HTTP (partial, 54 ms, and it does not disturb the Modbus side). Declaring
that as two endpoints gave two device identities, two topic trees and two sets
of aggregates for ONE physical inverter. That was built and removed on the same
evening; this is the model that replaces it.

An endpoint is now an access point, N units, and **M ordered sources**:

```yaml
endpoints:
  - id: fronius
    units: [1, 2, 3, 4]
    sources:
      - id: sunspec
        protocol: tcp
        host: 192.168.1.50
        template: fronius_sunspec_inverter
        poll_groups: { normal: { interval: 20 }, slow: { interval: 120 } }
      - id: solar_api
        protocol: http
        url: "…?Scope=Device&DeviceId=${unit_id}&DataCollection=CommonInverterData"
        template: fronius_solar_api_inverter
        poll_groups: { realtime: { interval: 5 } }
        stale_after_s: 15
```

**Identity belongs to the unit.** `fronius-u1` keeps one topic prefix, one
bucket, one tag and one history, whichever source produced a value. A source is
only how it arrived, and nothing in the routing identity names one.

**Order is precedence.** The first source offering a field owns it; a later one
fills that field only once the earlier has gone stale past its `stale_after_s`.
That makes failover automatic when a cached HTTP view freezes, without the
flapping "freshest wins" would cause. `stale_after_s: 0` never yields, which is
the right setting for a counter — one that alternated between sources would go
non-monotonic.

Nothing existing changes: a plain `connection:` is the shorthand for exactly one
source named `default`, so every config written before today is a one-source
endpoint and `dev.connection` still means the first source's transport. The
ModbusConfig build is now shared between devices and sources rather than
duplicated, so a knob added once reaches both.

This step is the schema and the expansion only. The runtime still polls the
first source; several clients writing into one store, per-field provenance, and
the UI card follow.

## 3.56.0

### 2026-09-12 — an endpoint can front an HTTP master (Solar API, phase P7)

The Fronius DataManager answers its Solar API in a **54 ms median** and its
Modbus in 1945-2376 ms, for the same data off the same box. Twenty-five HTTP
calls over live Modbus polling caused zero overruns and left Modbus latency
untouched: the web server answers from the cache the DataManager fills off its
own RS-485 side, which refreshes about every 2.6 s.

- **`${unit_id}` / `${endpoint_id}` / `${device_id}` now substitute in an
  endpoint's CONNECTION**, not only in its routing identity. An HTTP master
  addresses its units by URL rather than by a unit id inside a frame, so without
  this an endpoint could not describe one at all and four inverters needed four
  hand-written devices. A connection with no placeholders is untouched, so the
  Modbus shape is unchanged.
- **`fronius_solar_api_inverter`**, a bundled template reading ONE request per
  inverter (`GetInverterRealtimeData.cgi?Scope=Device&DeviceId=${unit_id}
  &DataCollection=CommonInverterData`): active power, frequency, AC voltage and
  current, DC voltage and current at 5 s, the energy counter at 30 s. Every
  field lands on the canonical vocabulary the Modbus side already uses.

What the Solar API cannot give, and therefore stays on Modbus: power factor,
reactive and apparent power, the SunSpec event flags, and the per-string MPPT
block. Per-phase voltage and current live in a second collection
(`3PInverterData`) and would cost a second request, so they stay on Modbus too.

Verified end to end against the production DataManager: one endpoint definition,
four units, all four online, and the plant aggregate live — 1048 W total,
49.963 Hz and 234.175 V averaged, energy summed.


### 2026-09-12 — design note P7: Solar API alongside Modbus

The Fronius migration plan (operator notes) gains phase P7. No code yet; the note records
the measurements that make the case, so the decision is not re-litigated from
memory.

The Modbus path on this DataManager is saturated and not only by us. Measured
today on the same box in the same afternoon: four inverters at 20 s delivered
17.3 transactions a minute with zero errors and zero overruns, while 10 s
delivered 15.7-17.1 with 14-16 % errors. Past roughly 26 a minute it does not
slow down gracefully, it collapses — we asked for more and got less. The old
meter collector meanwhile holds three sockets open permanently and the old
inverter collector reopens its socket every five seconds, on a device that runs
out of client slots near ten.

The same DataManager's HTTP interface answers in a median of **54 ms** (25
consecutive calls, worst 197 ms) and returns **all four inverters in one
request**, against 1945-2376 ms for a single Modbus read at that moment. Those
25 calls ran on top of live Modbus polling with zero overruns, zero errors and
unchanged Modbus latency: the web server answers from the cache the DataManager
fills off its own RS-485 side. Sampling PAC once a second for 46 s caught 18
distinct values, so that cache refreshes about every 2.6 s.

So: HTTP every 5-10 s for power, energy, frequency, per-phase voltage and
current, and status; Modbus every 20-30 s for what only it has — power factor,
reactive and apparent power, the event flags, and the MPPT strings. Fresher data
than today on what matters, with less Modbus than the configuration that has
been collapsing.

The note also records what is already built (`fronius-solar` on `protocol: http`
with a JSON-path template), the one genuinely new piece (an endpoint-level HTTP
source that fans one response out to N units), and the risks — chiefly that a
frozen cache looks identical to a healthy one over HTTP, so a staleness detector
is required.

## 3.55.0

### 2026-09-12 — a master device needs room to breathe

Our own long-lived Fronius collector waits **1.0 s after every device** and
**200 ms between register blocks**, and forces a 300 ms pause before each
inverter's read. Nothing overrides those defaults in production, so its 20 s
cycle contains at least four seconds of deliberate idle. We wrote that, and we
presumably wrote it because we had to.

MBG had no such gap: the arbiter releases and the next unit takes its turn
instantly, so four inverters hit one DataManager back-to-back with no breathing
room. That is a plausible reason we collapse above ~26 transactions a minute
while the older, slower collector does not fall over at all.

`connection.endpoint_min_gap_s` (default `0.0`, so nothing changes for anyone)
makes the endpoint arbiter hold the next caller until the gap has elapsed since
the last release. It belongs to the ACCESS POINT, not the device: when two
endpoints share one datalogger the most cautious declaration wins, so a second
endpoint cannot quietly undo the first one's breathing room. `min_gap_s` and
the accumulated `gap_waited_s` are reported in the endpoint's bus telemetry, so
what it costs is visible rather than inferred.

**What the simulation does and does not show.** Against a master that owes its
RS-485 side 0.8 s after every reply (four units, 50 registers, 5 s interval):

| gap | reads/min | per-transaction p50 |
|---|---|---|
| 0.0 s | 48.0 | 1.149 s |
| 0.2 s | 48.0 | 0.950 s |
| 0.5 s | 48.0 | 0.650 s |
| 1.0 s | 45.0 | 0.351 s |

In a pure queueing model the gap moves the wait from inside the transaction to
outside it; throughput is unchanged until the gap is large enough to throttle.
So this proves the knob works and costs nothing up to about 0.5 s — it does NOT
prove it cures the real collapse, which would require starvation to compound
(stale buffers, dropped frames). Modelling that would have been assuming the
conclusion, so the model deliberately does not. The real test is the real
datalogger, on a morning when it is not already drifting.

## 3.54.2

### 2026-09-12 — the grid meter was being read twice

Unit 240 behind the Fronius datalogger measures the grid connection, and so
does the Janitza UMG512 the gateway already polls. Sampled in the same second
the two agree on sign and magnitude (-11766 W against -12636 W, the gap being
that the Fronius reading was up to 10 s stale while the grid swung 400 W in
two), and their energy accumulators agree to the decimal (181193.922 against
181194.0 Wh imported). The Janitza reports four times a second instead of once
per ten, with a fuller set: reactive inductive/capacitive, apparent energy, the
whole power-quality side.

Reading it twice bought nothing and cost 6 transactions a minute on an access
point that collapses above roughly 26. Measured today, three ways:

| inverters / meter | demanded | achieved | errors | device-down alerts |
|---|---|---|---|---|
| 20s / 20s | 17.1 | 17.3 | 0 % | 0 |
| 10s / 20s | 28.9 | 26.2 | 0.8 % | 0 |
| 10s / 10s | 32.0 | 21.6 | 6.5 % | 11 |

Asking for more returned less: past the knee this datalogger does not saturate,
it collapses. The `fronius-meter` endpoint is now `enabled: false` — configured
and functional, simply not consuming wire — and the four inverters run at 10 s.

What is genuinely given up is per-phase energy (import/export per line), which
the Janitza template publishes only as totals today. If a consumer needs it, the
UMG512 has the registers and the answer is to select them there, not to read a
second meter over a saturated wire.

`scripts/fronius_parity.py` no longer compares unit 240 (four pairs, not five),
with the reason written where the pair used to be. `PARITY_INCLUDE_METER=1`
restores it.

## 3.54.1

### 2026-09-12 — a healthy device has a story too

The new acquisition log recorded only TROUBLE, so opening a device that is
perfectly fine — the Janitza, 52189 reads and zero errors — showed an empty
page that reads as broken rather than as healthy. Starting a poll group now
records what the work looks like: which group, how many registers, how many
requests that costs on the wire, and how often. That line is also the baseline
an operator compares against when the device later misbehaves.

Fronius meter 240 returned to a 10 s `normal` interval, restoring decision D6
of the migration plan. It is a single transaction, and this afternoon's retune
had moved it to 20 s along with the inverters for no reason. It was also the
dominant source of parity mismatches, since the reference collector samples it
twice as often on a signal that swings hard.

## 3.54.0

### 2026-09-12 — a device's acquisition log, finally addressable

Every `ModbusConnection` has always kept a timestamped ring of its own
troubles — unreachable, recovered, forced reopen, bus busy. The only reader was
the alert harvester, which fired on them and dropped them. So diagnosing a
misbehaving endpoint meant grepping container logs by hand for facts the
process already had in memory and could not be asked for. That is exactly how
this afternoon's Fronius tuning was done, and it should not have been.

- **`GET /api/devices/{id}/events`** returns the ring newest-first, with
  `?limit=` and `?level=error,warn` to narrow it to the problems. Alongside it
  comes the live per-group state — interval, last sweep, reads per sweep,
  overruns, age — because "what happened" and "what it is doing now" are the
  same question when an endpoint is struggling.
- **A Logs tab on the device page**, matching the one virtual meters already
  had: live follow, a problems-only filter, error and warning rows tinted, and
  the per-group table above the log.
- **The ring is 50 entries no longer, but 500.** A datalogger that stalls in
  bursts every few minutes buried the old ring before anyone could open the
  page.
- **Two failures that only ever reached the logger now reach the ring**: a
  failed batch, recorded with the address and register count that were asked
  for rather than a bare "something failed", and a poll group's overrun
  episode, recorded with the group, the sweep time and the interval it broke.
  Both are edge-triggered exactly like their log lines, so a group that cannot
  keep up for an hour is one entry and does not evict the reason it started.

The poller reaches the device's ring through `RegisterPoller._record`, which
swallows everything: observability must never raise into the acquisition path,
and there is a test that says so.

## 3.53.0

### 2026-09-12 — how many sockets an access point is worth is measured, not assumed

A master device fronts its units on one `host:port`, and how it behaves when
several transactions arrive at once is a property of that master which nobody
can look up. Some serialize everything internally: a production Fronius
DataManager costs ~0.4 s per read when we are its only caller and ~3 s with
five racing, and starts refusing connections near ten — there a second socket
buys nothing and spends a client slot. Others run an engine per line, and two
or three sockets cut the sweep almost proportionally. Until now the gateway
assumed the first shape for everyone.

- **`connection.max_connections`** (default `1`, range 1..8) gives an access
  point K sockets. Units are distributed sticky by unit id, so a unit always
  rides the same one and its reconnects never disturb a sibling. Transactions
  overlap **across** connections and still queue **within** each, so the
  turnstile that keeps a serializing master orderly is not given up to get
  concurrency. The default changes nothing for anyone.
- **`scripts/calibrate_endpoint.py`** answers the question against the real
  device: it probes concurrency 1..N with the real register block, reports
  reads/s, transaction p50/p95 and sweep time per level, and recommends the
  FEWEST connections that get within 10 % of the best sweep — refusing to
  recommend a level that started erroring or being refused. Read-only, writes
  nothing to the device or the config.
- **The endpoint page now shows what its wire costs**: connections in use,
  seconds per transaction (p50 and p95), reads per sweep, and the resulting
  floor — the fastest honest cadence at that shape. An interval below the floor
  is a promise the wire cannot keep, and the page says so instead of leaving
  the operator to infer it from overruns. Missed turns appear next to it.
Measured against two simulated masters with identical wire protocols and
opposite concurrency behaviour (four units, 50 registers, 0.35 s interval,
12 s runs — `scripts/calibrate_endpoint.py` recommends 1 and 4 respectively):

| `max_connections` | serializing master | parallel master |
|---|---|---|
| 1 | 40 sweeps, cadence p50 1.21 s | 40 sweeps, cadence p50 1.21 s |
| 2 | 40 sweeps, cadence p50 1.20 s | 80 sweeps, cadence p50 0.60 s |
| 4 | 40 sweeps, cadence p50 1.20 s | 137 sweeps, cadence p50 0.35 s |

Where concurrency helps it is worth 3.4x the data and the cadence you actually
configured; where it does not, the knob is inert. That is the property worth
having: it cannot make a serializing datalogger worse.

Run against the production Fronius DataManager (four inverters, the 49-register
`normal` block, while both the gateway and the reference collector were
polling), the script declined to recommend anything at all: every level, one
connection included, produced timeouts and late answers. The access point has
no spare capacity even for a probe, which is the strongest form of the same
conclusion — it stays at one connection. A calibration that refuses to answer
is worth more than one that guesses.

- **The calibration counts what a naive probe would miss.** An overloaded
  master answers late: the read times out, the connection moves on, and the
  stale reply turns up against the next transaction's id, where pymodbus drops
  it and carries on. The next read then pays for the previous one's failure and
  both look healthy. Late answers and over-timeout reads are now counted and
  disqualify the level, and a short frame is no longer taken for a read. The
  first live run reported a clean 1.2x win for two connections; with the
  counters it reported the truth.
- **Fixed: editing an endpoint erased the rest of its connection block.** The
  modal rebuilt `connection` from the three fields it shows, so timeouts, retry
  budgets and illegal-register lists written in `config.yaml` disappeared on the
  first unrelated edit. The whole block is now carried through.

## 3.52.2

### 2026-09-12 — parity-harness fixes found by running it

- **Two independent clocks are not compared.** Both systems publish
  `runtime/last_seen` and each stamps its own poll: comparing them produced a
  mismatch on every publish — 44 of 48 in the first live run — drowning the
  real signal. Seeing the leaf on both sides is still recorded in the ledger.
- **The power-factor sign flips at unity.** The raw register alternates between
  +10000 and −10000 while the inverter sits at 1.00, and both systems were
  observed doing it independently. A sign flip at |PF| ≈ 1 is the device
  talking. The tolerance band is closed at BOTH ends, because `|x| >= 0.99`
  alone would have waved through 1.0 against 100.0 — the ±100 scaling fault
  this comparison exists to catch.
- `corruption_reason` joined the accounted-for list: it only reaches the wire
  when the collector's reconciliation fires, so it was missing from the
  captured inventory and surfaced as UNACCOUNTED on the first live run.

After the fixes, a 130-second live sample read 99.62 % agreement across 65
compared leaves, zero unaccounted, with the five remaining mismatches all being
the gateway's own restart transient.

## 3.52.1

### 2026-09-12 — migration fix: a template that curates nothing prunes nothing

`--prune-uncurated` read "this template has no curated subset" as "every
selected register is stale" and emptied the device. `device_seed` seeds such a
template WHOLE, so on it every register IS curated. Caught on the live config
during the cutover — it wiped a production meter's entire selection, which the
script's own backup put straight back, and the gateway had not been restarted
onto it.

## 3.52.0

### 2026-09-12 — the cutover parity harness proves nothing is lost

The shadow phase is over, so `scripts/fronius_shadow_parity.py` becomes
`scripts/fronius_parity.py` and compares the reference collector against the
gateway instead of the gateway against itself.

- **Pairs re-pointed** to `fronius/inverter/N/` ↔ `mbg/devices/fronius-uN/` and
  `fronius/meter/240/` ↔ `mbg/devices/fronius-meter-240/`, bridging the two
  vocabularies with the legacy leaf map, identity for leaves spelled the same
  on both sides, and the derived pairs P3 built for exactly this
  (`status/text` ↔ `status`, `status/alarm` ↔ `alarm`, `status/active` ↔
  `active`). Power factor is a normal comparison now that the templates
  normalize it, and a collector `True` and a gateway `1` are the same fact.
- **A coverage ledger**, because agreement on the leaves we compare says
  nothing about the leaves we forgot. Every leaf either side publishes is
  compared, deliberately-not-carried-over WITH THE REASON, or unaccounted —
  and the cutover gate now requires the unaccounted bucket to be empty
  alongside the agreement and coverage thresholds.
- Checked against the collector's real inventory, captured off the live broker:
  62 inverter leaves and 46 meter leaves, of which 44 and 44 are compared, 18
  and 2 are dropped with a written reason, and **none are unaccounted**. The
  four temperatures are in that list because the collector published a fake
  `0.0` for registers this hardware does not implement.
- `tests/test_fronius_parity.py` pins that inventory, so a template change that
  silently stops publishing something fails at build time rather than at
  cutover — and it rejects a reason too short to be one.

## 3.51.0

### 2026-09-12 — `plants` is now `endpoints`

The concept was never PV-specific. One template + one access point + N unit ids
describes a Fronius DataManager fronting inverters, a master fronting a bank of
meters, and a master fronting temperature/humidity/PWM slaves equally well —
and the name only fit the first. Renamed while nothing consumes it yet: after
the cutover, the MQTT namespace would have had readers.

- `plants:` → `endpoints:` in config.yaml, `/api/plants` → `/api/endpoints`,
  `mbg/plants/<id>/…` → `mbg/endpoints/<id>/…`, the InfluxDB tag value
  `aggregate=plant` → `aggregate=endpoint`, and the UI page and its strings.
- **A config written by an older version keeps loading**: `plants:` is read as
  `endpoints:` and the next save writes the new key.
- The name now lines up with the machinery underneath it: the arbiter that
  serializes a shared access point and the socket that serves it are keyed by
  exactly the thing an endpoint entry describes.

## 3.50.0

### 2026-09-12 — the Fronius map is what the hardware actually answers

Read straight off a production Symo Advanced 20.0-3-M. Eleven points answer the
SunSpec not-implemented sentinel, always: the model-103 DC current and voltage,
every temperature (cabinet, heatsink, transformer, other) and both MPPT probes,
with their three scale factors. The gateway polled them and published nothing —
which is exactly why the temperatures never showed up.

- **They leave the curated set, not the map.** A Primo or a GEN24 may well
  implement them, so they stay documented and selectable; they are simply not
  seeded, so nobody polls a hole by default. The AC read is unchanged at 50
  registers (the dead points sit *inside* a contiguous block, and registers are
  free — transactions are not).
- **The MPPT block polls on its own cadence.** It sits 135 registers past the
  AC block, so it can never share a read with it (Modbus caps one read at 125):
  leaving it in the fast group made every AC sweep cost two transactions. The
  template now declares `normal` 5 s (AC: currents, voltages, power, energy,
  status), `slow` 30 s (MPPT strings) and `static` 3600 s — one fast read and
  one slow read per inverter, never more.
- Measured on the datalogger, this is what the tiering is worth: a read costs
  the same whether it asks for 2 registers or 95 (p50 2.5 s vs 1.2 s — the
  small one was, if anything, slower). Splitting the AC block into tiers would
  have cost a transaction and bought nothing; moving the block that could never
  merge anyway costs nothing and buys the cadence.
- `scripts/migrate_p3_fronius_pf_status.py` carries it into devices seeded
  earlier: it reports the uncurated registers by default and removes them with
  `--prune-uncurated` (61 registers to 50 on the live units). Removing a
  register is the operator's call; a migration must not quietly shrink what a
  device measures.

## 3.49.0

### 2026-09-12 — one master, one socket

A master device — a Fronius DataManager, a Modbus TCP/RTU gateway, an RS-485
bridge — fronts its units on ONE access point. Giving each unit its own socket
never made them independent (they still queue inside the master), and a master
that serves a handful of clients runs out of them: measured on the production
DataManager, five of the gateway's own sockets plus five probes and fresh
connections started timing out.

- **The socket belongs to the access point**, not to the unit. Devices sharing
  a `host:port` share one connection and the lock that serializes it; the last
  one to let go closes it, so stopping one inverter cannot take its three
  siblings off the master. A directly-attached serial line never shares (one
  master per line is a different rule), and `share_transport: false` restores a
  socket per unit.
- **What describes a unit stays with the unit**: its counters, latency, error
  taxonomy, reachability verdict and health are untouched. Units share a wire,
  never an identity — `tests/test_shared_transport.py` exists to keep that line
  from blurring.
- Tests gained a fixture that clears the pooled access points between cases: a
  socket pooled per `host:port` outlives the connection objects that borrow it,
  which is the point in production and cross-contamination in a test file.

## 3.48.0

### 2026-09-12 — fresher data: the gateway queues instead of racing

Measured on the production Fronius DataManager serving five units. A
50-register read costs **~0.4 s** when the gateway is its only caller. With
five of the gateway's own pollers racing each other it costs **~3 s**, the
aggregate rate falls **below one read per second**, and fresh connections
start timing out — the device serializes internally and serves a handful of
clients, so concurrency there buys nothing and costs everything.

- **Endpoint arbiter**: a FIFO turnstile per `host:port`. Every device that
  shares a gateway — a plant's units, two devices behind one bridge — takes its
  turn instead of elbowing in. FIFO on purpose: a plain lock hands the turn to
  whoever the OS wakes, and under steady contention one poller can wait a very
  long time. On by default (`serialize_endpoint`); it costs nothing when a
  device has the endpoint to itself. A missed turn skips the cycle and is
  **never** counted against the link — a busy gateway must not masquerade as a
  dead one — with one `bus_busy` event per episode.
- **Polling is fixed-rate, not fixed-delay.** The wait is `interval − sweep`,
  so a 5 s interval means a reading every 5 s rather than every 5 s plus
  however long the bus took. The slower the endpoint, the further the old
  behaviour drifted from the freshness the config promised. A group that cannot
  keep up still gets a breather (10 % of its interval), counts `overruns`, and
  says so once per episode.
- **`/api/status` reports what a sweep costs**: per poll group, `cycle_s` and
  the number of batch reads next to the interval — the two numbers an interval
  is actually chosen from.
- `scripts/bench_endpoint_arbiter.py` reproduces the whole thing against a
  simulated slow gateway, no hardware needed. Five units, 3 s interval, 30 s:

  | | reads/s | cadence | sweep |
  |---|---|---|---|
  | arbiter off | 0.83 | 8.0 s | 7.7 s |
  | arbiter on | 1.67 | 3.0 s (as configured) | 1.2 s |

## 3.47.0

### 2026-09-12 — a plant is an entity, not a grouping

Migration phase P4 of
the Fronius migration plan (operator notes). Code only —
no live config, broker or container was touched.

- **The plant has its own page.** Opened from its row in the devices list:
  status (`online` / `partial` / `offline`) and unit census, the grid of totals
  it publishes on `mbg/plants/<id>/…` with canonical labels and units, a unit
  table (health, last read, poll rate, errors — with rename and a way into each
  unit), the plant-totals toggle, the per-unit probe, and an Outputs card. Until
  now a plant was a row and a modal: four healthy unit rows said nothing about a
  plant sitting at 2/4.
- **An edit stops dropping what the form does not send.** A plant edit REPLACES
  the stored entry, so `write_locked`, `aggregates`, `http_output`, `rest_push`
  and hand-written per-unit ids/names used to vanish — a locked plant unlocked
  itself one save after the operator locked it. Routing identity (topic prefix /
  bucket / device tag) is now pinned on update, exactly as for a device.
- **A settings-only edit keeps the pollers running.** Re-materializing every
  unit on every save punched a hole in acquisition for a rename or a toggle. The
  units are rebuilt only when something they are BUILT from changed.
- **A plant is one endpoint, so its sinks are declared once**: `http_output` and
  `rest_push` join the write lock at plant level and propagate to every unit.
  Their cards now render on a plant unit's Outputs tab (they used to be hidden,
  and the backend refused them with "not a configurable device"), each saying
  the switch applies plant-wide. The orphan Power Quality tab — which rendered
  on a plant unit with no way to enable the recorder — is gone.
- **`POST /api/plants/{id}/test`** probes every unit on the shared endpoint, one
  answer each: the only way to tell "the datalogger is deaf" from "unit 3 is not
  configured on it".
- **`GET /api/status` carries `plants`**, and the InfluxDB read path resolves a
  plant id like a device id (its own aggregate series). An id that is neither a
  device nor a plant now answers 404 instead of silently reading the primary's
  bucket — a typo used to come back with somebody else's data.
- **Liveness, again**: `data_health()` answers `ok` when nothing has been polled
  YET, which is not the same as healthy. A client that has never produced a
  reading now defers to the transport flag, so a plant of unreachable units no
  longer shows three green units underneath an `offline` plant.
- `tools/e2e/plant_page_e2e.mjs` drives the whole page in a real browser
  (19 checks, green) against a throwaway instance.

## 3.46.0

### 2026-09-12 — power factor is a fraction; templates ship derived measurements

Migration phase P3 of
the Fronius migration plan (operator notes). Code only —
no live config, broker or container was touched.

- **A fixed `scale` may now accompany `scale_from`.** It divides AFTER the
  dynamic exponent, as the unit conversion the exponent cannot express. SunSpec
  reports power factor as a PERCENTAGE, so a Fronius unit published ±100 on
  `power_factor/total` while the Janitza beside it published ±1 — one canonical
  topic meaning two different things. The Fronius SunSpec maps (v2.1.0) carry
  `scale: 100` and now publish the same fraction as every other device. The
  scaling chain also rounds ONCE, at the end, with the combined decimal
  exponent: dividing after the SF rounding re-introduced exactly the float
  noise that rounding exists to kill (99.99 / 100 = 0.9998999999999999).
- **Templates can ship derived measurements.** A top-level `calculated:` block
  is seeded into every device made from the template, so a vendor's decoded
  status or an alarm flag travels WITH the device map instead of being retyped
  per unit — the fifth inverter added to a plant would otherwise speak
  differently from the first four. An entry may pin an explicit MQTT `topic`
  (a derived value usually belongs under an existing branch) and an `enum`,
  which turns the computed code into text through the same decoder real status
  registers use. No `topic` means the flat name, exactly as before: routing
  identity never shifts under an upgrade.
- **The Fronius inverter template decodes its own status**: `status/text`
  (the reference collector's wording, verbatim, so a consumer moving over sees
  the same words), `status/alarm` and `status/active` — the vendor's alarm and
  producing code sets, pinned by test.
- Saving calculated registers from the UI **preserves** `topic`, `measurement`,
  `enum` and the per-sink flags. Rebuilding each entry from a fixed field list
  silently re-routed a template-shipped measurement and turned its text back
  into a bare code.
- `scripts/migrate_p3_fronius_pf_status.py` carries both changes into devices
  already seeded (a selection is a copy taken once). Dry run by default, backs
  up before writing, idempotent, never overwrites a hand-edited scale, and
  reports — rather than silently retires — a hand-made measurement the template
  now supersedes.

## 3.45.0

### 2026-09-12 — one liveness verdict; plant counters that never walk backwards

Migration phases P1 and P2 of
the Fronius migration plan (operator notes). Code only —
no live config, broker or container was touched.

- **ONE liveness verdict** (`device_registry.client_is_live`): a device is alive
  when its acquisition pipeline is PRODUCING, not when a socket happens to be
  open. `client.connected` clears only on an explicit disconnect or the wedge
  backstop, so a datalogger that went dark overnight kept reporting "online" to
  Home Assistant, to MQTT and to the alert log while its data froze.
  `data_health()` already owned the freshness verdict; it now drives
  `availability`, `runtime/status`, the `dev:<id>` alert transition and the
  plant's unit census alike (`degraded` counts as alive — slow, not gone).
  `/api/plants` units gain `health` next to `connected`.
- **`runtime/read_errors`** joins `runtime/status` and `runtime/last_seen`;
  a `None` component leaves its topic untouched instead of publishing empty.
- **`forced_reopen` is edge-triggered**: the backstop still reopens a wedged
  link on every run of failures, but the EVENT is one per outage, re-armed by
  the first successful read. A sleeping endpoint no longer rotates the 50-entry
  event ring in minutes and buries what matters.
- **Plant counters use last-known values** and publish only when EVERY expected
  unit has one. Freshness-gating a lifetime counter made the plant total jump
  BACKWARDS at dusk (~178 MWh → 113 MWh as three of four inverters went dark),
  poisoning every `increase()` downstream. An incomplete sum is a lie, so the
  leaf is withheld and the retained topic keeps the last COMPLETE total.
- **Plant power factor is derived**, `Σ active / Σ apparent`, bounded to ±1 —
  averaging ratios weighted a 1 kW inverter like a 20 kW one. `power_factor_l*`
  is no longer aggregated. (Until phase P3 normalizes the Fronius templates, a
  UNIT's power factor is still the raw SunSpec ±100 while the plant's is a true
  fraction — do not compare the two topics.)
- **The census always publishes**: `status` / `units_online` / `units_total` go
  out on every cycle, including the one where nothing is fresh — precisely what
  a consumer needs at nightfall. `units_total` now counts the units EXPECTED to
  contribute (the enabled ones), so a disabled unit can neither hold the plant's
  counters hostage nor make `online` unreachable.
- **Plant InfluxDB**: the aggregate's bucket resolves its placeholders to the
  plant (no more literal `fronius_${unit_id}` on the wire), and writes honour
  the same change-detection contract as every other sink — a plant standing
  still overnight no longer writes 8 640 identical points per field.
- Fixed a test stub whose `get_stats()` answered `False`, blowing up whichever
  5-second alert-harvester tick happened to land inside that test (an
  intermittent "event harvest error" with no bug behind it).

## 3.44.0

### 2026-09-11 — plants publish their own output; unit workspace unified

- **Plant aggregates**: a plant is a real entity, so it publishes its own
  data — sums (powers, currents, energies) and averages (voltages,
  frequency, power factor, temperatures) of its units' fresh values, on
  `mbg/plants/<id>/<canonical topic>` plus `units_online`/`units_total`,
  and into InfluxDB under the SAME canonical measurements tagged
  `device=<plant_id>, aggregate=plant`. Freshness-aware: a stalled unit
  drops out instead of freezing the total. Opt out with
  `aggregates: false` on the plants: entry. The devices list shows the
  live plant total (Σ kW) on the group row.
- **Unit workspace unified**: a plant unit's Edit/Outputs tabs are now
  the SAME layout as every other device — plant-owned fields (connection,
  template, routing, sink toggles) render locked with an "Edit plant"
  banner instead of a special panel; per-unit things (measurement
  selection, poll intervals, write-protection at plant level) stay
  editable in place. Plant dialog gains MQTT/InfluxDB/HA-discovery
  toggles.

### 2026-09-11 (evening) — device runtime heartbeat, plant status, migration plan

- **Device runtime heartbeat**: every device publishes retained
  `runtime/status` (`online`/`offline`) and `runtime/last_seen` (ISO
  timestamp of the last successful read) next to `availability`, change-only
  — the long-lived collector leaf names, so liveness watchers keep working
  on the new namespace.
- **Plant status**: `mbg/plants/<id>/status` = `online` (all units fresh) /
  `partial` / `offline`, MQTT-only (text never reaches InfluxDB).
- **Migration plan recorded**: the Fronius migration plan (operator notes)
  — verified state, findings (liveness verdict, non-monotonic plant energy,
  PF units, missing collector leaves, UI parity gaps) and the phased plan
  for running MBG in parallel with the legacy Fronius collector on its own
  `mbg/devices/*` + `mbg/plants/*` namespace (no compat aliases).

## 3.43.0

### 2026-09-11 — MQTT namespace + plant-grouped devices page

- **Namespace convention**: device values live under `mbg/devices/<id>/…`
  (`mbg/vmeter/<id>/…` reserved for virtual-meter MQTT publishing).
  `default_topic_pattern` seeds new devices accordingly; pre-existing
  devices keep their persisted prefixes (routing identity is fixed).
- **Devices page IA**: a plant's units now nest UNDER their plant as an
  expandable group (chevron, unit census `N units`, `X/N online`,
  plant edit/delete on the group row; expansion state persists). The
  separate Plants card is gone — one list, reality-shaped.
- Migration decision recorded: at the read cutover, consumers move to
  the canonical topics (no long-lived legacy alias layer); the
  compat_aliases stay a migration bridge only.

## 3.42.0

### 2026-09-11 — Fronius plants speak canonical (same output as every meter)

Operator call: no reinvented wheels — a plant's output must look exactly
like the Janitza reference. The canonical dictionary is extended with the
PV/inverter domain (dc/*, mppt/N/*, temperature/*, status/*,
energy/active/generated, diagnostic/manufacturer+model) and the Fronius
SunSpec templates (v2.0.0) now use canonical register names throughout:
topics, InfluxDB measurements and field names derive from the dictionary,
so meters/<unit>/power/active/total, measurement `power_active`, field
`power_active_total` — identical shape to every other MBG device.

The legacy SunSpec-collector tree (fronius/inverter/N/W …) is now what it
always should have been: a COMPATIBILITY LAYER, expressed as
`mqtt.compat_aliases` built from the emitted
scripts/fronius_legacy_leaves.json (canonical topic → collector leaf,
verified register-for-register in tests). During the shadow phase the
aliases feed mbg/fronius/…; at cutover the same map re-targets
fronius/… and no consumer changes.

The canonical-naming lint now skips unrouted plumbing registers (SunSpec
scale factors publish nowhere, so naming them canonically buys nothing).

## 3.41.0

### 2026-09-11 — writes foundation: capability first, guards opt-in (F3a)

The write trust model is inverted: the product no longer decides what a
user may write — the USER does, and every restriction they declare buys
them something back.

- **Raw writes (L0)**: any register on any Modbus device can be written,
  even undeclared in the template, by passing `unguarded: true` — the
  explicit statement that no envelope exists. The master arming switch,
  per-device lock, authentication, rate limit and audit still apply:
  safety by configuration, not prohibition.
- **Guards are opt-in (L1)**: `write_min`/`write_max` are no longer
  required on writable registers; new `write_allowed` (exact-value set)
  guard. Declared guards enforce on every write and drive the write
  dialog (bounds shown and pre-checked, allowed sets, unguarded
  acknowledgement checkbox).
- **Per-device write lock**: the primary's hardcoded read-only became
  `security.primary_write_locked` (default true — behavior preserved);
  every other device gets `write_locked` (devices[]/plants entry,
  default unlocked) with a Write-protection card in the Outputs tab
  and an audited toggle endpoint. Plant units lock at plant level.
- New `GET /api/devices/{id}/write-info/{rtype}/{address}` feeds the
  dialog: declared? guards? lock? — before anything touches the bus.

## 3.40.0

### 2026-09-11 — SunSpec dynamic scale factors + plants

Two foundation features for SunSpec fleets (inverters behind a
datalogger — Fronius today, Deye/Huawei tomorrow):

**`scale_from` (dynamic scale factors).** A register can reference a
sibling `*_SF` register whose raw value is a signed base-10 exponent:
engineering = raw × 10^SF. The exponent is read live per batch (the SF
conventionally sits at a higher address than its dependents, so the
poller prescans it before decoding) and bridged across batches/cycles
with the last good value. No valid SF → the value reads as MISSING —
a wrongly-scaled reading is worse than no reading. `scale` and
`scale_from` are mutually exclusive (template validation enforces it,
including dangling referents). Verified against live hardware: a raw
model-103 frame from each of 4 Fronius Symo units decodes identically
to the dedicated SunSpec collector on every field (known delta:
Fronius' out-of-spec power-factor scaling, handled at template level).

**`plants:` (one template × N unit ids behind one endpoint).** A plant
materializes N ordinary devices from one template + one connection +
a list of unit ids — each with its OWN socket (unit-switching on a
shared socket corrupts some gateway buffers, and units must fail
independently). `${unit_id}`/`${plant_id}`/`${device_id}` substitute
per unit in topic prefix, bucket, device tag and name. Units seed
their register selection from the template at boot and are managed
THROUGH the plant (device CRUD refuses them). New API:
`GET/POST /api/plants`, `GET/PUT/DELETE /api/plants/{id}` with
aggregated unit availability; new Plants card + Add Plant dialog in
the Devices tab. Config reference documents both features.

## 3.39.1

### 2026-09-11 — virtual meters: idle-connection reaping (live-peer leak)

Production finding after 15 days of uptime: the fronius_ts vmeter had
accumulated 4 connections from the SAME live host (the Venus/Ekrano
network scan opens sockets to :502 and never closes them — one more after
every host-side incident, ages up to 212 h). TCP keepalive can't help: it
only catches DEAD peers, and a live kernel answers probes forever for a
socket its application abandoned.

New application-level reaper on the existing 10 s supervisor sweep: reads
`TCP_INFO.tcpi_last_data_recv` per client socket (kernel-side idle time —
no request attribution needed) and closes connections silent for
`transport.idle_timeout_s` (default 300; 0 disables; Linux-only, other
platforms keep keepalive alone). Active consumers poll every 1-2 s and
never approach the threshold. Close is marshalled onto the server's own
event loop; every reap is a stats event (`idle_reap`).

## 3.39.0

### 2026-08-28 — dedicated PQ history bucket (long retention)

PQ history is small but forensically precious — grid disputes run on
months, while a device's telemetry bucket typically expires in weeks.
New optional `pq_recorder.bucket`: routes `pq_events`/`pq_counters`/
`pq_waveforms` (and the API reads + the read-through archive) into a
dedicated bucket, auto-created with infinite retention if missing.
Default unchanged (the device's normal bucket).

## 3.38.2

### 2026-08-28 — CRITICAL: reject foreign-window waveform data

Live finding on the UMG512: the meter's `mk_hww.html` serves **only its
newest capture window** — a request for any older `_hww_nr` answers with
the newest window's samples in the same JSON shape (wrong timestamps, no
error). The read-through fallback and the recorder's archive path
happily stored those as the requested event's waveform (all 31 backfilled
traces from the 2026-08-27 forensics were the same newest window,
mislabeled — since purged).

- `fetch_waveform_live` and `_archive_waveforms` now validate every
  sample against the requested window (`window-1 .. window+120 s`) and
  drop foreign data — an unfetchable old window yields an honest empty
  result instead of a wrong chart.
- Docs: operational note on the newest-window-only limitation + the
  recommendation to keep `poll_s` short (60 s) so a new event's trace is
  archived before the next event displaces it.

## 3.38.1

### 2026-08-27 — waveform fetch: 60 s timeout + one retry

The meter reconstructs a trace from its recording memory on demand —
older windows can take tens of seconds and a busy meter occasionally
times out once (observed live: same window, first call 3 s, second call
>30 s). `fetch_waveform_live` and the recorder's archive path now use a
60 s timeout with a single retry, so clicking an older event reliably
completes instead of surfacing a load error.

## 3.38.0

### 2026-08-27 — PQ waveforms: read-through to the meter + page polish

- **Waveform read-through fallback**: `GET /api/pq/waveform` now falls
  back to fetching the trace live from the meter when nothing is archived
  (ring events that predate the recorder being enabled — the exact state
  every fresh install starts in), and archives it in the same pass so the
  next view is served from InfluxDB. Response carries `source: "device"`
  when the fallback ran. Module helpers `fetch_json` /
  `fetch_waveform_live` / `device_base_url` shared by recorder and route.
- **Power Quality page redesign**: events grouped by day with a severity
  dot (outage red / excursion amber / RVC teal); event detail header with
  cause badges + duration/min/max/avg/trigger-bound; explicit
  loading/empty/error overlays on the chart; newest event auto-selected on
  open so the pane is never blank; tabular-numeric timestamps; the
  "fetched live from the meter" source note.
- **Fix**: after `POST /api/pq/config`, `/api/devices` kept serving the
  stale `pq_recorder` block — `set_pq_recorder` rebuilds `config.devices`
  with new objects while the registry kept the old instance. The route now
  swaps it via `registry.replace()` (same idiom as the rest-push handler).
- **E2E**: `tools/e2e/pq_e2e.mjs` — Playwright suite covering the whole
  feature in a real browser (19 checks: login, template gating, event
  list, waveform incl. live read-through, Outputs card, config
  round-trip, tab hidden on non-Jasic devices, zero console errors).

## 3.37.1

### 2026-08-27 — PQ tab: capability declared in the template + gating fix

- **Fix**: the Power Quality tab appeared (disabled) on EVERY device and
  stayed dead on the Janitza too — `_deviceDetailHtml` gates on the
  workspace's trimmed `data` object, which never carried `pq_supported`.
  The flag is now copied into `data`, and the tab is **hidden entirely**
  on devices without the capability instead of rendered disabled.
- **The capability now lives in the device template** (the proper source
  of truth): top-level `pq_recorder: "jasic"` on `device_template` —
  declared in the bundled `janitza_umg512_pro`, round-trips through
  template export, and lets community templates for other Jasic-family
  meters enable the feature without code changes. Resolution:
  `template_supports_pq(template, template_id)` (template field first,
  legacy id-set fallback for templates that predate the field) — used by
  `/api/devices`, `/api/pq/*` and the recorder manager.

## 3.37.0

### 2026-08-27 — PQ recorder: UI config + alert integration

Phase 2 follow-up of the PQ recorder (3.36.0): the feature is now fully
operable from the UI and wired into the alert channels.

- **Outputs tab → "PQ event recorder" card** (Jasic-family devices only):
  enable toggle, poll interval, waveform archiving, base-URL override —
  saves via `POST /api/pq/config` and live-restarts the poller. Live
  status line (running / last poll / lifetime counters / last error) from
  `/api/pq/status`.
- **Alerts**: every NEW PQ event also fires the AlertManager
  (`alert_severity_for`: outage → critical, voltage/current/frequency
  excursion → warning, bare rapid-voltage-change → info; per-device key
  `pq_<id>` so the manager's min-interval throttles event bursts into one
  notification on the MQTT `<prefix>/alert` topic + webhook).
- `/api/devices` entries now carry the full `pq_recorder` config block
  (for the card) alongside `pq_supported`.
- EN 50160 weekly-verdict scraping was considered and **descoped**: the
  meter exposes no computed verdict registers — its own EN50160 page
  derives the indices client-side from FFT registers. A compliance
  verdict belongs in downstream analytics over the now-archived data.

## 3.36.0

### 2026-08-27 — PQ event recorder (Janitza/Jasic)

New opt-in feature: per-device acquisition of the on-device power-quality
event recorder on Janitza UMG-series meters (Jasic web firmware — UMG
604/605/508/511/512). Born from a real forensics need: after a morning of
grid outages the UMG512's 32-entry event ring had already wrapped, and the
Modbus map only exposes lifetime counters — the records themselves are only
served by the meter's unauthenticated web endpoints.

- **`multibus/pq_recorder.py`** — per-device poller (`pq_recorder:` config
  block, primary flat section or `devices[]` entry): reads
  `/lib/events/getevt.html` + `json.do` counters, decodes the 64-bit reason
  bitmask (one nibble per cause, one bit per channel — validated against the
  firmware's own `events.js`), and archives idempotently to InfluxDB:
  `pq_events` (per cause+channel, timestamped at event start),
  `pq_counters`, and `pq_waveforms` — the ~50 s half-wave-RMS traces
  (10 ms steps) of the channels implicated in each NEW event, fetched via
  `hww.html`/`mk_hww.html` before the device's own few-day retention drops
  them. New events also go to MQTT (`<prefix>/pq/event`, retained) and the
  gateway event log. New-event detection via a persisted high-water mark;
  the first sync archives the ring without announcing it.
- **API** (`multibus/routes/pq.py`): `GET /api/pq/status`,
  `GET /api/pq/events`, `GET /api/pq/waveform`, `POST /api/pq/config`
  (persists via the new `Config.set_pq_recorder` and live-restarts the
  poller).
- **UI**: device workspace → **Power Quality** tab (gated on a Jasic-family
  template + InfluxDB output): archived event list with decoded causes,
  click-through waveform chart (reuses the shared canvas renderer),
  lifetime counters.
- **Publisher plumbing**: public `InfluxDBPublisher.write_point()` (custom
  points ride the same connected-or-buffered delivery as register data) +
  `query_pq_events`/`query_pq_waveform`; public
  `MQTTPublisher.publish_topic()` for full-topic feature publishes.
- Docs: `docs/pq-recorder.md`, config-reference + API tables. Tests:
  `tests/test_pq_recorder.py` (decode table, waveform channel selection,
  first-sync/new-event/high-water semantics).

## 3.35.10

### 2026-08-18 — end-to-end review pass (pre-ESPHome-test, pre-public)

Full-system sweep: live health (30 h of logs, sinks, real consumers),
complete reconciliation of every audit backlog, code sweep (one TODO in
the whole tree — the intentional generated-YAML hint), i18n parity
(1062 = 1062 keys), and a live rehearsal of the ESPHome Builder pipeline
(template → generate → secrets → dashboard save → validate over the WS
stream on a throwaway ESPHome 2026.5.3: "Configuration is valid!", exit 0).

- **WS ping-after-close no longer logs ERROR** — the keepalive ping raced
  client disconnects (~3/h of noise, the only error class in 30 h of
  production logs). The handler now checks the socket state before the
  ping and treats the ASGI close race as a debug-level disconnect.
- **Bounded container logs in the bundled compose** (perf audit C5): a
  shared `x-logging` anchor (json-file, 10 MB × 3) on all 7 services — an
  appliance host can no longer fill its disk with container logs.
- **Disaster-recovery runbook** added to MANUAL §15 (EN+RO): clone →
  compose up → import ZIP → `restart_required` nuance with >1 device →
  re-check, plus the `esphome-config` volume note.
- Audit bookkeeping: two stale "remaining" lists corrected (.audit) — the
  datapath audit line still advertised 15 open findings against a file
  where all 36 are closed.

## 3.35.9

### 2026-08-17 — clean-clone walkthrough (go-public audit item) + fixes

Followed the README literally on a fresh clone, as a stranger would:
`git clone → cp .env.example .env → docker compose up -d` (full bundled
stack), first-run credentials from the log, login, wizard test-connection,
first device (EM24-shaped sim), first virtual meter, MQTT/HA discovery
flowing, vmeter serving over Modbus TCP, and the documented Docker test
path (`Dockerfile.test` → 907 passed). Three real gaps found and fixed:

- **Bundled InfluxDB/Grafana host ports were hardcoded** (8086/3000) — the
  exact audience of the bundled stack (people already running one) hit a
  bind failure with no knob. New `INFLUXDB_HOST_PORT` / `GRAFANA_HOST_PORT`
  in compose + `.env.example`.
- **The `:502` mapping had no knob either** — now
  `MODBUS_502_HOST_PORT` remaps the host side instead of editing the file.
  (Docker note from the walkthrough: one port collision in an `up -d`
  batch can leave OTHER containers half-created — running but with no
  networks. `docker compose down && up -d` after fixing the port is the
  clean recovery.)
- **Loadtest sim served int32 word-swapped** (high-word-first) relative to
  the EM24 wire convention (`Reg_s32l`, low-word-first) that the
  `carlo_gavazzi_em24` template decodes. The decoded chain
  (store → MQTT → vmeter) carried garbage that LOOKED consistent to an
  equally-swapped test reader — caught because MQTT showed 15 MV. Sim now
  writes low-word-first; capacity §R metrics (rates/latencies/footprints)
  are unaffected, values were never asserted on.

## 3.35.8

### 2026-08-17 — str(e) review (go-public audit item)

Systematic sweep of every place raw exception text reaches an API client
(~40 sites classified). The contract now enforced:

- **Broad `except Exception` → 500 handlers return a generic detail**
  (`internal error (<ClassName>) — see the server log`) and log the full
  traceback server-side. Fixed: `/api/config/apply`, reload-registers,
  the modbus/mqtt/influx config-update routes, the language-pack loader
  and the selected-registers save path — an OSError there used to echo
  container filesystem paths to the client.
- **Deliberate validation errors keep passing through verbatim** — our own
  `ValueError` messages (422/400) are the operator's fix-it text; the
  probe/test endpoints (`/api/devices/test`, MQTT/TLS probes, register
  probe) stay fully detailed by design. Regression-tested both directions
  (`tests/test_error_disclosure.py`).
- **Internal service URLs are redacted in error strings**: the serial
  bridge "unreachable" diagnostic and all three ESPHome dashboard error
  paths now run their URL through `redact_url` (userinfo/secret query
  stripped, host kept for diagnosis) — a credentialed
  `SERIAL_BRIDGE_URL`/ESPHome URL can no longer echo its password.
- Reviewed the `except: pass` inventory: the remaining silent catches are
  typed, best-effort persistence paths (audit/event-log writes) —
  deliberate, left as-is.

## 3.35.7

### 2026-08-16 — runtime paths anchored to the config directory

Closes the dev-mode wart noted in 3.35.6: every runtime file now derives
from `config_path.parent`, so `python main.py -c /elsewhere/config.yaml`
is fully self-contained instead of spilling into `./config` of whatever
CWD it was launched from. In the container nothing changes (CWD=/app,
config dir `/app/config` — resulting paths are byte-identical).

- `create_api` passes the config dir to **EventLog** (`events.jsonl`) and
  **TemplateRegistry** (`device_templates/`); main.py does the same for
  its boot-path TemplateRegistry.
- **InfluxDBPublisher** gains `buffer_dir` — the replay-buffer snapshot
  (`influx_buffer.jsonl`) now really lives "next to config.yaml" as its
  comment always claimed; `INFLUX_BUFFER_PATH` still overrides.
- **VirtualMeterManager** gets `virtual_meters.yaml` + `templates/` from
  the config dir (a `-c` instance no longer reads/persists vmeters in the
  repo checkout).
- **TLS fallback paths** (`certs/ui.crt|key`) follow the config dir.
- Signature defaults keep the old CWD-relative values for back-compat
  (standalone tools, tests that construct pieces directly).
- Tests: the two suites that built a bare `Config()` through `create_api`
  (write-guard, corrected-field) now anchor it in a temp dir — the test
  suite itself no longer writes `config/audit.jsonl` into the checkout.
  Two full randomized runs leave `config/` untouched.

Verified live-style: an instance launched from the repo CWD with `-c` to a
scratch dir wrote `events/audit/influx_buffer/virtual_meters` beside that
config.yaml and nothing into the repo.

## 3.35.6

### 2026-08-16 — Monitor empty-state placeholder, layout-aware and wrapped

The last mobile quirk from the 3.35.5 sweep:

- **The empty-chart hint no longer clips on phones** — the canvas text now
  word-wraps to the chart width instead of drawing one long line.
- **Direction follows the layout**: below 1024 px the value list sits
  *under* the chart (the CSS flips the order), so both the canvas hint and
  the "Getting started" banner now say "the list below" there; wide
  touch/mouse layouts keep the "on the left" copy. New i18n keys
  `monitor.hintNarrow` / `monitor.emptyHintNarrow` (EN+RO); the old touch
  banner copy said "the list above", which was wrong everywhere.

Known dev-mode wart (noted, not fixed here): several runtime paths
(`config/influx_buffer.jsonl`, `config/audit.jsonl`, `config/events.jsonl`,
snapshots) are CWD-relative, so an instance launched with `-c` pointing at
another directory spills them into `./config` — harmless in the container
(CWD=/app) but it polluted the repo checkout and briefly flaked the test
suite during a local demo run.

## 3.35.5

### 2026-08-16 — mobile polish (post-deploy verification pass)

Full mobile sweep (390×844, Playwright) across all 9 pages on a demo
instance: no page-level horizontal scroll anywhere; wide tables scroll in
their own containers. Two real quirks found and fixed:

- **Login overlay said "Modbus Gateway"** — the overlay renders before the
  language pack loads, so the pre-rebrand hardcoded fallback showed on
  every cold login. Fallback updated to "Multi-Bus Gateway".
- **History toolbar crushed its selects on phones** (device select showed
  ~2 characters). The chart toolbar now wraps below 1024 px and each
  select keeps a readable minimum width.

## 3.35.4

### 2026-08-16 — capacity campaign re-run on the current version

The 2026-08-01 load campaign (measured on v3.4.1) was re-validated on
v3.35.3 — the staleness notice on the capacity report is gone.

- **Harness modernized** for the current codebase: `seed_via_api.py` sends
  the explicit device `id` the API now requires and clones the vmeter
  template per instance (one-instance-per-template rule), binding each
  vmeter to a distinct seeded device; the loadtest compose seeds an
  auth-off config on first boot (first-run provisioning would 401 the
  seeder), builds the sim from `loadtest/` (root `.dockerignore` excludes
  it from the main context), and the sim pins pymodbus 3.15.
- **Results (§R in `loadtest/RESULTS.md`): no regression.** Composed ramp
  to 51 devices + 12 vmeters (MQTT ON) at 9.5% CPU / 111 MiB; 200-client
  swarm 790 reads/s, 0 errors, p99 15.8 ms; 30-min soak with 50,827 flap
  reconnects, RAM flat, 12/12 vmeters fresh in all 88 samples; fail-safe
  verified end-to-end with socket-refused proof and **stale-recovery
  improved to 2–3 s** (was ~6 s on 3.4.1).
- `loadtest/CAPACITY-REPORT.md` refreshed (v3.35.3 header, re-validation
  summary, template-shaped cost coefficients, MQTT gap closed);
  `docs/reliability.md` now cites the measured fail-safe proof.

## 3.35.3

### 2026-08-16 — two quirks caught by the screenshot session, fixed

Both surfaced while building the demo environment for the UI-guide
re-shoot — small, real, and now regression-tested:

- **Explicit UI fields win over `ui_config`** — the register save path
  spread `**ui_config` LAST, so its stale round-tripped copy of
  `show_on_dashboard`/`widget` silently overrode the value the caller
  actually set: hiding a dashboard card kept reverting on every save.
  Extras still round-trip; the explicit fields now always win.
- **Pure-Modbus discovery accepts loopback** — the scan/sweep/SunSpec
  guards rejected `127.0.0.1`, blocking legitimate commissioning against
  local simulators and, notably, probing the gateway's **own virtual
  meters** (127.0.0.1:1502) as a self-test. A Modbus frame to a local
  port cannot exploit an HTTP service, so loopback is now allowed there —
  while every HTTP-fetch guard (HTTP devices, Fronius Solar-API
  discovery) still rejects it: over HTTP, loopback is SSRF into the
  gateway's own API and neighboring local services.

## 3.35.2

### 2026-08-16 — the last unverified docs, verified (and one real role-gate fix)

Three independent verification agents covered the documents no prior pass
had touched systematically. Route surface: **all 142 routes documented,
zero ghosts**. What they caught:

- **Operator role gate (CODE fix)** — the documented contract granted the
  operator the fire-once TEST actions, but the segment matcher missed
  three shapes: the ad-hoc `POST /api/devices/test` probe (commissioning,
  4 segments) and the `rest-push/test` / `calculated/test` actions (6
  segments) were de-facto admin-only. The matcher now allows exactly
  those, nothing else at those depths; regression test added.
- **virtual-meter-spec.md** substantially corrected: pinned cumulative
  counters (excluded from device_fallback, frozen in EVERY policy — the
  spec claimed uniform on_stale degradation), legacy is a per-row
  fail-closed watchdog with the E1 unresolved-row withhold (not a "single
  watchdog, gaps keep last words"), the 4-register pad above the map top,
  the `fail` exception code pinned (2, same as an unmapped probe), the
  legacy quality-block caveats (count words read 0), plus previously
  unwritten wire behavior: all-stale ⇒ socket closed, write/FC1/FC2
  refusal, the freshness bound cascade + monotonic clock, the full
  sentinel-word table (incl. sm16/sm32 all-ones), sum semantics, the
  HTTP/JSON view contract, and port range/uniqueness.
- **API.md**: query `corrected` documented (single + batch + example),
  ui-security session re-issue, the logout exemption (viewer, not
  operator¹), builder routes that answer without ESPHome, `port=` on the
  builder WS, `measurement=` on /api/history, `GET /` serves the login
  shell.
- **architecture.md**: sessions persist (was "in-memory"), 7-day TTL (was
  12h), 120 min/200k buffer (was 10/50k), first-run login exception to
  "off by default", the true store entry shape (mono/interval), the
  correct decode stage order, apply_corrections as the one pipeline, the
  bound-cascade tiers + 300 s cap, self-heal scope, ungated alert kinds.
- **alerts-webhooks.md**: the three ungated alert conditions; no-redirects
  applies to every webhook POST. **csv-import.md**: sm16/sm32 types, the
  Wh unit contract, real alias lists, the example now matches the shipped
  download, YAML-only decode options stated. **upgrade-guide.md**: the UI
  path is Backup & Restore → Snapshots & Rollback. loadtest/README
  verified clean.

## 3.35.1

### 2026-08-16 — docs-vs-compose verification pass (independent re-check)

A fresh verification agent re-read every deployment claim against the
final compose. Nine real mismatches fixed:

- `up -d multi-bus-gateway` now starts EXACTLY the gateway — the
  `depends_on: mosquitto` silently dragged a second broker (and its host
  ports) into the overlay scenario; removed (the boot network-probe
  handles ordering).
- `SERIAL_BRIDGE_URL` was documented as settable but never passed to the
  container — now wired through compose + `.env.example`.
- config-reference: influx `org` default is `multibus`, buffer defaults
  are 120 min / 200,000 (were 12× stale), plus a new **compose-stack
  variables** table (broker/explorer ports, Influx first-boot vars,
  Grafana login, `PV_STACK_NETWORK`, `BRIDGE_EXCLUDE`).
- rtu-serial: the portmap lives in the `serial-bridge-data` volume, not a
  repo path; architecture.md's process model now describes the bundled
  stack; MANUAL §1 no longer implies you must supply a broker/Influx;
  README project trees list `mosquitto/config/` and `serial-bridge/`;
  legacy `janitza-*` container names → `mbg-*`; `MQTT_BROKER_PORT`
  disambiguated from the gateway's `MQTT_PORT` override; `docker run`
  notes it ships no broker.
- New §16 note (both manuals): the bundled stack's own doors — anonymous
  broker default + credential recipe, Explorer, Influx, Grafana login —
  and what to lock down beyond a trusted LAN.

## 3.35.0

### 2026-08-16 — the complete stack out of the box + the documentation catches up

**Deploy: one command, everything included.** `docker compose up -d` now
brings up the COMPLETE solution — gateway + **bundled Mosquitto broker**
(the gateway's default broker host is `mosquitto`, so publishing works
from the first boot) + **MQTT Explorer** on :4000 (see the data flowing) +
InfluxDB (self-configured on first boot, org/bucket `multibus`) + Grafana
+ ESPHome. Nothing external to install; a user testing the product gets a
working pipeline end-to-end. Want less? `docker compose up -d
multi-bus-gateway mosquitto`. Prefer your own broker/Influx? Repoint from
the UI — the bundled ones are ordinary containers. The created network
carries the ecosystem name (`pv-stack-network`, overridable), so later
services join it by name; the `docker-compose.pv-stack.yml` overlay
remains for joining an EXISTING stack (start only the gateway services).
The `rtu-bridge` profile stays the one opt-in (it needs `/dev`). Broker
config ships in-repo (`mosquitto/config/`) with a two-line recipe for
adding credentials; `.env.example` seeds working (change-me) Influx and
Grafana credentials.

**Documentation: complete-coverage pass to 3.3x.** Driven by two full
inventories (feature-gap vs the four main docs; a code-level catalog of
every defensive mechanism):

- **New page: [`docs/reliability.md`](docs/reliability.md)** — the entire
  fail-safety catalog in one place: wire→value integrity, link
  robustness, virtual-meter fail-safety, MQTT/InfluxDB delivery
  guarantees, config safety, and every security enforcement point, each
  with what it protects against and where it lives. Linked from the
  READMEs, both manuals and SECURITY.md.
- **SECURITY.md** gains the 7-layer security-model summary (first-run
  login, roles/passkeys/sessions, API key incl. the WS subprotocol,
  allowlist, the hardware-write gating chain, browser and process
  hardening); the stale "change default credentials" advice is gone.
- **Both manuals** (EN + RO, mirrored): the unit contract (§6.1), the
  transport-uniform decode pipeline with the symmetric monotonic filter
  (§6.2), retained availability + retained-command guard + HA
  number/select + compat aliases (§8), the true Influx buffer numbers
  (120 min / 200k, data-relative) + auth detection + backfill
  schema-from-selection (§9), unresolved-row withhold + per-row bounds +
  pinned counters (§11), link-verdict reachability + the query `corrected`
  field (§13), offset-on-write (§14), the full self-heal scope (§15), and
  §16 rewritten around sessions re-issue, WS API key, CSRF and browser
  hardening; §2 describes the complete stack.
- **READMEs** (RO + EN brought to parity): complete-stack quick start,
  Dockerfile.test test command, 140+ endpoints, missing doc links, HA
  write entities, enum/unit-contract feature bullets, rtu-bridge profile.
- Defaults aligned with the bundled stack: `mqtt.broker: mosquitto`,
  `influxdb.url: http://influxdb:8086`, org/bucket `multibus`
  (config.example + config-reference updated; existing configs are
  explicit and unaffected).

## 3.34.3

### 2026-08-15 — the canonical unit is visible where scales are set

The canonical dictionary always carried a unit per field (the API exposed
it), but the template editor never showed it — so nothing warned when a
kWh row sat under an energy_* name that promises Wh, which is exactly how
the Fronius 65A shipped mislabeled. The editor's Unit cell now:

- shows the canonical unit as a tooltip whenever the row's name is
  canonical ("canonical unit is Wh");
- flags AMBER on a mismatch, live while typing, with the fix spelled out
  (adjust the scale to deliver the canonical unit, or rename the row) —
  the same affordance names already had.

Server-side the save-time warning (3.30.0) remains the hard backstop;
this puts the contract in front of the person typing the scale.

## 3.34.2

### 2026-08-15 — modal stacking + wide template editor (UI); Fronius 65A unit settled empirically

- **Fronius 65A energy unit: kWh×10, settled by measurement** — the day's
  two magnitude-based conclusions were BOTH wrong (first "kWh" looked
  impossible on the assumption the meter was days old; then "Wh" looked
  right until the owner noted the meter is an old unit re-wired — its big
  lifetime index is legitimate). The decisive test: 12.4 minutes at
  ~±300 W moved both energy counters by ZERO ticks — impossible for a Wh
  counter (tens of units expected), exactly right for kWh at 0.1
  resolution. The catalog template and the live selection now convert
  kWh×10 raw to canonical Wh via scale 0.01; the template description
  records the method. Lesson encoded: for counter units, magnitude
  arguments are not evidence — a rate test is.

- **Nested modals stack by open order** — every modal shared z-index 1000,
  so which of two OPEN modals painted on top was DOM order: the enum
  "Decode states" builder (declared early in index.html) rendered BEHIND
  the template editor that opened it. openModal now assigns an
  incrementing z-index (reset on close), so the latest-opened dialog
  always wins; closing a nested modal no longer unlocks the body scroll
  while its parent is still open.
- **Template editor fits without horizontal scroll on desktop** — the
  15-column register grid was capped at 1120px and scrolled sideways.
  Now min(1560px, 96vw) with tighter cell padding, shrinkable text cells
  and explicit select widths (FC no longer truncates). Verified with
  Playwright at 1536×864 and 1440×900 across three CSS density variants
  (scrollWidth == clientWidth; vertical scroll only); below desktop
  widths the overflow-x fallback remains.

## 3.34.1

### 2026-08-15 — a security save no longer logs out its own author

Live incident (caught by the operator minutes after the 3.34.0 deploy): disabling
login, then re-enabling it while setting passwords, revoked EVERY session —
including the caller's — so the very next write returned 401, which the UI
misread as "enter the API key" (a dead end when no key is configured).

- The `ui-security` save now RE-ISSUES a fresh admin session cookie to the
  caller whenever passwords rotate or login turns on (with login previously
  off, the caller just SET the admin password — they are the admin). Other
  sessions stay revoked, as intended.
- The UI's 401 handler now checks `/api/auth/status` first: login enabled
  with no live role = dead session → the login overlay ("Session expired"),
  NOT the API-key prompt. The key prompt remains for the case it was built
  for (auth off / role present but a configured key missing).
- Regression test drives the exact incident sequence end-to-end.

## 3.34.0

### 2026-08-15 — deploy split, first-run login, release pipeline (repo stays private)

The go-public checklist executed to the last pre-flip item — the repository
remains PRIVATE; only the actual flip work (history purge, screenshot
re-shoot, vendor-doc licensing decision, GHCR tag) is still pending.

- **Deploy compose split** — the base `docker-compose.yml` stays fully
  standalone (creates its own network); the new `docker-compose.pv-stack.yml`
  overlay repoints the shared alias at an EXISTING external network
  (`pv-stack-network`, overridable via `PV_STACK_NETWORK`), so the gateway
  joins a wider stack with `-f base -f overlay` and zero base-file edits.
  The serial bridge now ships as the opt-in `rtu-bridge` compose profile
  (read-only /dev, cgroup-scoped ttyUSB/ttyACM, non-root) — closing the
  docs/compose mismatch the external audit flagged.
- **First-run login (B5)** — a fresh install (no config.yaml) generates an
  admin password, stores it hashed with auth ENABLED, and prints it once to
  the log. Bare-metal bind default is now loopback (`ui.host: 127.0.0.1`,
  `UI_HOST` env override); the container image sets `UI_HOST=0.0.0.0`
  explicitly — exposure is governed by the compose port mapping.
- **Backfill uses the live schema (B3)** — the point-building logic
  (`get_measurement`/`get_tags`/`build_point`) is extracted from the
  publisher as module functions; backfill maps HIST params to ADDRESSES
  only and derives everything else from `config/selected_registers.json`,
  with a line-protocol equality test. A deselected address is skipped, not
  written with a guessed schema.
- **Catalog enums** — status/identity registers now decode: Fronius 65A
  `model_id` (731, field-verified) and the EM24 detection register 0x000B
  (1651, from the cited Victron map) map to text via `enum`; unknown codes
  read honestly as `unknown (n)`. (Enums are declared per register IN the
  device template — `enum`/`bits`/`mask`/`shift` — and flow through
  selection, decode and HA typing automatically.)
- **Packaging hygiene** — GHCR release workflow added (fires ONLY on a
  version tag; gateway + serial-bridge, multi-arch; no tag pushed yet),
  `NOTICE` for the vendored MIT/Apache-2.0 UI assets, the last two missing
  AGPL headers, `config.example.yaml` refreshed (dead blocks removed,
  defaults aligned, referenced from the config reference), load-test swarm
  ported to pymodbus 3.15 (`device_id=`) with a staleness notice on the
  capacity report.
- **Docs truth pass** (21 findings from a full consistency sweep): README
  (both languages), MANUAL (both), config-reference, API.md, architecture,
  CONTRIBUTING and the compose override example now describe the CURRENT
  behavior — first-run generated login, loopback default bind, persisted
  sessions (a restart keeps you logged in; only the lockout counter is
  in-memory), the `rtu-bridge` profile, the pv-stack overlay, `UI_HOST` and
  `JANITZA_REGISTERS_PATH` documented.
- **Privacy scrub (pre-flip)** — real deployment details genericized in
  code/comments (reverse-proxy hostname, BMS neighbour naming, personal
  lockfile command); the remaining flip-only items (production screenshots,
  history purge, vendor register-list licensing) are inventoried
  separately.
- Tests: 899 passed, 0 skipped; both compose configurations validate.

## 3.33.0

### 2026-08-15 — reconciliation vs the re-verified external open list

The external audit's "Open Audit Items" list (re-verified at 3.28.0) was
reconciled against 3.32.0: most entries were already closed by the §I work
(decode unification, Wh canonical + pinned counters, self-heal, sm16,
WS key, lifecycle serialization, test-quality). These are the residuals
that were still real:

- **Boot discovery hooks are write-aware (HIGH)** — `main.py` registered
  its own hooks that published HA discovery WITHOUT write rules, and the
  write-aware `_sync_device_discovery` only ran from the device CRUD
  routes. After a plain restart the write-blind hooks won the first MQTT
  connect: every HA number/select was republished as a plain sensor and
  its command topic unsubscribed — control worked until the first restart,
  then silently died. ONE owner now: `create_api` registers the
  write-aware set at boot; `main.py` registers nothing.
- **A `read_bits` success resets the shared fail counter** — register
  failures + bits successes on a mixed device interfered and could trip a
  bogus forced reopen.
- **`encode_string` no longer byte-swaps under badc/dcba** — the parser
  documents strings as byte-sequential (ordering is a numeric-only
  concern); the encoder disagreed, so 'ABCD' round-tripped as 'BADC'.
- **`.good` promotion refuses a devices-shrink** — a file cut at a section
  boundary can stay plausible (modbus/mqtt intact) while losing the
  devices tail; promoting it destroyed the only recovery copy. Load now
  skips the promotion (with a warning) when devices would shrink vs the
  snapshot; an INTENTIONAL removal refreshes `.good` via `save_yaml_config`
  directly, so the conservative gate never goes stale.
- **The test suite does no outbound network I/O** — the write-guard tests
  executed `/api/config/apply` on a default config and built a REAL
  MQTTPublisher that connected to 192.168.1.100 in a daemon thread
  (verified: "No route to host" during runs; on an unlucky LAN, a real
  broker). Stubbed; a full run now opens zero non-loopback sockets.
- **pytest.ini** (there was none): `testpaths`, `-rs` (skips visible with
  reasons, never silent dots), and `error::DeprecationWarning` for our own
  modules — which immediately caught a real one (`asyncio.get_event_loop`
  in the poller thread, deprecated 3.12/removed 3.14) — fixed. CI coverage
  now includes `main.py` (was invisible at ~10%); unused `pytest-asyncio`
  dev-dependency dropped; catalog-test file handles closed.
- Docs: upgrade-guide no longer contradicts itself about the
  `config_version` stamp; the README test command uses `Dockerfile.test`
  (the runtime image has no pytest); API.md documents the two deliberate
  login-off 403s (snapshot download, secrets export); config-reference /
  upgrade-guide / yaml-import linked from the README; CONTRIBUTING states
  the real CI gates (ruff, coverage floor, random test order).

Still deferred to the go-public window (unchanged, tracked
separately): GHCR release pipeline (B6), first-run generated
password + bind default (B5), backfill schema-from-config (B3 — live is
canonical post-Migration A, the public example is not), config.example
refresh, AGPL headers + vendor NOTICE, capacity re-run (swarm still calls
`slave=`), serial-bridge compose/doc alignment.

- Tests: 5 new; suite at 896 passed, 0 skipped.

## 3.32.0

### 2026-08-15 — lifecycle serialization + test-quality (backlog §I CLOSED)

The last items of the externally-audited backlog section. Nothing here
touches the served vmeter frames; the theme is "no doubled work, no
hammering, no lying tests".

- **Poller lifecycle is serialized + idempotent** — `start_polling` /
  `reconnect` / `reload_registers` / `disconnect` used to interleave under
  concurrent Applies, leaving a DOUBLED poller set (every group polled
  twice — double bus load). A lifecycle RLock serializes them on both the
  Modbus and HTTP clients, and a second `start_polling` stops the existing
  set first instead of appending. MQTT input clears its monotonic filters
  on a live register swap (a re-mapped address must not inherit a stale
  counter baseline).
- **`read_bits` shares `read_registers`' failure tail** — the coil/discrete
  path had NO wedge backstop (a wedged-but-open link never forced a
  reopen) and declared "unreachable" on EVERY failed batch — the exact
  event-ring flapping the register path was cured of in DP-8.
- **Connect-refused backoff follows `modbus.retry_delay`** — was a
  hardcoded 100 ms, hammering a down device with connects at 10/s per
  poll group (live config: 1 s).
- **vmeters routes are deliberately sync** — they join server threads
  (stop/reload can block seconds); as `async def` those joins ran ON the
  event loop, freezing every request incl. `/ws`. Sync `def` routes run
  in FastAPI's threadpool; a module note guards against re-asyncing.
- **Shutdown disconnects devices in parallel** (bounded 8 s join) —
  sequential 5 s-per-device joins could outlast docker's stop grace
  period, and the SIGKILL lost the InfluxDB replay buffer flush.
- **Test-quality** — the interval-clamp test exercises the real
  constructor (it used to re-implement the expression and assert on its
  own copy); `test_input_registers_rejected` was a PERMANENT skip (the
  fixture never had a non-primary device) and now actually proves FC4
  writes are refused; 5 of 8 `inspect.getsource` string-asserts replaced
  with behavioral tests — both authorization-boundary ones (operator
  write-matcher segment anchoring, tombstone-forget edge) now drive a
  real app with a real operator session (403 = the role gate refused),
  plus esphome error-body close, poller no-publish-after-stop and
  json_view monotonic aging (the 3 kept ones assert non-security wiring
  markers). **CI runs with `pytest-randomly`** — order-dependence (the E8
  class) now fails loudly; verified locally: 3 randomized full runs
  green, 891 passed.

## 3.31.0

### 2026-08-15 — self-heal on truncated configs, sm16 encode, WS API-key (backlog §I)

Three more externally-audited gaps closed — all latent, none touch the
live serving path (vmeter frames stay byte-identical to a real meter).

- **Self-heal covers valid-but-truncated files** — YAML/JSON that PARSES
  can still be a husk (empty file, bare scalar, cut before the sections
  every save writes unconditionally). config.yaml now has a plausibility
  gate (dict with `modbus`/`mqtt`) so a husk routes through the existing
  .bad + heal-from-.good path instead of being loaded "successfully" and
  then CLOBBERING the .good snapshot with itself. selected_registers.json
  (primary AND per-device) gains the same .good/.bad contract it never
  had — a truncated selection used to silently empty every poller; now it
  heals from the last known-good snapshot. Deselect-all (`registers: []`
  key present) is still a legitimate save shape and loads normally.
- **Sign-magnitude encode + fail-loud** — `sm16`/`sm32` decode existed,
  but encode fell into the generic `_split32` fallback: TWO words for a
  one-register type, corrupting the adjacent register on write. Proper
  sign-magnitude branches added (round-trip proven against the parser in
  all four byte orders), NA sentinels defined (all-ones = max negative
  magnitude — NOT "negative zero", which decodes to a plausible 0), and
  an unhandled data type now raises instead of silently emitting int32
  words — every caller already catches and degrades the row loudly.
- **Builder stream requires the API key** — `_write_guard` is an HTTP
  middleware, so with login off the `/api/builder/stream` WebSocket
  (which can flash firmware OTA) accepted anyone on the IP allowlist even
  when a key was configured. The key is now enforced on the stream like
  on HTTP writes: `X-API-Key` header (scripts) or the
  `mbg-api-key.<base64url(key)>` subprotocol (browsers can't set custom
  WS headers; a query param would leak into access logs). The UI sends
  the subprotocol automatically from its stored key.
- Tests: 13 new; suite at 883 passed.

## 3.30.0

### 2026-08-15 — canonical Wh + counters never fail over (backlog §I)

Closes the two design gaps the external audit flagged around virtual-meter
energy semantics. Both were LATENT (no fallback twin configured, catalog
templates unused live) but armed the moment a second meter arrived.

- **Wh is the canonical energy unit** — the live ESS-critical chain
  (umg512 selection → vmeter templates → Influx/MQTT/NR/alertd/HA) was
  already Wh, while the docs, `canonical_fields.py` and all 7 catalog
  templates said kWh: the same canonical name carried units 1000× apart
  across devices. Canonical map + generated docs flipped to the Wh family
  (Wh/varh/VAh); the 7 catalog templates convert natively-kWh maps in the
  selection scale (mechanical `scale/1000`, descriptions updated); a
  conformance test pins the contract for future templates. Save-time
  validation WARNS (loosening-only) when a canonical name declares a
  non-canonical unit. New helpers: `canonical_unit_for`,
  `is_cumulative_field`. The one live offender (`fronius_rtu`, own bucket,
  no consumers) is patched to Wh in the overnight window.
- **Cumulative counters are pinned, never failed over** — device_fallback
  used to rewrite ALL live rows to the twin, including lifetime energy
  totals: a switch to a different physical meter is a non-monotonic jump
  that corrupts Victron/DataManager kWh statistics. Counter rows
  (`is_cumulative_field`) now stay on the primary with `pin_on_stale`:
  on outage they freeze at last-good (a frozen counter is a true
  statement — and an unavailable span would fail the DataManager's whole
  block read) in EVERY policy incl. the legacy gate, while instantaneous
  rows fail over; recovery resumes with a legitimate forward jump.
  Never-resolved rows still fail loudly (E1 intact).
- Tests: 9 new; suite at 870 passed.

## 3.29.0

### 2026-08-15 — ONE decode pipeline for every transport (backlog §I)

The wire→value correction logic existed in six drifted copies (the external
audit's highest-leverage finding): the Modbus poll path had every stage,
while HTTP/JSON and MQTT inputs silently skipped nan/enum/bits/monotonic
and the on-demand query returned raw-with-caller-scale only.

- **`value_decode.apply_corrections()`** is now the single pipeline —
  nan sentinel on the RAW value → enum/bits decode → raw/scale + offset →
  optional monotonic counter filter — with an `info['stage']` diagnostic
  (`sentinel` | `decode_failed` | `filter_drop`) preserving the DP-6/DP-10
  edge-triggered warnings. Every stage engages only when the register
  declares it, so existing configs decode bit-identically (verified: zero
  live HTTP/MQTT registers declare any of these features today).
- **Modbus poller** now calls the shared helper (behavior unchanged —
  golden tests pinned before the refactor).
- **HTTP/JSON poller + MQTT input** gain the full pipeline: a declared
  nan sentinel is held instead of published as a real measurement, enums
  decode to text, and a monotonic energy counter finally gets rollover
  protection on non-Modbus sources (per-register `MonotonicFilter`, owned
  by the poller — stateful stage stays with polling callers only).
- **Query now (single + batch)** returns an ADDITIVE `corrected` field
  when the queried address is a selected register — the exact value the
  poll path would publish (stateless: a debug read never advances filter
  state). The raw `value` contract is unchanged.
- Tests: 21 new (pipeline contract, per-transport feature tests, query
  `corrected`); suite at 861 passed.

## 3.28.0

### 2026-08-15 — data-path audit CLOSED (batch 3) + external audit criticals

Closes every remaining item of the internal data-path audit (DP-2, 18, 19,
21-27, 29-33, 35) and folds in the verified criticals of an independent
external audit (run against 3.25.1).

- **Vmeter zero-serving closed (external E1, CRITICAL):** a template row
  whose source NEVER resolved (rename/deselect/typo) was skipped with "keep
  last value" — but there was no last value: the zero-seeded block served a
  plausible 0 W to the inverter while the meter reported healthy, violating
  the spec's own "absence is never encodable" rule. Such a row now fails the
  freshness verdict (meter withheld LOUDLY, `unresolved` event) until it
  resolves once; the pinned-gap contract still holds for rows seen before.
- **One master per bridged line (external E2, CRITICAL + DP-19):** two
  rtu-tcp devices on one bridge endpoint were accepted and then evicted each
  other forever (bridge is kickolduser). The device validator now enforces
  endpoint uniqueness like the plain-RTU branch does for serial ports, and
  Test-connection refuses an endpoint a running device is polling.
- **Retained commands never actuate hardware (external E7):** a retained
  MQTT command (one `mosquitto_pub -r` test, one HA `retain: true`)
  re-wrote the device on EVERY reconnect, passing all validation. Retained
  deliveries on command topics are dropped and cleared at subscribe.
- **Test suite no longer green by filename luck (external E8):** an
  API_KEY env leak made the auth/RBAC suite order-dependent (reproduced:
  25-82 failures under shuffling). Autouse isolation fixture; their exact
  failing order now passes.
- **Ship closed-er:** default `auth_password` "" (matches the shipped
  example) and `AuthState.reload` refuses to enable login with an
  empty/default password — covering hand-edit/import/restore, not just the
  UI route. MQTT-TLS test probe fails CLOSED. `canonical_url` escaped
  against `</script>` stored XSS. Security headers applied to the
  login-shell short-circuit. TLS private key 0600 from creation.
- **Write path is now the exact inverse of the read path:** `offset` is
  applied on every write (raw = (value−offset)×scale), threaded through
  the HA write, the manual route, the dead-man lease revert and both
  read-backs — a scale:10/offset:−40 setpoint written as 30 °C used to
  land as −10 °C, including on the safety revert.
- **MonotonicFilter is symmetric:** an implausible UPWARD step (>50%)
  needs the same coherent confirmation as a reset — a flipped high word
  no longer injects a phantom mega-delta and poisons the baseline.
- **MQTT correctness tail (DP-2/21..25):** the whole
  check→publish→confirm sequence holds the cache lock (no more racing
  same-topic writers desyncing broker vs cache); floats compare rounded
  (changed-mode no longer degenerates to all on noisy registers);
  update_config reconnects on connection-identity change (re-arms the LWT
  on the new prefix, clears the old retained status) and rebuilds
  compat_aliases; alias counters split on rc; failed HA-discovery clears
  retry; outage drops + command drops are counted.
- **Influx tail (DP-26/27/29):** replay groups per bucket (no more tiny
  interleaved writes); `_g_` stripped as a PREFIX only (interior matches
  collapsed two names into one field — verified identical on every live
  name); write_api snapshot non-blocking under the swap lock.
- **Bridge tail (DP-18/30/31/32):** dead-PID lockfile sweep runs on every
  reconcile (an orphan lock beside a LIVE ser2net used to kill the bus
  indefinitely); /health reports the DATA path (ser2net dead = unhealthy,
  and the container healthcheck uses it); portmap fsync + loud corrupt
  load + entry validation; threaded control API with client timeouts;
  zero-adapter reconciles stop rewriting config every 10s; serial params
  env-overridable (BRIDGE_SERIAL_PARAMS).
- **Store/diag (DP-35/33):** the HA write read-back store update is a
  whole-dict swap; bus_trace re-points the TransactionManager's captured
  send so /api/bus-trace works again on pymodbus 3.15.
- **WebSocket init serializes a snapshot** of the live store, not the live
  dict (a poller insert mid-dumps dropped the socket); the MQTT-input
  fan-out is exception-guarded so one poisoned payload can no longer
  silently kill the source's network thread; the boot path passes
  allow_nonlan_http_devices like the other two constructors.
- Suite: 840 passed; the external report's exact order-dependent failure
  case re-run green. Remaining external items adjudicated to backlog
  (decode-pipeline unification, vmeter unit/counter failover semantics,
  self-heal on truncated-valid YAML, sm16 encode, ws API-key gating) and
  go-public (GHCR workflow, example config, license headers, capacity
  re-run) — see the adjudication file.


## 3.27.0

### 2026-08-15 — data-path audit batch 2 (DP-5..14, 16 + DP-34/36)

- **DP-5 — orphan pollers eliminated.** The stop event is now checked
  between read-groups AND between retry attempts (M1 covered only the
  outer loop), so a stopping poller exits within one in-flight
  transaction; a config reconnect additionally RETIRES the old connection
  (reads/writes refuse it) — a timed-out join can no longer leave a second
  concurrent Modbus master reopening the old client on the same endpoint.
- **DP-6 — enum/bits decode failure holds last-good.** A corrupt
  enum/bits config (unparsable mask/shift) used to overwrite the last good
  value with a FRESH None — the vmeter never fail-closed and MQTT
  published "None". Now: skip the write (cache holds), warn once per
  register, recover silently.
- **DP-7/34 — short and empty responses are failures.** A non-error reply
  with fewer registers than requested counted as success (tail registers
  silently dropped, freshness refreshed); an empty reply retried with no
  backoff and no error count. Both now fail the batch and retry.
- **DP-8 — partial loss is visible.** Reachability is a LINK verdict tied
  to the consecutive-failure backstop (one chronically-failing batch no
  longer flaps unreachable/recovered every cycle, rotating the event ring
  in ~25s); `data_health` gains per-group staleness (`stale_groups`
  degrades the verdict — the connection timestamp is driven by the fastest
  group and hid a frozen slow group) and a `batch_failures` counter.
- **DP-10 — counter resets must be COHERENT.** Three unrelated corrupt
  reads could be adopted as a "reset" baseline (the exact phantom-delta
  the filter exists to stop). Confirming reads must now stay within 5% of
  the drop (a real post-reset counter grows minutely vs the drop); the
  adoption — previously the one traceless transition — logs a WARNING.
- **DP-11 — shutdown flush order.** close() closes the batching write_api
  FIRST (its failures land in the replay buffer), then drains, THEN
  persists — the old order snapshotted before the flush, losing the final
  batch and even unlinking the snapshot right before points landed in it.
  Reconnect join raised 2s→15s (a drain in progress raced close()).
- **DP-12/28 — the buffer window is a window of DATA.** Age pruning is now
  relative to the newest buffered point, not the wall clock — wall-relative
  pruning silently capped real outage protection at ~10 minutes (during
  the outage AND at restore, where a delayed restart threw the whole valid
  snapshot away). Defaults raised deliberately: buffer_minutes 10→120,
  buffer_max_points 50k→200k (hard RAM bound ~40 MB).
- **DP-13 — drops invalidate the change cache.** A stable value whose
  buffered point died was never written again until it physically changed;
  any drop (prune or poison chunk) now clears last-written state so
  post-recovery values re-write.
- **DP-14 — backfill heals interior holes.** The auto path only checked
  the TAIL gap, so the classic incident (Influx down an hour, live writes
  resumed before the next cron tick) was never repaired.
  aggregateWindow(createEmpty) now scans the lookback for interior holes
  and backfills the earliest one with padded bounds. (+DP-36: stale
  docstring aligned with the canonical schema.)
- **DP-16 — HA command worker survives reconnect()** (it was joined in
  disconnect() and never restarted; post-reconnect commands filled the
  queue and blamed "queue full").
- **DP-9 — identity collisions rejected at save.** Duplicate
  (register_type, address) — distinct Modbus address spaces collapse onto
  one store key, last-write-wins — and duplicate names (nondeterministic
  vmeter binding + shared MQTT topic + Influx series; the class caught
  live at Migration B) now 400 with the exact collision. Span overlaps
  only WARN: live maps legitimately read overlapping windows (fronius_rtu
  serves int32@10 alongside uint16@11) and HTTP/MQTT addresses are
  synthetic — verified against all 8 live selections before shipping.
- +13 tests (suite 840+).

## 3.26.0

### 2026-08-15 — data-path audit batch 1 (DP-1/3/4/15/17/20) + sessions + UI a11y

- **DP-1/DP-15 (MQTT liveness):** the PRIMARY device now publishes a
  retained `{prefix}/availability` topic like every other device — it was
  the only one without a liveness signal, so a dead Janitza was
  indistinguishable on the broker from a steady one, indefinitely.
  Availability now confirms AFTER a successful publish (a dropped `offline`
  retries next tick instead of leaving a false `online` forever) and the
  availability cache clears on reconnect (a broker that lost retained state
  gets fresh values). Operationally: `mqtt.heartbeat_interval: 30` enabled
  on the live config — unchanged values republish every 30s, so retained
  data can no longer be hours-old without anyone noticing.
- **DP-3 (InfluxDB silent loss):** `/ping` is unauthenticated in InfluxDB
  2.x, so a rotated/revoked token (or deleted bucket) kept `connected:true`
  while 100% of writes failed 401/403/404 and replay dropped chunks of up
  to 5000 points as "permanent". Write errors now classify 401/403/404
  explicitly: `auth_failed` flag (fires an operator alert), connected
  dropped (reconnect also re-creates a missing bucket), and replay
  re-buffers on those instead of dropping — only 400/422 (genuinely
  malformed data) still drop. New confirmed-delivery counters
  (`writes_confirmed`, `last_confirm_age_s`) from the write_api success
  callback — the enqueue counters stay green during an outage; these don't.
- **DP-4/DP-17 (serial-bridge):** the reconcile signature now includes the
  DEV PATH — an unplug+replug inside one 10s window with kernel
  renumbering left ser2net opening a dead `/dev` (or the wrong bus)
  forever. The main reconcile loop and the udev-event path are individually
  guarded: a transient OSError no longer kills the supervisor (and a
  healthy ser2net with it); the udev log message no longer blames udev for
  reconcile errors. Docstring now states the real topology: uevents do not
  reach a bridge-network netns — the 10s reconcile IS the hotplug path.
- **DP-20 (compounded timeouts):** all pymodbus clients are built with
  `retries=0` — the library default (3) multiplied with MBG's own
  retry_attempts, turning a wedged link into 12s per call / ~38s per batch
  / ~76s per 0.25s realtime cycle. MBG owns the retry policy.
- **Sessions persist across restarts** (see 04d6c52): a container
  restart/upgrade no longer logs every browser out — sessions live in
  config/sessions.json (SHA-256 hashes only, 0600), pruned at load.
- **UI accessibility/visual batch 1** (see c170a06): AA contrast inks on
  both themes, 118 label associations, 325 decorative icons hidden from
  SRs, real login dialog, keyboard theme toggle, skip-link + landmark,
  reduced-motion, one reconnect toast per outage, human-readable error
  toasts, empty-state contract.
- Full data-path audit (36 adjudicated findings, 5 tracks). +10 tests
  (suite 830+).

## 3.25.1

### 2026-08-15 — non-root ergonomics + docs debt for the 3.24/3.25 wave

- **chown-then-drop entrypoints (MBG + serial-bridge).** A fresh install
  mounts a root-owned config volume, and the non-root app could read but
  never write (snapshots/saves failed with PermissionError — caught by a
  fresh-volume smoke test). The entrypoint now starts as root only to chown
  the mounted volume (`/app/config` / `/data`), then drops via `setpriv`
  (`--init-groups` keeps serial-bridge's dialout membership); the long-lived
  process never runs as root, and no manual chown is needed on install or
  upgrade.
- **Docs debt closed:** shipped docker-compose.yml + both README `docker
  run` examples gain the `ip_unprivileged_port_start=0` sysctl (with the
  drop-them-together note for :502); upgrade-guide gains a "Non-root
  containers (3.24.1+)" section (symptoms included); config-reference gains
  the top-level `config_version` row and keeps the `compat_aliases` row.

## 3.25.0

### 2026-08-15 — Migration B: `mqtt.compat_aliases` (topic-migration dual-publish)

- **New `mqtt.compat_aliases`:** every publish whose topic starts with `from`
  is ALSO published under `to`, with per-leaf renames — old consumers keep
  receiving byte-identical topics during a prefix migration (zero-gap). One
  choke point in `_publish` covers register data, vmeter state, data_health,
  status and alerts; `publish_state` now funnels through `_publish` for
  exactly that reason. Counted in stats (`messages_aliased`); survives a
  config load→save round-trip. +6 tests; documented in config-reference.md.
- Purpose-built for the janitza→meters prefix flip (the live config change
  is operational, not in this repo): primary prefix `janitza/umg512` →
  `meters/umg512`, four energy leaves canonicalized (`consumed`→`import`,
  `delivered`→`export`, `iqh4`/`cqh4`→`reactive/import|export`), and the
  latent per-phase energy leaf collision (six disabled registers all
  pointing at the total's topic) fixed while in there.

## 3.24.2

### 2026-08-15 — config version stamp (audit MEDIUM-2)

- **Every save stamps `config_version`** (the writing gateway's version) as
  the first key of config.yaml. Loading a file stamped by a NEWER gateway —
  a downgrade — warns loudly, raises a rate-limited `config-downgrade`
  alert, and surfaces in `/api/status` → `config_status.written_by[_newer]`:
  the next save from the older version silently drops every setting the
  newer one introduced, and that could previously happen with no trace.
  Load itself is never blocked (fail-open, malformed stamps count as 0).
  +4 tests; documented in upgrade-guide.md.

### 2026-08-15 — stack ops (docker-setup, same window)

- Memory limits: esphome 2g (firmware compiles spike), grafana 1g,
  image-renderer 1g (influxdb already capped at 6g since 2026-07-15).
- Image pins: esphome → 2026.5.3, grafana → 13.0.2 (both match the running
  versions), image-renderer → by digest (the Go renderer publishes no
  readable version tag). No more surprise majors via watchtower on :latest.

## 3.24.1

### 2026-08-15 — non-root containers (audit P2)

- **MBG runs as uid 10001 (`mbg`), non-root.** The app tree stays root-owned
  read-only; the only writable path is the mounted `/app/config` (host dir
  chown'd once to 10001). The privileged `:502` bind is solved with the
  compose-level per-container sysctl `net.ipv4.ip_unprivileged_port_start=0`
  — scoped to the container's own network namespace, no capability grant,
  no host-wide sysctl.
- **serial-bridge runs as uid 10002 (`bridge`), non-root, in `dialout`**
  (gid 20 matches the host's group on the bound tty nodes). Its writable
  paths got explicit ownership: `/etc/ser2net/` (config moved out of `/etc`
  proper — the atomic rewrite needs directory write permission;
  `SER2NET_CFG` env-overridable), the UUCP lock dirs (stale-lock sweep +
  ser2net's own lockfiles), `/data` (state volume, host-chown'd). The `/dev`
  bind is now **read-only** (blocks node creation from inside; tty I/O on
  existing nodes is unaffected) on top of the existing tty-only
  device_cgroup_rules. Hotplug verified non-root (udev watch + the periodic
  reconcile fallback); Seplos exclusion intact.
- Both smoked as throwaway containers before the live window; live-verified
  after: meters fresh, EM24 decodes, consumers reconnected, volume writes
  land under the new uids.

## 3.24.0

### 2026-08-15 — pymodbus 3.6.9 → 3.15.0: vmeter serving core on SimData/SimDevice

- **Dependency:** pymodbus pinned to 3.15.0 (line 3.6 unmaintained ~2 years;
  MBG exposes Modbus TCP servers on the LAN, and the 3.7+ line carries the
  fully rewritten framing/transaction layer those servers should be parsing
  with). Client-side renames: `slave=` → `device_id=`, `ModbusRtuFramer` →
  `FramerType.RTU`.
- **Vmeter server core rewritten on the SimData/SimDevice model.** 3.13+
  reduced the classic datastore (`ModbusSlaveContext`/data blocks) to a
  deprecated shim that deep-copies its values at server build — live block
  updates would silently never reach clients (a frozen meter, exactly the H1
  failure class). The serving core now builds a `SimDevice` directly:
  - live updates mutate the runtime's registers list in place — one atomic
    slice per value, read back as one slice, so the tear-free contract holds
    lock-free even under quality_block (the old sparse path needed a
    read/write lock);
  - the two-island map (meter map + quality block) uses SimData's native
    undefined-address refusal — reads below/outside/between islands get
    illegal-address, preserving real-meter probing (DataManager
    disambiguation);
  - `SimDevice(id=0)` answers on any unit id (the old `single=True`);
  - one instrumentation choke point (wrapped `async_getValues`/`setValues`):
    per-read stats, the 'fail'-policy span refusal, the read-only write
    refusal, and a new coils/discrete refusal (the shared block would
    otherwise serve register bits where a real meter refuses).
  Verified semantics-equivalent on the wire by a 12-point prototype before
  the rewrite; the P2 word-tearing and read-only tests were rebuilt against
  the real new mechanisms (granularity + end-to-end client writes).
- Load-test device fleet (`loadtest/sim_devices.py`) migrated to the same
  model; churn now mutates the runtime registers directly.
- Suite: 806 passed on 3.15.0, ruff clean, coverage gate met.

## 3.23.7

### 2026-08-14 — audit M3+M4: `enabled` default symmetry, HA writes off the paho thread

- **M3 — a config row missing `enabled` now counts as ON on every path.**
  Boot (`start_all`) has always defaulted a missing `enabled` key to on, but
  `_reload_instance` and `update_instance` read the key with no default: a
  hand-edited/legacy row started fine at boot, then the next template save
  silently STOPPED the meter (reload stops first, checks after), and an
  instance PATCH refused to live-restart it. One predicate
  (`_inst_enabled`, default on) is now the single source of truth for all
  seven readers. Also **`set_enabled(on=True)` rolls back on start failure**:
  a bad port/bind used to answer HTTP 500 with `enabled: true` already
  persisted — the next boot tripped over the same bad config; the flag now
  reverts (mirroring `update_instance`'s revert) and the route answers 400
  ("enable reverted"), keeping 404 for an unknown instance. +2 tests.
- **M4 — HA write commands run on a dedicated worker, not paho's network
  thread.** `_mqtt_write_command` does blocking Modbus I/O (write + read-back)
  under the connection lock shared with the pollers; executed inside
  `on_message`, one slow/retrying RTU device stalled the entire MQTT sink —
  publishes, subscriptions and keepalives included. `_on_message` now only
  decodes and enqueues; a single `mqtt-command-worker` thread drains commands
  in arrival order (writes stay serialized). The queue is bounded (32): a
  broker flood drops commands with a warning instead of building an unbounded
  backlog of stale writes. Worker joins on `disconnect()`. +4 tests
  (including an off-thread execution proof).

## 3.23.6

### 2026-08-14 — audit M1+M2: poller stop race, live-store ghosts (evening batch)

- **M1 — lost-stop race in the pollers.** A `stop()` landing between
  `Thread.start()` and the first line of `run()` was overwritten by
  `running = True`; with the stop event ALREADY SET, `wait(interval)` returned
  instantly — an unkillable zombie poller issuing back-to-back Modbus reads
  through the OLD callback (worst on the WiFi/RTU bridge). The stop event is
  now the single source of truth in both `RegisterPoller` and the HTTP
  `_JsonPoller` (`running` stays as an observability mirror). The HTTP poller
  also drops its uninterruptible `time.sleep` (audit L2): a 60 s group's
  thread no longer outlives its device by a full interval. +5 tests.
  (The jitter tests stopped their poller by flipping the `running` flag
  directly — under the new contract that no longer stops anything, and the
  first full-suite run OOM'd at 14 GB from a poller spinning against a
  call-recording MagicMock. They now use the real `stop()` primitive —
  exactly the single-stop-primitive discipline M1 introduces.)
- **M2 — live-store entries at deselected addresses are purged on register
  reload.** A template re-select that moves a register to a new address while
  keeping its canonical name left the OLD entry frozen in the store;
  name-based lookup binds the first match in insertion order, so vmeter rows
  read the ghost's frozen timestamp and fail-stopped the whole meter until a
  process restart. `purge_deselected()` now runs on every reload path
  (per-device re-select, primary re-select, /api/config/reload-registers,
  apply) — mirroring the calc-address purge that already existed. +4 tests.
- **Failover/lifecycle test coverage** for the 3.21–3.23 surface that shipped
  thinnest (manager 49%, routes 27%): instance add/edit/toggle/delete with
  `device_fallback` through the REST routes, template editor round-trip, the
  3.23.0 published-state contract (policy+bounds+quality+routing), and an
  end-to-end primary-stale→twin→recovery switch. +8 tests.

## 3.23.5

### 2026-08-14 — audit P1 batch: reproducible builds, gates, self-contained UI, docs debt

- **Reproducible builds:** `requirements.lock` (exact pins, the set the live
  image runs) is now what the Dockerfile and CI install; `requirements.txt`
  stays the intent file. Dependabot watches pip/docker/actions weekly.
- **CI gates:** ruff lint (config in `ruff.toml`; F-rules enforced, deliberate
  compact-style E7s excluded), coverage floor 72% (`--cov-fail-under`),
  per-test `--timeout=120` so a hung server fails in minutes not hours.
- **Self-contained UI again:** bootstrap-icons vendored under
  `ui/vendor/bootstrap-icons/` (was a cdn.jsdelivr.net runtime dependency —
  broken icons on air-gapped installs, a supply-chain surface, and a CDN
  beacon from every operator's browser); CSP tightened back to self-only.
- **Ad-hoc Modbus probe LAN-guarded:** `/api/devices/test` now applies the
  same LAN-egress policy as every discovery route — it doubled as an internal
  TCP port-scanner (audit L1). +2 tests.
- **Durability:** fsync-before-rename in the three atomic writers that lacked
  it (`virtual_meters.yaml`, snapshot index, builder profiles) — power loss
  can no longer zero them.
- **sm16/sm32 end-to-end:** accepted by the template validator and the CSV
  alias table (they decoded fine but a community map using them previewed OK
  and then failed on save). +1 test.
- **Healthchecks:** the image healthcheck follows `UI_PORT` (a non-8080 deploy
  was permanently "unhealthy"); serial-bridge Dockerfile gains its own
  healthcheck (`GET /adapters`).
- **Docs debt closed:** `alerts-webhooks.md` rewritten (it denied the 3.8.0
  threshold engine); MANUAL RO/EN at full parity (Device Builder ported to EN,
  failover/device_fallback/staleness state, opt-in decode+transport options);
  `architecture.md` describes the 3.23-era system; new `config-reference.md`,
  `upgrade-guide.md`, `yaml-import.md`; API.md gains canonical-fields,
  import-yaml, `device_fallback`; READMEs tell the truth about env
  pass-through (compose ships those lines commented) and count 11 templates.
- Lint sweep: unused imports/variables removed across the tree (ruff --fix).

## 3.23.4

### 2026-08-14 — build hygiene + janitza-monitor name retired

- **`.dockerignore` added** (audit 2026-08-14). The build context shrinks from
  ~54 MB to the shippable tree, and — the structural part — `COPY config/`
  can no longer bake runtime state into an image: a tree where the app has run
  carries `config.yaml` (live credentials), `passkeys.json`, snapshots and
  audit logs, and the previous image had 51 snapshot ZIPs + a test-run audit
  log baked in. Only `config/templates/` and the `*.example.*` files ship.
- **Legacy `janitza-monitor` references retired** across the repo: HA discovery
  `manufacturer` is now `multi-bus-gateway` (identifiers/via_device untouched —
  those are stable HA registry keys), tool paths and doc-comments point at the
  renamed data dir, bundled
  template author renamed. Deployment side (same date): data dir renamed,
  compose paths/env (`MBG_UI_PORT`/`MBG_API_KEY`), legacy network alias
  dropped (no consumer left), backfill cron path fixed (was silently dead —
  called a script location that no longer existed), MBG config added to the
  nightly stack backup (it was in no backup scope at all).

## 3.23.3

### 2026-08-14 — security: close the S4 redaction residual (audit)

- **`Cookie`/`session` values are now masked** in the audit log and everywhere
  else `redact_obj`/`_SECRET_KEYS` applies: an HTTP-input device configured
  with a `Cookie:` auth header landed verbatim in `audit.jsonl`.
- **Scalar URL leaves in the snapshot diff are masked.** `_mask()` deep-redacted
  dict/list subtrees but returned scalar strings raw, so a changed
  `https://user:token@host` device/influx/webhook URL surfaced its userinfo in
  `GET /api/config/snapshots/{sid}/diff` — an endpoint a **viewer** can read.
  Scalars at url-ish leaves now pass through `redact_url` like everything else.

## 3.23.2

### 2026-08-14 — vmeter: a text-valued row can no longer disarm the fail-safe

- **An unencodable source value (text enum/bits/string on a numeric row)
  degrades that ROW to missing instead of aborting the whole block rebuild.**
  Before, one such row raised inside `_rebuild_block` on every supervisor tick
  — freshness was never computed again, the stale-stop branch was unreachable,
  and the meter kept serving the last-built frame as live indefinitely:
  precisely the frozen-data-into-a-control-loop failure the staleness watchdog
  exists to prevent. Edge-triggered warn/recovery events per register
  (`encode`), so a misbound row is visible in Logs without flooding.
- **`json_view()`** applies the same rule (a text member makes a `sum` row
  missing, never a 500 on the JSON feed).
- **Template save validation:** binding a source that currently carries text to
  a numeric row is rejected with a clear error at save time (string-typed rows
  still accept text sources). Runtime guard remains for sources that turn into
  text later (template edit on the source device, enum added).
- Conformance tests now derive their synthetic sources from the template's own
  rows keyed by register ADDRESS (the protocol contract), so canonical-name
  migrations can't silently break them again.

## 3.23.1

### 2026-08-13 — serial-bridge: survive unclean shutdowns (stale UUCP lock + dead ser2net)

- **Stale UUCP lockfiles are cleared before (re)starting ser2net.** A host
  freeze or container kill leaves `/run/lock/LCK..ttyUSB*` behind; container
  PIDs restart from low numbers, so the stale lock's PID can match a live
  process and gensio then refuses every serial open with GE_INUSE ("Object was
  already in use") — surviving even a host reboot, because the container layer
  persists. Incident 2026-08-13: `fronius_rtu` unreadable for ~7h. Locks are
  only touched while ser2net is not running, when any lock in the container is
  stale by definition.
- **A dead ser2net is now respawned by the periodic reconcile.** The
  unchanged-adapter-set early return only short-circuits while the ser2net
  process is actually alive; before, a crashed ser2net stayed down until the
  next adapter hotplug event.

## 3.23.0

### 2026-08-13 — Staleness policy + routing in the published meter state

- The retained vmeter state (`vmeter/<id>/state`) now carries the **staleness
  policy and its bounds** (`on_stale`, `stale_after_s`, `max_hold_s`), the last
  rebuild's **quality** counts (fresh/stale/missing), and live **failover**
  routing (per register: candidates + which source is active + on_primary). A
  monitor (alertd / HA / dashboards) can now see HOW a meter degrades and which
  redundant source is feeding it — not just that it went stale. `status()` gains
  `stale_after_s` / `max_hold_s` to back this. Additive; no electrical data
  duplicated.

## 3.22.0

### 2026-08-13 — Instance-level redundant source device (device_fallback)

- **A virtual-meter instance can now name a secondary "twin" source device.**
  One field on the instance (`device_fallback`) makes the WHOLE meter transparently
  fail over per register when its source goes stale — no per-register template
  edits, because canonical field names are identical across devices (`what's on
  one is on the other, if it exists`). At start, each bare-name `live` register is
  rewritten into a failover pair `[name, <fallback>.name]`, reusing the tested
  failover resolver (first fresh wins, auto-recovers to the source). Const, sum,
  already-failover, and explicit `device.register` registers are left untouched.
- **Where:** the Add/Edit **instance** modal (🎚) gains a *Secondary source device
  (failover)* dropdown next to the source device — the instance is where physical
  sources are bound, so redundancy belongs there. The per-register **template**
  failover (3.21.0) stays as the granular tool (different fallback per register /
  arbitrary pairing); the instance field is the one-switch ergonomic layer on top.
  Both drive the same engine — nothing is removed.
- **Thorough observability (so a problem is traceable after the fact):** a
  start-time coverage log per instance (`device_fallback X → Y — N registers
  wired; twin has now: […]; armed/waiting: […]`); every runtime switch logs to
  BOTH the event ring (UI Logs / alertd) AND the process log (grep-able), naming
  the meter, register and both sources — warn on drop to a lower-priority source,
  info on recovery; and `status()` exposes live `failover` routing (per register:
  candidates + which is active + on_primary), surfaced as an on-card badge
  (`✓ on primary` / `⇢ n/m on fallback`).
- **Safety:** the fallback device is validated at save (must be a known device,
  must differ from the source) and re-checked at start (a mis-set value is ignored
  with a warning, never blocks a control-critical meter from starting). A
  configured-but-offline twin validates and arms; failover engages the moment it
  publishes. Off by default, fully back-compatible.

## 3.21.0

### 2026-08-13 — Redundant-source failover, editable from the UI

- **Failover is now a first-class source kind in the vmeter template editor.**
  The measurement-source dropdown gains **Failover (live…)** alongside
  Const/Live/Sum; the value field takes a comma-separated list in priority order
  (`primary, fallback, …`, `device.register` for a cross-device source). The
  editor round-trips it as `source: {failover: […]}` — the runtime resolver
  (3.9.0) serves the first *fresh* candidate, auto-switches to the next when the
  primary goes stale, and switches back the instant the primary recovers, logging
  each switch as a vmeter event.
- **Fixes a data-loss trap:** before this, a template already carrying a
  `failover:` source had no matching dropdown option, so opening it in the editor
  silently reset the row to `const` on save. The option now binds correctly, and
  the soft "unknown source device" check extends to each name in a sum/failover
  list (catches a typo'd `device.register` prefix on any redundant source).
- **Decode panel** now renders a failover register as `⇢ a → b → c` (priority
  order) instead of mislabeling the source list as a constant.
- Backend (normalize/validate/serialize/resolve) already supported failover; this
  release wires it end-to-end through the operator UI. Additive — existing
  templates and the const/live/sum paths are unchanged.

## 3.20.0

### 2026-08-13 — Community YAML template import

- **YAML register-map import** — a vendor/community device map in YAML becomes an
  MBG device-template preview (reviewed, then saved), symmetric with the existing
  CSV import. Richer than CSV: per-register `enum`/`bits`/`mask`/`shift`/`offset`/
  `thresholds` and the full write envelope (`writable`, `write_min/max/safe`) pass
  through untouched, so a map that already speaks MBG imports at full fidelity.
- Accepts a bare list, a `registers:` list (also `points`/`signals`/`sensors`/…),
  or a `device_template:` wrapper, and matches field names loosely (`reg`/`addr`,
  `type`/`datatype`, `factor`/`gain`, `desc`→`label`) — reusing the CSV importer's
  alias/address/type machinery. `id`/`name`/`vendor`/`model` fall back to the
  document's own meta. Rows with no address (and no `json_path`), bad addresses, or
  duplicates are skipped with a warning; unknown types coerce to the default.
- New `POST /api/device-templates/import-yaml` (2 MB cap) returns the same preview
  shape as import-csv (`register_count`/`warnings`/`validation_errors`). The
  Template Manager gets an **Import YAML** button; the shared import modal is now
  format-aware. Additive — no change to existing templates or the CSV path.

## 3.19.0

### 2026-08-13 — Backlog close-out (3/3): HA connectivity + coverage

- **Per-device connectivity binary_sensor** — each non-primary device now
  publishes a retained `…/availability` (online/offline, only on change, driven
  by the health harvester) and a matching HA `binary_sensor` with
  `device_class: connectivity`, so a source device going down is visible in Home
  Assistant as a diagnostic entity, not just in the gateway's Status page.
- Closes the Home-Assistant polish set: explicit `enabled_by_default` (3.7.0),
  enum/text sensors flow as text with numeric typing suppressed (3.10.0), and now
  connectivity. The `value_template |default` guard is N/A — MBG publishes raw
  values to the state topic, not templated payloads.

## 3.18.0

### 2026-08-13 — Backlog close-out (2/3): config self-healing, alert hygiene

- **Config self-healing** — a good load now keeps a `config.yaml.good` snapshot;
  a later corrupt edit falls back to that **last-known-good** config (not bare
  defaults), so the primary keeps polling the right host through a bad edit. The
  broken file is preserved as `.yaml.bad`, saves stay disabled until it's fixed,
  and the condition is surfaced in `/api/status` (`config.healthy`) and raised as
  an alert instead of only a log line.
- **Threshold alerts suppressed on stale data** — the threshold engine no longer
  evaluates a register the device has stopped refreshing (down/frozen); the band
  holds and resumes cleanly on reconnect, so a comms loss can't fire a phantom
  crossing.
- **Connection-sharing audit** — verified MBG opens **one** Modbus socket per
  device, shared across its poll groups (not one per group/vmeter); no change
  needed.

## 3.17.0

### 2026-08-13 — Backlog close-out (1/3): decode, write-refresh, wedged link

- **Signed-magnitude decode** — data types `sm16` / `sm32` (top bit = sign,
  not two's complement) for meters that encode a direction bit that way.
- **Write-then-refresh** — after a successful write (HTTP API *and* HA
  write-entity), the register's read-back value is pushed into the live store,
  so the virtual meters / UI reflect a setpoint immediately instead of at the
  next poll (a slow-group setpoint could otherwise lag 60 s).
- **Wedged-link forced reopen** — a serial/PTY port (or a stuck ser2net bridge)
  can stay "open" while every read errors, so `is_socket_open()` never trips and
  the normal reconnect never fires. After 5 consecutive failed polls the
  connection now force-closes so the next read reopens a fresh client; the event
  is recorded and counted (`forced_reopens`). TCP already self-heals — this is
  the belt-and-braces for RTU.

## 3.16.0

### 2026-08-13 — Data-readiness gate (drop all-zero frames)

- **`modbus.drop_all_zero`** — a sleepy device (an inverter at night) can answer
  a read with an ALL-ZERO frame instead of an error; published as-is that reads
  as real 0 V / 0 W data and pollutes charts + averages. With this on, a poll
  group whose numeric values are **all exactly zero** (and there are ≥2 of them)
  is dropped — the cache keeps the last-good values until the device wakes. The
  ≥2 guard means a lone legitimate zero is never withheld, and voltage/frequency
  are never 0 on an awake device, so an all-zero measurement frame is a reliable
  asleep signature (a cumulative energy group stays non-zero, so it isn't
  affected). Per-device; off by default; +5 tests.

## 3.15.0

### 2026-08-13 — Per-device illegal-register skip-list

- **`modbus.illegal_registers`** — a per-device list of addresses the slave
  answers with ILLEGAL DATA ADDRESS (exception 02). The batch reader now never
  bridges a merged read across one of them (splitting the block instead) and
  drops a selected register that sits on one, so a single unmapped hole *inside*
  a contiguous run can no longer poison the whole block — the case `max_gap: 0`
  can't fix. Accepts decimal or `0x…`; a per-device override lives under that
  device's `connection:`. Round-trips through config; +7 tests. Empty by
  default — no behaviour change.

## 3.14.0

### 2026-08-13 — Home Assistant write-entities (number / select)

A **writable** register on a non-primary device can now be *controlled* from
Home Assistant, not just read. **Off by default and double-gated** — turning
broker-publish access into hardware-write access is deliberate.

- **Discovery** — with `mqtt.allow_write_entities` on, a writable holding
  register is published as an HA **`number`** (bounds from the template's
  `write_min`/`write_max`, `mode: box`) or, if it has an `enum` map, a
  **`select`** (options = the enum labels). Its command topic (`…/set`) is
  subscribed. Everything else stays a plain sensor; the primary is never
  writable.
- **Command handler** — an incoming command is executed as a Modbus write only
  after **re-validating everything** (the broker is not a trusted caller):
  `mqtt.allow_write_entities` **and** `security.allow_writes` both on, the
  register writable in its **template** (the allowlist — never the saved
  register), the value within bounds (a select label is mapped to its code and
  bounds-checked too), a per-device **rate limit**, and an **audit record**.
- The write runs on the MQTT thread through the same `write_value` path (takes
  the connection lock, serialized with the poller). Toggling the gates
  re-publishes the affected entities and drops stale command subscriptions.
- +12 tests (discovery number/select, command routing, and every gate on the
  handler). Live behaviour unchanged unless both gates are enabled.

## 3.13.0

### 2026-08-13 — Per-register offset

- **`offset`** — engineering value is now `raw / scale + offset`, so a register
  with a zero-point or unit shift decodes correctly (e.g. Kelvin×10 → °C with
  `scale: 10, offset: -273.15`, or a sensor whose 0 isn't the electrical 0).
  Applied after scale on **every** transport (Modbus / HTTP / MQTT), so a
  register's offset means the same thing everywhere; skipped for enum/bitfield
  registers (they decode to text). An **Offset** column sits next to Scale in
  the template editor. Threaded template → autoselect → save → load; +7 tests.
  Default `0` — purely additive.

## 3.12.0

### 2026-08-13 — Enum / bitfield builder in the template editor

The decode maps added in 3.10.0 were JSON-only; now they have a UI. Each
register row in the template editor gets a **States** button (badged when a map
is set) that opens a builder modal:

- Toggle **Enum** (value → label) or **Bitfield** (bit position → name); add /
  remove rows in a small table instead of hand-writing JSON.
- **Validation on Apply** — integer keys (decimal or `0x…`), unique, in range
  (bits 0-63), non-empty labels — so an invalid map can never be saved.
- Enum **Advanced**: `mask` + `shift` for a packed sub-field.
- Writes `enum`/`bits`/`mask`/`shift` onto the register; **Clear** removes them.
  Persists through the existing save path (parse → to_dict → disk); +1 test
  pins the round-trip.

## 3.11.0

### 2026-08-13 — Poller startup jitter

- **`polling.startup_jitter_s`** (0 = off, default) — each poll group waits a
  random delay in `[0, min(interval, startup_jitter_s)]` before its **first**
  read, so several devices/groups don't fire in lock-step and hammer a shared
  transport (notably the RTU-over-TCP serial bridge) at boot. The jitter is
  capped at the group's own interval, so it can never delay a group by more than
  one of its cycles — a slow-group energy row is never withheld from the virtual
  meters longer than its cadence already allows. A per-device
  `modbus.startup_jitter_s` overrides the global default. +6 tests.

## 3.10.0

### 2026-08-13 — Enum / bitfield decode for status registers

A register can now turn a raw **status** value into meaning instead of serving a
bare number that means nothing to a human, to Home Assistant, or to the
threshold engine.

- **`enum`** — `{code: label}` maps one state to text (`7` → `Fault`); an
  unmapped value becomes `"unknown (<n>)"`, never a silent wrong label and never
  the bare number. Optional `mask` + `shift` extract a packed sub-field first
  (`(raw & mask) >> shift`) for status words.
- **`bits`** — `{bit: name}` expands a status word into the joined names of its
  set bits (`0b1101` → `overvoltage, overtemp, overcurrent`); no bit set → the
  idle label (default empty).
- Decoded on the Modbus poll path right after parsing; the value becomes a
  **string** and flows through MQTT / InfluxDB / HA exactly like the existing
  string registers (scale and the monotonic filter are numeric-only and skipped).
- **Pairs with HA typing + alerting** — an enum/bits register is recognised as a
  text sensor, so the invalid numeric `state_class`/`device_class`/unit
  inference is suppressed automatically; and the threshold engine / alertd can
  now act on a decoded state instead of a raw code.
- Threaded through template → autoselect → save → load; +13 tests. Purely
  additive — a register without `enum`/`bits` is unchanged.

## 3.9.0

### 2026-08-13 — Redundant-source failover for virtual meters

A virtual-meter register can now be backed by an **ordered list of redundant
sources** instead of one — the reliability guard for the ESS feed. A single
source outage no longer stops the meter.

```yaml
source: { failover: ["_G_P_SUM3", "fronius.power_active_total"] }
```

- **First-fresh wins** — each rebuild serves the highest-priority candidate that
  is fresh (within that row's freshness bound); a missing/stale candidate is
  skipped in order. The primary is preferred whenever fresh, so recovery
  switches back automatically.
- **Degrades through `on_stale`** — if *no* candidate is fresh the row behaves
  exactly as a single stale source (under `fail` the read is refused — never a
  silently-stale value into the ESS). Composes with the existing freshness
  watchdog and quality block unchanged.
- **Observable** — a change of serving source logs one event (`warn` on drop to
  a lower-priority source, `info` on recovery); the `combined` alias matches
  evcc's name for the same idea. Editor + template save/load round-trip the new
  kind. +9 tests. Existing single-source meters are untouched.

## 3.8.0

### 2026-08-13 — Value-based alerting (threshold engine)

Turns each register's **visual** thresholds — the same `warningLow/dangerLow/
warningHigh/dangerHigh` limits that colour the dashboard — into alert **events**,
delivered over the existing alert path (MQTT + webhook + event log) and onward to
an external notification service for Telegram/SMS. **Off by default**
(`alerts.signals.threshold: false`).

- **Hysteresis state machine** (`multibus/threshold_engine.py`) — *fast to alarm,
  slow to clear*: escalation fires on the raw limit (safety), while clearing to
  normal requires the value to retreat past the boundary by `threshold_deadband_pct`
  (default 2 %). A value hovering at a limit cannot flap. One band per value, so a
  higher severity inherently suppresses the lower one; events fire only on band
  transitions, never on steady state.
- **Reuses the existing `AlertManager`** — a crossing calls the same rate-limited
  `fire()` path as the device/sink/latency/buffer signals; no new channels. Point
  `alerts.webhook_url` at an alertd webhook input and the events flow to whatever
  channels alertd already has. alertd itself is unchanged.
- **Read-only, off the hot path** — evaluation runs in the existing 5 s event
  harvester over each device's live value store; the poll loop is untouched.
- **Live-tunable** from Settings → Alerts (`signals.threshold`,
  `threshold_deadband_pct`, `threshold_alert_on_start`); band state is pruned when
  a register or device goes away so a removed limit can't leave a stuck alarm.
- +36 tests (exhaustive band/hysteresis matrix + AlertManager integration).

## 3.7.0

### 2026-08-12 — Reliability batch: decode & transport hygiene

Correctness at the wire→value boundary and quieter, truthful transport
logging. Every item is **off by default or opt-in**, so existing deployments
behave exactly as before until a template or setting turns it on.

- **Not-available sentinel decode** — a register may declare `nan` (True = the
  data type's SunSpec not-implemented value such as `0x8000`/`0xFFFF`, or an
  explicit raw value / list). A match now reads as *missing* rather than a
  garbage number (e.g. −32768 °C), so a disconnected phase or an unpopulated
  SunSpec model no longer poisons a chart or an average. Float NaN/Inf are
  always dropped.
- **Cumulative-counter hygiene** — an energy register may declare
  `monotonic: true`. A downward glitch on a Wh/kWh/varh counter would look to
  the Home Assistant Energy Dashboard, Victron, or an InfluxDB `difference()`
  like a counter *reset* and inject a huge phantom delta; the guard now drops a
  single downward read (the cache keeps serving the last-good value) while still
  accepting a genuine, sustained reset (meter replaced/rebooted). Enabled on the
  cumulative import/export/total registers of the bundled meter templates (ABB
  B21/B23, Carlo Gavazzi EM24, Eastron SDM120/630, Schneider iEM3000, Fronius
  Smart Meter); `net` registers are left unguarded since they legitimately fall.
- **Edge-triggered reachability logging** — a device going unreachable now logs
  one WARN and emits one `unreachable` event; recovery logs one INFO and a
  `recovered` event; the noisy per-poll-group failure lines dropped to DEBUG. On
  flaky Wi-Fi / an RTU-over-network bridge the log tells you *when* a link
  flapped instead of burying it in repetition.
- **Publish max-interval heartbeat** — `mqtt.heartbeat_interval` (0 = off,
  default): in `changed` mode a steady value is republished after N seconds so
  it keeps a fresh timestamp and Home Assistant does not grey the entity out.
- **Explicit per-register Home Assistant typing** — a register may now declare
  `device_class`, `state_class`, `entity_category`, `enabled_by_default`,
  `icon`, and `suggested_display_precision`; each overrides the unit heuristic,
  and the literal `"none"` suppresses an inferred class. The two discovery
  builders now share one typing helper. Diagnostic registers (model id, firmware
  revision, serial) on the Fronius Smart Meter template are typed as
  `entity_category: diagnostic` with no `state_class` — a text serial no longer
  ships an invalid `measurement` state class. Reactive-energy counters (`kvarh`,
  `kVAh`) are now correctly `total_increasing` instead of `measurement`.

## 3.6.0

### 2026-08-12 — Canonical field naming, auto-canonicalize, reliability hardening

**Uniform field names across every device.** A register's `name` is now drawn
from a canonical dictionary (`docs/canonical-fields.md`, 56 fields) so the same
physical quantity is named the same everywhere — `voltage_l1_n` on every meter
instead of `ull_0` on one and `v_l1` on another. MQTT topics are hierarchical
(`voltage/l1_n`), the InfluxDB field stays the flat canonical name, and
auto-select applies both from the dictionary. A template opts in with
`"canonical": true`; non-canonical or duplicate names surface as load warnings.
All bundled vendor maps (ABB B21/B23, Carlo Gavazzi EM24, Eastron SDM120/630,
Schneider iEM3000) + the Fronius Smart Meter template are canonical.

- **Auto-canonicalize** — one click infers canonical names for a cryptic
  register map from each row's label/name/unit, via a conservative server-side
  classifier (`/api/canonical-fields/guess`) that returns *nothing* when unsure
  rather than a plausible-but-wrong name (verified 0 wrong renames across the
  real vendor maps). In the register + template editors: datalist autocomplete,
  an inline "did you mean …?" hint, and auto-filled MQTT topic + measurement;
  CSV import reports the canonical count.
- **Virtual-meter fail-safe** — `on_stale: fail` option so a vanished/renamed
  source register makes the meter fail safe instead of serving a stale/0 value
  as live into a downstream ESS.
- **Reliability** — the per-device connection lock is released during a read's
  retry backoff, so a slow poll group no longer stalls the realtime group;
  WebSocket broadcast fans out concurrently; DNS resolution is bounded by the
  device timeout; an HTTP fetch that overruns its interval backs off instead of
  tight-looping; HA discovery clears the retained config of a removed register
  (no ghost sensor).
- **Maintainability** — device commissioning + config endpoints extracted from
  `create_api` into `routes/` modules; the soft-delete lifecycle moved to a
  `TombstoneStore` collaborator; the config section setters collapsed to one
  helper. New test coverage for the backfill tool, the tombstone store, and the
  canonical classifier (adversarial cases).
- **Open-source readiness** — `SECURITY.md`, `CONTRIBUTING.md`,
  `CODE_OF_CONDUCT.md`, and GitHub issue/PR templates; internal engineering
  notes kept out of the published tree.

## 3.5.0

### 2026-08-11 — Modbus RTU as a first-class citizen + serial-over-TCP bridge

RTU now has two modes, both shipped and validated live against a real Fronius
Smart Meter 65A-3 (rebranded Carlo Gavazzi EM24) on an FTDI USB-RS485 adapter.
See [`docs/rtu-serial.md`](docs/rtu-serial.md).

- **New `rtu-tcp` transport** (`modbus_client._build_client`): `ModbusTcpClient`
  + `ModbusRtuFramer` tunnels RTU frames over a raw TCP socket, so a device can
  reach an adapter through a network bridge instead of a local `/dev` line.
  Wired through device validation, the ad-hoc probe (Test connection) and
  bus-trace (decoded as RTU wire framing).
- **`serial-bridge` service** (ser2net + a Python supervisor): exposes each USB
  serial adapter as a **stable internal TCP endpoint**, keyed by USB serial or
  (serial-less CH340) physical port-path, persisted across replug/restart.
  Unprivileged (`/dev` bind + cgroup rules), hotplug-aware (udev + periodic
  reconcile), data ports internal-only, control API on localhost. A
  `BRIDGE_EXCLUDE` list guarantees an adapter owned by another service (e.g. a
  BMS) is **never** opened by the bridge.
- **MBG stays unprivileged**: the primary path no longer maps `/dev` — RTU goes
  over the bridge. Direct mode (`devices:` + `protocol: rtu`) remains for static
  setups.
- **Wizard**: Modbus RTU enabled with a mode sub-toggle — *Over network
  (auto-detect)* (default) with a **Scan** button + adapter dropdown that binds
  the device to an adapter's stable endpoint, and *Direct serial*. i18n EN+RO.
- **New endpoints**: `GET /api/bridge/adapters` (scan, degrades gracefully when
  the bridge is down), `GET /api/serial-ports` (local `/dev` for direct mode).

## 3.4.2

### 2026-08-01 — quality_block word-tearing fix (shared datastore lock)

Closes the last open P2 from the v3.4.0 audit. Under `quality_block` the vmeter
serves from a `ModbusSparseDataBlock`, which writes a multi-word value
**word-by-word**; the supervisor's block rebuild (`_push_to_ctx`) ran outside
any lock the server's read path (`getValues`) shared, so a consumer reading a
2-word float32 mid-rebuild could observe a torn hybrid (new high word + stale
low word → a wildly wrong value into an ESS loop).

- **Shared `_store_lock`** now guards both the write (whole block rebuild) and
  the read (`getValues`) — but **only when `quality_block` is on**. The default
  `ModbusSequentialDataBlock` writes each value as one atomic slice, so its hot
  read path stays **byte-identical and lock-free** (zero production impact —
  quality_block is opt-in and off in production).
- **Validated under load** (isolated harness, quality_block ON vs OFF, up to
  400 clients): the lock adds **no measurable latency** — quality_block-with-lock
  and quality_block-without-lock are statistically indistinguishable (p99
  ~40–72 ms, high variance, overlapping). The ~2× slowdown vs the sequential
  block at high client counts is the **sparse block's inherent cost** (dict vs
  slice), present with or without the lock, and irrelevant at production scale
  (~2 clients/vmeter → ~2 ms either way).
- **Deterministic race test** (`test_quality_block_no_word_tearing_under_concurrency`):
  drives the real `_push_to_ctx` + `_store_lock` with an injected inter-word
  delay; with the fix, zero torn reads; without the write-side lock, ~3M torn
  reads/second.

## 3.4.1

### 2026-07-31 — hardening pass from the full-system audit (2 independent audits, adjudicated)

Remediation of the confirmed findings from the v3.4.0 full-system audit (both
audit reports cross-checked claim-by-claim in an internal adjudication). No
unconditional P1 survived v3.4.0; this closes the cluster of conditional
fail-opens and data-integrity gaps.

**Freshness / ESS-safety (the wall-clock + unbounded gaps):**
- **Calc engine integrates on the monotonic clock** — `dt` for rate/integral
  formulas was `time.time()`-based, so a wall step (the 2026-07-28 chrony +138s
  class) between two runs corrupted the derived series written to InfluxDB. Now
  `time.monotonic()`. (No live calc used it yet, but a shipped preset would.)
- **Derived freshness bound is capped** (`MAX_DERIVED_STALE_S = 300s`) — a
  misconfigured huge poll interval could otherwise relax the auto-bound to
  hours and serve dead data as "fresh" to the ESS. Explicit per-row
  `stale_after_s` stays uncapped.
- **`update_instance` rejects non-finite bounds** (`math.isfinite`) like
  `add_instance` — an `inf` `stale_after_s` disabled the freshness watchdog.
- **Modbus write rejects NaN/Infinity** — they survived the min/max envelope
  (every comparison is False) and `struct.pack` would ship the bit pattern to a
  real device. Rejected 422 up front (the encoder's NaN sentinel path is
  untouched — it never comes from a write).

**Fail-closed security:**
- **MQTT TLS fails closed** on both directions (publisher + input) and both
  discovery probes — a `tls_set()` failure no longer falls through to a
  cleartext connect. (Production runs `tls_enabled: false`, so this is a no-op
  live.)
- **Operator role gets URL redaction** too — only admin now sees raw
  URL-embedded credentials from `/api/config`, `/api/config/influxdb`,
  `/api/devices` (was viewer-only).
- **Passkey import guard** — a merge-import (`/api/config/import`) no longer
  silently overwrites `passkeys.json` from a possibly-foreign bundle; only a
  full trusted restore installs it.

**Persistence / integrity:**
- `save_selected_registers` now holds `_file_lock` (the primary shares its file
  with the locked energy/calc writers).
- Backup bundle **includes deleted-device tombstones** (`devices/<id>/device.json`)
  and restores them — export→restore no longer loses delete→restore recovery.
- `events.jsonl` is **0600 + fsync** (was world-readable 0644, unsynced).
- Genuinely non-atomic writers fixed: user device templates and the LKG-meta
  sidecar now temp+fsync+rename.

**Deploy / resource:**
- `docker-compose.yml` uses `${UI_PORT:-8080}` — `docker compose up` no longer
  aborts on a clean host with an unset `.env`.
- WebSocket connections capped (`MAX_CONNECTIONS = 64`) — refused past the cap
  instead of accumulating to FD exhaustion.
- `Dockerfile.test` quotes the `pip install "pytest>=…"` pins (the shell was
  eating them as redirections).
- Corrected the false "no word-tearing" comment on the vmeter datastore write.

**Deferred (documented, not in this release):** HA retained-discovery orphan
tombstoning for removed vmeters/deselected registers (P2, device-delete is
already handled); non-root container + image-digest pinning (need a live-volume
`chown` at deploy — deploy-coordination); P3 docs/version stamps, ~5 dead
methods, 36 unused i18n keys. Verified false positives (rejected): Flux
injection in `/api/history` (validated/escaped) and forced org-admin InfluxDB
token (`ensure_bucket` fails gracefully).

## 3.4.0

### 2026-07-31 — automatic per-row freshness bound from the poll-group interval

The 3.3.4 per-row gate exposed a tuning burden: rows fed by a slow poll
group had to carry a hand-set `stale_after_s` or the meter flapped. 3.4.0
derives that bound automatically:

- **Drivers stamp the poll cadence**: Modbus and HTTP pollers add
  `interval` to every batch item; the store keeps it per entry (push/MQTT
  sources have none). Calculated registers inherit the SLOWEST input's
  interval (a result cannot refresh faster than its slowest input).
- **The provider derives the bound**: `_lookup` returns
  `(value, mono, 2.5 × interval)` — 2.5× tolerates one missed poll plus
  jitter. For dotted cross-device sources the device threshold and the
  cadence bound are combined with max() (both exist to prevent
  false-stale flapping).
- **The vmeter applies a loosening-only cascade** (`_row_bound`): an
  explicit row `stale_after_s` wins outright (may tighten or relax);
  otherwise a derived/source bound may only RELAX the instance floor —
  a realtime row's 0.625s cadence bound must never override the 15s
  instance bound, or a single hiccup would flap the meter.
- **Templates simplified**: the hand-tuned `stale_after_s: 150` rows added
  at the 3.3.4 deploy are removed — the derived bound computes the same
  150s for the 60s slow group, now automatically for any future row.

## 3.3.4

### 2026-07-31 — security-hardening audit remediation

Point-by-point remediation of the 2026-07-31 security-hardening audit
(all findings independently re-verified against v3.3.3 first):

- **P1 — legacy freshness is now fail-CLOSED per row.** The default
  `on_stale: legacy` mode encoded individually-stale rows and judged only the
  NEWEST timestamp, so "A fresh + B expired" kept the server up serving B's
  old words as live to an ESS. Every row that resolves to a value is now
  judged against its own bound cascade (row → source device → instance) and
  one stale/unstamped row stops the whole meter. Missing rows keep the pinned
  gap contract (the production EM24 depends on it); legacy still never
  refuses individual reads. `health_state` follows the supervisor's gate
  immediately instead of waiting for `_last_fresh_ts` to age out.
- **Export/import round-trip regression (introduced in 3.3.3) closed both
  ways**: the sanitized export now also redacts `rest_push.url` (device +
  root) and `influxdb.url`; the merge-import recognizes a URL that is exactly
  the live URL's redacted form and keeps the live original
  (`connection.url`, `rest_push.url`, `influxdb.url`) — a sanitized
  export→import no longer overwrites a working URL with `?api_key=***`.
- **Calculated values keep their timestamps end-to-end**: the calc batch now
  carries `ts`/`mono` (same shape as the poller batch), so InfluxDB stamps
  the point with the OLDEST input's time instead of falling back to `now()`
  for a stale result.
- **Lost-update races serialized**: virtual-meter instance mutations
  (add/update/remove/enable) run under a config lock; builder profile
  save/delete under a profile lock; `save_calculated`, `save_energy_fields`,
  `save_device_poll_groups` and `save_calculated_templates` now hold
  `_file_lock` like the register writer.
- **Template handling hardened**: `_start_one` and the two friendly-name
  fallbacks resolve templates through `_template_path` (a hand-edited
  `template: ../x` can no longer read outside the templates dir); the
  template editor's YAML dump escapes free text (name/source/note) with
  JSON-string quoting, so quotes/newlines can't corrupt the file.
- **Route validation**: discovery unit-sweep/SunSpec/MQTT-browse now
  range-check ports (1..65535) like the scan routes; builder `generate`
  validates `registers` as a list of strings and maps TypeError → 422;
  `package_import_url` restricted to http(s)/github without embedded
  credentials; artifact `file`/`download` params validated and the
  Content-Disposition filename sanitized; the builder stream's `port` accepts
  only `OTA` or a `/dev/...` serial path.
- **Secret redaction**: viewer-role `GET /api/config` and
  `/api/config/influxdb` redact URLs (same convention as `/api/devices`);
  env-override reporting redacts `INFLUXDB_URL`; audit entries redact URL
  VALUES (not just secret key names) and a URL-shaped `target`; the ESPHome
  dashboard URL rejects embedded credentials on save and is redacted in
  settings/status responses.
- **Cleanup**: the ad-hoc MQTT test tears down `loop_stop()`+`disconnect()`
  in a `finally`; per-poll-group `age_s` moved to the monotonic clock;
  http_client's write-only `last_success_ts` removed; `ClockStepGuard`'s dead
  `grace_s` parameter removed; stale "grace window"/"unix_ts" docstrings
  corrected; the vacuous `in_grace` source-text assertion replaced — freshness
  tests are now behavioral (legacy gate, future-stamp rejection in
  `_rebuild_block`/`json_view`/`health_state`).

Not addressed (deliberate): ~40 unused legacy i18n keys (en/ro key sets are
equal; removal is churn without behavior change).

## 3.3.3

### 2026-07-31 — dead-code + loose-ends cleanup (final audit pass)

A dead-code/consistency audit of the day's changes; every finding verified:

- **Restored docs/API.md** — it had been accidentally truncated to 0 bytes
  during the version bumps while six docs still linked to it.
- **Removed ClockStepGuard dead code** — after freshness went monotonic,
  `freshness_now`/`in_grace`/`_offset`/`_grace_until`/`_grace_ceiling`/
  `MAX_TOTAL_GRACE_MULT`/`grace_s` had no production callers; the guard is now
  a minimal step-detector for the diagnostic `clock_step` event.
- **http_client**: `last_success_mono` was stamped even on a FAILED connect
  (would read fresh after a failure) — now only in the success branch; dropped
  a dead `now = time.time()`.
- **`/api/meters` staleness** moved to the monotonic clock and now fails closed
  (was wall-clock ISO, and failed OPEN on a malformed timestamp).
- **`add_instance`** validates the template id through `_template_path`
  (blocks a `../` traversal that bypassed the id regex).
- **`forget_restorable_device`** now runs under the device-mutation lock
  (could race a concurrent restore on the same dir).
- Generated firmware and Modbus/MQTT discovery now range-check ports
  (1..65535); the ESPHome dashboard client closes its login error response;
  sanitized export redacts device connection URLs; builder settings/profiles
  no longer double-audit; several stale comments/docstrings corrected.

597 tests pass.

## 3.3.2

### 2026-07-31 — senior self-review of today's releases

A critical pass over the 3.1.x–3.3.1 changes caught the tail of the
clock-step class the monotonic switch had left behind:

- **Fixed a wall/monotonic mix the 3.3.0 age-display fix missed**: the stale
  event message ("last fresh N s ago") still subtracted a now-monotonic
  timestamp from `time.time()`, so a genuine stale event logged a ~1.7e9-second
  age. It now uses the monotonic clock.
- **Dropped the freshness grace window entirely.** With monotonic freshness a
  real stale is real regardless of any clock step, so gating the stop on the
  grace window was not just unnecessary but mildly harmful — it could delay a
  genuine fail-safe stop for a source that died during a step. The stop now
  fires immediately; the ClockStepGuard is kept only for its diagnostic
  `clock_step` event.
- **Closed the class on the SOURCE side too**: the Modbus/HTTP/MQTT drivers now
  judge their own staleness (and the device-down alert that follows) on the
  monotonic clock, so an NTP step no longer false-marks a healthy source
  down or fires a spurious device-down alert. Absolute `last_success_ts`
  stays wall for display.

604 tests pass, incl. adversarial tests that jump the wall clock and prove
both the virtual-meter freshness and the driver staleness are unaffected.

## 3.3.1

### 2026-07-31 — minor P3 batch (audit cleanup)

Closing the low-severity remainder of the audit, each verified in code:

- **Modbus poller** no longer publishes a late batch after `disconnect()` —
  it rechecks `self.running` between the read and the publish (matching the
  HTTP poller), so a slow read during an edit can't push a stale batch into
  the store the virtual meters serve.
- **ESPHome discovery** no longer reports a silent (timed-out) TCP service on
  port 6053 as an "encrypted ESPHome device"; a timeout is now distinguished
  from a connection reset and the host is dropped, not mislabeled.
- **Operator role** can no longer reach `DELETE /api/devices/restorable/<id>`
  when the id is literally `write`/`test`/`payload-sample` (the live-action
  matcher now excludes the admin-only `restorable` sub-tree).
- **Audit hygiene**: node-YAML config saves (which self-audit key-names only)
  are excluded from the generic body capture, so a pasted literal
  `wifi_password:`/OTA key inside the YAML never lands in `audit.jsonl`.
- **FD hygiene**: the ESPHome dashboard client closes HTTP error responses,
  and the InfluxDB backfill closes its urlopen response.

603 tests pass.

## 3.3.0

### 2026-07-31 — monotonic freshness + serialized device mutations

Two structural hardenings that close whole classes of finding for good.

**Monotonic freshness clock (definitive clock-step fix).** Every driver now
stamps a monotonic timestamp (`mono`) alongside the wall measurement time;
the store and calculated registers carry it (calc inherits the oldest input's,
None when none), and the virtual meter judges freshness as
`time.monotonic() - mono <= bound` at every site — the Modbus block, the
quality-block age, the supervisor's legacy stop, `json_view` and
`health_state`. Because `time.monotonic()` is unaffected by wall-clock/NTP
steps, freshness is now IMMUNE to a step of any size in either direction by
construction — no rebasing, no grace window needed for correctness. A value
with no monotonic stamp fails closed (not-fresh). The wall `ts`/`timestamp`
fields are unchanged (display/InfluxDB). The ClockStepGuard remains only to
log a `clock_step` diagnostic event; it no longer gates the freshness verdict.

**Serialized device mutations.** create/update/delete/restore each do a
check-then-act across validate → persist → client-swap → registry; they now
run under one lock (via a signature-preserving decorator), so two concurrent
requests can't orphan a client's poller threads or leave 2× pollers
double-publishing every value.

598 tests pass, incl. an adversarial test that lies about the wall clock and
proves the freshness verdict depends only on the monotonic clock.

## 3.2.0

### 2026-07-31 — Lot F: audit hardening (P2 + P3 batch)

Working through the thorough audit's remaining findings (each verified in
code; the two P1s shipped in 3.1.6). 597 tests pass.

**Security / secret hygiene**
- Viewer roles no longer see credential-bearing URLs: `http_url`, the REST
  sink url and `rest_push.url` are redacted in the device list; `/api/status`
  redacts `http_url` for every role; the alerts `webhook_url` is redacted for
  non-admins.
- Snapshot ZIPs, the LKG bundle and restored config files (config.yaml,
  passkeys.json) are written `0600` — no more world-readable secrets in
  `config/snapshots/`. Existing `audit.jsonl`/`passkeys.json` are tightened
  to `0600` on load.
- Importing a sanitized backup no longer wipes per-device secrets or the
  webhook token: the merge refills stripped `connection.password`/headers and
  `rest_push` headers per device, and keeps the live `webhook_url` when the
  imported one is its stripped prefix.
- The IP allowlist now also gates the unauthenticated SPA shell; device
  restore re-validates the tombstone through the create-time SSRF/LAN checks;
  a non-ASCII login username no longer crashes the auth path (which would
  have skipped lockout accounting).

**Reliability / correctness**
- The clock-step grace window is now bounded — a clock stuck in a correction
  loop can no longer suppress the freshness fail-safe indefinitely.
- `add_instance` rejects non-finite/non-positive `stale_after_s`/`max_hold_s`
  (an `inf` bound would defeat the watchdog), matching `update_instance`.
- Virtual-meter `stop()` joins its supervisor and the restart branch rechecks
  the stop flag — a disable/delete mid-tick can't orphan an unsupervised
  server on the port.
- Config-file writes hold the file lock (no half-written `config.yaml` from
  two concurrent saves). The HTTP-JSON `json_view` reads the step-rebased
  freshness clock. `PATCH` is now audited and snapshotted. ESPHome discovery
  validates the port range.

Deferred (noted for a dedicated change): full device-CRUD mutation
serialization (needs a careful handler refactor) and end-to-end monotonic
freshness timestamps (the definitive fix for the whole clock-step class).

## 3.1.6

### 2026-08-01 — two P1s from the thorough audit round

- **Path traversal → arbitrary file write via the Energy endpoint (P1).**
  `POST /api/energy/fields?device=<id>` fed the id straight into
  `device_registers_path`, which joined it raw — `?device=../../../tmp/x`
  wrote a JSON file outside the config tree (unauthenticated on the
  trusted-LAN default). The 3.1.3 `_safe_device_id` guard covered the
  tombstone callers but NOT this path. Fixed at the chokepoint:
  `device_registers_path` now validates the id as a single safe segment
  (protecting all seven callers), and the energy endpoints 404 an unknown
  device.
- **Missing-timestamp staleness laundering (P1).** A value with no driver
  measurement time had its store timestamp fabricated as `now()` (in both the
  poller store-write and the calculated-register path), which the vmeter then
  read as fresh — defeating the fail-safe. The store now carries a separate
  numeric freshness clock `ts` (None when the driver gave no time; calculated
  registers inherit the oldest input's), and the vmeter reads it and fails
  closed on None. Display timestamps are unchanged.

590 tests pass.

## 3.1.5

### 2026-08-01 — freshness guard: the 'hold' policy site too

A third independent audit (reviewing the 3.1.3 tree) confirmed the 3.1.4
future-timestamp fix and found one data-serving site it had missed: the
`hold` staleness policy served a last-good value while `now - held_ts <=
max_hold_s`, which a backward clock step turns negative — extending the hold
by the step size. That branch now uses the same `_is_fresh` guard
(`0 <= now - held_ts <= max_hold_s`), so a held stamp from before a backward
step can't stretch the hold. The audit also verified 3.1.4's other freshness
sites, tombstone/`_safe_device_id` path safety and the 0600 files as healthy.
587 tests pass.

## 3.1.4

### 2026-08-01 — freshness future-timestamp guard (ESS-critical)

Independent audits (running against an older checkout, but the finding holds
on HEAD) surfaced a residual in the virtual-meter clock-step handling: the
3.1.2 `freshness_now()` rebasing covers the grace window, but AFTER grace a
store timestamp captured *before a backward clock step* is in the future
relative to the new wall clock, so `now - ts < 0` slipped through as fresh —
a dead source could read as live to the ESS for up to the step size.

Every freshness verdict now rejects a future timestamp: fresh requires
`0 <= now - ts <= bound` (helper `_is_fresh`), applied in `_rebuild_block`,
the supervisor's legacy stop check, `json_view` and `health_state` — the
latter two now also read the step-rebased clock. Genuinely fresh data still
rides a step; a dead source stays stale in both step directions, verified
adversarially. 586 tests pass.

## 3.1.3

### 2026-07-31 — regression sweep (path-traversal fix)

A post-change review of the restore feature found — and fixed — a
**self-introduced path-traversal**: `DELETE /api/devices/restorable/<id>`
with an id of `..` mapped to `config/devices/..` = the config dir and
`shutil.rmtree`'d the ENTIRE configuration. Now every id that maps to a
`config/devices/<id>` path is validated as a single safe segment (no `..`,
`/`, `\`, NUL); the restore endpoint maps a bad id to 422, not 500.
Regression-tested so it can never come back.

Also verified clean after the 3.1.2 audit fixes: the virtual-meter freshness
guard is correct in BOTH clock-step directions (stale never looks fresh —
adversarially checked), audit-log rotation still produces 0600 files,
generated-YAML quoting leaves UTF-8 (Romanian diacritics) intact, and the
delete tombstone preserves connection secrets at 0600 so a restore is
complete.

## 3.1.2

### 2026-07-31 — second audit pass (verified fixes)

Another cross-checked audit (external models + in-code verification; false
positives rejected). Six genuinely-valid fixes; 581 tests pass.

- **Virtual-meter freshness is now fully clock-step immune** — the earlier
  guard only held the instance-level *stop*; the per-register freshness in
  `_rebuild_block` and the quality-block age still used raw wall-clock, so a
  jump could momentarily mark fresh rows stale or report a false age. The
  guard now exposes a rebased `freshness_now()` used across the whole verdict;
  the grace window is floored at 5 s so a sub-second meter still rides a step.
- **`passkeys.json` and `audit.jsonl` are created 0600** (identity material,
  matching how `config.yaml` is already handled).
- **Generated-YAML quoting escapes ALL control characters** (incl. NUL/DEL),
  not just newlines/tabs — a hostile label can't break out of the scalar.
- **ESPHome discovery rejects a truncated HelloResponse** (requires the full
  declared body) — no false-positive from a partial frame.
- **`MODBUS_STALE_AFTER_S`** documented in `.env.example` and compose.
- **Builder UI**: status fetch checks `response.ok` (a real HTTP error no
  longer renders as the "disabled" form), and settings labels are associated
  with their inputs (`for`/`id`).

Rejected as non-issues after verification: influx buffer in backups (runtime
state, by design), passkeys in the sanitized export (already correct — it
travels only with secret-bearing backups), ESPHome URL SSRF (admin-only,
consistent with the app's trusted-LAN model).

## 3.1.1

### 2026-07-30 — audit hardening pass (security · backup · reliability)

A cross-checked review (internal 5-domain audit + three independent external
models, every finding verified in code before acting) produced three fix lots.
Output stays byte-identical on the data path; 569 tests pass.

**Security & backup**
- **Sanitized config export** now strips `esphome.password` and the token
  from `alerts.webhook_url` (endpoint kept so a restore still works) — a
  "share-safe" backup no longer carries the ESPHome dashboard credential.
- **Backup/restore completeness**: snapshots and the export ZIP now include
  `builder_profiles.json`, the virtual-meter templates under
  `config/templates/`, and `calculated_templates.json`; `passkeys.json`
  travels with secret-bearing backups — a disaster restore no longer loses
  hardware profiles, emulated meters, or WebAuthn logins.
- **Adopt** no longer echoes the live MQTT broker password to the browser:
  `/api/builder/generate` returns a sentinel that `/api/devices` resolves
  server-side.

**Reliability & correctness**
- ESPHome discovery hardened: full-length varint protobuf lengths, exact
  3-byte header reads (a fragmented peer no longer aborts the sweep), a
  soft-fail per host, and IPv4/IPv6-correct result sorting.
- The Builder's blocking dashboard login moved off the asyncio event loop
  (WebSocket compile/flash streams no longer risk a stall).
- Module caches in the Builder routes are lock-guarded; virtual-meter
  quality age clamps at 0 across a backward clock step; generated-YAML
  scalar quoting escapes newlines/tabs.

**Devices — restore a deleted device**
- Deleting a non-primary device now keeps its FULL definition (a tombstone:
  connection + template + routing, beside the register selection), not just a
  stray registers file. A "Deleted devices (restorable)" card on the Devices
  page lists them with one-click **Restore** (rebuilds the exact device) and
  **Forget** (drops the kept settings for good — no more orphan dirs).
- Fixed a latent mismatch: re-adding an id whose kept registers belong to a
  DIFFERENT template now re-seeds from the assigned template instead of
  decoding against the wrong map.

**Ops & UI**
- Standalone `docker compose up -d` works on a fresh host (the external
  stack network moved to `docker-compose.override.yml.example`).
- `.env.example` + manual document `TZ` and the `ESPHOME_*` variables.
- Builder console caps its buffer (a huge compile log can't freeze the
  tab), the node list shows a loading state, icon-only actions carry
  `aria-label`s, and status-pill text colors come from theme variables.
- Manual §15 now spells out exactly what a backup does and does NOT include.

## 3.1.0

### 2026-07-24 — Device Builder (ESPHome-backed node firmware)

A new **Device Builder** card on the Devices page turns the gateway into a firmware authoring point
for remote ESP32/ESP8266 nodes — RS485/Modbus readers at other sites that
publish back over MQTT. An external, stock **ESPHome** container does the
compiling; the gateway drives it entirely over its HTTP/WS API (no shared
volume, no new Python dependencies), so enabling the feature is one URL in
Devices → Device Builder. Off by default; everything degrades gracefully without it.

- **Node management** — list (incl. mDNS-discovered adoptables), import
  YAML, editor with server-side validation, live-log console for
  compile / OTA flash / device logs (WebSocket relay), artifact downloads.
- **Generate from template** — the differentiator: pick any Modbus device
  template + register subset and get firmware YAML (uart/modbus/
  modbus_controller with correct value types, byte order, scale folded into
  filters, poll groups → update_interval/skip_updates) publishing scalars to
  explicit per-register topics.
- **One-click Adopt** — the same wizard also creates the PAIRED gateway
  side: a user device-template and an MQTT-input device with byte-identical
  topics, so data flows in with zero double configuration.
- **USB web flasher** — first-time flashing from the browser via a locally
  vendored esp-web-tools (no CDN/cloud), with Improv Wi-Fi provisioning over
  the same cable (`improv_serial:` is part of every generated firmware).
- **Hardware profiles** — shareable board/pin presets for the wizard
  (`config/builder_profiles.json`), plus two safe built-ins.
- **Fleet** — "Update all" streams ESPHome's rebuild+OTA of every outdated
  node through the same console.
- **Security** — YAML content and command streams are admin-only under
  auth; every state change and stream lands in the audit log; secrets are
  redacted everywhere (the secrets.yaml helper only ever appends missing
  keys and never logs values).
- Compose ships the `esphome` build-engine service by default (dashboard
  port unpublished — the gateway proxies everything); `ESPHOME_URL` seeds
  the feature on a fresh deploy, so it works with zero configuration.
- **LAN discovery for ESPHome nodes** — Discover devices gains an "ESPHome
  nodes (native API)" sweep: unicast probing of port 6053 with a pre-auth
  plaintext hello for identity (Docker-friendly — no mDNS required);
  adoptable nodes can be imported into the Builder in one click.

## 3.0.0

The 3.0.0 line — successor to the Janitza UMG 512 monitor under the
**Multi-Bus Gateway** name (same engine, new identity). Dated entries below,
newest first.

### 2026-07-10 — relicensed to AGPL-3.0

- **License change**: the project is now **GNU Affero General Public License
  v3.0** (was PolyForm Noncommercial 1.0.0). It is free and open-source under
  the AGPL — commercial use is allowed, but distributing a modified version, or
  offering it as a **network/SaaS service**, requires making the **complete
  source code** available to those users under the same license. The
  paid-commercial-license model no longer applies.
- `LICENSE` is the verbatim AGPL-3.0 text; the full FSF notice header was added
  to every first-party source file (90 files). README badges and license
  sections (EN + RO) updated. No code behavior change.

### 2026-07-10 — sessions, canonical address & illustrated guide

Post-hardening follow-ups within 3.0.0:
- **7-day sliding sessions** (was 12 h) — the session cookie renews on each
  request, so day-to-day operators aren't re-prompted for login constantly.
- **Canonical-address redirect** (`ui.canonical_url`) — a client-side steer
  onto the canonical HTTPS hostname so cookies, passkeys and HSTS bind to one
  origin; a `?local` escape hatch (sticky `mbg-stay-local` flag) keeps the raw
  IP reachable when DNS or the proxy is down.
- **Illustrated UI guide** (`docs/GHID-UI.md`) — a page-by-page walkthrough
  with per-page screenshots captured from the live production instance.
- Docs: MANUAL §18c (what consumers see when a source is lost), an R&D
  integration test plan & procurement list, and a pinned Zigbee coordinator
  recommendation.

### 2026-07-07 — hardening & performance pass

Pre-release hardening of 3.0.0: a nine-domain senior architecture review and a
seven-domain performance audit (both adversarially verified), then fixes.
Output remains byte-identical; 503 tests pass.

#### Correctness & safety (from the architecture review)
- **Virtual meters are read-only**: writes are refused with a Modbus exception
  so a consumer cannot inject a value (e.g. a false grid reading into an ESS
  control loop).
- **Restart equivalence**: the boot path resolves each device's template
  byte-order exactly like the runtime path — a non-big device no longer decodes
  word-swapped garbage after a restart.
- **Staleness is never laundered**: the value store carries the measurement
  time (not callback time); MQTT-in drops retained deliveries by default;
  calculated registers inherit the oldest contributing input's freshness.
- **Config lifecycle**: device edits are transactional (a failed edit can't
  drop the device); publishers are resolved live on shutdown so the InfluxDB
  buffer flushes; `update_ui_security` validates-then-commits.
- **Reconnection**: pollers restart unconditionally after a blip; the influx/
  mqtt monitor threads resume instead of dying on a stale stop flag; MQTT-in
  uses `connect_async` so a broker down at startup is retried.
- **Security**: response headers (CSP/HSTS/X-Frame/nosniff); audit-CSV
  formula-injection escape; session revocation on password change; operator
  role matcher segment-anchored; SSRF redirect policy (no HTTPS→HTTP downgrade,
  strip auth cross-host); passkey opaque-origin rejection; a pre-auth OOM via
  unbounded body buffering closed; snapshot download gated even when auth is off.
- **Drivers**: `reg.scale` applied consistently on HTTP/MQTT-in; NaN/inf
  rejected on every driver and never published; the InfluxDB unit heuristic
  tests most-specific first (VA is no longer voltage, varh no longer reactive
  power); poison replay chunks (4xx) are dropped instead of blocking the buffer.

#### Performance / constrained hardware (from the perf audit)
- GZip on responses (register catalog ~988 KB → ~40 KB over the LAN).
- `threading.stack_size(512K)` before spawning threads (virtual footprint at
  40 threads ~320 → ~32 MB).
- Poll-group interval floor (50 ms; `0` refused) — sub-second is preserved for
  the one control-loop register.
- Register catalog memoized + served with an ETag (304 on revalidation; no
  event-loop stall on UI boot / device switch); SPA shell cached on mtime.
- Calculated-register ASTs compiled once at load (−65 % per eval).
- One `TemplateRegistry` (was loaded twice); production image ships runtime
  deps only (227 → 213 MB).
- Documented constrained-hardware profile & capacity envelope (MANUAL §18b):
  an RPi 3 comfortably runs ~4–5 devices + ~3 virtual meters at realtime ≥ 1 s;
  the single GIL at a fast cadence — not RAM — is the only wall.

### 2026-07-06 — initial release under the Multi-Bus Gateway name

First release under the **Multi-Bus Gateway** name (successor of the
Janitza UMG 512 monitor; same engine, new identity). Highlights vs 2.7.0:
multi-device southbound (Modbus TCP/RTU-master, HTTP/JSON, MQTT-in),
device-template catalog, composite virtual meters with staleness policies
and an in-band quality block (61440, convention v1), calculated registers,
REST push, diagnostics page (frame-level bus monitor, register probe,
SunSpec walk, error taxonomy), MQTT topic browse + json_path picker,
config snapshots/rollback/semantic-diff/last-known-good, audit trail,
admin/operator/viewer roles, passkeys (WebAuthn), /metrics (Prometheus),
reverse-proxy support (ui.trusted_proxies), built-in HTTPS, MQTT TLS
(mutual), IP allowlist, and a gated Modbus write path with dead-man leases.
