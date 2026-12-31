# What a program may rely on (API 1)

The REST API has two parts. **What is listed here stays as it is** while the number is the same. Everything else in [API.md](API.md)
serves the gateway's own pages and may change in any version. Need something that is not in the list? Ask for it in an issue.

## Pin the number

```
GET /api/values?device=grid
MBG-API: 1
```

Every answer of a route under `/api/` says the number in the same header; one that is refused at the door (no login: 401) may not. Send it with **every request**, and a gateway that no longer keeps that number answers
`400` before the route does anything (signing in comes first, and the refusal of a write is in the audit): a program made for another version cannot write to an inverter what it did not mean.

```json
{ "detail": { "errors": ["the program asks for API 1, this gateway keeps 2"], "api": 2, "oldest": 2 } }
```

Without the header all works as before. `GET /api/contract` gives the number, the version and the list below, with types, for a program to read.

## The rule

- **Not a break, the number stays:** a new route, a new field in an answer, a new optional parameter, a new word in a text such as `health` or `reason`, a wrong value put right.
  A program ignores fields it does not know, and treats an unknown word as "something else".
- **A break, the number goes up:** a listed route or field taken away or renamed, another type, unit, sign or meaning, a parameter that becomes required.
  The [changelog](../CHANGELOG.md) then says **BREAKING**, and what to change.
- **Security comes first:** a hole is closed at once, also when a program has to change for it.
- A test asks every line of the list of a running gateway, and refuses a version that takes one back under the same number.

## The list

Types: number, text, yes/no, object, list; "or null" also means it may be absent; "any" is a number, a text or an object, as the device or the command has it. Signing in and roles: [API.md](API.md#authentication--roles).

| Route | Fields |
|---|---|
| GET `/health` | `status` text; `devices.judged` number or null; `devices.ok` number or null; `devices.degraded` number or null; `devices.down` number or null; `devices.asleep` number or null; `role.role` text; no sign-in needed |
| GET `/api/contract` | `api` number; `oldest` number; `version` text; `stable` object; this list |
| GET `/api/status` | `version` text; `devices[].id` text; `devices[].name` text; `devices[].enabled` yes/no; `devices[].connected` yes/no; `devices[].health` text |
| GET `/api/devices` | `devices[].id` text; `devices[].name` text; `devices[].enabled` yes/no; `devices[].template` text; `devices[].endpoint_id` text; `devices[].kind` text; `devices[].commands` list; `devices[].mqtt_topic_prefix` text |
| GET `/api/values` | `device` text; `values{}.name` text; `values{}.value` any; `values{}.ts` number or null |
| GET `/api/endpoints` | `endpoints[].id` text; `endpoints[].name` text; `endpoints[].units[].device_id` text; `endpoints[].units[].name` text; `endpoints[].units[].group_id` text; `endpoints[].units[].role` text; `endpoints[].units[].connected` yes/no; `endpoints[].units[].health` text |
| GET `/api/devices/{device_id}/commands` | `device` text; `commands[].name` text; `commands[].label` text; `commands[].params` object; `commands[].enabled` yes/no; `commands[].last` object or null |
| POST `/api/devices/{device_id}/commands/{name}` | `status` text; `reason` text or null; `params` object; `before` object or null; `after` object or null; `device` text; `command` text or null; `ts` number or null |
| POST `/api/devices/{device_id}/commands/{name}/dry-run` | as the command itself; nothing is written |
| GET `/api/commands/history` | `history[].ts` number; `history[].user` text; `history[].target` text; `history[].status` text; `history[].detail` any |
| GET `/api/history` | `name` text; `every` text; `series[].t` text; `series[].v` number or null; with `fn` mean, min, max or last; `fn=all` answers in another shape |
| GET `/api/history.csv` | the columns: [API.md](API.md) |
| GET `/api/energy.csv` | the columns: [API.md](API.md) |
| GET `/api/rules` | `rules[]`, each as in `/api/rules/{rule_id}` |
| GET `/api/rules/{rule_id}` | `id` text; `label` text; `enabled` yes/no; `mode` text; `kind` text; `target` object; `live.state` text or null; `live.error` text or null; `live.units{}.want` object or null; `live.units{}.actual` any; `live.units{}.paused_until` number or null |
| GET `/api/rules/{rule_id}/decisions` | `decisions[].ts` number; `decisions[].device` text; `decisions[].action` text; `decisions[].reason` text; `decisions[].state` text or null |
| POST `/api/rules/{rule_id}/enable` | `status` text; `rule`, as in `/api/rules/{rule_id}` |
| POST `/api/rules/{rule_id}/mode` | `status` text; `rule`, as in `/api/rules/{rule_id}` |
| GET `/api/alarms` | `alarms` list; `counts.active` number; `counts.unacknowledged` number; `counts.worst` text or null |

**Refusals** are an HTTP status with a JSON object: `detail`, or, for a command, `status` and `reason`. The status decides, the text is for people.

**Measurement names** in `values`, `history` and rules come from the device's template. The common ones and their units: [canonical-fields.md](canonical-fields.md).
MQTT topics have their own page: [mqtt-contract.md](mqtt-contract.md).
