# Upgrading and downgrading

How to move between gateway versions without losing configuration — and the one
trap to know about before going *backwards*.

## Upgrading (3.x → newer 3.x)

An upgrade is just a new image over the same mounted config:

```bash
# published image (default): pin the release in .env, pull it, restart on it
sed -i '/^#* *MBG_VERSION=/d' .env && echo 'MBG_VERSION=3.120.1' >> .env
docker compose pull multi-bus-gateway
docker compose up -d multi-bus-gateway

# from source: same, with a local build
git pull && docker compose build multi-bus-gateway && docker compose up -d multi-bus-gateway
```

The line in `.env` holds for every later `docker compose up`; `latest` follows
the newest release. (Written in front of one command, `MBG_VERSION=…` counts for that
command only.) **Rolling back** needs the `config` directory from before
the update as well, so copy it first, with the gateway stopped: the steps are in
[operations.md → Rolling back](operations.md#rolling-back).

Your configuration lives outside the container (`./config` bind mount:
`config.yaml`, per-device register selections, templates, virtual meters,
snapshots), so nothing about an upgrade touches it.

Configuration is **additive-forward across 3.x**: the loader reads only the
keys it knows and fills defaults for anything missing, so an older
`config.yaml` always loads on newer code, and new features arrive **opt-in**
(disabled until you enable them). Unknown keys are ignored at load time — a
config carrying keys from an even newer version still parses.

Since 3.24.2 every save stamps `config_version` (the writing gateway's
version) into `config.yaml` — see the downgrade section below. The stamp is
informational: loading never depends on it, so the compatibility contract is
exactly the above. (Device *templates* additionally carry a `schema_version`,
and newer template schemas are rejected with a clear error.)

## 3.98 → 3.101 — what to know before upgrading

No config migration: nothing in `config.yaml` is renamed. Act on these:

**Access and security**
- **`/metrics` answers loopback only** unless the scraper is admitted. A
  Prometheus on another host now gets **403**: add its IP or subnet to
  `security.metrics_allowlist` (opens `/metrics` only), or have it admitted
  by a set `security.allowlist`. See MANUAL §17.
- **Passkey and password logins share one lockout per IP.** A locked-out IP
  gets `429 {"error": "locked_out", "retry_after_s": N}` from passkey
  `login/finish` too, and a malformed passkey assertion now counts as a
  failed login (it used to be a 500).
- To let the gateway switch a CAN interface (Settings → CAN), grant
  `--cap-add NET_ADMIN` **and** `MBG_CAN_NET_ADMIN=1`; without them nothing
  changes (MANUAL §5.5).

**Backups, restores and reloads**
- **A restore or an import locks every write path by default**
  (`lock_writes=true`): after it, unlock each device deliberately. Locking
  also suspends the rules that write (an over-voltage rule included) until
  you unlock. A script that restores and expects writes to continue must
  send `lock_writes=false`; `dry_run=true` shows what would be unlocked.
- An import or restore now **starts added devices and stops removed ones**
  without a restart. A device whose connection the bundle moved keeps its
  old connection and **refuses writes (403) until a restart**; a command
  still queued for a device that was rebuilt is refused (409).
- **A reload is a clean load:** a section you deleted from `config.yaml`
  returns to its default on the next reload or apply (it used to keep the
  old in-memory value). A reload of a file that cannot be read is refused
  and the running configuration is kept.

**Data**
- **InfluxDB: a numeric `<field>_code` beside each enum/bits field.** The
  text stays in the field it always had (string); the raw code is written
  as a float under `<field>_code` (absent when no code can be recovered).
  New fields appear in the device's measurement; nothing existing changes
  type. See [influxdb-schema.md](influxdb-schema.md).
- A counter that steps **back** by a little is held, not adopted as a reset;
  a lasting step back is adopted after 1 h.
- An installation's voltage and frequency averages skip units that are
  asleep or read 0.
- A unit counts as **online** only while its fastest-polled values are
  fresh: a unit kept "online" by a slow metadata register now reads offline
  — the Status counts can drop.
- **Home Assistant:** a disabled device announces nothing; its retained
  discovery configs are cleared once. A virtual meter's discovery is
  re-sent only on a broker reconnect or a configuration change (it was
  republished every few minutes).
- Optional MQTT throttling (`mqtt.min_interval_s`, `deadband_pct`,
  `throttle_poll_groups`) is **off** unless set.
- Updated bundled templates (Seplos V3 tap 1.10.0 with `valid_min` /
  `valid_max` plausibility bounds, UMG 512 1.1.0 with monotonic counter
  flags) reach a device only through **⋯ → Update from template…**.

**Alerts**
- **Virtual-meter alerts are on by default** (`alerts.signals.vmeter`):
  not serving, serving held values, consumer lost. With alerting enabled
  they fire after the upgrade; tune `alerts.vmeter` (or per meter in
  `virtual_meters.yaml`) or set the signal to `false`.
- The InfluxDB *dropped points* alert now names its cause (a schema/field
  type rejection or a full buffer).
- Successful commands are logged at INFO; repeated no-op commands and
  refused logins are coalesced in the audit; the audit keeps 2 MB per file
  (current + 5); successful health-probe requests no longer appear in the
  access log.

**Rules**
- A rule's "the read-back already matches" now needs a read-back taken
  **after** the rule's last write; a rule may write once more where it used
  to trust an older read-back.

**UI**
- **The navigation moved:** Dashboard · Assets (Devices, Virtual Meters,
  Virtual BMS) · Configuration (Rules, Templates) · System (Diagnostics,
  Settings) · Status. Page addresses (`#/devices`, `#/vmeters`, `#/config`…)
  are unchanged; a device's dashboard view is `#/dashboard/<device>`. A UI
  automation that clicked the old top-level tabs must open the group first.

## 3.92 → 3.98 — what to know before upgrading

No config migration: every device, topic, bucket and Home Assistant id keeps
its name. What changes on the first start, and what an API client or an
automation may notice:

**On the first start**
- Two settings are written into `config.yaml`, each with one INFO log line:
  `influxdb.heartbeat_interval: 600` (an unchanged value is written to
  InfluxDB again every 10 minutes in `changed` mode; `0` turns it off) and a
  `preview:` section (`max_requests: 4`, `listen_s: 10`, the budget of the
  read check in Add Device). The file is written like a save from the UI, so
  **comments and YAML anchors in it are dropped** — keep a copy if you rely
  on them. In a high-availability pair, upgrade both nodes to the same
  version.
- The next save also writes `identity_scope: legacy` (and `gateway.id` when
  one is set) and `primary_device:`. `legacy` keeps today's names; only a
  fresh install uses the `gateway` scope (`mbg/<gateway>/devices/<id>`,
  bucket `<gateway>-<id>`). Changing the scope later names new devices only.
- A fresh install no longer creates a Janitza UMG 512 device; an existing
  install keeps its device #1.

**Devices and writes**
- **New devices are write-locked**, and so are devices adopted from MQTT
  discovery, new installations and restored devices (a restored one also
  with its command bindings off). Unlock each one deliberately. Devices you
  already have keep their setting.
- **A bus that a device only listens on is never transmitted on.** Test, the
  unit sweeps, the SunSpec walk and a bridge's scan answer 409 there, and a
  save that would poll such a bus is refused. Disable the listener first if
  you really mean to poll.
- **A register that a command writes cannot be written raw** (Home
  Assistant entity, `POST /api/devices/{id}/write`, admin and `unguarded`
  included). Home Assistant drops such an entity; use the command.
- **`POST /api/devices/{id}/write`** refuses what can never be written (an
  HTTP device, a read-only bus such as a tap) with **400** before the write
  lock's **403**. Raw writes queue per device and may answer 409
  (`superseded`, `expired`, `cancelled`), 429, 503 or 504.
- **MQTT commands complete asynchronously:** read `<prefix>/cmd/result` for
  the outcome. The retained `cmd/<name>/state` holds only what was applied.
- Turning a device's MQTT output or its Home Assistant discovery off now
  removes its Home Assistant entities.

**API clients**
- `PATCH /api/devices/{id}` is new and **requires `If-Match`** (428 without
  it, 412 when stale). The other device writes accept `If-Match` (412 when
  stale) and behave as before without it. An ETag does not survive a
  restart: read the device again.
- Saves are checked more strictly, each refusal a 422 at its field: the
  advanced connection keys have ranges, the primary meter's `retries` is a
  whole number 0..10, `POST /api/pq/config` needs `poll_s` ≥ 30, topic
  prefixes must be valid and must not overlap another one, a REST push
  header sent with its masked value under a new name is refused, an
  installation role must be a device type id. Values already stored are not
  judged again until a save changes them.
- A device keeps its protocol class: a Modbus device without a template can
  no longer be turned into an HTTP or MQTT device with `PUT` — create a new
  one.

**In the UI**
- The device page's tabs are **Live · Data · Setup · Diagnose**; editing is
  in the **Edit** dialog (⋯ → Edit…, or the **E** key). Bookmarks to the old
  Connection, Outputs, Attributes and Meters tabs open Setup at that section.
- Add Device is a new dialog (Connection, Check, Name & save); serial ports
  are picked from a list of the host's ports.

`rules.recheck`, `commands.raw_lanes` and the environment variables
`MBG_RULES_RECHECK` / `MBG_RAW_LANES` are not settings: if a file holds them
they are ignored with one log line and dropped by the next save.

## 3.92 — the Device Builder moved out (breaking)

- ESP flashing, ESPHome builds and the node list moved out of the gateway;
  they are the separate project [multi-bus-gateway-esphome](https://github.com/sm26449/multi-bus-gateway-esphome). The Builder card, `/api/builder/*`,
  the USB flasher and the `ESPHOME_*` variables are gone.
- The bundled compose no longer starts an `esphome` container. If you keep
  your own copy of `docker-compose.yml`, its `esphome` service and
  `esphome-config` volume can go (back the volume up first if it holds node
  YAMLs you want to keep). Remove `ESPHOME_*` lines from `.env`.
- An `esphome:` block in `config.yaml` is ignored (one log line at start)
  and dropped by the next save; nothing to do.
- To link to the new service from Devices, set **Settings → Security → ESP
  nodes service** (`ui.nodes_url`, e.g. `/nodes/`). Put it behind the same
  login by having the reverse proxy ask `GET /api/auth/forward`.

## 3.86 — the template decides how a unit is shown

No config migration. What you may notice:

- **Duplicate installation totals stop.** A field whose template says how
  it combines is no longer also combined by the name rules. On a bank read
  with `seplos_bms_v3_rtu_tap`, `energy_remaining` stops at once and
  `power_active_total` after **Update from template** on the installation
  (an existing unit keeps the totals it was seeded with). Read
  `pack_energy_remaining` / `pack_total_power` instead. Their last retained
  message stays on the broker; clear it with
  `mosquitto_pub -r -n -t '<totals topic>/power_active_total'` (and
  `…/energy_remaining`).
- **Labels and totals from an improved template** reach existing units only
  through **Update from template** — since 3.87 the installation page
  announces it when there is something to apply and shows the changes
  first; what a unit *shows* (the `display` block) changes at once.

## 3.84.0 — audit hardening: what you may notice after upgrading

No config migration. Behaviour changes an operator can observe:

- **Restoring a snapshot (or importing a backup) that changes credentials
  now logs every session out** — including other browsers/devices. The
  admin doing the restore keeps their session (it is re-issued). This
  closes the gap where a stolen cookie survived "restore last week's
  snapshot to kick the attacker". Passkeys of accounts that no longer
  exist are pruned, and a passkey login now carries the account's
  *current* role, not the one frozen at enrollment.
- **Home Assistant may lose a number/select entity** it should never have
  had: discovery no longer advertises a writable register whose value
  depends on a live scale factor (`scale_from`) or that a command writes
  first, unless an enabled HA-faced command fronts it. Writing those raw
  produced wrongly-scaled values; use the command entity instead. HA
  writes also enforce the template's `write_allowed` set and refuse
  values the encoder would have silently clamped — a payload that
  "worked" before by being mangled is now rejected (see the gateway log).
- **The operator role can run template commands** (`POST
  /api/devices/{id}/commands/{name}`, dry-run, and the power-limit
  alias). Group fan-out stays admin-only.
- On a login-off box "secured" with `API_KEY`, the config GETs
  (`/api/config`, `/api/config/influxdb`, `/api/config/alerts`) now
  REDACT URL-embedded secrets unless the key is presented — a script that
  read the raw webhook/Influx URL anonymously must send `X-API-Key`.
  A settings save that round-trips the redacted form keeps the stored
  secret.
- Rule timing (rate limit, reassert, staleness) runs on the monotonic
  clock: an NTP step no longer delays a reassert or expires an override
  early. `fast` steps and stale safe-wants are exempt from
  `min_interval_s`. Operator clamps now also cap `on_stale` wants.
- A clean container stop now really writes every active write-lease's
  safe value (it used to skip the write and still clear the lease file).
- The bundled broker ships an ACL scaffold (`mosquitto/config/acl.example`)
  — opt-in, see security-hardening §4. Grafana and ESPHome are pinned in
  compose instead of `:latest`.

## 3.81.0 — the bundled stack requires credentials (breaking)

Only installs that run the **bundled** `docker-compose.yml` stack are
affected; a gateway pointed at your own broker/InfluxDB is not.

What changed:

- Mosquitto no longer accepts anonymous clients. `MQTT_USERNAME` and
  `MQTT_PASSWORD` in `.env` are required — `docker compose up` refuses to
  start the broker without them — and the password file is regenerated from
  them at every start (on the `mosquitto-data` volume).
- `DOCKER_INFLUXDB_INIT_PASSWORD`, `DOCKER_INFLUXDB_INIT_ADMIN_TOKEN` and
  `GF_SECURITY_ADMIN_PASSWORD` have no built-in default any more; they must
  be in `.env`.
- MQTT Explorer (no login of its own) starts only with `--profile debug`
  and listens on `127.0.0.1` when it does. Its image is tag-pinned.
- `STACK_BIND` (default `0.0.0.0`) prefixes the broker, InfluxDB and Grafana
  port mappings; `STACK_BIND=127.0.0.1` keeps them host-local.

Migration, in order:

1. Add to `.env` (copy the lines from `.env.example`):

   ```
   MQTT_USERNAME=mbg
   MQTT_PASSWORD=<a long random secret>
   ```

   and make sure the three Influx/Grafana values are present (they were
   already there if you copied `.env.example` when you installed).
2. `docker compose up -d` — the gateway reads `MQTT_USERNAME`/`MQTT_PASSWORD`
   itself (they are passed through as config overrides), so it reconnects
   with credentials on the same start. Check `docker compose logs mosquitto`
   for `mosquitto version … running` and the gateway's MQTT dot in the UI.
3. Give the same credentials to **every other client** of that broker: Home
   Assistant's MQTT integration, Node-RED broker nodes, Telegraf, scripts.
   Until you do, they are refused with `not authorised` and their retained
   topics simply stop updating — nothing is deleted.
4. If a dashboard host reached MQTT Explorer on `:4000`, start it with
   `docker compose --profile debug up -d` and reach it through an SSH
   tunnel or on the host itself; it never had a login.
5. Optional: extra broker users for third-party clients —
   `docker compose exec mosquitto mosquitto_passwd -b /mosquitto/data/passwd <user> <pass>`
   then `docker compose kill -s HUP mosquitto`. The first user is rewritten
   from `.env` at each start; the others persist on the volume.

Rolling back to 3.80.x restores anonymous access to the broker as before —
remove the credentials from the other clients only if you go back.

## From 3.105.1 to 3.120.0

**Before:** stop the sequences that run and wait for commands held for a time to end. Copy the whole `config` directory, with the
gateway stopped, and keep the 3.105.1 image. A backup export is not enough here: imported rules arrive in shadow mode.

**After:** look at *Automations → Rules* (each rule armed or in shadow as it was), at *Status*, and, if you have one, at the preview of
the Virtual BMS before you arm it.

**What changes for a script or another program:**

| Where | Before | Now |
|---|---|---|
| `mbg/sequences/<id>/run` | any message started it, also an empty one or `START` | only a JSON object: `{}` or `{"params": {…}}` |
| The topic of a command | an empty message ran it | an empty message is ignored; `{}`, the value (`70`) or the parameters (`{"value": 70}`) run it, as before |
| A device with several sources | the map of a switched-off source could describe a write | the first enabled Modbus source writes, with its own map; if it does not run, 409 and nothing is written |
| A time of day (`format: hhmm`, after *Review and apply*) | `555` | `"05:55"`, with `num: 555` beside it in the API |
| `live.units[…].actual` of a rule, its MQTT event, `rule_event` in InfluxDB | the raw register | the value of the command; a text when the register holds none of its values, and then InfluxDB gets no `actual` |
| `POST …/mode`, `…/enable`, `…/force` of a rule with `If-Match` | the header was not read | 412 when the rule was changed since; read it again |
| State of charge of a Virtual BMS | a pack without a capacity hardly counted | a plain average when a pack has no capacity |

**A device or an installation called `drm`:** its formulas go on reading it. The grid operator's order has the same name in formulas, so the DRM
page refuses inputs until the device is added again under another id.

**Going back to 3.105.1:**

1. With no order of the grid operator in force, put the rules that follow DRM in shadow. Then, while 3.120.0 still runs with the broker
   connected, remove the DRM inputs and take the quick actions off MQTT and Home Assistant: the older version cannot take their
   retained topics away (`mbg/actions/…`, `mbg/drm/state` and their discovery topics). Look in the broker that they are gone.
2. Stop the gateway and put back the `config` directory from before the update. **Do not start 3.105.1 on the directory of 3.120.0:** a
   rule with *Do not stop while…* would stay armed without that protection, a rule or a sequence that uses `state_is()` fails, a
   sequence perhaps after its first commands, and the first save drops the newer settings.
3. Start 3.105.1 and look at the rules before you arm anything.

## From 3.120.0 to 3.120.1

| Where | Before | Now |
|---|---|---|
| A sequence with a command that was not confirmed (*unverified*) | the next command ran | it aborts and undoes, unless a `wait_until` or `check` on that device came true in between, or the step says `unverified: continue` ([rules.md](rules.md#310-sequences-commands-in-order)) |
| The rule that follows the page DRM | `drm.export_limit_w` and the meter, with its sign | works as it is; `drm.room_pct` as its signal follows the sign and is safe when the meter goes silent ([rules.md](rules.md#316-one-order-for-the-whole-plant-drm)) |
| DRM with an input that was never read | the connection limit held | the order is not known: nothing raises the inverters, and `export_limit_w` is `null` in the API and over MQTT |
| `PUT /api/drm` while a contact is closed | saved at once | 409 with `effects` when it acts at once; send it again with `accept` |
| Ending a stop | the contact had to be known as released | its board has to answer and show it released |
| A Virtual BMS with a pack left out that says 0 A | the other packs went on | that side stays 0 for the bank |
| `override_s` or `force` over MQTT on a rule of the `safety` layer | it paused or forced the rule | refused, with an alert; `clamp` and `enabled: false` are as before, and so are the page and the API |
| A rule whose device holds the value, but whose other registers (an enable flag) are not read | it counted as held | asked for, and after 30 s written once |
| A write with a lease while the disk is full or broken | written, the lease only in memory | 503, nothing written; stops and safe values still go out |
| A lease that ended, and the device reads another value than the safe one | closed | asked again, more and more seldom, with an alarm |
| `max_on_s` of a rule | not looked at during a force or without a reading | holds then too |
| A CSV or YAML map with a table it does not know (`fc` = `43`), or two word orders | read as holding registers, ABCD | the row is left out, or the import stops, and says why |
| Two solar sources that read the same device | counted twice | counted once; the next save of the setup asks to remove one |

Going back to 3.120.0: put a rule that reads `drm.room_pct` in shadow first, or write the older signal in it. 3.120.0 does not know the name, and the rule would only hold.

## Downgrade warning

Going back to an older version is where data can be lost — **silently**:

- Older code *loads* a newer `config.yaml` fine (unknown keys are ignored).
- But the first **save** from older code rewrites `config.yaml` with only the
  keys that version knows. Any key introduced later — a new section, a new
  option you had enabled — is **dropped without a warning**. The same applies
  to newer per-register options in the register files.

- A rule is read without the options the older version does not know, and an
  armed one **stays armed without them**.

So an older version is started only on the `config` directory from before the
update: the steps are in
[operations.md → Rolling back](operations.md#rolling-back).

## Snapshots and the boot seatbelt

You rarely need to prepare for an upgrade manually, because the gateway
snapshots itself:

- **Automatic snapshots** — after every successful config mutation (debounced,
  so a burst of edits produces one snapshot), a verbatim ZIP of the whole
  config bundle (config.yaml, per-device registers, templates, virtual meters)
  is written to `config/snapshots/` (kept: 50, file mode `0600` — snapshots
  include secrets; they are restore points, not sharing exports).
- **Last known good (LKG)** — a separate snapshot stamped only after the app
  has booted **and stayed healthy**.
- **Boot seatbelt** — at startup, a `config.yaml` that no longer parses is
  restored from the LKG automatically and boot retries once, so a bad manual
  edit or a torn write can't brick an unattended box. Additionally, a corrupt
  file detected at load falls back to the in-process `.yaml.good` copy, the
  broken file is preserved as `config.yaml.bad`, and **saves are disabled**
  until it's repaired (surfaced in `/api/status` → `config`).

Restore, download, diff ("what changed since this snapshot") and delete are all
in **System → Settings → Backup & Restore → Snapshots & Rollback**.

## Non-root containers (3.24.1+)

The gateway process runs as a dedicated non-root user (uid 10001; the
serial-bridge as 10002 in `dialout`). Two things follow:

- **Config volume ownership is automatic.** The entrypoint starts as root
  only to `chown` the mounted `/app/config` to the app user, then drops
  privileges (`setpriv`) — fresh installs and upgrades need no manual
  `chown`. Only if you override the container user (`docker run --user`)
  must the host directory ownership match that user.
- **Port `:502` needs one sysctl.** It is a privileged port, and the app no
  longer runs as root — add `net.ipv4.ip_unprivileged_port_start=0` as a
  *per-container* sysctl (already present in the shipped `docker-compose.yml`
  and the README `docker run` example). It applies inside the container's own
  network namespace only; no capabilities, no host-wide change. Ports ≥1024
  (the default 1502–1512 range) need nothing. Symptom of a missing sysctl: a
  virtual meter on 502 logs a bind `PermissionError` while meters on 1502+
  serve fine.

## Downgrades and the config version stamp (3.24.2+)

Every save writes a `config_version` stamp (the writing gateway's version) as
the first key of `config.yaml`. If you **downgrade** and the file carries a
newer stamp, the gateway loads it fine — unknown keys are simply not read —
but logs a warning, raises a `config-downgrade` alert, and flags it in
`/api/status` → `config.written_by_newer`: **the next save from the
older version silently drops every setting the newer version introduced.**
Either upgrade back before saving, or accept the loss knowingly. (There is no
migration framework; the stamp exists precisely so a downgrade+save can no
longer lose settings *silently*.)

## Field-naming note (3.6+)

Since 3.6.0 the bundled vendor templates use **canonical field names**
([canonical-fields.md](canonical-fields.md)) — the same physical quantity is
named the same on every device (`voltage_l1_n` everywhere), and the name drives
the MQTT topic and the InfluxDB field.

Upgrading the app does **not** rename anything on a configured device: register
selections are per-device copies, and template updates are not retroactive. But
if you **re-assign** an updated template to a device (or import a canonical
map), its MQTT topics and InfluxDB field names change — update any dashboards,
automations or queries keyed on the old names at the same time.

See also: [config-reference.md](config-reference.md) · [MANUAL.md](MANUAL.md) ·
[canonical-fields.md](canonical-fields.md) · [API.md](API.md)
