# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
"""Modbus TCP Client for Janitza UMG 512-PRO."""

import contextlib
import time
import logging
import random
import sys
import threading
from collections import deque
from typing import Dict, List, Optional, Callable, Any

from pymodbus import FramerType
from pymodbus.client import ModbusSerialClient, ModbusTcpClient, ModbusUdpClient

from multibus.transports.modbus import bus_trace
from multibus.transports.serial import bridge_guard
from multibus.transports.health import age_s, health
from multibus.core import role as gateway_role, why as _why
from multibus.core.config import (BUS_OVER_TCP_PROTOCOLS, SERIAL_PROTOCOLS, WIRE_FRAMING, ModbusConfig,
                     PollGroup, SelectedRegister, store_key)
from multibus.codec.counter_filter import DailyCounterFilter, MonotonicFilter, PartGuard, energy_unit, known_of, part_rule
from multibus.codec.register_parser import RegisterParser
from multibus.codec.value_decode import apply_corrections, scale_exponent
from multibus.transports.driver import prepared

BUSY_WINDOW_S = 60.0     # occupancy is measured over the last minute
BUSY_MIN_S = 5.0         # and said only once that much has been seen
# one late sweep is a hiccup (a retry, a busy bus); a group that cannot keep
# up is late again and again
OVERRUN_LATE_SWEEPS = 3
# LOG-OVR-1: an overrun episode clears only after this many in-time sweeps in
# a row that also span this long — one in-time sweep re-armed it ~48×/h
OVERRUN_CLEAR_SWEEPS = 5
OVERRUN_CLEAR_S = 300.0


def _fmt_s(seconds: float) -> str:
    """Seconds with up to two decimals, no trailing zeros: 0.25 → '0.25',
    5.0 → '5', 1.5 → '1.5' (an interval of 0.25 s used to read '0s')."""
    try:
        return f"{float(seconds):.2f}".rstrip("0").rstrip(".") or "0"
    except (TypeError, ValueError):
        return str(seconds)


