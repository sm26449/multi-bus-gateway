# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The day counters outlive what reads them (EO-NIGHT-3, ADR-0085).

A day counter summed by its source over whoever is awake falls at dusk, and the gateway holds
the day's highest (codec/counter_filter.py). That highest was lost with the poller: a gateway
restarted in the evening took the partial sum for the day's total and published it. Here it is
kept for as long as the process runs, and after a restart it is taken from the history.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Dict, Tuple

from multibus.codec.counter_filter import DayKnown
from multibus.core import clock

logger = logging.getLogger(__name__)
TRIES, AGAIN_S = 10, 30.0
WAIT_S = 2.0            # what a poller's first read waits for the answer, all its counters together
FIRST_S = 900.0         # a large total this early in the day is yesterday's
_known: Dict[Tuple, DayKnown] = {}
_lock = threading.Lock()


def _where(src: Any) -> Tuple:
    """Which equipment a source reads: another one behind the same name has its own total."""
    conn = getattr(src, 'connection', None)
    http, mqtt = getattr(src, 'http', None) or {}, getattr(src, 'mqtt_in', None) or {}
    return (str(getattr(src, 'protocol', '')), str(http.get('url')), str(mqtt.get('broker')), str(mqtt.get('topic')), str(mqtt.get('vars')),
            str(getattr(conn, 'bus', '')), str(getattr(conn, 'unit_id', '')))


def _key(device_id: str, src: Any, reg: Any) -> Tuple:
    # what turns the raw value into this one is part of it: a corrected scale begins anew,
    # or the total of the wrong one would be held until midnight
    return (device_id, str(getattr(src, 'id', '')), *_where(src), reg.name, str(getattr(reg, 'unit', '') or ''),
            *(str(getattr(reg, k, None)) for k in ('scale', 'offset', 'scale_from', 'address', 'json_path', 'topic',
                                                      'data_type', 'register_type', 'valid_min', 'valid_max')))


def keeper(device_id: str, src: Any) -> Callable[[Any], DayKnown]:
    """What one source's driver asks for each of its day counters."""
    def of(reg: Any) -> DayKnown:
        with _lock:
            return _known.setdefault(_key(device_id, src, reg), DayKnown())
    return of


def recall_all(publisher, devices) -> bool:
    """``recall`` for every built client. It never stops who calls it: a start, a take-over."""
    try:
        return recall(publisher, rows(devices))
    except Exception as e:  # noqa: BLE001 — without it a day's total may be partial; without a start there is nothing
        logger.warning("day counters: today's totals are not taken from the history — %s", e)
        return False


def recall(publisher, asked) -> bool:
    """Ask the history for today's highest of every day counter in ``asked``
    (``(device, DayKnown, register)`` rows), on a thread. False: nothing to ask, or nobody."""
    if not asked or not hasattr(publisher, 'day_of_counter') or not getattr(publisher.config, 'enabled', False):
        return False
    until = time.monotonic() + WAIT_S
    for _dev, known, _reg in asked:
        known.deadline, known.pending = until, threading.Event()
    threading.Thread(target=_ask, args=(publisher, list(asked)), daemon=True, name='DayMemory').start()
    return True


def _ask(publisher, left) -> None:
    pause = threading.Event()
    for _n in range(TRIES):
        again, silent = [], False
        for row in left:
            dev, known, reg = row
            midnight, day = _today()
            got = None
            if not silent:                      # one that does not answer is not asked for the rest too
                try:
                    got = publisher.day_of_counter(dev.influxdb_bucket, dev.influxdb_device_tag, reg.name, midnight)
                except Exception as e:  # noqa: BLE001 — the history is a help, never a reason not to read
                    logger.debug("day counters: history not read: %s", e)
                silent = got is None
            if got is None:
                again.append(row)
            else:
                v = highest(got, midnight, getattr(reg, 'valid_min', None), getattr(reg, 'valid_max', None))
                if v is not None:
                    known.recall(v, day)
                    logger.info("device %s: %s goes on from today's %s (history)", dev.id, reg.name, v)
            if known.pending is not None:
                known.pending.set()             # who waited goes on, answered or not
        left = again
        if not left:
            return
        pause.wait(AGAIN_S)
    logger.warning("day counters: the history did not answer for %s — a total read after dusk may be partial",
                   ', '.join(f'{d.id}/{r.name}' for d, _k, r in left))


def highest(got: Dict[str, Any], midnight: float, lo=None, hi=None, reset_below: float = 0.02):
    """The highest a day counter reached today, or None. ``got``: ``before`` (the value before
    midnight, or None) and ``values``, both as (value, epoch). A source may repeat yesterday's total
    after midnight: values that begin the day where yesterday ended, or that are already large in
    its first minutes, are yesterday's until they move."""
    values = [(v, t) for v, t in got.get('values') or [] if (lo is None or v >= lo) and (hi is None or v <= hi)]
    before = (got.get('before') or (None,))[0]
    if values and before:
        v0, t0 = values[0]
        if v0 == before or (t0 - midnight < FIRST_S and v0 > before * reset_below):
            while values and values[0][0] == v0:
                values.pop(0)
    top = None
    for v, _t in values:
        if top is None or v > top or v <= top * reset_below:
            top = v
    return top


def stale(device_id: str) -> bool:
    """The device was read by this process, but not today (it was switched off since)."""
    today = clock.day_key()
    with _lock:
        held = [k.held for key, k in _known.items() if key[0] == device_id]
    return bool(held) and not any(h and h[1] == today for h in held)


def _today():
    now = clock.local()
    return now.replace(hour=0, minute=0, second=0, microsecond=0, fold=0).timestamp(), now.date().isoformat()


def rows(devices) -> list:
    """The day counters of the built clients, as ``recall`` takes them."""
    out = []
    for dev, client in devices or []:
        for _src, driver in getattr(client, 'parts', None) or []:
            of = getattr(driver, 'day_known', None)
            if of is None:
                continue
            out += [(dev, of(r), r) for r in getattr(driver, 'registers', None) or [] if getattr(r, 'daily', False)]
    return out
