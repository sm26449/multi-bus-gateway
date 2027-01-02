# Operating the gateway

Day-2 work on a running Multi-Bus Gateway: moving between versions and
back, what to back up and how to put it back, where the logs and health
signals are, how to remove everything cleanly — and what your consumers see
while the gateway is down. Install paths are in [install.md](install.md);
symptoms and fixes in [troubleshooting.md](troubleshooting.md).

## Upgrading

An upgrade is a new image over the same mounted `./config`; nothing about it
touches your configuration (the loader is additive-forward across 3.x — see
[upgrade-guide.md](upgrade-guide.md)).

```bash
# published image: pin the release in .env, pull it, restart on it
sed -i '/^#* *MBG_VERSION=/d' .env && echo 'MBG_VERSION=3.120.1' >> .env
docker compose pull multi-bus-gateway
docker compose up -d multi-bus-gateway

# from source
git pull && docker compose build multi-bus-gateway && docker compose up -d multi-bus-gateway
```

`MBG_VERSION` accepts a version (`3.120.1`), a minor line (`3.120`) or
`latest`; `docker compose build` ignores it. Naming the service keeps the
bundled broker/InfluxDB untouched. Running the RTU bridge? It carries the
same tag, so pull and restart it in the same breath:
`docker compose --profile rtu-bridge pull serial-bridge && docker compose
--profile rtu-bridge up -d serial-bridge`. (The bridge image carries the same `X.Y.Z`, `X.Y` and
`latest` tags as the gateway, so one `MBG_VERSION` pins both.)

After the restart the new version is at the bottom of every page of the UI
(and `version` in `/api/status`); the log does not name it. The next save stamps `config_version` into `config.yaml`.

## Rolling back

An older version does not know what a newer one added. Started on the newer
`config` directory it leaves those settings out, and says nothing: an armed
rule can lose a protection it was given (*Do not stop while…*, for example)
and **stays armed**. The first save then drops them from the files. So an
older image always goes with the `config` directory from **before** the
update. Keep both at every update: with the gateway stopped,
`cp -a config config-before-X.Y.Z`.

