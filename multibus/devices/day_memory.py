# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The day counters outlive what reads them (EO-NIGHT-3, ADR-0085).

A day counter summed by its source over whoever is awake falls at dusk, and the gateway holds
the day's highest (codec/counter_filter.py). That highest was lost with the poller: a gateway
restarted in the evening took the partial sum for the day's total and published it. Here it is
kept for as long as the process runs, and after a restart it is taken from the history.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, Tuple

from multibus.codec.counter_filter import DayKnown
from multibus.codec.register_parser import RegisterParser
from multibus.core import clock

logger = logging.getLogger(__name__)
TRIES, AGAIN_S = 10, 30.0
WAIT_S = 2.0            # what a poller's first read waits for the answer, all its counters together
FIRST_S = 900.0         # a large total this early in the day is yesterday's
SINCE_FILE = 'day_counters.json'     # beside config.yaml
_known: Dict[Tuple, DayKnown] = {}
_lock = threading.Lock()
_since: Dict[str, list] = {}         # device/source/name → [what reads it, since when (0: always), order of its words]
_since_path: list = []               # the one file, once the configuration's place is known


def _where(src: Any) -> Tuple:
    """Which equipment a source reads: another one behind the same name has its own total."""
    conn = getattr(src, 'connection', None)
    http, mqtt = getattr(src, 'http', None) or {}, getattr(src, 'mqtt_in', None) or {}
    return (str(getattr(src, 'protocol', '')), str(http.get('url')), str(mqtt.get('broker')), str(mqtt.get('topic')), str(mqtt.get('vars')),
            str(getattr(conn, 'bus', '')), str(getattr(conn, 'unit_id', '')))


def _order(byte_order: str) -> str:
    """One word for each way of putting the registers together ('abcd' is 'big')."""
    swap, words = RegisterParser.resolve_order(byte_order)
    return f"{int(swap)}{int(words)}"


def _key(device_id: str, src: Any, reg: Any, byte_order: str = 'big') -> Tuple:
    # what turns the raw value into this one is part of it: a corrected scale begins anew,
    # or the total of the wrong one would be held until midnight
    return (device_id, str(getattr(src, 'id', '')), *_where(src), reg.name, str(getattr(reg, 'unit', '') or ''),
            *(str(getattr(reg, k, None)) for k in ('scale', 'offset', 'scale_from', 'address', 'json_path', 'topic',
                                                      'data_type', 'register_type', 'valid_min', 'valid_max')),
            _order(byte_order))              # last: ``_slot`` keeps it apart


def keeper(device_id: str, src: Any, byte_order: str = 'big') -> Callable[[Any], DayKnown]:
    """What one source's driver asks for each of its day counters. ``byte_order``: the one its
    registers are decoded with (the template's)."""
    def of(reg: Any) -> DayKnown:
        key = _key(device_id, src, reg, byte_order)
        with _lock:
            if key not in _known:
                _known[key] = DayKnown()
                if _since_path and _note_since(key):
                    _save_since()
            return _known[key]
    return of


# ── since when a name is read from where it is now (UPG-A11) ─────────────────
# The history knows a counter by its name only. A register put under the same name during the day
# must not take the other one's total for its own after a restart.

def _slot(key: Tuple) -> Tuple[str, str, str]:
    """(device, source and name; what it is read from and how; the order of its words) of a counter's key."""
    how = hashlib.sha256(repr(key[:-1]).encode()).hexdigest()[:16]
    return '/'.join((key[0], key[1], key[2 + len(_where(None))])), how, key[-1]


def _note_since(key: Tuple) -> bool:
    """Caller holds the lock. True when the record changed."""
    slot, how, order = _slot(key)
    was = _since.get(slot)
    if was is not None and was[0] == how:
        if was[2:] == [order]:
            return False
        if len(was) < 3:                     # from a version that did not write the order: it is learnt
            was.append(order)
            return True
    _since[slot] = [how, 0.0 if was is None else clock.now(), order]
    return True


def _save_since() -> None:
    path = _since_path[0]
    try:
        tmp = f'{path}.tmp'
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f:
            json.dump(_since, f)
        os.replace(tmp, path)
    except OSError as e:                     # without it a changed counter may be held too high until midnight
        logger.warning("day counters: %s is not written: %s", path, e)


def keep_in(path) -> None:
    """Remember it in this file, and compare what runs already with what an earlier start left there."""
    with _lock:
        _since.clear()
        _since_path[:] = [str(path)]
        try:
            with open(path, encoding='utf-8') as f:
                _since.update({str(k): [str(v[0]), float(v[1]), *map(str, v[2:3])] for k, v in json.load(f).items()})
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError) as e:
            _since.clear()
            logger.warning("day counters: %s is not readable: %s", path, e)
        if any([_note_since(key) for key in _known]):
            _save_since()


def _read_since(known: DayKnown) -> float:
    with _lock:
        return next((_since.get(_slot(key)[0], (None, 0.0))[1] for key, k in _known.items() if k is known), 0.0)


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
                since = _read_since(known)
                if since > midnight:            # what was recorded before is another register's
                    got = {'before': None, 'values': [(v, t) for v, t in got.get('values') or [] if t >= since]}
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