class _WireMeter:
    """How long the wire was actually held in the last minute.

    Each transaction adds the time it held the bus — from having the turn to
    giving it back, so queue wait behind other slaves is never counted (a bus
    summed per device's sweep time is counted ~N times: "1031 % busy", D21).
    O(1) amortised: one append, one add, trimmed as it goes; the lock is held
    for exactly that, and readers take it only to sum."""

    __slots__ = ('_lock', '_held', '_sum', '_missed', '_born', '_lost')

    def __init__(self, now: Optional[float] = None):
        self._lock = threading.Lock()
        self._held = deque()          # (t_end_mono, held_s)
        self._sum = 0.0
        self._missed = deque()        # t_mono of each turn given up waiting
        self._lost = deque()          # (t_end_mono, held_s, who) of the turns nobody answered
        self._born = time.monotonic() if now is None else now

    def _trim(self, now: float) -> None:
        start = now - BUSY_WINDOW_S
        held = self._held
        while held and held[0][0] < start:
            self._sum -= held.popleft()[1]
        missed = self._missed
        while missed and missed[0] < start:
            missed.popleft()
        lost = self._lost
        while lost and lost[0][0] < start:
            lost.popleft()

    def add(self, held_s: float, now: Optional[float] = None, lost_by=None) -> None:
        """``lost_by``: (device, unit) that did not answer in this turn."""
        now = time.monotonic() if now is None else now
        with self._lock:
            self._held.append((now, held_s))
            self._sum += held_s
            if lost_by is not None:
                self._lost.append((now, held_s, lost_by))
            self._trim(now)

    def miss(self, now: Optional[float] = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            self._missed.append(now)
            self._trim(now)

    def snapshot(self, now: Optional[float] = None) -> Optional[Dict[str, float]]:
        """{busy_s, window_s, missed, lost} over the window (lost: seconds spent
        waiting for an answer that did not come, per (device, unit)), or None
        before BUSY_MIN_S has been observed."""
        now = time.monotonic() if now is None else now
        with self._lock:
            self._trim(now)
            window = min(BUSY_WINDOW_S, now - self._born)
            if window < BUSY_MIN_S:
                return None
            busy = self._sum
            if self._held:
                # the oldest transaction may have started before the window
                t_end, held = self._held[0]
                busy -= max(0.0, (now - window) - (t_end - held))
            lost: Dict[Any, float] = {}
            for t_end, held, who in self._lost:
                lost[who] = lost.get(who, 0.0) + min(held, max(0.0, t_end - (now - window)))
            return {'busy_s': max(0.0, busy), 'window_s': window,
                    'missed': len(self._missed), 'lost': lost}

    def share(self, now: Optional[float] = None) -> Optional[float]:
        snap = self.snapshot(now)
        return None if snap is None else min(1.0, snap['busy_s'] / snap['window_s'])


class _EndpointArbiter:
    """A FIFO turnstile for one TCP endpoint.

    Measured on a production Fronius DataManager serving five units: a
    50-register read costs ~0.4 s when the gateway is the only caller, and
    ~3 s when five of its own pollers race each other — with the aggregate
    rate falling BELOW one read per second, and fresh connections starting to
    time out. The device serializes internally and serves few clients, so
    concurrency buys nothing and costs everything. Queueing here turns five
    clients back into one well-mannered one.

    FIFO on purpose: a plain Lock hands the turn to whoever the OS wakes, and
    under steady contention one poller can wait a very long time. Every unit
    gets its turn in the order it asked.
    """

    def __init__(self):
        self._cv = threading.Condition()
        self._waiting = deque()
        self._busy = False
        self.turns = 0
        self.timeouts = 0
        # Breathing room between consecutive transactions on this access point.
        #
        # A master device is a small computer with its own job: a Fronius
        # DataManager has to poll its RS-485 side while it answers us. Hit
        # back-to-back it starves that side, and the symptom is not a polite
        # slowdown but collapse — measured on a production one, demanding 32
        # transactions a minute returned 21.6 with 6.5 % errors, while
        # demanding 26 returned 26. The collector this replaces never had that
        # problem because it waits a full second after every device and 200 ms
        # between register blocks, leaving the datalogger idle about a fifth of
        # the time ON PURPOSE.
        #
        # 0 keeps the old behaviour, so nothing changes for a device that has
        # its bus to itself or a gateway that does not care.
        self.min_gap = 0.0
        self._free_at = 0.0
        self.gap_waited_s = 0.0
        # What a turn actually COSTS on this access point. Every interval
        # decision downstream is a division by this number, so it is measured,
        # never assumed — a DataManager answers in ~0.4 s alone and ~3 s with
        # company, and no configuration file can know which you have.
        self.samples = deque(maxlen=200)
        # what the lane's wire held in the last minute (one value per lane,
        # whatever number of devices share it — D21)
        self.wire = _WireMeter()

    def acquire(self, budget_s: float) -> None:
        """Wait for this caller's turn, or raise TimeoutError."""
        me = object()
        with self._cv:
            self._waiting.append(me)
            deadline = time.monotonic() + max(0.0, budget_s)
            while self._busy or self._waiting[0] is not me:
                left = deadline - time.monotonic()
                if left <= 0:
                    try:
                        self._waiting.remove(me)
                    except ValueError:  # pragma: no cover — already popped
                        pass
                    self.timeouts += 1
                    self.wire.miss()
                    self._cv.notify_all()
                    raise TimeoutError("endpoint busy")
                self._cv.wait(left)
            # The turn is ours; now respect the endpoint's cooldown. Waiting
            # HERE (holding _busy, at the head of the queue) rather than in
            # release() keeps the gap honest when only one caller is active,
            # and keeps it from being paid twice when many are.
            gap = self.min_gap
            if gap > 0:
                # loop: a bare wait() is cut short by any peer's release/
                # timeout notify, which used to shave the cooldown — min_gap
                # exists for masters that brown out under back-to-back
                # transactions, so it must be strict (audit 2026-10-01)
                _gap_t0 = time.monotonic()
                while True:
                    left = self._free_at - time.monotonic()
                    if left <= 0:
                        break
                    self._cv.wait(left)
                self.gap_waited_s += time.monotonic() - _gap_t0
            self._waiting.popleft()
            self._busy = True
            self.turns += 1

    def release(self, held_s: float = None, lost_by=None) -> None:
        with self._cv:
            self._busy = False
            if self.min_gap > 0:
                self._free_at = time.monotonic() + self.min_gap
            if held_s is not None:
                self.samples.append(held_s)
                self.wire.add(held_s, lost_by=lost_by)
            self._cv.notify_all()

    def cost(self):
        """(p50, p95, n) seconds per transaction on this lane, or (None, None, 0)
        before anything has been measured."""
        xs = sorted(self.samples)
        if not xs:
            return None, None, 0
        return (xs[len(xs) // 2], xs[min(len(xs) - 1, int(len(xs) * 0.95))], len(xs))

    @contextlib.contextmanager
    def turn(self, budget_s: float):
        """Take the endpoint for one transaction, or raise TimeoutError."""
        self.acquire(budget_s)
        try:
            yield
        finally:
            self.release()


class _EndpointTransport:
    """The socket a group of devices shares, and the lock that keeps their
    transactions from overlapping on it.

    A master device — a Fronius DataManager, a Modbus TCP/RTU gateway, an
    RS-485 bridge — fronts several units behind ONE access point. Giving each
    unit its own socket does not make them independent: they still queue inside
    the master, and a device that serves only a handful of clients runs out of
    them (measured: five of the gateway's own sockets plus five probes, and
    fresh connections started timing out). One access point, one socket, one
    queue — which is exactly how the long-lived collector this replaces did it.

    What stays PER UNIT is everything that describes the unit: its counters,
    its latency, its error taxonomy, its reachability verdict and its health.
    Units share a wire, never an identity.
    """

    def __init__(self, key: str = ""):
        self.key = key
        # RLock, and shared: it serializes both the wire transaction and the
        # client swap behind it, so one unit's forced reopen can never land
        # between another unit's is_socket_open() check and its read.
        self.lock = threading.RLock()
        self.client = None
        self.connected = False
        self.users = 0
        # The pause after every (re)connect (connect_settle_s). Like the gap,
        # it belongs to the access point: the most cautious unit wins.
        self.settle_s = 0.0
        self.wire = _WireMeter()      # a serial line's: a network one is measured at its arbiter


_TRANSPORTS: Dict[str, _EndpointTransport] = {}
_TRANSPORTS_LOCK = threading.Lock()


_LINE_NAMES: Dict[str, str] = {}               # configured path -> the name its transport is shared under


def _line_name(canonical, path) -> str:
    """The name a serial line's transport is shared under. The device node behind a path changes
    (an adapter absent at start, pulled out, numbered again after a replug): a line in use keeps
    the name it was opened under, another path to the same node joins it, and a node number that
    now belongs to another adapter is not taken for the old one (AUD-ACQ-7)."""
    path = str(path or '').strip()
    if not path:
        return 'serial:'
    node = canonical(path)
    with _TRANSPORTS_LOCK:
        for p in [p for p, n in _LINE_NAMES.items() if lane_key(n, 0, 0) not in _TRANSPORTS]:
            del _LINE_NAMES[p]                 # nobody has that line open any more
        name = _LINE_NAMES.get(path) or next((n for p, n in _LINE_NAMES.items() if canonical(p) == node), None)
        if name is None:
            name = f"serial:{node}"
            if lane_key(name, 0, 0) in _TRANSPORTS:       # of a line that has another node now
                name = f"serial:{path}"
        _LINE_NAMES[path] = name
        return name


def lane_key(host: str, port: int, lane: int) -> str:
    return f"{host}:{port}#{lane}"


def transport_for(host: str, port: int, shared: bool, lane: int = 0,
                  settle_s: float = 0.0) -> _EndpointTransport:
    """The socket holder for one LANE of an access point.

    An access point may be served by several sockets, and each unit sticks to
    one of them: "two connections, two or three units on each" is a real and
    sometimes faster shape. How many lanes help is a property of the MASTER, not
    of us — one that serializes internally (a Fronius DataManager: measured
    ~0.4 s per read alone, ~3 s with five callers racing) wants exactly one,
    while a gateway with per-unit engines can overlap. So the number is
    configuration, the default is the safe 1, and
    ``scripts/calibrate_endpoint.py`` measures which yours is.

    ``shared`` False (or no host — a directly-attached serial line) hands back a
    private lane, so a device that owns its transport behaves as it always has.

    ``settle_s`` is this unit's pause after connecting; the transport keeps the
    largest any of its users declared (ADR-0015).
    """
    settle_s = max(0.0, float(settle_s or 0.0))
    if not shared or not host:
        tp = _EndpointTransport()
        tp.settle_s = settle_s
        return tp
    key = lane_key(host, port, lane)
    with _TRANSPORTS_LOCK:
        tp = _TRANSPORTS.get(key)
        if tp is None:
            tp = _TRANSPORTS[key] = _EndpointTransport(key)
        tp.users += 1
        # the same rule as endpoint_min_gap_s: a second unit on the same
        # gateway cannot quietly shorten the first one's pause
        if settle_s > tp.settle_s:
            tp.settle_s = settle_s
        return tp


def release_transport(tp: _EndpointTransport) -> bool:
    """Give up one user's claim. Returns True when that was the LAST user and
    the socket should be closed — a unit going away must not take the master
    down for its siblings."""
    if not tp.key:
        return True
    with _TRANSPORTS_LOCK:
        tp.users -= 1
        if tp.users > 0:
            return False
        _TRANSPORTS.pop(tp.key, None)
        return True


_ARBITERS: Dict[str, _EndpointArbiter] = {}
_ARBITERS_LOCK = threading.Lock()


def endpoint_bus_stats(host: str, port: int) -> Dict[str, Any]:
    """What this access point costs us, measured: lanes in use, seconds per
    transaction, turns taken and turns missed. The number every poll interval
    is ultimately divided by."""
    prefix = f"{host}:{port}#"
    with _ARBITERS_LOCK:
        lanes = {k: a for k, a in _ARBITERS.items() if k.startswith(prefix)}
    p50s, p95s, turns, timeouts, n = [], [], 0, 0, 0
    for a in lanes.values():
        p50, p95, cnt = a.cost()
        turns += a.turns
        timeouts += a.timeouts
        if cnt:
            p50s.append(p50); p95s.append(p95); n += cnt
    return {
        "lanes": len(lanes) or 1,
        "tx_p50_s": round(sum(p50s) / len(p50s), 3) if p50s else None,
        "tx_p95_s": round(max(p95s), 3) if p95s else None,
        "samples": n, "turns": turns, "missed_turns": timeouts,
        "min_gap_s": max((a.min_gap for a in lanes.values()), default=0.0),
        "gap_waited_s": round(sum(a.gap_waited_s for a in lanes.values()), 1),
    }


def bus_occupancy(host: str, port: int) -> Optional[Dict[str, Any]]:
    """How busy the bus behind host:port was in the last minute, measured on
    the wire: Σ over its lanes of (held ÷ window), capped at 1 — lanes on a
    gateway may overlap, the share never goes above the whole. None before
    anything has been measured."""
    prefix = f"{host}:{port}#"
    with _ARBITERS_LOCK:
        wires = [a.wire for k, a in _ARBITERS.items() if k.startswith(prefix)]
    return _occupancy(wires)


def line_occupancy(path: str) -> Optional[Dict[str, Any]]:
    """The same for a serial line of this host that is open."""
    name = _LINE_NAMES.get(str(path or '').strip())
    with _TRANSPORTS_LOCK:
        tp = _TRANSPORTS.get(lane_key(name, 0, 0)) if name else None
    return _occupancy([tp.wire]) if tp is not None else None


def _occupancy(wires) -> Optional[Dict[str, Any]]:
    lost: Dict[Any, float] = {}
    busy_s = share = 0.0
    window = 0.0
    missed = 0
    seen = False
    for wire in wires:
        snap = wire.snapshot()
        if snap is None:
            continue
        seen = True
        busy_s += snap['busy_s']
        window = max(window, snap['window_s'])
        share += snap['busy_s'] / snap['window_s']
        missed += snap['missed']
        for who, s in snap['lost'].items():
            lost[who] = lost.get(who, 0.0) + s / snap['window_s']
    if not seen:
        return None
    return {'share': min(1.0, share), 'busy_s': round(busy_s, 3),
            'window_s': round(window, 1), 'missed': missed, 'lanes': len(wires),
            'lost_share': min(1.0, sum(lost.values())),
            'lost_by': [{'device': who[0], 'unit': who[1], 'share': round(s, 4)}
                        for who, s in sorted(lost.items(), key=lambda x: -x[1])]}


def endpoint_arbiter(host: str, port: int, lane: int = 0,
                     min_gap: float = 0.0) -> _EndpointArbiter:
    """The turnstile for one LANE — the same object for every connection that
    shares that socket, whichever device or endpoint owns them. Transactions on
    DIFFERENT lanes overlap; that overlap is the concurrency."""
    key = lane_key(host, port, lane)
    with _ARBITERS_LOCK:
        arb = _ARBITERS.get(key)
        if arb is None:
            arb = _ARBITERS[key] = _EndpointArbiter()
        # The gap belongs to the ACCESS POINT, so the most cautious declaration
        # among the devices sharing it wins — a second endpoint on the same
        # datalogger cannot quietly undo the first one's breathing room.
        if min_gap > arb.min_gap:
            arb.min_gap = float(min_gap)
        return arb


# Suppress pymodbus exception logging
logging.getLogger("pymodbus").setLevel(logging.CRITICAL)


logger = logging.getLogger(__name__)


def _sleep(seconds: float) -> None:
    """Every pause the Modbus client takes (connect settle, retry backoff,
    write gap): `time.sleep`, resolved at call time. A test patches this
    one name to see only the client's own sleeps — never another thread's
    on the shared `time` module (FLK-3)."""
    time.sleep(seconds)


def coil_truthy(v) -> bool:
    """Coerce an API value to a coil bool. Strings '0'/'false'/'off'/'no'/'' and
    0/False/None are OFF; everything else is ON. Plain bool(v) is wrong here —
    it makes the string 'false' truthy, so a caller sending {"value":"false"}
    would switch the coil ON."""
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ('', '0', 'false', 'off', 'no'):
            return False
        try:
            return float(s) != 0.0          # '0.0', '0e0', '-0' … → OFF
        except ValueError:
            return True
    return bool(v)


class _SaysWhy:
    """pymodbus answers False for a connect that failed and only logs the error:
    keep it (``connect_error``), so what is said names the cause."""
    connect_error: Optional[BaseException] = None
    _connecting = False

    def connect(self):
        self.connect_error, self._connecting = None, True
        try:
            return super().connect()
        finally:
            self._connecting = False

    def close(self):
        if self._connecting:                 # pymodbus closes inside its own except block
            self.connect_error = sys.exc_info()[1] or self.connect_error
        super().close()


_SAYING: Dict[type, type] = {}


def _saying(cls):
    if cls not in _SAYING:
        _SAYING[cls] = type(cls.__name__, (_SaysWhy, cls), {})
    return _SAYING[cls]


def read_table(client, table: str, address: int, count: int, unit_id: int):
    """One request to the table a value lives in: FC1 coils, FC2 discrete
    inputs, FC3 holding registers, FC4 input registers."""
    ask = {'coil': client.read_coils, 'discrete': client.read_discrete_inputs,
           'input': client.read_input_registers}.get(table, client.read_holding_registers)
    return ask(address=address, count=count, device_id=unit_id)


def _build_client(config: ModbusConfig):
    """Create a pymodbus client for the configured transport:
      - tcp      → ModbusTcpClient (native Modbus/TCP)
      - rtu      → ModbusSerialClient (direct serial line)
      - rtu-tcp  → ModbusTcpClient with the RTU framer (RTU frames tunnelled over
                   a raw TCP socket — talks to a serial-over-TCP bridge like
                   ser2net; host/port point at the bridge endpoint)
      - ascii    → ModbusSerialClient with the ASCII framer (':' … LRC CRLF)
      - ascii-tcp → ModbusTcpClient with the ASCII framer (through a bridge)
      - udp      → ModbusUdpClient (Modbus TCP frames in datagrams)
    One factory so connect() and the per-read reconnect stay in sync."""
    proto = getattr(config, 'protocol', 'tcp')
    # retries=0: pymodbus' own per-call retry (default 3) MULTIPLIES with the
    # application-level retry_attempts loop in read_registers — on a wedged
    # link that compounded to (1+3)×timeout per call, ~38s per batch, ~76s
    # per 0.25s realtime cycle (audit DP-20). MBG owns the retry policy.
    if proto in ('rtu', 'ascii'):
        from multibus.transports.serial.bus_claims import serial_path_error
        why = serial_path_error(config.serial_port)
        if why:
            raise ValueError(why)
        return _saying(ModbusSerialClient)(
            port=config.serial_port,
            framer=FramerType.ASCII if proto == 'ascii' else FramerType.RTU,
            baudrate=int(config.baudrate),
            parity=config.parity,
            stopbits=int(config.stopbits),
            bytesize=int(config.bytesize),
            timeout=config.timeout,
            retries=0,
        )
    if proto in ('rtu-tcp', 'ascii-tcp'):
        return _saying(ModbusTcpClient)(host=config.host, port=config.port,
                                        framer=FramerType.ASCII if proto == 'ascii-tcp' else FramerType.RTU,
                                        timeout=config.timeout, retries=0)
    if proto == 'udp':
        return _saying(ModbusUdpClient)(host=config.host, port=config.port,
                                        timeout=config.timeout, retries=0)
    return _saying(ModbusTcpClient)(host=config.host, port=config.port,
                                    timeout=config.timeout, retries=0)


def _endpoint(config: ModbusConfig) -> str:
    """Human label for logs/UI."""
    proto = getattr(config, 'protocol', 'tcp')
    if proto in SERIAL_PROTOCOLS:
        return f"{config.serial_port}@{config.baudrate}{' ascii' if proto == 'ascii' else ''} unit {config.unit_id}"
    if proto in BUS_OVER_TCP_PROTOCOLS or proto == 'udp':
        return f"{proto} {config.host}:{config.port} unit {config.unit_id}"
    return f"{config.host}:{config.port}"


def _classify_error(obj) -> str:
    """Sort a failed attempt into the taxonomy an engineer diagnoses by:
    exception_<code> (the slave answered NO), timeout (silence — wiring,
    slave id, dead device), connection (TCP layer), other. pymodbus returns
    ExceptionResponse/ModbusIOException as result objects and raises
    ConnectionException/OSError, so both shapes land here."""
    exc_code = getattr(obj, "exception_code", None)
    if exc_code is not None:
        return f"exception_{exc_code}"
    s = str(obj).lower()
    if "timeout" in s or "no response" in s:
        return "timeout"
    if any(w in s for w in ("connect", "refused", "unreachable", "reset",
                            "broken pipe", "not open", "no route")):
        return "connection"
    return "other"


class ModbusConnection:
    """Modbus connection (TCP or RTU serial) with thread-safe access."""

    def __init__(self, config: ModbusConfig, trace_label: str = "",
                 settle_default: float = 0.0):
        self.config = config
        self.trace_label = trace_label or _endpoint(config)
        # the bus this unit's questions travel on — what the monitor filters by
        _proto = str(getattr(config, 'protocol', 'tcp')).lower()
        self.bus = (getattr(config, 'serial_port', '') if _proto in SERIAL_PROTOCOLS
                    else f"{config.host}:{config.port}")
        # The socket lives on the ACCESS POINT, not on the unit: several units
        # behind one master share it (and the lock that serializes it), while
        # every counter below stays this unit's own.
        # A directly attached serial line is shared the same way, keyed by its
        # port: several slaves on one RS-485 bus = several devices, ONE open
        # tty, one transaction at a time.
        _serial = _proto in SERIAL_PROTOCOLS
        _shared = bool(getattr(config, 'share_transport', True))
        # Which socket this unit rides on. Sticky by unit id, so a unit always
        # uses the same lane (its reconnects never disturb a sibling on another)
        # and the units spread evenly when there is more than one.
        _lanes = 1 if _serial else max(1, int(getattr(config, 'max_connections', 1) or 1))
        self.lane = (int(getattr(config, 'unit_id', 0) or 0) % _lanes) if _shared else 0
        # The pause after connecting: the connection's own word, else the
        # template's protocol default, else none. The transport may hold a
        # larger one from a sibling — that is the one that runs.
        _own = getattr(config, 'connect_settle_s', None)
        self.settle_s = float(settle_default or 0.0) if _own is None else float(_own)
        if _serial:
            # keyed by the line itself, so an alias shares it (ADD-15)
            from multibus.transports.serial.bus_claims import canonical_serial
            self._tp_args = (_line_name(canonical_serial, getattr(config, 'serial_port', '')), 0,
                             _shared and bool(getattr(config, 'serial_port', '')), 0, self.settle_s)
        else:
            # datagrams to host:port are not the stream to host:port
            self._tp_args = (f"udp:{config.host}" if _proto == 'udp' else config.host,
                             config.port, _shared, self.lane, self.settle_s)
        self._tp = transport_for(*self._tp_args)
        self._claimed = True          # this unit's one share of the access point (_claim / disconnect)
        self._claim_lock = threading.Lock()
        self.lock = self._tp.lock
        self.successful_reads = 0
        self.failed_reads = 0
        # Wedged-link backstop: a serial/PTY port (or a stuck ser2net bridge) can
        # stay "open" while every read errors — is_socket_open() never trips, so
        # the normal reconnect path never reopens it. After this many consecutive
        # failed polls, force a close+reopen regardless. (TCP already self-heals;
        # this is the belt-and-braces for RTU.)
        self._consecutive_fail = 0
        self._reopen_after_fails = 5
        self.forced_reopens = 0
        # The backstop keeps firing for as long as the link stays down — but the
        # EVENT is worth one line per OUTAGE, not one per run of failures. An
        # endpoint that is simply gone (a datalogger asleep for the night) used
        # to append a 'forced_reopen' every ~20 s, rotating the 50-entry event
        # ring in minutes and burying the events that mattered.
        self._reopen_logged = False
        # Shared-endpoint arbiter: several devices (an endpoint's units) behind one
        # gateway must not race each other on it. None = this connection has
        # the endpoint to itself, and the gate below costs nothing.
        self._arbiter = (endpoint_arbiter(
                             config.host, config.port, self.lane,
                             float(getattr(config, 'endpoint_min_gap_s', 0.0) or 0.0))
                         if getattr(config, 'serialize_endpoint', False)
                         and config.host else None)
        self._bus_busy_logged = False
        # this connection's own wire time in the last minute: its share of
        # the bus, whether it shares the bus or has it to itself
        self._wire = _WireMeter()
        self._turn_lost = False
        # Retired connections never touch the wire again (audit DP-5): after a
        # config reconnect swaps in a NEW ModbusConnection, an orphan poller
        # still finishing its cycle would otherwise REOPEN this one on demand —
        # two concurrent clients on one endpoint (catastrophic on RTU, where
        # responses carry no transaction id).
        self._retired = False
        # Failed batches (retry budget exhausted) — the per-batch loss that
        # data_health's connection-level timestamp can't see (audit DP-8).
        self.batch_failures = 0
        # why the last attempt failed, in words (None: it was answered)
        self.why: Optional[_why.Reason] = None
        self._guard_detail = ''
        # First-class dropout observability (mirrors VMeterStats.record_event):
        # a timestamped ring of read failures + last success/failure times, so a
        # Janitza comms loss leaves a record in the app, not just docker logs.
        #
        # Sized for an EPISODE, not a moment. A datalogger that stalls in bursts
        # every few minutes buries a 50-entry ring before anyone opens the page;
        # diagnosing one cost an afternoon of grepping container logs by hand,
        # for facts the process already had. 500 covers hours of a healthy
        # device and a full bad night of a sick one.
        self.events: deque = deque(maxlen=500)
        self.last_success_ts: Optional[float] = None
        self.last_success_mono: Optional[float] = None   # step-immune staleness
        self.last_failure_ts: Optional[float] = None
        self.last_latency_ms: Optional[float] = None
        # per-ATTEMPT error taxonomy (an error retried away still happened on
        # the wire): {"timeout": n, "exception_2": n, "connection": n, ...}
        self.error_counts: Dict[str, int] = {}
        self._ev_lock = threading.Lock()
        # Edge-triggered reachability: log ONE warning when the device drops and
        # ONE info when it recovers, staying quiet (debug) while down — a flaky
        # link would otherwise spam a warning per failed batch × poll group.
        self._reachable = True
        self._lost_mono = time.monotonic()      # when it was last found gone

    @contextlib.contextmanager
    def _endpoint_gate(self):
        """Yield True once this connection may talk to a shared endpoint, or
        False when its turn never came inside the budget. A missed turn is NOT
        a device failure: the cycle is skipped, exactly as if it had not come
        round yet, so a busy gateway never masquerades as a dead one."""
        if self._arbiter is None:
            with self.lock:                  # the caller's own lock, taken first: waiting is not wire time
                self._turn_lost = False
                _t0 = time.perf_counter()
                try:
                    yield True
                finally:
                    held = time.perf_counter() - _t0
                    by = (self.trace_label, self.config.unit_id) if self._turn_lost else None
                    self._wire.add(held, lost_by=by)
                    self._tp.wire.add(held, lost_by=by)
            return
        try:
            self._arbiter.acquire(self.config.endpoint_wait_s)
        except TimeoutError:
            self._note_bus_busy()
            yield False
            return
        self._turn_lost = False
        _t0 = time.perf_counter()
        try:
            yield True
        finally:
            held = time.perf_counter() - _t0
            by = (self.trace_label, self.config.unit_id) if self._turn_lost else None
            self._arbiter.release(held, by)
            self._wire.add(held, lost_by=by)

    @contextlib.contextmanager
    def transaction(self, label: Optional[str] = None):
        """One turn on the wire for a caller that sends its own request (the
        read preview, preview.py): the endpoint's turn, then the transport
        lock, then a connected client — the very order read_registers keeps,
        so a preview takes turns with the devices on the bus and keeps the
        access point's gap. Yields the client, or None when no turn came or
        the bus could not be opened (nothing was sent). ``label``: what the
        bus monitor calls this traffic (the connection's own label else)."""
        with self._endpoint_gate() as turn, self.lock:
            if not turn or self._retired or not self._ensure_connected():
                yield None
                return
            client = self.client
            try:
                yield client
            finally:
                bus_trace.trace.commit(client, label or self.trace_label, self.bus)

    def _note_bus_busy(self) -> None:
        """One event per episode of endpoint congestion — the operator needs to
        know the gateway is the bottleneck, not to have the ring filled with it."""
        self.why = _why.reason('no_turn', where=self.bus, s=f'{self.config.endpoint_wait_s:.0f}')
        if self._bus_busy_logged:
            return
        self._bus_busy_logged = True
        logger.warning("%sshared endpoint busy: no turn within %.0fs — cycle skipped",
                       self._tag_or_empty(), self.config.endpoint_wait_s)
        self.record_event('warn', 'bus_busy',
                          f'shared endpoint busy — no turn within '
                          f'{self.config.endpoint_wait_s:.0f}s, cycle skipped')

    def _tag_or_empty(self) -> str:
        return f"[{self.trace_label}] " if self.trace_label else ""

    def _note_reachable(self) -> None:
        """A successful read — announce recovery once if we were down. Hot path:
        the plain-bool read short-circuits without a lock; only the rare
        transition takes _ev_lock (double-checked, so peer pollers log once)."""
        if self._reachable:
            return
        with self._ev_lock:
            if self._reachable:
                return
            self._reachable = True
            self._reopen_logged = False       # the next outage announces itself
            self._bus_busy_logged = False
        logger.info("Modbus device recovered (%s)", _endpoint(self.config))
        for hook in list(getattr(self, 'on_recovered', ()) or ()):
            try:
                hook()
            except Exception:  # noqa: BLE001 — a hook never breaks the read path
                logger.debug("recovery hook failed", exc_info=True)
        self.record_event("info", "recovered",
                          f"device reachable again after {_why.lasted(time.monotonic() - self._lost_mono)}")

    def _note_unreachable(self, reason: str) -> None:
        """A read that exhausted its retries — announce the drop once, then stay
        quiet (debug) until recovery so an outage doesn't flood the log."""
        if not self._reachable:
            logger.debug("Modbus still unreachable (%s): %s", _endpoint(self.config), reason)
            return
        with self._ev_lock:
            if not self._reachable:
                return
            self._reachable = False
            self._lost_mono = time.monotonic()
        logger.warning("Modbus device unreachable (%s): %s", _endpoint(self.config), reason)
        self.record_event("warn", "unreachable", reason)

    def _count_error(self, obj) -> None:
        """Tally one failed attempt into the taxonomy. Never raises."""
        try:
            kind = _classify_error(obj)
            self._read_tl().kind = kind          # THIS thread's read, which the setup check reads
            self.why = self._why_failed(kind, obj)
            self._turn_lost = kind in ('timeout', 'connection')     # said by the turn that holds the bus
            with self._ev_lock:
                self.error_counts[kind] = self.error_counts.get(kind, 0) + 1
        except Exception:  # noqa: BLE001
            pass

    def _why_failed(self, kind: str, obj) -> _why.Reason:
        """One failed attempt in words: the ones a Test of this device says."""
        where, unit = self.bus or _endpoint(self.config), self.config.unit_id
        if isinstance(obj, str) and kind == 'connection':
            if self._guard_detail:
                return _why.Reason(self._guard_detail)
            e = getattr(self.client, 'connect_error', None)
            return _why.said(e, where) if e else _why.reason('connect_failed', where=where)
        if kind.startswith('exception_'):
            return _why.reason('exception', unit=unit, where=where, exc=kind[len('exception_'):])
        if kind == 'timeout':
            return _why.reason('no_answer', unit=unit, where=where)
        if isinstance(obj, str):
            return _why.reason('short_answer', unit=unit, where=where)
        said = _why.said(obj, where)
        return said if said.code or kind != 'connection' else _why.reason('closed', where=where)

    def snapshot_errors(self) -> Dict[str, int]:
        with self._ev_lock:
            return dict(self.error_counts)

    def record_event(self, level: str, kind: str, message: str, ts: Optional[float] = None) -> None:
        """Append an acquisition event (level: error|warn|info). Never raises."""
        try:
            with self._ev_lock:
                self.events.append({
                    "ts": round(ts if ts is not None else time.time(), 3),
                    "level": level, "kind": kind, "message": str(message)[:300],
                })
        except Exception:  # noqa: BLE001
            pass

    def snapshot_events(self) -> list:
        """A lock-guarded copy of the event ring. Iterating the deque without the
        lock can raise 'deque mutated during iteration' when a poller thread
        appends at maxlen mid-snapshot."""
        with self._ev_lock:
            return list(self.events)

    # `client` and `connected` describe the SOCKET, so they live on the shared
    # transport; every counter and verdict beside them describes the UNIT and
    # stays here. Properties keep the rest of this class written as if it owned
    # the socket outright.
    @property
    def client(self):
        return self._tp.client

    @client.setter
    def client(self, value):
        self._tp.client = value

    @property
    def connected(self) -> bool:
        return self._tp.connected

    @connected.setter
    def connected(self, value: bool) -> None:
        self._tp.connected = bool(value)

    def _new_client(self):
        """Build a fresh pymodbus client, wired into the bus-trace monitor."""
        client = _build_client(self.config)
        # bus-trace decodes by WIRE framing, not transport: rtu-tcp puts RTU
        # frames (CRC, no MBAP) on the socket, so trace it as 'rtu'; ASCII
        # (serial or tunnelled) as 'ascii'; UDP carries MBAP like TCP.
        _wire = WIRE_FRAMING.get(getattr(self.config, 'protocol', 'tcp'), 'tcp')
        bus_trace.trace.instrument(client, label=self.trace_label, proto=_wire)
        return client

    def connect(self) -> bool:
        """Establish the Modbus connection (TCP or RTU serial).

        Under the transport lock, like disconnect() and the in-read reconnect:
        on a shared endpoint this swaps ``tp.client`` for every sibling unit,
        and an unlocked swap could close the client another unit was mid-
        transaction on. connect() stays a FORCED reopen (callers use it to
        retire a wedged socket for all siblings — pinned by
        test_shared_transport); it just can't land mid-transaction anymore.
        The class comment always promised this; connect() was the one path
        that didn't keep it (audit 2026-10-01)."""
        self._claim()
        with self.lock:
            if self._retired:                             # let go for good (ADR-0062 D6)
                return False
            try:
                if self.client:
                    try:
                        self.client.close()
                    except Exception:  # noqa: BLE001
                        pass
                if not gateway_role.wire_allowed():       # a standby never opens a device's wire
                    self.client, self.connected = None, False
                    return False
                if not self._bus_is_still_ours():
                    self.client, self.connected = None, False
                    return False
                self.client = self._new_client()
                self.connected = self.client.connect()
                if self.connected:
                    logger.info(f"Modbus connected to {_endpoint(self.config)}")
                    self._settle()
                else:
                    self.why = self._why_failed('connection', 'connect refused')
                return self.connected
            except Exception as e:
                logger.error(f"Modbus connection error: {e}")
                self.why = _why.said(e, self.bus)
                return False

    def _claim(self) -> None:
        """Take this unit's share of the access point again after a disconnect
        (a standby made active): the count says who still needs the socket."""
        with self._claim_lock:
            if self._claimed or self._retired:
                return
            if self._tp.key:
                self._tp = transport_for(*self._tp_args)
                self.lock = self._tp.lock
            self._claimed = True

    def disconnect(self):
        """Give up this unit's claim on the access point, closing the socket
        only when the last unit lets go — stopping one inverter must not take
        its three siblings off the master with it. Once: a second disconnect
        would give up a sibling's claim (ADR-0062 D6)."""
        with self._claim_lock:
            if not self._claimed:
                return
            self._claimed = False
        with self.lock:
            last = release_transport(self._tp)
            if last:
                if self.client:
                    try:
                        self.client.close()
                    except Exception:  # noqa: BLE001
                        pass
                self.client = None
                self.connected = False
                logger.info("Modbus disconnected")
            else:
                logger.debug("%sreleased the shared access point (%d user(s) left)",
                             self._tag_or_empty(), self._tp.users)

    def _read_tl(self):
        tl = self.__dict__.get('_tl')
        if tl is None:
            tl = self.__dict__.setdefault('_tl', threading.local())
        return tl

    def last_read_error(self) -> Optional[str]:
        """Why THIS thread's last read failed: 'exception_2', …, or None (it
        was not refused by the device — a busy turn, a stop, a retired
        connection). Another poller's failure never leaks in."""
        return getattr(self._read_tl(), 'kind', None)

    def read_registers(self, address: int, count: int,
                       register_type: str = "holding",
                       stop_event=None) -> Optional[List[int]]:
        """Read holding (FC3) or input (FC4) registers, thread-safe, with retry.

        The lock is held only around each attempt's actual bus transaction and
        is RELEASED during the inter-retry backoff sleep — so a slow/failing read
        in one poll group (e.g. 'slow') can't hold the shared connection for its
        whole retry budget and stall a 'realtime' read waiting behind it. Modbus
        transactions still never overlap (each is serialized by the lock); they
        just interleave between retries. Re-checking the socket at the top of
        every attempt makes this safe against a peer thread reconnecting."""
        self._read_tl().kind = None
        for attempt in range(self.config.retry_attempts):
            # a retired connection (config reconnect swapped it out) or a
            # stopping poller must not spend the remaining retry budget on the
            # wire (audit DP-5) — bail between attempts, never mid-transaction
            if self._retired or (stop_event is not None and stop_event.is_set()):
                return None
            retry_sleep: Optional[float] = None
            # The shared endpoint comes BEFORE the connection lock: a gateway
            # that serializes internally gets slower, not faster, when its
            # clients race each other (see _EndpointArbiter).
            with self._endpoint_gate() as _turn, self.lock:
                if not _turn:
                    return None
                try:
                    # Reconnect if needed, through the one door every other
                    # path uses — it closes a dead client first, and on a
                    # standby it puts nothing on the wire
                    if not self._ensure_connected():
                        if not gateway_role.wire_allowed():
                            return None
                        self._count_error("connect refused")
                        # config-controlled, like every other failure path
                        # (was a hardcoded 100 ms — hammered a down device
                        # with connects at 10/s per group)
                        retry_sleep = self.config.retry_delay

                    if retry_sleep is None:
                        # Janitza uses 0-based addressing in documentation
                        # but Modbus protocol is 0-indexed, so we use address directly
                        _t0 = time.perf_counter()
                        _read = (self.client.read_input_registers if register_type == "input"
                                 else self.client.read_holding_registers)
                        try:
                            result = _read(address=address, count=count, device_id=self.config.unit_id)
                        finally:
                            bus_trace.trace.commit(self.client, self.trace_label, self.bus)

                        if (not result.isError() and result.registers
                                and len(result.registers) >= count):
                            self.successful_reads += 1
                            self.last_success_ts = time.time()
                            self.last_success_mono = time.monotonic()
                            self.last_latency_ms = round((time.perf_counter() - _t0) * 1000, 1)
                            self._consecutive_fail = 0
                            self.why = None
                            self._note_reachable()
                            return result.registers
                        elif result.isError():
                            self._count_error(result)
                            if attempt < self.config.retry_attempts - 1:
                                retry_sleep = self.config.retry_delay
                        else:
                            # short or EMPTY non-error response (audit DP-7):
                            # counting it a success would silently drop the tail
                            # registers — and the old code retried the empty
                            # case with no backoff and no error count. Both now
                            # retry like any other bad read.
                            got = len(result.registers or [])
                            self._count_error(f"short response {got}/{count}")
                            if attempt < self.config.retry_attempts - 1:
                                retry_sleep = self.config.retry_delay

                except Exception as e:
                    logger.debug(f"Read error at address {address}: {e}")
                    self._count_error(e)
                    self.connected = False
                    if attempt < self.config.retry_attempts - 1:
                        retry_sleep = self.config.retry_delay

            if retry_sleep:
                _sleep(retry_sleep)   # lock RELEASED → a realtime read can slip in

        self.record_event('error', 'batch_failed',
                          f'{count} registers at {address} failed after '
                          f'{self.config.retry_attempts} attempt(s)' + (f': {self.why}' if self.why else ''))
        with self.lock:                        # counter RMW shared across pollers
            self.failed_reads += 1
            self.batch_failures += 1
            self._consecutive_fail += 1
            # a wedged-but-"open" link never trips is_socket_open() → force a
            # close so the next read reopens a fresh client
            _link_down = self._consecutive_fail >= self._reopen_after_fails
            if _link_down and self.client:
                try:
                    self.client.close()
                except Exception:  # noqa: BLE001
                    pass
                self.connected = False
                self.forced_reopens += 1
                self._consecutive_fail = 0
                if not self._reopen_logged:      # once per outage, not per run
                    self._reopen_logged = True
                    self.record_event('warn', 'forced_reopen',
                                      f'link wedged — forced reopen after '
                                      f'{self._reopen_after_fails} consecutive failures')
        self.last_failure_ts = time.time()
        # Reachability is a LINK verdict, not a batch verdict (audit DP-8): one
        # chronically-failing batch among healthy ones used to flap
        # unreachable/recovered every cycle, rotating the 50-event ring in ~25s
        # and burying real dropouts. Only a run of consecutive failures long
        # enough to trip the wedge backstop declares the link unreachable; the
        # per-batch loss stays visible via batch_failures + error_counts +
        # per-group staleness in data_health.
        if _link_down:
            self._note_unreachable(str(self.why or f"addr {address} count {count} — no response after "
                                                   f"{self.config.retry_attempts} attempts"))
        else:
            logger.debug("%sbatch failed addr %s count %s (%d attempts)",
                         f"[{self.trace_label}] ", address, count,
                         self.config.retry_attempts)
        return None

    def _ensure_connected(self) -> bool:
        """(Re)establish the socket; close a dead client first. Caller holds lock.
        Every read, write, probe and scan comes through here: a standby
        gateway closes the socket and puts nothing on the wire."""
        if self._retired:                    # let go while its caller waited for the lock
            return False
        if not gateway_role.wire_allowed():
            if self.client:
                try:
                    self.client.close()
                except Exception:  # noqa: BLE001
                    pass
            self.client, self.connected = None, False
            return False
        if not self.connected or not (self.client and self.client.is_socket_open()):
            if self.client:
                try:
                    self.client.close()
                except Exception:  # noqa: BLE001
                    pass
            if not self._bus_is_still_ours():
                self.client, self.connected = None, False
                return False
            self.client = self._new_client()
            self.connected = self.client.connect()
            if self.connected:
                self._settle()
        return self.connected

    def _bus_is_still_ours(self) -> bool:
        """Through our serial bridge: does its port still carry the adapter
        this bus was bound to? Asked before every fresh connect, never per
        read (bridge_guard.py). A refusal keeps the device off the wire — it
        must never read, or write, another bus — and says so once."""
        ok = bridge_guard.allow(self.config)
        st = bridge_guard.state(self.config.host, self.config.port) or {}
        status = st.get("status", "ok") if st else "ok"
        if status in ("unbound",):
            status = "ok"
        self._guard_detail = '' if ok else str(st.get("detail") or "the bridge serves another adapter on this port")
        prev = getattr(self, '_guard_status', "ok")
        if status == prev:                 # one event per episode, not per connect
            return ok
        self._guard_status = status
        if status == "ok":
            self.record_event("info", "bus_verified", st.get("detail", "bus verified"))
        elif status == "unverified":
            self.record_event("warn", "bus_unverified", st.get("detail", "bus not verified"))
        else:
            self.record_event("error", f"bus_{status}",
                              st.get("detail", "the bridge serves another adapter on this port"))
        return ok

    def _settle(self) -> None:
        """The transport's pause after a fresh connect (connect_settle_s).
        Caller holds the transport lock and keeps it through the pause: a
        sibling unit on the same socket must not send into a gateway that is
        still waking up. Once per connect, never per read."""
        s = self._tp.settle_s
        if s > 0:
            logger.debug("%ssettling %.1fs after connect", self._tag_or_empty(), s)
            _sleep(s)

    def read_bits(self, address: int, count: int,
                  register_type: str = "coil",
                  stop_event=None) -> Optional[List[bool]]:
        """Read coils (FC1) or discrete inputs (FC2). Returns a list of bools.

        Lock released during the retry backoff sleep — same fairness fix as
        ``read_registers`` so a slow bit-read can't stall another poll group."""
        self._read_tl().kind = None
        for attempt in range(self.config.retry_attempts):
            if self._retired or (stop_event is not None and stop_event.is_set()):
                return None                       # audit DP-5, same as read_registers
            retry_sleep: Optional[float] = None
            with self._endpoint_gate() as _turn, self.lock:   # shared endpoint first
                if not _turn:
                    return None
                try:
                    if not self._ensure_connected():
                        self._count_error("connect refused")
                        retry_sleep = self.config.retry_delay   # was hardcoded 0.1
                    else:
                        _read = (self.client.read_discrete_inputs if register_type == "discrete"
                                 else self.client.read_coils)
                        try:
                            result = _read(address=address, count=count, device_id=self.config.unit_id)
                        finally:
                            bus_trace.trace.commit(self.client, self.trace_label, self.bus)
                        if not result.isError():
                            self.successful_reads += 1
                            self.last_success_ts = time.time()
                            self.last_success_mono = time.monotonic()
                            # shared link verdict: a bits success proves the
                            # SAME wire healthy — without this reset, register
                            # failures + bits successes on a mixed device
                            # interfere and trip a bogus forced reopen
                            self._consecutive_fail = 0
                            self.why = None
                            self._note_reachable()
                            return list(result.bits)[:count]
                        self._count_error(result)
                        if attempt < self.config.retry_attempts - 1:
                            retry_sleep = self.config.retry_delay
                except Exception as e:  # noqa: BLE001
                    logger.debug(f"Read-bits error at address {address}: {e}")
                    self._count_error(e)
                    self.connected = False
                    if attempt < self.config.retry_attempts - 1:
                        retry_sleep = self.config.retry_delay
            if retry_sleep:
                _sleep(retry_sleep)   # lock RELEASED → another group can slip in
        # Same failure tail as read_registers (external audit: this path had
        # NO wedge backstop — a coil-only device on a wedged-but-open link
        # never forced a reopen — and declared unreachable on EVERY failed
        # batch, the exact flapping read_registers was cured of in DP-8).
        self.record_event('error', 'batch_failed',
                          f'{count} coil(s)/discrete(s) at {address} failed '
                          f'after {self.config.retry_attempts} attempt(s)' + (f': {self.why}' if self.why else ''))
        with self.lock:                    # counter RMW shared across pollers
            self.failed_reads += 1
            self.batch_failures += 1
            self._consecutive_fail += 1
            _link_down = self._consecutive_fail >= self._reopen_after_fails
            if _link_down and self.client:
                try:
                    self.client.close()
                except Exception:  # noqa: BLE001
                    pass
                self.connected = False
                self.forced_reopens += 1
                self._consecutive_fail = 0
                if not self._reopen_logged:      # once per outage, not per run
                    self._reopen_logged = True
                    self.record_event('warn', 'forced_reopen',
                                      f'link wedged — forced reopen after '
                                      f'{self._reopen_after_fails} consecutive failures')
        self.last_failure_ts = time.time()
        if _link_down:
            self._note_unreachable(str(self.why or f"bits addr {address} — no response after "
                                                   f"{self.config.retry_attempts} attempts"))
        else:
            logger.debug("%sbits batch failed addr %s count %s (%d attempts)",
                         f"[{self.trace_label}] ", address, count,
                         self.config.retry_attempts)
        return None

    # the last failed write may be on the device all the same: it was sent and nothing answered.
    # Whoever arms a dead-man asks it, under the same lane that wrote.
    last_write_unsure = False

    def write(self, address: int, *, register_type: str = "holding",
              values: Optional[List[int]] = None, coils=None,
              prefer_fc6: bool = False):
        """Write to the device. FC5/FC15 for coils, FC6/FC16 for holding registers.

        These function codes are idempotent (writing the same value twice yields
        the same state), so a single reconnect-and-retry is safe. Returns
        (ok: bool, error: Optional[str]). Never writes input/discrete (read-only).
        A standby gateway writes nothing: the one place every write passes.
        """
        if not gateway_role.wire_allowed():
            return False, gateway_role.STANDBY_WRITE
        # a device that needs a breath between writes (its template's
        # protocol.min_write_gap_s — an interface that relays them slowly):
        # wait out the rest of the gap before taking the bus
        gap = float(getattr(self, 'min_write_gap_s', 0) or 0)
        if self._retired:
            return False, "connection retired (reconfigured)"
        if gap > 0:
            # one write at a time on this device, and the gap measured from the
            # END of the previous one: a setup write and a command arriving
            # together must not go out back to back
            with self.__dict__.setdefault('_write_gap_lock', threading.Lock()):
                wait = getattr(self, '_last_write_mono', 0.0) + gap - time.monotonic()
                if wait > 0:
                    _sleep(min(wait, gap))
                try:
                    return self._write_now(address, register_type=register_type, values=values,
                                           coils=coils, prefer_fc6=prefer_fc6)
                finally:
                    self._last_write_mono = time.monotonic()
        return self._write_now(address, register_type=register_type, values=values,
                               coils=coils, prefer_fc6=prefer_fc6)

    def _write_now(self, address: int, *, register_type: str = "holding",
                   values: Optional[List[int]] = None, coils=None,
                   prefer_fc6: bool = False):
        # a write queues on the shared endpoint like any read: a command that
        # barges in mid-sweep is exactly what makes a cheap gateway stumble
        self.last_write_unsure, asked = False, False
        with self._endpoint_gate() as _turn, self.lock:
            if not _turn:
                return False, "shared endpoint busy"
            try:
                if not self._ensure_connected():
                    return False, "not connected"
                slave, done = self.config.unit_id, 0
                asked = True                      # from here the request may be on the wire
                try:
                    if register_type == "coil":
                        if isinstance(coils, (list, tuple)) and len(coils) != 1:
                            result = self.client.write_coils(address=address,
                                                             values=[bool(c) for c in coils], device_id=slave)
                        else:
                            v = coils[0] if isinstance(coils, (list, tuple)) else coils
                            result = self.client.write_coil(address=address, value=bool(v), device_id=slave)
                    elif register_type == "holding":
                        vals = list(values or [])
                        if getattr(self, 'fc16_only', False):
                            # a device that must never see FC6 (its template's
                            # protocol.fc16_only): whatever the caller asked (DEYE-W1)
                            result = self.client.write_registers(address=address, values=vals, device_id=slave)
                        elif getattr(self, 'single_writes', False):
                            # a device that knows no FC16 (its template's
                            # protocol.single_register_writes): one FC6 per word,
                            # in order, stopping at the first refusal
                            result = None
                            for i, v in enumerate(vals):
                                result = self.client.write_register(address=address + i, value=v, device_id=slave)
                                if hasattr(result, "isError") and result.isError():
                                    break
                                done += 1
                        elif len(vals) == 1 and prefer_fc6:
                            result = self.client.write_register(address=address, value=vals[0], device_id=slave)
                        else:
                            result = self.client.write_registers(address=address, values=vals, device_id=slave)
                    else:
                        return False, f"{register_type!r} is read-only (only holding/coil are writable)"
                finally:
                    bus_trace.trace.commit(self.client, self.trace_label, self.bus)
                if hasattr(result, "isError") and result.isError():
                    self._count_error(result)
                    # the device's own refusal is an answer; silence is not (AUD-CMD-2)
                    refused = getattr(result, 'exception_code', None) is not None
                    self.last_write_unsure = not refused or done > 0
                    return False, str(result)
                return True, None
            except Exception as e:  # noqa: BLE001
                self._count_error(e)
                self.connected = False
                self.last_write_unsure = asked
                return False, str(e)


def plan_reads(registers, parser, max_read: int = 0, config=None, provided=()) -> tuple:
    """``(groups, skipped)``: the reads that bring these registers, and those that cannot be read.

    One read is one table (the four share an address space and nothing else), at most ``max_read``
    words (0: 120, a margin under the protocol's 125 — a wider one is always refused), over gaps of
    ``config.max_gap`` words at most (0 for a strict device), never across an address of
    ``config.illegal_registers`` nor into or out of a range of ``provided`` (first, last)."""
    limit = max_read if 0 < max_read < 120 else 120
    max_gap = max(0, int(getattr(config, 'max_gap', 10)))
    illegal = set(getattr(config, 'illegal_registers', None) or [])

    def seg(addr):
        return next((i for i, (lo, hi) in enumerate(provided) if lo <= addr <= hi), -1)

    def refused(lo, hi):
        return bool(illegal) and any(a in illegal for a in range(lo, hi))

    groups: List[Dict] = []
    skipped, cur = [], None
    for reg in sorted(registers, key=lambda r: r.address):
        table = getattr(reg, 'register_type', 'holding')
        # coils and discrete inputs are single bits, not words
        words = 1 if table in ('coil', 'discrete') else parser.get_register_count(reg.data_type)
        end = reg.address + words
        if refused(reg.address, end):
            skipped.append(reg)
            continue
        if (cur is not None and table == cur['register_type'] and seg(reg.address) == seg(cur['start'])
                and reg.address <= cur['end'] + max_gap and max(cur['end'], end) - cur['start'] <= limit
                and not refused(cur['end'], reg.address)):
            cur['end'] = max(cur['end'], end)
            cur['registers'].append(reg)
        else:
            cur = {'start': reg.address, 'end': end, 'register_type': table, 'registers': [reg]}
            groups.append(cur)
    for g in groups:
        g['count'] = g['end'] - g['start']
    return groups, skipped


def part_rules(registers) -> Dict[Any, dict]:
    """The ``part_of`` rules that can be judged, by row key: the total and every other part are
    read too, and all count the same thing (Wh and kWh do, Wh and varh do not)."""
    kinds = {r.name: energy_unit(getattr(r, 'unit', ''))[0] for r in registers}
    out: Dict[Any, dict] = {}
    for r in registers:
        rule = part_rule(getattr(r, 'part_of', None))
        if rule and getattr(r, 'monotonic', False) and {
                kinds.get(n) for n in (r.name, rule['total'], *rule['others'])} == {kinds[r.name]}:
            out[r.key] = rule
    return out


class RegisterPoller(threading.Thread):
    """
    Polling thread for a specific poll group.

    Each poll group (realtime, normal, slow) has its own interval and registers.
    """

    def __init__(self, name: str, interval: int, registers: List[SelectedRegister],
                 connection: ModbusConnection, parser: RegisterParser,
                 publish_callback: Callable, device_id: str = "",
                 startup_jitter_s: float = 0.0,
                 sf_refs: Optional[set] = None,
                 sf_last_good: Optional[Dict[str, float]] = None,
                 setup=None, max_read: int = 0, day_known=None,
                 rules: Optional[Dict[Any, dict]] = None, part_known: Optional[Dict[str, tuple]] = None):
        self.day_known = day_known             # its day counters' memory (devices/day_memory.py)
        # what the device must be told before some registers exist (device_setup.py)
        self.setup = setup
        # the template's protocol.max_registers_per_read (0 = the protocol's own)
        self.max_read = int(max_read or 0)
        # Multi-device: tag the thread + logs with the device so several devices'
        # identically-named poll groups (realtime/normal/slow) are distinguishable.
        super().__init__(daemon=True,
                         name=f"Poller-{device_id}-{name}" if device_id else f"Poller-{name}")
        self.device_id = device_id
        self._tag = f"[{device_id}] " if device_id else ""
        self.poll_group_name = name
        # A 0/negative interval would spin the loop with no pause, hammering the
        # bus (and the device) as fast as the transport allows. Clamp to a 50 ms
        # floor as a last-line guard — the API rejects it earlier with a clear
        # error, but any code path is safe here.
        try:
            interval = max(0.05, float(interval))
        except (TypeError, ValueError):
            interval = 5.0
        self.interval = interval
        # first-fire jitter is capped at the interval so it can never delay a
        # group by more than one of its own cycles (a slow-group energy row is
        # never held from the vmeters longer than its cadence already allows)
        try:
            self.startup_jitter_s = max(0.0, min(float(startup_jitter_s), interval))
        except (TypeError, ValueError):
            self.startup_jitter_s = 0.0
        self.registers = registers
        self.connection = connection
        self.parser = parser
        self.publish_callback = publish_callback

        self.running = False
        self._stop_event = threading.Event()
        # set to sweep NOW instead of at the next cadence tick — a write's
        # read-back should reach the outputs in seconds, not at the next hour
        self._kick = threading.Event()
        # the cadence wait sleeps on THIS event; both stop() and poll_now()
        # set it. poll_now used to wake the wait through _stop_event and then
        # CLEAR it — a real stop() landing between the `running` check and
        # that clear was erased, leaving an unkillable poller that a register
        # reload would then run alongside the new set (audit 2026-10-01)
        self._wake = threading.Event()
        self._in_wait = False

        # Poll rate tracking
        self.poll_count = 0
        self.last_poll_time = None       # wall time (display)
        self.last_poll_mono = None       # monotonic (step-immune age)
        # How long the last sweep actually took on the wire, and how often it
        # outran its own interval. The operator tuning "read more often" needs
        # exactly these two numbers: an interval below the cycle time buys
        # nothing but a hot bus.
        self.last_cycle_s = None
        self.overruns = 0
        self._overrun_logged = False
        # LOG-OVR-1: in-time sweeps since the last late one, and since when
        self._late_n = 0                 # late sweeps in a row
        self._in_time_n = 0
        self._in_time_since: Optional[float] = None

        # Optimize reads by grouping consecutive addresses
        self._read_groups = self._create_read_groups()

        # Per-register monotonic guard for cumulative energy counters (opt-in via
        # `monotonic: true`). Keyed by address; re-seeds on the first read after a
        # reload since a fresh poller is built each time. Empty unless a register
        # opts in, so the default poll path is untouched.
        self._counter_filters: Dict[int, MonotonicFilter] = {}
        self._daily_filters: Dict[int, DailyCounterFilter] = {}
        # enum/bits registers whose decode failed — edge-triggered warn (DP-6)
        self._decode_failed: set = set()

        # SunSpec dynamic scale factors: names referenced by any register's
        # `scale_from`, plus their last-good raw exponents. The last-good dict
        # bridges batches/cycles — a dependent may sit in an earlier group
        # than its SF, and a failed group read must not unscale survivors.
        # DEVICE-WIDE when the client provides them (sf_refs/sf_last_good):
        # the refs/memo used to be rebuilt per poll GROUP, so an operator who
        # moved the *_SF register to a different group than its dependents
        # silently killed the dependents forever — the SF poller had no
        # dependents in ITS group so it never recorded the exponent, and the
        # dependents' group never saw the SF register (audit 2026-10-01).
        self._sf_refs = sf_refs if sf_refs is not None else {
            r.scale_from for r in registers if getattr(r, 'scale_from', '')}
        self._sf_last_good: Dict[str, float] = (
            sf_last_good if sf_last_good is not None else {})
        self._sf_sweep: Dict[str, Any] = {}       # what the running sweep read, before its frame is accepted

        # counters that are a part of a total (`part_of`, ADR-0098): what the whole DEVICE last
        # read of the counters they are held against — the total sits in another poll group
        rules = part_rules(registers) if rules is None else rules
        self._part_names = {n for rule in rules.values() for n in (rule['total'], *rule['others'])}
        self._part_known: Dict[str, tuple] = part_known if part_known is not None else {}
        self._part_guards = {r.key: PartGuard(rules[r.key], self._part_known, getattr(r, 'unit', ''), interval)
                             for r in registers if r.key in rules}
        self._part_said: set = set()

        # Data-readiness gate: drop an all-zero frame (sleepy device) — opt-in.
        self._drop_all_zero = bool(getattr(
            getattr(connection, 'config', None), 'drop_all_zero', False))

    def _note_sweep(self, elapsed: float, now: float) -> None:
        """Count an overrun and say so ONCE per episode (log + device ring).

        LOG-OVR-1: one in-time sweep used to close the episode, so a group
        hovering at its interval re-warned ~48 times an hour. The episode now
        clears only after ``OVERRUN_CLEAR_SWEEPS`` in-time sweeps in a row
        spanning at least ``OVERRUN_CLEAR_S``. It opens after
        ``OVERRUN_LATE_SWEEPS`` late ones in a row; ``overruns`` counts each.
        The poll cadence is untouched.
        """
        if elapsed > self.interval:
            # can't keep up: the caller still leaves a breather rather than
            # polling back-to-back
            self.overruns += 1
            self._late_n += 1
            self._in_time_n, self._in_time_since = 0, None
            if not self._overrun_logged and self._late_n >= OVERRUN_LATE_SWEEPS:
                self._overrun_logged = True
                logger.warning(
                    "%sPoller %s: a sweep takes %ss but the interval is "
                    "%ss — the group cannot keep up; raise the interval "
                    "or reduce what it reads",
                    self._tag, self.poll_group_name, _fmt_s(elapsed), _fmt_s(self.interval))
                # Edge-triggered in the ring too: an episode is one
                # entry, so a device that cannot keep up for an hour
                # does not evict the reason it started.
                self._record('warn', 'overrun',
                             f'{self.poll_group_name}: sweep took '
                             f'{_fmt_s(elapsed)}s, interval is '
                             f'{_fmt_s(self.interval)}s')
            return
        self._late_n = 0
        if not self._overrun_logged:
            return
        if self._in_time_since is None:
            self._in_time_since = now
        self._in_time_n += 1
        if (self._in_time_n >= OVERRUN_CLEAR_SWEEPS
                and now - self._in_time_since >= OVERRUN_CLEAR_S):
            self._overrun_logged = False
            self._in_time_n, self._in_time_since = 0, None
            logger.info("%sPoller %s: back inside its %ss interval (%ss)",
                        self._tag, self.poll_group_name, _fmt_s(self.interval), _fmt_s(elapsed))
            self._record('info', 'overrun_cleared',
                         f'{self.poll_group_name}: back inside its '
                         f'{_fmt_s(self.interval)}s interval '
                         f'({_fmt_s(elapsed)}s)')

    def _note_parts(self, results: Dict[int, Any]) -> None:
        """Keep, for every poll group of the device, what the parts of a total are held against."""
        if not self._part_names:
            return
        for d in results.values():
            reg, v = d['register'], d['value']
            if reg.name in self._part_names and isinstance(v, (int, float)) and not isinstance(v, bool):
                self._part_known[reg.name] = (v * energy_unit(getattr(reg, 'unit', ''))[1], d['mono'], self.interval)

    def _say_part(self, reg, stage) -> None:
        """Say once an episode that a part reads the whole total."""
        if stage == 'part_repeat':
            if reg.key not in self._part_said:
                self._part_said.add(reg.key)
                logger.info(f"{self._tag}{reg.name}@{reg.address}: the device answers its total here "
                            f"({self._part_guards[reg.key].rule['total']}); it is not used, the last good value stays")
        elif stage is None:
            self._part_said.discard(reg.key)

    def _record(self, level: str, kind: str, message: str) -> None:
        """Put a poller-level fact into the DEVICE's event ring.

        The poller knows things the connection cannot see — which group swept,
        how long it took, whether it outran its interval — and those are exactly
        the facts an operator needs when an endpoint starts misbehaving. They
        used to exist only as container-log lines, addressable by nothing.
        """
        try:
            self.connection.record_event(level, kind, message)
        except Exception:  # noqa: BLE001 — observability never breaks polling
            pass

    def _create_read_groups(self) -> List[Dict]:
        """
        Group consecutive register addresses for optimized batch reads.

        Returns list of groups with start address, count, and register configs.
        """
        if not self.registers:
            return []

        # a register a setup step provides exists only once the step is written:
        # never batch it with one the device always answers, or a refusal (the
        # setup not written yet, writes off, a power cut) loses both
        groups, skipped = plan_reads(self.registers, self.parser, self.max_read,
                                     getattr(self.connection, 'config', None),
                                     list(self.setup.ranges()) if self.setup else [])
        for reg in skipped:
            logger.warning(f"{self._tag}skipping {reg.name}@{reg.address}: "
                           f"on the illegal-register skip-list")
        return groups

    def _poll_registers(self) -> Dict[int, Any]:
        """
        Poll all registers in this group.

        Returns dict mapping address -> parsed value.
        """
        results = {}
        parts: List[tuple] = []
        scaled_later: List[tuple] = []
        # this sweep's factors and whether each row had anything but zeros: the whole device shares the
        # cache, and a sleeping one's zeros must not reach it (SF-SLEEP-1)
        self._sf_sweep = {}
        spoke: List[bool] = []

        for group in self._read_groups:
            # a stop() must end the cycle HERE, not after n_groups × the retry
            # budget (audit DP-5 — this lingering window is what produced
            # orphan pollers at config reconnect)
            if self._stop_event.is_set():
                return results
            gtype = group.get('register_type', 'holding')
            read_ts = time.time()   # measurement time — travels with the value
            read_mono = time.monotonic()  # monotonic pair for step-immune freshness

            # coils (FC1) / discrete inputs (FC2): bits, one per address
            if gtype in ('coil', 'discrete'):
                bits = self.connection.read_bits(group['start'], group['count'], gtype,
                                                 stop_event=self._stop_event)
                if bits is None:
                    # per-group detail is DEBUG; the device-level edge warning
                    # (_note_unreachable) is the one-line "device down" signal
                    logger.debug(f"{self._tag}Failed to read {gtype}s {group['start']}-{group['end']}")
                    continue
                for reg in group['registers']:
                    off = reg.address - group['start']
                    if 0 <= off < len(bits):
                        # a bit stays a number, also when its map has words for it: rules, virtual meters,
                        # thresholds and charts count on 1 and 0 (BITS-NUM-1)
                        results[reg.key] = {'value': 1 if bits[off] else 0,
                                                'register': reg, 'ts': read_ts,
                                                'mono': read_mono,
                                                'interval': self.interval}
                continue

            raw_data = self.connection.read_registers(
                group['start'], group['count'], gtype,
                stop_event=self._stop_event)

            if raw_data is None:
                logger.debug(f"{self._tag}Failed to read registers {group['start']}-{group['end']}")
                # refused as an illegal address where a setup step provides the
                # registers: the device forgot its setup (a power cut) — redo it
                if (self.setup and self.connection.last_read_error() == 'exception_2'
                        and self.setup.covers(group['start'], group['count'])):
                    self.setup.invalidate(f"registers {group['start']}-{group['end']} refused")
                continue

            # SunSpec dynamic-SF prescan: parse referenced *_SF registers
            # FIRST so same-batch dependents scale on this read's exponent
            # (the SF conventionally sits at a HIGHER address than its
            # dependents, so streaming order alone would lag one cycle).
            if self._sf_refs:
                for reg in group['registers']:
                    if reg.name not in self._sf_refs:
                        continue
                    off = reg.address - group['start']
                    cnt = self.parser.get_register_count(reg.data_type)
                    if off + cnt <= len(raw_data):
                        # one that is not available drops its dependents: the last good
                        # exponent stands in only for a read that was lost (SF-NAN-1)
                        self._sf_sweep[reg.name] = scale_exponent(self.parser.parse_value(
                            raw_data[off:off + cnt], reg.data_type), reg)

            # Parse each register in this group
            here = {r.name for r in group['registers']}
            for reg in group['registers']:
                offset = reg.address - group['start']
                reg_count = self.parser.get_register_count(reg.data_type)
                if offset + reg_count <= len(raw_data):
                    row = (reg, raw_data[offset:offset + reg_count], read_ts, read_mono)
                    spoke.append(any(row[1]))
                    # a part of a total is judged after the whole sweep: what it is held against
                    # may sit in a later read
                    if reg.key in self._part_guards:
                        parts.append(row)
                    elif getattr(reg, 'scale_from', '') and reg.scale_from not in here:
                        # its scale factor comes with another read, maybe a later one of this sweep: decoded
                        # now, the first value is lost for a whole interval, an hour for a power limit (SF-FIRST-1)
                        scaled_later.append(row)
                    else:
                        self._decode_row(results, *row)

        for row in scaled_later:
            self._decode_row(results, *row)

        # Data-readiness gate: a device that answers a read while asleep (an
        # inverter at night) returns ALL zeros; published that reads as real
        # 0 V/0 W. Drop the frame (cache keeps last-good) when every numeric
        # value is exactly zero — requiring >=2 so a lone legitimate 0 isn't
        # withheld (voltage/frequency are never 0 on an awake device, so an
        # all-zero measurement frame is the asleep signature).
        if self._asleep_frame(results, parts):
            logger.debug(f"{self._tag}{self.poll_group_name}: all-zero frame "
                         f"dropped (device not ready)")
            return {}
        if not self._drop_all_zero or len(spoke) < 2 or any(spoke):
            for name, sf in self._sf_sweep.items():
                if sf is None:
                    self._sf_last_good.pop(name, None)
                else:
                    self._sf_last_good[name] = sf

        self._note_parts(results)
        for row in parts:
            self._decode_row(results, *row)
        return results

    def _factors(self) -> Dict[str, Any]:
        """The device's last good scale factors, under what this sweep read."""
        return {n: f for n, f in {**self._sf_last_good, **self._sf_sweep}.items() if f is not None}

    def _asleep_frame(self, results: Dict[int, Any], parts: List[tuple]) -> bool:
        """Every number of the sweep is zero, on a device that answers so while it sleeps
        (``parts``: rows not decoded yet; such a frame must teach their guards nothing)."""
        if not self._drop_all_zero:
            return False
        nums = [d['value'] for d in results.values()
                if isinstance(d['value'], (int, float)) and not isinstance(d['value'], bool)]
        nums += [any(words) for _reg, words, *_ in parts]
        return len(nums) >= 2 and all(v == 0 for v in nums)

    def _decode_row(self, results: Dict[int, Any], reg, reg_values, read_ts: float, read_mono: float) -> None:
        """One register's words → its value in ``results``, or nothing when it is missing."""
        # sentinel/enum/scale/offset/monotonic all live in the
        # SHARED pipeline now (apply_corrections — this exact
        # sequence used to exist here inline and in five drifted
        # copies elsewhere); the parser only parses.
        value = self.parser.parse_value(reg_values, reg.data_type)
        if value is not None:
            f = None
            if getattr(reg, 'monotonic', False):
                f = self._counter_filters.get(reg.key)
                if f is None:
                    f = self._counter_filters[reg.key] = MonotonicFilter()
            df = None
            if getattr(reg, 'daily', False):
                df = self._daily_filters.get(reg.key)
                if df is None:
                    df = self._daily_filters[reg.key] = DailyCounterFilter(known=known_of(self, reg), wait=True)
            _info: Dict[str, str] = {}
            guard = self._part_guards.get(reg.key)
            value = apply_corrections(value, reg, counter_filter=f,
                                      info=_info,
                                      siblings=self._factors() if getattr(reg, 'scale_from', '') else None,
                                      daily_filter=df,
                                      part_guard=guard)
            if guard is not None:
                self._say_part(reg, _info.get('stage'))
            if value is None:
                _stage = _info.get('stage')
                if _stage == 'decode_failed':
                    # corrupt enum/bits config (audit DP-6): hold
                    # last-good and warn once per register
                    if reg.key not in self._decode_failed:
                        self._decode_failed.add(reg.key)
                        logger.warning(
                            "%s%s@%s: enum/bits decode failed — "
                            "holding last-good (check mask/shift)",
                            self._tag, reg.name, reg.address)
                elif _stage == 'filter_drop':
                    logger.debug(f"{self._tag}{reg.name}@{reg.address}: "
                                 f"dropped counter glitch (held)")
                elif _stage == 'sf_missing':
                    logger.debug(f"{self._tag}{reg.name}@{reg.address}: "
                                 f"no valid scale factor "
                                 f"('{reg.scale_from}') yet — held")
                return            # sentinel/decode/filter → missing
            if getattr(reg, 'enum', None) or getattr(reg, 'bits', None):
                self._decode_failed.discard(reg.key)
            if f is not None and f.just_reset and not _info.get('stage'):
                # the one transition that used to leave no trace
                # (audit DP-10) — a wrongly-adopted baseline
                # poisons every downstream delta
                logger.warning(
                    f"{self._tag}{reg.name}@{reg.address}: "
                    f"counter RESET adopted (new baseline "
                    f"{value}) after {f.reset_reason}")
            results[reg.key] = {
                'value': value,
                'register': reg,
                'ts': read_ts,
                'mono': read_mono,
                # the poll cadence travels with the value — the
                # vmeter derives a per-row freshness bound from it
                'interval': self.interval,
            }

    def run(self):
        # Create event loop for this thread (required by pymodbus 3.x). A
        # poller thread is always fresh, so build the loop directly —
        # get_event_loop() in a loop-less thread is deprecated (3.12 warns,
        # 3.14 raises) and only ever took the new-loop branch here anyway.
        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        created_loop = True

        # The STOP EVENT is the single source of truth (audit 2026-08-14 M1).
        # A stop() that lands between Thread.start() and this line used to be
        # overwritten by `running = True` — and with the event already set,
        # every `wait(interval)` returned instantly: an unkillable zombie
        # poller hammering the bus back-to-back through the OLD callback.
        if self._stop_event.is_set():
            logger.info(f"{self._tag}Poller {self.poll_group_name}: stopped before first poll")
            return
        self.running = True                    # observability mirror only
        self.started_mono = time.monotonic()
        reg_addrs = [r.address for r in self.registers]
        logger.info(f"{self._tag}Poller {self.poll_group_name}: started with {len(self.registers)} registers, interval {self.interval}s")
        logger.debug(f"{self._tag}Poller {self.poll_group_name}: addresses {reg_addrs[:10]}...")

        try:
            # Stagger the FIRST read by a random fraction of the interval so
            # several devices/groups don't fire in lock-step and collide on a
            # shared transport (RTU-over-TCP bridge) at boot. Interruptible: a
            # stop() during the wait sets the event, so the loop won't run.
            if self.startup_jitter_s > 0:
                delay = random.uniform(0, self.startup_jitter_s)
                logger.debug(f"{self._tag}Poller {self.poll_group_name}: startup jitter {delay:.2f}s")
                self._stop_event.wait(delay)
            while not self._stop_event.is_set():
                cycle_start = time.monotonic()
                try:
                    if self.setup:
                        self.setup.ensure()          # cheap once written
                    data = self._poll_registers()

                    # a disconnect() during a slow read sets the event — don't
                    # publish a late batch (decoded against a possibly-old map)
                    # into the store the vmeters serve
                    if self._stop_event.is_set():
                        break
                    if data:
                        self.publish_callback(self.poll_group_name, data)
                        self.poll_count += 1
                        self.last_poll_time = time.time()
                        self.last_poll_mono = time.monotonic()
                        logger.debug(f"{self._tag}Poller {self.poll_group_name}: read {len(data)} values")

                except Exception as e:
                    import traceback
                    logger.error(f"{self._tag}Poller {self.poll_group_name} error: {e}\n{traceback.format_exc()}")

                # Fixed RATE, not fixed delay. The interval is the cadence the
                # operator asked for, not a pause bolted onto however long the
                # bus took: a 3 s sweep under a 5 s interval used to produce an
                # 8 s cadence, and the slower the endpoint the further the data
                # drifted from the freshness the config promised.
                elapsed = time.monotonic() - cycle_start
                self.last_cycle_s = round(elapsed, 3)
                self._note_sweep(elapsed, time.monotonic())
                if self._kick.is_set():          # asked for during the sweep
                    self._kick.clear()
                    continue
                self._in_wait = True
                self._wake.wait(
                    max(self.interval * 0.1, 0.05, self.interval - elapsed))
                self._in_wait = False
                self._wake.clear()
                self._kick.clear()
                # _stop_event is stop-only and never cleared here: the while
                # condition re-checks it, so a stop that raced a kick wins
        finally:
            # Close the loop we created so its FDs don't leak — every register
            # reload spawns fresh poller threads, each with a fresh event loop.
            if created_loop:
                try:
                    loop.close()
                except Exception:  # noqa: BLE001
                    pass
            self.running = False               # mirror follows the event
            logger.info(f"{self._tag}Poller {self.poll_group_name}: stopped")

    def stop(self):
        self.running = False
        self._stop_event.set()
        self._wake.set()                       # interrupt the cadence wait too

    def poll_now(self) -> None:
        """Sweep at the next opportunity instead of at the cadence tick."""
        self._kick.set()
        if self._in_wait:                      # wake the cadence wait now
            self._wake.set()


class ModbusClient:
    """
    Main Modbus client for Janitza UMG 512-PRO.

    Features:
    - Multiple poll groups with different intervals
    - Optimized batch reads for consecutive registers
    - Thread-safe connection sharing
    - Automatic reconnection
    """

    def __init__(self, config: ModbusConfig, registers: List[SelectedRegister],
                 poll_groups: Dict[str, PollGroup], publish_callback: Callable = None,
                 byte_order: str = "big", device_id: str = "",
                 setup_steps: Optional[List[Dict]] = None, setup_gate: Optional[Callable] = None,
                 min_write_gap_s: float = 0.0, max_read: int = 0,
                 single_writes: bool = False, connect_settle_s: float = 0.0,
                 fc16_only: bool = False):
        """
        Initialize Modbus client.

        Args:
            config: Modbus connection configuration
            registers: List of registers to poll
            poll_groups: Dict of poll group configurations
            publish_callback: Callback for publishing data (poll_group, data)
            byte_order: word/byte order for decoding (big/little/badc/dcba). From
                the device template's protocol.byte_order; default big (Janitza).
            device_id: owning device id, tagged into poller thread names + logs
                (multi-device disambiguation). Empty for the legacy single-device.
        """
        self.config = config
        self.registers = registers
        self.poll_groups = poll_groups
        self.device_id = device_id
        self.publish_callback = publish_callback or (lambda *args: None)

        self.byte_order = byte_order
        self.parser = RegisterParser(byte_order)
        # the template's protocol.connect_settle_s; the connection's own wins
        self.connect_settle_s = float(connect_settle_s or 0)
        self.connection = ModbusConnection(config, trace_label=device_id,
                                           settle_default=self.connect_settle_s)
        self.min_write_gap_s = float(min_write_gap_s or 0)
        self.single_writes = bool(single_writes)
        self.fc16_only = bool(fc16_only)
        self.max_read = int(max_read or 0)
        # the template's setup writes; written before the first poll and again
        # when the device returns from an outage (it may have rebooted)
        from multibus.transports.modbus.device_setup import SetupRunner
        self.setup = SetupRunner(self.connection, setup_steps or [], device_id, setup_gate) if setup_steps else None
        self._wire_connection()

        self.pollers: List[RegisterPoller] = []
        self._detached = False       # this unit let go (disconnect); see ``connected``
        # Serializes start_polling / reconnect / reload_registers / disconnect
        # (external audit): two concurrent Applies used to interleave the
        # stop-clear-start sequences and leave a DOUBLED poller set (every
        # group polled twice — twice the bus load, interleaved timestamps).
        # RLock: reconnect() calls start_polling() while holding it.
        self._lifecycle_lock = threading.RLock()

    # The transport's own flag, not a copy taken at boot (A2-01, ADR-0060): the
    # pollers reconnect inside ModbusConnection._ensure_connected(), which only
    # ever sets the transport flag — a copy kept here said "not connected" for
    # the life of the process after one refused boot connect, and the device
    # read ``degraded`` (``reconnecting``/``partial``) while it polled fine.
    # The transport may be SHARED by several units on one access point, so this
    # unit never writes its flag: letting go (disconnect) is this unit's own
    # ``_detached``, and the socket closes only when the last unit lets go.
    # One unit's read exception clears the SHARED transport flag until the socket
    # is reopened; a sibling whose own last read succeeded is still connected
    # (review: pv-u1 must not read "reconnecting" because pv-u4 timed out).
    @property
    def connected(self) -> bool:
        conn = self.__dict__.get('connection')
        if conn is None or self.__dict__.get('_detached', False):
            return False
        if conn.connected:
            return True
        ok = getattr(conn, 'last_success_ts', None)
        bad = getattr(conn, 'last_failure_ts', None)
        return ok is not None and (bad is None or ok > bad)

    @connected.setter
    def connected(self, value: bool) -> None:
        self._detached = not value

    def connect(self) -> bool:
        """Connect to Janitza device. A refused connect is not a let-go: the
        pollers keep reconnecting, and the flag follows the transport."""
        self._detached = False
        return bool(self.connection.connect())

    def disconnect(self):
        """Disconnect and stop all pollers."""
        with self._lifecycle_lock:
            for poller in self.pollers:
                poller.stop()
            for poller in self.pollers:
                poller.join(timeout=5)
            self.pollers.clear()
            self.connection.disconnect()
            self.connected = False

    def start_polling(self):
        """Start polling threads for each poll group. Serialized + idempotent:
        a second call (boot racing an Apply) stops the existing set first —
        appending blindly would poll every group twice."""
        with self._lifecycle_lock:
            self._start_polling_locked()

    def _start_polling_locked(self):
        if self.pollers:
            logger.warning("start_polling called with %d pollers already running "
                           "— stopping them first (double-start guard)",
                           len(self.pollers))
            for poller in self.pollers:
                poller.stop()
            for poller in self.pollers:
                poller.join(timeout=5)
            self.pollers.clear()
        # Group registers by poll group
        registers_by_group: Dict[str, List[SelectedRegister]] = {}
        for reg in self.registers:
            group_name = reg.poll_group
            if group_name not in registers_by_group:
                registers_by_group[group_name] = []
            registers_by_group[group_name].append(reg)

        # SunSpec scale factors are a DEVICE-wide contract: compute the
        # referenced-SF set over every register and share one last-good memo
        # across the groups, so an SF polled in one group still scales its
        # dependents in another (a fresh start re-seeds, like the per-group
        # filters)
        device_sf_refs = {r.scale_from for r in self.registers
                          if getattr(r, 'scale_from', '')}
        device_sf_last_good: Dict[str, float] = {}
        device_rules, device_part_known = part_rules(self.registers), {}

        # Create poller for each group with registers
        for group_name, regs in registers_by_group.items():
            if group_name not in self.poll_groups:
                logger.warning(f"Unknown poll group: {group_name}, using 'normal'")
                group_name = 'normal'

            group_config = self.poll_groups.get(group_name)
            if not group_config:
                continue

            poller = RegisterPoller(
                name=group_name,
                interval=group_config.interval,
                registers=regs,
                connection=self.connection,
                parser=self.parser,
                publish_callback=self.publish_callback,
                device_id=self.device_id,
                startup_jitter_s=getattr(self.config, 'startup_jitter_s', 0.0),
                sf_refs=device_sf_refs,
                sf_last_good=device_sf_last_good,
                setup=self.setup,
                max_read=self.max_read,
                day_known=getattr(self, 'day_known', None),
                rules=device_rules,
                part_known=device_part_known,
            )
            poller.start()
            self.pollers.append(poller)
            # A log that only ever records TROUBLE is an empty page on a
            # healthy device, which reads as broken rather than as fine. The
            # shape of the work is itself the baseline an operator compares
            # against when it later goes wrong: which groups exist, how often,
            # how many registers, and how many requests that costs on the wire.
            self.connection.record_event(
                'info', 'poll_started',
                f'{group_name}: {len(regs)} register(s) in '
                f'{len(poller._read_groups)} request(s) every '
                f'{poller.interval:g}s')

        logger.info(f"Started {len(self.pollers)} polling threads")

    def read_register(self, address: int, data_type: str = 'float',
                      register_type: str = 'holding') -> Optional[Any]:
        """
        Read a single register (for on-demand queries).

        Args:
            address: Register address
            data_type: Data type for parsing
            register_type: 'holding' (FC3) or 'input' (FC4)

        Returns:
            Parsed value or None
        """
        if register_type in ("coil", "discrete"):
            bits = self.connection.read_bits(address, 1, register_type)
            return bool(bits[0]) if bits else None
        count = self.parser.get_register_count(data_type)
        raw_data = self.connection.read_registers(address, count, register_type)

        if raw_data:
            return self.parser.parse_value(raw_data, data_type)
        return None

    def poll_now(self, group: str = None) -> int:
        """Make the named poll group (or every group) sweep at once. Returns
        how many pollers were kicked. Used after a write, so the read-back
        reaches MQTT/InfluxDB in seconds rather than at the next cadence."""
        n = 0
        for p in self.pollers:
            if p.running and (group is None or p.poll_group_name == group):
                p.poll_now()
                n += 1
        return n

    def write_value(self, address: int, register_type: str, data_type: str,
                    value, scale: float = 1.0, offset: float = 0.0,
                    prefer_fc6: bool = False):
        """Encode `value` and write it. Holding → RegisterEncoder (FC6/FC16),
        respecting the device's byte order and scale; coil → a boolean (FC5).
        Returns (ok, error, written_words). Input/discrete are read-only.
        """
        if register_type == "coil":
            on = coil_truthy(value)
            ok, err = self.connection.write(address, register_type="coil", coils=on)
            return ok, err, [1 if on else 0]
        if register_type != "holding":
            return False, f"{register_type!r} registers are read-only", None
        from multibus.codec.encoder import RegisterEncoder
        try:
            words = RegisterEncoder(self.byte_order).encode(value, data_type, scale,
                                                            offset=offset)
        except Exception as e:  # noqa: BLE001
            return False, f"encode failed: {e}", None
        ok, err = self.connection.write(address, register_type="holding",
                                        values=words, prefer_fc6=prefer_fc6)
        return ok, err, words

    def read_registers_batch(self, registers: List[Dict],
                             failed: Optional[Dict[int, str]] = None) -> Dict[int, Any]:
        """
        Read multiple registers in optimized batches.

        Args:
            registers: List of dicts with 'address' and 'data_type'

        Returns:
            Dict mapping store key (address + its table's offset) -> parsed value;
            ``failed`` is filled with why each of the others has none
        """
        if not registers:
            return {}

        from types import SimpleNamespace
        rows = [SimpleNamespace(address=r['address'], data_type=r.get('data_type', 'float'), nan=r.get('nan'),
                                register_type=r.get('register_type', 'holding')) for r in registers]
        results: Dict[int, Any] = {}
        failed = {} if failed is None else failed
        # the poller's own planning: this device's span, gaps and refused addresses (CX-BUS-03)
        groups, skipped = plan_reads(rows, self.parser, self.max_read, self.connection.config,
                                     list(self.setup.ranges()) if self.setup else [])
        for row in skipped:
            failed[store_key(row.address, row.register_type)] = 'on the illegal-register skip-list'
        for g in groups:
            bits = g['register_type'] in ('coil', 'discrete')
            raw = (self.connection.read_bits if bits else self.connection.read_registers)(
                g['start'], g['count'], g['register_type'])
            for row in g['registers']:
                key, off = store_key(row.address, row.register_type), row.address - g['start']
                if raw is None:
                    failed[key] = (None if bits else self.connection.last_read_error()) or 'not read'
                elif bits:
                    results[key] = bool(raw[off]) if off < len(raw) else None
                else:
                    n = self.parser.get_register_count(row.data_type)
                    results[key] = (self.parser.parse_value(raw[off:off + n], row.data_type, nan=row.nan)
                                    if off + n <= len(raw) else None)
                if key in results and results[key] is None:
                    del results[key]
                    failed[key] = 'no value'
        return results

    def update_config(self, new_config: ModbusConfig):
        """Update Modbus configuration."""
        self.config = new_config
        self.connection.config = new_config
        logger.info(f"Modbus config updated: {new_config.host}:{new_config.port}")

    def update_registers(self, registers: List[SelectedRegister],
                         poll_groups: Optional[Dict[str, PollGroup]] = None):
        """Update register list and poll groups. ``None`` poll groups keeps the
        current ones (ADR-0033 common contract)."""
        registers = prepared(self, registers)
        self.registers = registers
        if poll_groups is not None:
            self.poll_groups = poll_groups
        logger.info(f"Modbus registers updated: {len(registers)} registers")

    def reconnect(self) -> bool:
        """
        Reconnect to Modbus device with current config.
        Stops pollers, disconnects, reconnects, and restarts pollers.
        """
        logger.info("Modbus reconnecting...")
        self._lifecycle_lock.acquire()
        try:
            if self.__dict__.get('_retired'):          # let go for good: its successor has the wire
                return False
            return self._reconnect_locked()
        finally:
            self._lifecycle_lock.release()

    def _wire_connection(self) -> None:
        """What the template asks of THIS device's connection — the pause
        between writes, FC6-only or FC16-only writes, the setup and its outage hook. Run again whenever the
        connection is replaced (a reconnect), or the setup would keep writing
        through the retired one."""
        self.connection.min_write_gap_s = self.min_write_gap_s
        self.connection.single_writes = self.single_writes
        self.connection.fc16_only = self.fc16_only
        if self.setup:
            self.setup.connection = self.connection
            self.setup.invalidate("connection replaced", force=True)
            self.connection.on_recovered = [lambda: self.setup.invalidate("device back after an outage", force=True)]

    def _reconnect_locked(self) -> bool:
        # Stop all pollers. With the stop event now checked between read-groups
        # AND between retry attempts (audit DP-5), a poller exits within one
        # in-flight transaction — but RETIRE the old connection regardless: a
        # join that still times out must never leave an orphan able to REOPEN
        # the old client and run a second concurrent Modbus master on the
        # same endpoint (no transaction ids on RTU — responses would match
        # the wrong request).
        for poller in self.pollers:
            poller.stop()
        for poller in self.pollers:
            poller.join(timeout=5)
            if poller.is_alive():
                logger.warning("%spoller %s still finishing after stop — old "
                               "connection retired, it cannot touch the wire",
                               f"[{self.device_id}] " if self.device_id else "",
                               poller.poll_group_name)
        self.pollers.clear()

        # Disconnect + retire: read/write paths refuse a retired connection.
        self.connection._retired = True
        self.connection.disconnect()

        # Create new connection with current config
        self.connection = ModbusConnection(self.config, trace_label=self.device_id,
                                           settle_default=getattr(self, 'connect_settle_s', 0.0))
        self._wire_connection()

        # Reconnect. Start pollers UNCONDITIONALLY: they reconnect on demand
        # inside read_registers, so gating start_polling on the immediate
        # connect would leave the device permanently unpolled after a momentary
        # blip at save/apply/restore time (the boot path self-heals the same
        # way). The return value is only the immediate-connect report.
        self._detached = False
        ok = bool(self.connection.connect())
        self.start_polling()
        if ok:
            logger.info("Modbus reconnected successfully")
        else:
            logger.warning("Modbus immediate reconnect failed — pollers will retry")

        return ok

    def reload_registers(self):
        """Reload registers and restart pollers without full reconnect."""
        logger.info("Reloading Modbus registers...")
        with self._lifecycle_lock:
            for poller in self.pollers:
                poller.stop()
            for poller in self.pollers:
                poller.join(timeout=5)
            self.pollers.clear()
            # Restart pollers unconditionally (they reconnect on demand) — a
            # device briefly unreachable at reload time must not be left
            # unpolled forever.
            self.start_polling()
        logger.info("Modbus registers reloaded")

    def _bus_occupancy(self) -> Optional[float]:
        wire = getattr(getattr(self, 'connection', None), '_wire', None)
        share = wire.share() if wire is not None else None
        return None if share is None else round(share, 4)

    def get_stats(self) -> Dict:
        """Return client statistics."""
        # Calculate poll rate (polls per second across all pollers)
        total_polls = sum(p.poll_count for p in self.pollers)

        # Calculate theoretical poll rate based on intervals
        # Each poller contributes 1/interval polls per second
        poll_rate = 0.0
        for poller in self.pollers:
            if poller.running and poller.interval > 0:
                poll_rate += 1.0 / poller.interval

        last_success = self.connection.last_success_ts
        last_success_mono = self.connection.last_success_mono
        now_mono = time.monotonic()      # ages are monotonic (step-immune)
        poll_groups_detail = [
            {'name': p.poll_group_name, 'interval': p.interval,
             'last_poll_ts': p.last_poll_time,
             'age_s': (round(now_mono - p.last_poll_mono, 1)
                       if getattr(p, 'last_poll_mono', None) else None),
             'poll_count': p.poll_count,
             # what one sweep costs on the wire, and whether it outran its
             # interval — the two numbers an interval is chosen from
             'cycle_s': getattr(p, 'last_cycle_s', None),
             'reads': len(getattr(p, '_read_groups', []) or []),
             'overruns': getattr(p, 'overruns', 0)}
            for p in self.pollers]

        return {
            'connected': self.connected,
            'host': self.config.host,
            'port': self.config.port,
            'unit_id': self.config.unit_id,
            'successful_reads': self.connection.successful_reads,
            'failed_reads': self.connection.failed_reads,
            'errors': self.connection.failed_reads,
            'error_counts': self.connection.snapshot_errors(),
            'poll_groups': len(self.pollers),
            'total_registers': len(self.registers),
            'total_polls': total_polls,
            'poll_rate': round(poll_rate, 2),
            'last_success_ts': last_success,
            'last_failure_ts': self.connection.last_failure_ts,
            'last_latency_ms': self.connection.last_latency_ms,
            'staleness_age_s': age_s(last_success_mono) if last_success_mono else None,
            'poll_groups_detail': poll_groups_detail,
            # this device's share of its bus in the last minute, measured on
            # the wire (0..1, None before 5 s) — never its queue wait
            'bus_occupancy': self._bus_occupancy(),
            # the template's setup writes: done? how many runs, the last error
            **({'setup': self.setup.stats()} if self.setup else {}),
            'events': self.connection.snapshot_events(),
        }

    def data_health(self, stale_threshold_s: Optional[float] = None) -> Dict:
        """Acquisition-pipeline health: ok | degraded | down.

        Staleness uses the connection's last successful read (driven by the
        FASTEST poll group). The effective threshold is raised to >= 3x the
        fastest poll interval so a slow-only config can't false-positive. Returns
        ``idle`` when nothing is configured to poll, and stays ``ok`` on cold
        start until a read has actually failed (avoids a false 'down' right
        after boot). ``None`` uses the default 30 s threshold (ADR-0033)."""
        if stale_threshold_s is None:
            stale_threshold_s = 30
        last = self.connection.last_success_ts
        last_mono = self.connection.last_success_mono   # step-immune staleness
        connected = self.connected
        if not self.registers:
            # Nothing is being asked of the wire, so nothing can be healthy: a
            # unit with an empty selection showed a green light for hours.
            return health("idle", stale=False, staleness_age_s=None,
                          last_success_ts=last, connected=connected)
        if not self.pollers:
            # Something IS selected but no poller runs — the first connect was
            # refused, or the client was never started. That is not idle: the
            # caller's connection gate turns this ``ok`` into degraded.
            return health("ok", stale=False, staleness_age_s=None,
                          last_success_ts=last, connected=connected,
                          **({} if connected else self._why_said()))
        fastest = min((p.interval for p in self.pollers if p.running),
                      default=stale_threshold_s)
        threshold = max(float(stale_threshold_s), fastest * 3 + 2)
        if last_mono is None:
            status = "down" if self.connection.last_failure_ts else "ok"
            age = None
        else:
            age = time.monotonic() - last_mono          # NTP-step-proof
            if age > threshold:
                status = "down"
            elif age > threshold / 2:
                status = "degraded"
            else:
                status = "ok"
        if not connected and status == "ok":
            status = "degraded"
        # Per-group staleness (audit DP-8): the connection timestamp is driven
        # by the FASTEST group, so one chronically-failing batch/group was
        # invisible — health said ok while a whole group's registers were
        # frozen. A group that has polled before but not produced data for
        # 3× its own interval (+2s slack) degrades the verdict.
        stale_groups = []
        for p in self.pollers:
            _mono, slack = getattr(p, 'last_poll_mono', None), 2
            if _mono is None:
                # never answered: counted from its start, with time for a crowded bus (AUD-ACQ-3)
                _mono, slack = getattr(p, 'started_mono', None), 30
            if not p.running or _mono is None:
                continue
            g_age = time.monotonic() - _mono
            if g_age > p.interval * 3 + slack:
                stale_groups.append({"group": p.poll_group_name,
                                     "age_s": round(g_age, 1),
                                     "interval_s": p.interval})
        if stale_groups and status == "ok":
            status = "degraded"
        return health(status, stale=status != "ok",
                      staleness_age_s=round(age, 1) if age is not None else None,
                      last_success_ts=last, connected=connected,
                      threshold_s=round(threshold, 1),
                      stale_groups=stale_groups,
                      # how many groups poll: some stale is "partial", all is
                      # the whole device late (ADR-0054)
                      groups_running=sum(1 for p in self.pollers if p.running),
                      batch_failures=self.connection.batch_failures,
                      **(self._why_said() if status != "ok" else {}))

    def _why_said(self) -> Dict[str, Any]:
        said = getattr(self.connection, 'why', None)
        return {'reason': said} if said else {}
