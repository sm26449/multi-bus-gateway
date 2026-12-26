# What each alarm means, and what to do

*[Română](alarms.ro.md)*

**Analysis → Alarms** lists what is wrong now and what happened that nobody has
acknowledged. *Acknowledge* says you have seen it: it repairs nothing and switches
nothing off. An alarm that is over leaves the list once it is acknowledged; the last
500 are kept under it.

The list works by itself. **Being told on the phone does not:** on a fresh install
sending alerts is off. Switch it on in **System → Settings → Alerts**, and give the
alerts somewhere to go: an MQTT topic or a web address.

There are two levels, error and warning. In the tables, … stands for a name or a number. The
texts are in English in both languages of the interface.

## Devices

| Alarm | What it means | What to do |
|---|---|---|
| `down — …` | the gateway has read nothing from the device for 45 s (120 s after a start). The reason follows | Power, cable, address. The reason says where to look: *does not answer* = power or address; *refused* = the port; *no Modbus answer* = unit id, A/B wires, speed and parity. A device that sleeps with the sun raises no alarm at night. New device? [replace-device.md](replace-device.md) |
| `read latency … ms exceeds … ms` | the device answers slowly (default limit 1000 ms) | A busy bus or a slow logger: longer intervals in ⋯ → **Polling…**, fewer measurements, or a higher limit in Settings → Alerts |
| the name of a fault or an alarm of the device | the device itself reports it, through a field its template marks as an alarm | Read the manual of the device for that code. The gateway only passes it on |
| `above danger limit …`, `above warning limit …`, `below danger limit …`, `below warning limit …` | a value passed a limit you set. Off until you switch on *Value thresholds* in Settings → Alerts | Check the value on the spot. A wrong limit is changed in ⋯ → **Measurements…** |
| `PQ event …` | a meter recorded a voltage dip, swell or interruption. It is over by the time it is shown | Look at the event in Analysis → Power Quality, then acknowledge |

## Serial buses

| Alarm | What it means | What to do |
|---|---|---|
| `line errors …/min (frame, parity, overrun, break) over …/min` | what arrives on the wires is damaged | Speed and parity equal on every unit, termination at both ends only, shield, distance from power cables. Two units with one address also do this |
| `bus silent for … s while asked (limit … s)` | the gateway asks and nobody on the bus answers | The wire is cut, A and B are swapped, or everything on it is without power |
| `… TCP reconnects in … s (limit … per 10 min)` | the connection to the serial bridge drops again and again | The network or Wi-Fi to the bridge; another program connected to the same port |

## Virtual meters

| Alarm | What it means | What to do |
|---|---|---|
| `not serving — its consumers get no live answer for … s (source stale beyond the hold)` | who reads this meter (an inverter, for example) gets nothing and goes to its own safe state | Repair the source device: it has its own alarm |
| `serving HELD values for … s (its source is stale)` | the last good values are given for a short time | Same as above, sooner |
| `no request from its consumer for … s — the consumer stopped polling (lost its meter?)` | nobody asks for the values any more | The consumer: is it on, does it have the right address and port. One that sleeps at night does this too |

## Rules and writes

| Alarm | What it means | What to do |
|---|---|---|
| `rule '…' cannot apply … on …: … failures in a row (…)` | the device does not take what the rule sends; the protection may not work | The reason is in brackets: writes off, device locked, no answer. Try the command by hand from the device |
| `evaluation failed: …`, `rule '…' could not be loaded and is inactive: …` | this rule does not decide anything | Open it in Configuration → Rules, correct it, save |
| `rules.yaml could not be loaded — ALL rules are inactive until it is repaired: …` | **no rule works** | Restore the last restore point, or repair the file |
| `armed rule(s) … stopped (…) — nothing was released: their targets hold their last values.` | rules disappeared from the file; the devices keep the last value they were given | Bring the rules back, or set the safe value from the device page |
| `no rule is deciding` | the rules engine has stopped | Restart the gateway and keep the log for a report |
| `rule … left armed: …`, `rule … left armed and … did not take the safe values (…)` | a rule was switched off, but its device was not put back to the safe value | **Check the device** and send the safe value by hand |
| `…: the safe value after its write lease (… …) has not been confirmed for … s (… attempts): …` | a temporary write ended and the device did not confirm its return | **Check the device.** It is tried again until it answers |
| `sequence …: …` | a sequence was cut short, by a restart for example | Look at the state of the plant before you start it again |

## MQTT and InfluxDB

| Alarm | What it means | What to do |
|---|---|---|
| `MQTT` `down — not responding` | no connection to the broker: Home Assistant and other programs see old values. The alarm does not say why | System → Settings → MQTT: address, user, password. The log names the cause; `docker compose ps mosquitto` |
| `InfluxDB` `down — not responding` | the history is not written; points wait for at most 120 minutes | `docker compose ps influxdb`, and is the [disk full](disk-full.md)? |
| `InfluxDB rejects writes (auth/bucket) — token rotated or bucket missing; points are buffering until fixed` | the token or the bucket is wrong | System → Settings → InfluxDB: paste the right token |
| `store-and-forward buffer … points exceeds …` | many points wait | InfluxDB is away or slow: see the two rows above |
| `… point(s) dropped (store-and-forward buffer full or too old) — raise the buffer size/retention` | that part of the history is lost | Bring InfluxDB back; the hole stays |
| `… point(s) rejected by InfluxDB (field-type/schema conflict) — check the field types, not the buffer` | a value changed its type (number, text) after a change of model | Give the measurement another name, or use a new bucket |

## The gateway

| Alarm | What it means | What to do |
|---|---|---|
| `the disk is almost full: … MB left for …`, `the disk is full, nothing can be saved in …: make room, then save again` | soon, or already, nothing can be saved | [disk-full.md](disk-full.md) |
| `config.yaml failed to load — running on last-known-good/defaults; saves disabled until repaired`, `config.yaml could not be reloaded — the running configuration was kept; saves disabled until repaired` | the file is damaged, by a hand edit for example; the gateway runs on the last good copy | Restore a restore point ([troubleshooting.md](troubleshooting.md#container-restarts-or-will-not-start)) |
| `config.yaml written by … but … is running — saving from this version drops newer settings` | an older version runs on a newer configuration | Go back to the newer version before you save anything |

Not here? The event log (**System → Status → Events**) has the lines before it;
[troubleshooting.md](troubleshooting.md) goes by symptom. For programs:
[alerts-webhooks.md](alerts-webhooks.md).