1. Read what your version needs in the
   [upgrade guide](upgrade-guide.md) (for 3.120:
   [going back to 3.105.1](upgrade-guide.md#from-31051-to-31200)).
2. Put the armed rules in shadow and end the actions that are active, so that
   each device is at its safe values. Look at the devices, not only at the page.
3. Stop the gateway and change the directory and the version **together**:
   ```bash
   docker compose stop multi-bus-gateway
   mv config config-of-the-newer-version
   cp -a config-before-X.Y.Z config
   sed -i '/^#* *MBG_VERSION=/d' .env && echo 'MBG_VERSION=3.105.1' >> .env
   docker compose pull multi-bus-gateway
   docker compose up -d multi-bus-gateway
   ```
   Put your older version in place of 3.105.1. The pin in `.env` also keeps a later `up -d` from moving forward again.
4. Check the devices and every rule, one by one. The rules are armed or in
   shadow **as they were before the update**; what you changed since is in
   `config-of-the-newer-version`.

**No copy from before the update?** Put every rule in shadow and lock the
writes (*Settings → Security*) before you change the version, then compare each
rule with what you want before you arm it. The older version logs
`config.yaml was written by gateway … settings introduced after … will be
DROPPED by the next save`, raises a `config-downgrade` alert and flags
`/api/status → config.written_by_newer`. A snapshot taken on the newer
version is for going forward again: restore it there, never on the older one.

## What to back up

Three things, and all three are needed to rebuild a machine: the gateway's
**`./config`**, the **`.env`** beside `docker-compose.yml` (the stack's four
passwords are in no backup of the gateway: keep a copy in a password safe),
and the **database**, if you want the history.

Everything the gateway itself owns is in the mounted `./config`. *Export* is
the backup you download, *restore point* the snapshots the gateway takes by
itself:

| File | What it holds | Export | Restore point |
|---|---|---|---|
| `config.yaml` | devices, installations, bridges, outputs, security, alerts | yes, without secrets unless you ask | yes |
| `selected_registers.json`, `devices/*/selected_registers.json`, `devices/*/sources/*/selected_registers.json` | the measurements each device reads | yes | yes |
| `device_templates/` | your own device register maps (the bundled ones are in the image) | yes | yes |
| `templates/` | your own virtual-meter templates (the three shipped ones are in the image) | yes | yes |
| `virtual_meters.yaml` | virtual meters | yes | yes |
| `rules.yaml`, `sequences.yaml` | rules and command sequences | yes; every rule **in shadow** | yes, as they are |
| `quick_actions.yaml` | the actions of the Actions page | yes; an import presses none, and one that is active ends first, with its safe value | yes |
| `drm.yaml` | what each input of the grid operator's equipment means | yes; an import takes it only where none is set up | yes |
| `calculated_templates.json`, `canonical_fields_user.json` | saved formulas, your standard names | yes | yes |
| `attributes.yaml` | facts about the equipment: site, installations, devices | yes; coordinates only with the network identity | yes |
| `mqtt_discovery.json` | what the MQTT finder looks for and ignores | yes | yes |
| `passkeys.json` | passkeys | only with secrets | yes |
| `service_tokens.json` | the tokens of other programs | **no**: make new ones after a move | no |
| `certs/`, `opcua/` | this machine's certificates | no: made again; OPC UA clients must trust the new one | no |
| `devices/*/device.json` | what a deleted device keeps for its *Restore* | no | yes |
| `role.json` | the role of this machine | no | no |
| `audit.jsonl`, `audit-machine.jsonl` | what people did, what programs did (each 2 MB × 6 files) | no: copy them if you need them | no |
| `events.jsonl`, `alarms.json` | the event log, the alarm list with its history | no | no |
| `snapshots/` | the restore points: automatic, manual, last known good | no | — |
| `sessions.json`, `write_leases.json`, `rules_state.json` with its second copy `rules_state.bak.json`, `influx_buffer.jsonl` and other working files | what the gateway remembers while it runs | no: worthless or wrong elsewhere | no |

The export names what it left out in its `manifest.json` (`not_included`),
and the page says it after the download.

Two ways to capture it, both valid:

- **A backup export** — **System → Settings → Backup & Restore → Export** (or
  `GET /api/config/export`): one ZIP with every row marked *yes* above.
  Secrets are stripped by default; `include_secrets=true` (admin, audited;
  the API key only while login is off) keeps them and adds `passkeys.json`.
  The addresses of your devices are in it either way. Keep one off the box.
- **A copy of the directory** — `tar czf mbg-config-$(date +%F).tgz config`
  while the gateway runs is fine (every writer is atomic), but stop it first
  if you want `sessions.json` and the Influx buffer consistent too.

**With the ESP nodes page** ([install.md, section J](install.md#j-esp-nodes-boards-installed-from-the-browser)) there
is one more backup to make, because no backup of the gateway has it: on that page, **Activity → Download a backup**
(admin). The zip holds each board's wiring and names, the kept builds, and the passwords the boards were built with, so
keep it where `.env` is kept. Without it a board keeps working, but it can only be changed by installing it again over
USB. To put it back, follow
[that project's steps](https://github.com/sm26449/multi-bus-gateway-esphome/blob/main/docs/history.md#backup-and-restore),
then open the page and see that every board is listed, online, and with its version.

### The history and the other volumes

The bundled services keep their data in named volumes, which are in neither
copy: `mosquitto-data` (retained messages), `influxdb-data` +
`influxdb-config` (**your history**), `grafana-data` (dashboards),
`serial-bridge-data` (the adapter port map), `mqtt-explorer-config`. Docker
puts the project's name in front (`multi-bus-gateway_influxdb-data` when the
directory is `multi-bus-gateway`; `docker volume ls` shows yours), and
`docker run -v` with a name that does not exist makes an **empty** volume
without a word. So let Compose find them. In the directory of
`docker-compose.yml`:

```bash
# back up the history: stop the database, pack its two volumes, start it again
docker compose stop influxdb
docker compose run --rm --no-deps --user 0 -v "$PWD":/backup --entrypoint tar influxdb \
  czf /backup/influxdb-$(date +%F).tgz -C / var/lib/influxdb2 etc/influxdb2
docker compose up -d influxdb
ls -lh influxdb-*.tgz                         # a few hundred bytes means an empty volume
tar tzf influxdb-$(date +%F).tgz | grep influxd.bolt
```

While the database is stopped the gateway keeps the points (120 minutes, at
most 200 000) and writes them when it is back.

Putting it back **replaces** what the volumes hold:

```bash
docker compose stop influxdb
docker compose run --rm --no-deps --user 0 -v "$PWD":/backup --entrypoint sh influxdb \
  -c 'a=$(ls /backup/influxdb-*.tgz | tail -n 1); tar tzf "$a" > /tmp/list && grep -q influxd.bolt /tmp/list \
      && find /var/lib/influxdb2 /etc/influxdb2 -mindepth 1 -delete && tar xzf "$a" -C / && echo "restored from $a" \
      || echo "NOT restored: look at the lines above"'
docker compose up -d influxdb
```

It takes the newest archive of the directory, and reads it to its end before it deletes anything: a missing, broken or empty
archive leaves the volumes as they are. The users and the token come
back with it: they are those of the backup, not the ones in a new `.env`.

Grafana the same way, with `grafana`, `var/lib/grafana` and, for the check, `grafana.db`.

**How long the history is kept.** A bucket the gateway makes keeps every point for `influxdb.raw_days` (365 days; Settings →
InfluxDB; 0 = for ever). Older history stays as one row every 5 minutes, with the mean over time, the lowest, the highest
and the last value, in a second bucket without expiry, `<bucket>_5m`. A bucket that exists is never altered by itself:
Settings → InfluxDB → *How long the history is kept* lists each one, with a button that gives it the setting. Making it
shorter is refused until the archive holds everything that would be deleted.

A bucket made before 3.104 has **90 days**: press *Keep 365 days* there, or its older points are deleted. By hand:

```bash
docker compose exec influxdb influx bucket list                                   # copy the ID of the bucket
docker compose exec influxdb influx bucket update --id <ID> --retention 0         # 0 = forever
```

## Restoring

**A snapshot** (same host, same volume; rules come back as they were, armed
ones included, unless you lock the writes): **System → Settings → Backup & Restore →
Snapshots & Rollback**, pick one, *Diff* to see what a rollback undoes,
*Restore*. The restore first takes a `pre-restore` snapshot, so it is itself
reversible, and writes the bundle verbatim through the validated writer.

**A backup ZIP on a fresh host** — the disaster-recovery path of
[MANUAL.md §15](MANUAL.md#15-config-safety-snapshots-rollback-backup): bring
up a fresh gateway (with your saved `.env`), log in with the first-run password, **System → Settings → Backup &
Restore → Import** the ZIP. The import first checks the bundle with the
same rules the settings pages apply (allowlist and proxy entries must
parse, the webhook must be http(s), HTTP sources must be on the LAN, rules
must validate — a bad bundle is refused before anything is written), then
merges over the live config (stripped secrets survive, wherever they sit),
takes a `pre-import` snapshot. It answers `restart_required: true`
whenever the configuration has any device besides the primary one, so on
almost every machine; restarting is safe and settles it:
`docker compose restart multi-bus-gateway`. A sanitized export asks you to
re-enter secrets; `passkeys.json` is only honoured from a with-secrets
bundle.

**Rules and sequences** in the bundle are added to those that exist here.
Every imported rule arrives **in shadow**: read its preview, then arm it.
A rule that is armed here is not replaced; one that would not pass a save is
left out, and the page names it with its reason. A backup made by an older version
holds no rules: the page says so and the rules that are here stay. Not in the
bundle: the tokens of other programs (make new ones in Settings → Security)
and the history.

**A manual copy** — when the UI is not reachable at all:

```bash
docker compose stop multi-bus-gateway
tar xzf mbg-config-2026-09-23.tgz          # recreates ./config
docker compose up -d multi-bus-gateway      # the entrypoint chowns it for uid 10001
```

Ownership needs no fixing by hand (the container does it at start); only a
`docker run --user` deployment must match the directory owner itself.

**The gateway's identity survives a restore.** A snapshot restore or a
backup import keeps this gateway's `gateway.id` and `identity_scope` (the
names new devices get) unless you ask for the bundle's
(`restore_identity=true`), so restoring one gateway's backup onto another
does not make them announce the same topics and entities.

**A deleted device.** Deleting a device keeps its definition
(`devices/<id>/device.json`) and its register file. Right after the delete
a toast offers **Undo** for 10 s; later, ⋯ → **Deleted devices: restore…**
(on the Devices list or a device page) opens the **Restore** dialog. Each
deleted device is listed with when it was deleted and how many measurements
it had; one that cannot come back as it was says why, in the restore's own
words, before you click. A restored device rebuilds
exactly — connection, template, register selection — except that it comes
back **write-locked** with its **command bindings off**: unlock them from
its ⋯ when ready. A REST push it had resumes with it. API:
`GET /api/devices/restorable?check=true`.

## Logs

```bash
docker compose logs -f multi-bus-gateway          # follow
docker compose logs --since 1h multi-bus-gateway  # recent window
docker compose logs multi-bus-gateway | grep AUDIT
```

- Every service in the compose uses the `json-file` driver capped at
  **10 MB × 3 files** (the `x-logging` anchor), so logs cannot fill an
  appliance disk. Older lines rotate away — anything you need to keep,
  ship elsewhere.
- Line format: `<timestamp> - <module> - <LEVEL> - <message>`, timestamps in
  the container's local time (UTC unless you pass `TZ` to the gateway
  service).
- **`AUDIT` lines** (3.80.0) mirror every entry of `config/audit.jsonl` —
  logins (including failures and `locked out`), passkey events, every
  Modbus write, exports/imports, snapshot restores — with user, IP, action
  and status, secrets redacted. The same trail is on the **Status** page
  (admin) and as CSV at `GET /api/audit/export.csv`.
- Debug level: `python main.py --debug` on bare metal; in Compose, add
  `command: ["python", "main.py", "-c", "config/config.yaml", "--debug"]`
  to the gateway service in a local override.
- The **event log** (`config/events.jsonl`, up to 30 000 entries or 8 MB; the Status page shows the last 300)
  is the operator-facing subset: read failures, sink connects/disconnects,
  virtual-meter lifecycle, rollbacks, alerts.

## Health and metrics

Neither needs a login (a probe cannot log in). `/health` answers everybody
the IP allowlist admits, when you set one. **`/metrics` answers only the
gateway's own machine** until you name others in `security.metrics_allowlist`
(or in `security.allowlist`); anyone else gets 403.

**`GET /health`** — the container probe. The body's `status` is the worst of
the virtual meters and of every enabled device, with `devices` (counts:
`judged`, `ok`, `degraded`, `down`, `asleep`), a `modbus` block for the
primary meter's data and per-meter entries. A device that sleeps with the
sun, or that is disabled, is not judged:

| HTTP | `status` | Meaning |
|---|---|---|
| 200 | `ok` | every device answers, meters serving and fresh |
| 200 | `degraded` | a device is down, stale or not yet connected, or a meter is serving with a stale source — a correct fail-safe, not a fault |
| 200 | `down` | **every** device is down: the machine works, nothing is measured |
| **503** | `down` | an **enabled virtual meter is not serving** — something a restart may fix |

Watch `status`, not only the code: a dead device never fails the probe: restarting the container cannot
fix your wiring, and the freshness watchdog already protects consumers. The
Dockerfile `HEALTHCHECK` (every 30 s, 30 s start period, 3 retries, follows
`UI_PORT`) is what `docker compose ps` reports as `healthy`/`unhealthy`; an
unhealthy container is **not** restarted by `restart: unless-stopped` — that
policy acts on exits.

**`GET /metrics`** — Prometheus text: `gateway_device_up / poll_rate /
reads_total / errors_total / read_latency_ms / staleness_seconds / health`,
`gateway_mqtt_connected / published_total`, `gateway_influx_connected /
written_total / buffer_points / dropped_total`, `gateway_vmeter_up /
requests_total / request_rate / errors_total / connections / quality`,
`gateway_clock_offset_seconds` and `gateway_clock_answer_age_seconds` (only with an NTP server set; the offset only
while it is known), `process_resident_memory_bytes`, `process_cpu_seconds_total` (the gateway's own),
and per listen-only (rtu_tap) bus `gateway_bus_frames_total / crc_errors_total /
orphan_frames_total / exception_responses_total / resync_dropped_bytes_total /
inferred_windows_total / writes_seen_total / paired_across_junk_total /
unpaired_responses_total{bus=...}` — once per bus, not
repeated on every tapped unit.
`gateway_device_up` is the device's state: 1 while it gives data (or sleeps with
the sun, as an inverter does at night), 0 once it is silent, even with the
connection still open. Counters and health only, never configuration. `GET /api/status` (login
required when auth is on) carries the same plus `config` (`healthy`,
`saves_disabled`, `bad_file`, `written_by`, `written_by_newer`).

## Uninstalling

Removing the gateway completely, in the order that leaves nothing behind:

1. **Let Home Assistant forget the devices first.** Deleting a device in the
   UI clears its retained discovery so HA drops the entities; do that for
   each device and virtual meter while the gateway still runs. Otherwise HA
   keeps orphaned entities you delete by hand under Settings → Devices.
2. **Stop and remove the stack** — profiles included, so the bridge goes too:
   ```bash
   docker compose --profile rtu-bridge --profile debug down -v --rmi all   # containers, network, images AND the named volumes
   sudo rm -rf ./config                             # your configuration, snapshots, audit trail
   ```
   `down -v` deletes `influxdb-data` and `grafana-data` — export what you
   want to keep first. Without `-v` the volumes stay for a later reinstall.
   If you joined an existing network with the overlay, `down` leaves that
   network alone.
3. **Clear retained MQTT topics** — only if the broker survives (your own
   broker, or the bundled one without `-v`). With `retain: true` (the
   default) the last values, availability and discovery configs stay on the
   broker forever. Wipe them with an empty retained publish per topic:
   ```bash
   # inventory first
   mosquitto_sub -h 192.168.1.10 -v --retained-only -t 'multibus/#' -t 'meters/#' -t 'mbg/#' -t 'homeassistant/#'
   # then clear (repeat per topic; a loop over the inventory works)
   mosquitto_pub -h 192.168.1.10 -r -n -t 'mbg/gateway/status'
   ```
   What to look for: `<mqtt.topic_prefix>/#` (default `mbg/gateway`; an older install `multibus/umg512` —
   values, `status`, `availability`, `alert`, `vmeter/<id>/state`,
   `pq/event`), each non-primary device's own prefix (default pattern
   `mbg/devices/<id>`), `mbg/#` (endpoint aggregates `mbg/endpoints/<id>/…`),
   and the discovery configs under `mqtt.ha_discovery.prefix` (default
   `homeassistant`): `homeassistant/+/mbg_dev_<device>/+/config` for
   devices, `homeassistant/sensor/multibus/+/config` for the primary's
   sensors, `homeassistant/+/janitza_vmeter/+/config` for virtual meters.
   Add any `mqtt.compat_aliases` prefixes you configured.
4. Bare metal: `systemctl disable --now multi-bus-gateway`, remove the unit,
   the checkout and the `mbg` user.

## When the gateway is down

What each consumer sees while the process is stopped, crashed or being
upgraded — and what to expect when it returns
([MANUAL.md §18c](MANUAL.md#18c-what-consumers-see-when-a-source-is-lost)):

| Consumer | While down | On return |
|---|---|---|
| **Virtual-meter clients** (Victron, Fronius, PLC) | the TCP port is closed — *connection refused*, exactly like an unplugged meter; their own meter-loss fail-safe engages | servers start with the instances, but serve only once the source is fresh (`fail`/`sentinel`/`hold` per policy); consumers reconnect on their own |
| **Home Assistant** | the broker publishes the Last-Will: `<prefix>/status` = `offline`, so every entity whose availability points there goes **unavailable** (device entities also carry `<device prefix>/availability`); retained values stay visible as the last known state | `online` is re-asserted retained, discovery republished, the change cache cleared so the full state is republished |
| **MQTT automations** | value topics stop updating; a retained value carries no freshness stamp — gate on `<prefix>/status` | first publish after reconnect is a full state |
| **InfluxDB / Grafana** | a **gap** in every series (never a flat line) | points buffered before the stop are replayed from `config/influx_buffer.jsonl` with their original timestamps |
| **REST push / `GET /api/meters/<id>`** | no pushes; the feed is unreachable | pushes resume on the interval |
| **Alerts** | none can be sent — the MQTT LWT is the only signal | `device`/`sink` recovery alerts fire only if a down alert had been sent |

A planned restart (`docker compose up -d` on a new tag) is a few seconds of
the above; the shutdown disconnects devices in parallel and flushes the
Influx buffer before exiting, so nothing is lost. Recreating the container
also drops every virtual-meter connection — schedule upgrades when the
consumers can tolerate the blink.

See also: [install.md](install.md) · [troubleshooting.md](troubleshooting.md) ·
[upgrade-guide.md](upgrade-guide.md) ·
[reliability.md](reliability.md)

The commands on this page are checked by `tests/meta/test_doc_commands.py`.
