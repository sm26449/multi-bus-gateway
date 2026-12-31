# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What a program may rely on in the REST API, and the number it can pin (ADR-0096).

``API`` is raised only when something listed here is taken away or changes its meaning, name, type or unit. New routes and new
fields do not raise it. What is not listed serves this gateway's own pages and may change in any version.
`docs/api-contract.md` is the text; `tests/refactor/test_api_contract.py` asks every line of a running gateway.

A field: ``a.b`` inside, ``a[].b`` of every item of a list, ``a{}.b`` of every value of an object whose keys are names.
Its type: n number, s text, b yes/no, o object, l list; ``?`` = may be null, or absent."""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

API = 1
OLDEST = 1                                  # the oldest number still answered as it was promised
HEADER = 'MBG-API'

_RULE = {'id': 's', 'label': 's', 'enabled': 'b', 'mode': 's', 'kind': 's', 'target': 'o', 'live.state': 's?', 'live.error': 's?',
         'live.units{}.want': 'o?', 'live.units{}.actual': 'any', 'live.units{}.paused_until': 'n?'}
_RAN = {'status': 's', 'reason': 's?', 'params': 'o', 'before': 'o?', 'after': 'o?', 'device': 's', 'command': 's?', 'ts': 'n?'}


def _in(prefix: str, fields: Dict[str, str]) -> Dict[str, str]:
    return {prefix + k: t for k, t in fields.items()}


STABLE: Dict[str, Dict[str, str]] = {
    'GET /health': {'status': 's', 'devices.judged': 'n?', 'devices.ok': 'n?', 'devices.degraded': 'n?', 'devices.down': 'n?', 'devices.asleep': 'n?', 'role.role': 's'},
    'GET /api/contract': {'api': 'n', 'oldest': 'n', 'version': 's', 'stable': 'o'},
    'GET /api/status': {'version': 's', 'devices[].id': 's', 'devices[].name': 's', 'devices[].enabled': 'b', 'devices[].connected': 'b', 'devices[].health': 's'},
    'GET /api/devices': {'devices[].id': 's', 'devices[].name': 's', 'devices[].enabled': 'b', 'devices[].template': 's', 'devices[].endpoint_id': 's',
                         'devices[].kind': 's', 'devices[].commands': 'l', 'devices[].mqtt_topic_prefix': 's'},
    'GET /api/values': {'device': 's', 'values{}.name': 's', 'values{}.value': 'any', 'values{}.ts': 'n?'},
    'GET /api/endpoints': {'endpoints[].id': 's', 'endpoints[].name': 's', 'endpoints[].units[].device_id': 's', 'endpoints[].units[].name': 's',
                           'endpoints[].units[].group_id': 's', 'endpoints[].units[].role': 's', 'endpoints[].units[].connected': 'b', 'endpoints[].units[].health': 's'},
    'GET /api/devices/{device_id}/commands': {'device': 's', 'commands[].name': 's', 'commands[].label': 's', 'commands[].params': 'o', 'commands[].enabled': 'b',
                                              'commands[].last': 'o?'},
    'POST /api/devices/{device_id}/commands/{name}': _RAN,
    'POST /api/devices/{device_id}/commands/{name}/dry-run': _RAN,
    'GET /api/commands/history': {'history[].ts': 'n', 'history[].user': 's', 'history[].target': 's', 'history[].status': 's', 'history[].detail': 'any'},
    'GET /api/history': {'name': 's', 'every': 's', 'series[].t': 's', 'series[].v': 'n?'},
    'GET /api/history.csv': {},
    'GET /api/energy.csv': {},
    'GET /api/rules': _in('rules[].', _RULE),
    'GET /api/rules/{rule_id}': _RULE,
    'GET /api/rules/{rule_id}/decisions': {'decisions[].ts': 'n', 'decisions[].device': 's', 'decisions[].action': 's', 'decisions[].reason': 's', 'decisions[].state': 's?'},
    'POST /api/rules/{rule_id}/enable': {'status': 's', **_in('rule.', _RULE)},
    'POST /api/rules/{rule_id}/mode': {'status': 's', **_in('rule.', _RULE)},
    'GET /api/alarms': {'alarms': 'l', 'counts.active': 'n', 'counts.unacknowledged': 'n', 'counts.worst': 's?'},
}


def view(version: str) -> Dict[str, Any]:
    return {'api': API, 'oldest': OLDEST, 'version': version, 'stable': STABLE}


def refuse(asked: Optional[str]) -> Optional[Tuple[int, Dict[str, Any]]]:
    """The answer to a request that pins a number this gateway does not keep; None when it does, or nothing was pinned."""
    if asked is None:
        return None
    n = asked.strip()
    if n.isascii() and n.isdigit() and len(n) < 6:
        if OLDEST <= int(n) <= API:
            return None
        why = f'the program asks for API {int(n)}, this gateway keeps {OLDEST if OLDEST == API else f"{OLDEST} to {API}"}'
    else:
        why = f'{HEADER} is a whole number, as in {HEADER}: {API}'
    return 400, {'detail': {'errors': [why], 'api': API, 'oldest': OLDEST}}
