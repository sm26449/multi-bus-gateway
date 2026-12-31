# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Listen-only Modbus RTU tap: read a bus someone ELSE is mastering.

A classic Modbus RTU bus has exactly one master. Plenty of valuable buses
already have theirs — a BMS master pack polling its slaves, a vendor
datalogger polling its meters, a PLC owning its drives — and putting a second
active master on the wire corrupts frames for both. The tap mode makes MBG a
silent observer instead: it opens the serial port, NEVER transmits a byte,
reassembles the frames the existing master/slave exchange produces, pairs
requests with responses, and feeds the decoded register values through the
same correction/store/publish pipeline a polled device uses.

Topology: one :class:`TapReader` per serial port (the port cannot be shared),
dispatching to one :class:`RtuTapClient` per observed unit id. Devices declare
``connection: {protocol: rtu_tap, serial_port: /dev/ttyX, unit_id: N, ...}``;
several devices on the same port share the reader automatically.

What the tap understands:
  * FC 03/04 request→response pairs → a window of holding/input registers
    (the bread and butter of any polling master);
  * FC 06 single-register writes and FC 16 multi-register write REQUESTS →
    the written values (watching a master push setpoints is half the reason
    to tap a bus while debugging);
  * exception responses (counted, surfaced in stats).

Framing is timing-based like the spec says (3.5 character silence ends a
frame) with CRC-16 as the arbiter; a CRC failure drops the buffered bytes and
the stream re-synchronizes at the next silent gap.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import Any, Callable, Dict, List, Optional, Tuple

from multibus.codec.register_parser import RegisterParser
from multibus.codec.value_decode import apply_corrections, scale_exponent
from multibus.transports.driver import prepared
from multibus.core import why as _why
from multibus.transports.health import age_s, health

logger = logging.getLogger(__name__)

# A response later than this after its request is an orphan (TAP-PAIR-1).
# At 19200 8N1 a character is 0.52 ms: an 8-byte request is ~4 ms, the
# largest Seplos block (PIB, 57 bytes) ~30 ms, and a slave answers within a
# few tens of ms. Our timestamps are read-chunk times (pyserial returns every
# ~50 ms), so request→response spans at most ~2 chunks plus the slave's
# turnaround. 0.3 s keeps a wide margin for that (and for a bridge's TCP
# batching) while no longer bridging a whole master poll cycle as 1.0 s did.
# The real guard is strictness: only the frame RIGHT BEFORE a response, with
# no resync in between, can be its request.
_RESPONSE_WINDOW_S = 0.3
_MIN_GAP_S = 0.00175            # 3.5 chars at 19200+; slower bauds compute more
_STATS_LOG_S = 600.0            # the periodic stats line: every ten minutes
_ASKED_S = 120.0                # a unit asked this recently is a slave: never inferred
_JUNK_SAMPLES = 8               # discarded byte runs kept for diagnosis…
_JUNK_SAMPLE_BYTES = 32         # …each one's first bytes, hex
# a window with at least this many range-guarded rows, more than half of them
# implausible, is not this unit's data: dropped whole (TAP-PLAUS-1)
_WINDOW_GUARD_MIN = 3


def crc16(data: bytes) -> int:
    """Modbus CRC-16 (poly 0xA001), little-endian on the wire."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            lsb = crc & 1
            crc >>= 1
            if lsb:
                crc ^= 0xA001
    return crc


def frame_crc_ok(frame: bytes) -> bool:
    if len(frame) < 4:
        return False
    return crc16(frame[:-2]) == (frame[-2] | (frame[-1] << 8))


class RtuFramer:
    """Incremental RTU frame splitter: protocol-aware + CRC-validated.

    Timing alone cannot split frames here: a tap reads the port in chunks
    (pyserial returns ~50 ms batches) and at 19200 baud a whole
    request→response exchange fits inside ONE chunk, so inter-frame silence
    is invisible to us. Instead, frames are extracted greedily from the head
    of the buffer by trying each PLAUSIBLE length for the function code and
    letting CRC-16 arbitrate — the same approach every serious bus sniffer
    uses. The 3.5-character silence remains the RESYNC signal: a head that
    validates at no candidate length (we attached mid-frame, or a byte got
    corrupted) is dropped once the bus goes quiet, and the stream realigns
    on the next exchange.

    Pure — fed with ``(bytes, monotonic_time)`` so it is testable without a
    serial port."""

    def __init__(self, baudrate: int = 9600, bytesize: int = 8,
                 parity: str = 'N', stopbits: int = 1):
        bits = 1 + bytesize + (0 if parity in ('N', 'n', '') else 1) + stopbits
        char_time = bits / float(baudrate or 9600)
        self.gap = max(_MIN_GAP_S, 3.5 * char_time)
        self._buf = bytearray()
        self.dropped_bytes = 0            # resync cost, surfaced in stats
        # bytes slid out since the last good frame: the next frame is told how
        # many, so the reader knows the bus had a hole right before it
        self._run_dropped = 0
        self._run_head = bytearray()      # the run's first bytes, for the sample ring
        # the last few discarded runs, so the junk can be identified (TAP-DIAG-1)
        self.junk_samples: deque = deque(maxlen=_JUNK_SAMPLES)

    def _candidates(self) -> List[int]:
        """Plausible total frame lengths for the buffer head's function code."""
        b = self._buf
        fc = b[1]
        out = []
        if fc & 0x80:
            out.append(5)                                  # exception response
        elif fc in (1, 2, 3, 4):
            out.append(8)                                  # read request
            if len(b) > 2:
                out.append(5 + b[2])                       # read response
        elif fc in (5, 6):
            out.append(8)                                  # write single (req == echo)
        elif fc in (15, 16):
            out.append(8)                                  # write-multi response
            if len(b) > 6:
                out.append(9 + b[6])                       # write-multi request
        else:                                              # unknown FC: best guesses
            out.append(8)
            if len(b) > 2:
                out.append(5 + b[2])
        return sorted({n for n in out if 4 <= n <= 260})

    def _extract(self, final: bool = False) -> List[Tuple[bytes, int]]:
        """Greedy head extraction with one-byte-slide resync: ``(frame,
        bytes dropped right before it)`` pairs.

        Wall-clock gaps are useless here — the serial layer hands us ~20-50 ms
        chunks, so every chunk boundary looks like silence. Resync is purely
        CRC-driven instead: when every candidate length for the head is
        already buffered and none validates, the head byte is junk — slide one
        byte and retry. ``final`` (true silence: an empty read) also slides
        through a PARTIAL head rather than waiting for bytes that will not
        come."""
        frames = []
        while len(self._buf) >= 4:
            cands = self._candidates()
            matched = None
            for n in cands:
                if len(self._buf) >= n and frame_crc_ok(bytes(self._buf[:n])):
                    matched = bytes(self._buf[:n])
                    break
            if matched is not None:
                frames.append((matched, self._run_dropped))
                self._close_run()
                del self._buf[:len(matched)]
                continue
            if max(cands) <= len(self._buf) or final:
                if len(self._run_head) < _JUNK_SAMPLE_BYTES:
                    self._run_head.append(self._buf[0])
                del self._buf[:1]          # junk head — slide to realign
                self.dropped_bytes += 1
                self._run_dropped += 1
                continue
            break                          # head plausible but incomplete — wait
        return frames

    def _close_run(self) -> None:
        """A good frame ends a discarded run: remember a sample of it."""
        if self._run_dropped:
            self.junk_samples.append({'ts': round(time.time(), 3), 'bytes': self._run_dropped,
                                      'hex': self._run_head.hex()})
        self._run_dropped = 0
        self._run_head = bytearray()

    def pull(self, data: bytes, now: float) -> List[Tuple[bytes, int]]:
        """One read's worth: ``data`` appended (an empty read is bus silence,
        which also slides through a junk head). Returns ``(frame, bytes
        dropped right before it)`` — a non-zero count means the bus had a hole
        the reader must not pair across (TAP-PAIR-1)."""
        if data:
            self._buf.extend(data)
            return self._extract()
        return self._extract(final=True)

    def feed(self, data: bytes, now: float) -> List[bytes]:
        """Append bytes and return every complete frame at the buffer head."""
        if data:
            self._buf.extend(data)
        return [f for f, _ in self._extract()]

    def flush(self, now: float) -> List[bytes]:
        """On bus silence (an empty read): slide through any junk head too."""
        return [f for f, _ in self._extract(final=True)]


ALL_UNITS = -1          # observe(ALL_UNITS, w): w._heard(unit, fc, kind, detail, now) for every frame

# counters that belong to the BUS (one reader), not to any unit on it
BUS_ERROR_KINDS = ('crc_errors', 'orphan_frames', 'exception_responses', 'resync_dropped_bytes')
# every counter of the bus's own (``TapReader.stats()``) a diagnostics view
# shows once per bus — never summed over the units that share the reader
BUS_COUNTER_KINDS = ('frames', 'writes_seen') + BUS_ERROR_KINDS + (
    'inferred_windows', 'paired_across_junk', 'unpaired_responses')


def unique_buses(stats_list) -> List[Dict[str, Any]]:
    """The distinct tapped buses behind a list of ``get_stats()`` dicts:
    one ``bus`` dict per reader (keyed by its port), whatever number of units
    on that bus reported it. Non-tap stats (no ``bus`` dict with a port) are
    skipped. Pure — the way a view counts a bus ONCE (TAP-DIAG-2)."""
    seen: Dict[str, Dict[str, Any]] = {}
    for st in stats_list or ():
        bus = (st or {}).get('bus') if isinstance(st, dict) else None
        if isinstance(bus, dict) and bus.get('port') and 'crc_errors' in bus:
            seen.setdefault(str(bus['port']), bus)
    return list(seen.values())


class TapReader:
    """One serial port, one reader thread, many per-unit clients."""

    @staticmethod
    def line_of(conn_cfg) -> Tuple[int, str, int, int]:
        """(baud, parity, stopbits, bytesize) as the port is opened."""
        return (int(getattr(conn_cfg, 'baudrate', 9600) or 9600),
                str(getattr(conn_cfg, 'parity', 'N') or 'N').upper(),
                int(getattr(conn_cfg, 'stopbits', 1) or 1),
                int(getattr(conn_cfg, 'bytesize', 8) or 8))

    def __init__(self, conn_cfg):
        # a serial port on this host, or a bus behind a bridge: the bridge
        # (our ser2net, a transparent converter) passes on every byte the bus
        # carries — the framing is CRC-driven, so TCP's lost gaps do not matter
        self.host = str(getattr(conn_cfg, 'host', '') or '') if not getattr(conn_cfg, 'serial_port', '') else ''
        self.tcp_port = int(getattr(conn_cfg, 'port', 0) or 0)
        self.adapter = str(getattr(conn_cfg, 'adapter', '') or '')   # bridge_guard.py
        self.port = conn_cfg.serial_port or f"{self.host}:{self.tcp_port}"
        self.line = self.line_of(conn_cfg)
        self.baudrate, self.parity, self.stopbits, self.bytesize = self.line
        self._clients: Dict[int, 'RtuTapClient'] = {}
        # receive-only listeners beside the devices (the read preview): never
        # displace a unit's device, and keep the port open while they listen
        self._observers: Dict[int, List[Any]] = {}
        # the read request that was the LAST frame on the bus: (unit, fc, addr,
        # count, t), or None. Any other frame, or a resync, clears it — a
        # response pairs only with the frame right before it (TAP-PAIR-1).
        self._last_req: Optional[Tuple[int, int, int, int, float]] = None
        # unit -> when it was last asked: a unit the master polls is a slave,
        # so an unpaired response from it lost its request — never inferred
        # while it is being polled (_ASKED_S)
        self._asked: Dict[int, float] = {}
        # learned window shapes: (fc, byte_count) -> start address. On a
        # multi-drop bus the MASTER device answers no requests — it emits its
        # own blocks unsolicited (the Seplos master pack does exactly this).
        # Every paired exchange teaches us what a block of that shape means,
        # so an unpaired response dispatches at the learned address. A shape
        # seen with two different addresses becomes ambiguous and never infers.
        self._shape: Dict[Tuple[int, int], Optional[int]] = {}
        self.inferred = 0
        self._serial = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._framer = RtuFramer(self.baudrate, self.bytesize,
                                 self.parity, self.stopbits)
        # port-level observability (every client reports these)
        self.frames = 0
        self.last_frame_mono: Optional[float] = None     # the bus is alive: someone talks on it
        self.crc_errors = 0
        self.orphans = 0
        self.exceptions = 0
        self.writes_seen = 0
        self.paired_across_junk = 0     # paired although the resync dropped bytes in the gap
        self.unpaired_responses = 0     # CRC-valid read responses with no strict pairing
        self._stats_log_mono: Optional[float] = None    # the periodic stats line, time-based
        self.open_error = ""
        # last decoded frames, newest last — the debug half of the feature
        self.recent: deque = deque(maxlen=200)

    # ── lifecycle ──────────────────────────────────────────────────────────
    def register(self, unit_id: int, client: 'RtuTapClient') -> bool:
        with self._lock:
            self._clients[unit_id] = client
            if self._thread is None:
                return self._start_locked()
            return self._serial is not None

    def unregister(self, unit_id: int) -> None:
        with self._lock:
            self._clients.pop(unit_id, None)
            if not self._clients and not self._observers:
                self._stop_locked()

    def observe(self, unit_id: int, observer: Any) -> bool:
        """Hear ``unit_id``'s windows too (``observer._ingest_window``), beside
        whatever device reads that unit — the read preview (ADR-0031 §5). The
        port is opened when nobody had it open, and stays open until the last
        device or observer leaves: a reference count. Nothing is written."""
        with self._lock:
            self._observers.setdefault(int(unit_id), []).append(observer)
            if self._thread is None:
                return self._start_locked()
            return bool(self.host) or self._serial is not None

    def unobserve(self, unit_id: int, observer: Any) -> None:
        with self._lock:
            lst = self._observers.get(int(unit_id)) or []
            if observer in lst:
                lst.remove(observer)
            if not lst:
                self._observers.pop(int(unit_id), None)
            if not self._clients and not self._observers and self._thread is not None:
                self._stop_locked()

    def _start_locked(self) -> bool:
        if self.host:
            # over the network: the wire loop connects (and reconnects) itself
            self.open_error = ""
            self._stop = threading.Event()         # this loop's own: an old one never resumes
            self._serial = _TcpSource(self.host, self.tcp_port, self.adapter)
            self._thread = threading.Thread(target=self._run, daemon=True,
                                            name=f"rtu-tap:{self.port}")
            self._thread.start()
            logger.info("rtu_tap %s: listening through the bridge (read-only)", self.port)
            return True
        opened = self._open_serial()
        # the wire loop runs either way: a port missing now (a USB adapter
        # plugged in later, a PTY not made yet) or lost later (the adapter
        # pulled out) is opened again on its own, every few seconds — as the
        # bridge connection already is. Before, it stayed down for good.
        self._stop = threading.Event()         # this loop's own: an old one never resumes
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name=f"rtu-tap:{self.port}")
        self._thread.start()
        return opened

    REOPEN_S = 3.0

    def _open_serial(self) -> bool:
        try:
            from multibus.transports.listening import open_quiet_serial
            self._serial = open_quiet_serial(
                self.port, baudrate=self.baudrate, parity=self.parity,
                stopbits=self.stopbits, bytesize=self.bytesize,
                timeout=0.05)                      # poll the gap at 20 Hz
        except Exception as e:  # noqa: BLE001 — port missing/busy: say why, try again later
            said = _why.said(e, self.port)
            if said != self.open_error:            # once per distinct reason, not every 3 s
                logger.warning("rtu_tap %s: cannot open port — %s (trying again every %g s)",
                               self.port, e, self.REOPEN_S)
            self.open_error = said
            self._serial = None
            return False
        self.open_error = ""                       # a past failure is not today's
        logger.info("rtu_tap %s: listening (%d baud, read-only)", self.port, self.baudrate)
        return True

    def _stop_locked(self) -> None:
        self._stop.set()
        if self._serial:
            try:
                self._serial.close()
            except Exception:  # noqa: BLE001
                pass
        self._serial = None
        self._thread = None

    # ── the wire loop ──────────────────────────────────────────────────────
    def _run(self) -> None:
        stop = self._stop                          # the event of THIS loop
        ser = self._serial
        while not stop.is_set():
            if ser is None:
                # a serial port not open (missing at start, or lost): try again
                if stop.wait(self.REOPEN_S):
                    break
                with self._lock:
                    if stop.is_set():
                        break
                    self._open_serial()
                    ser = self._serial
                continue
            try:
                data = ser.read(512)
            except Exception as e:  # noqa: BLE001 — adapter yanked mid-read
                if stop.is_set():
                    break              # our own close() interrupted the read
                self.open_error = _why.said(e, self.port)
                if isinstance(ser, _TcpSource):
                    # a network hiccup: say so, wait, connect again
                    logger.warning("rtu_tap %s: bridge connection lost — %s", self.port, e)
                    ser.close()
                    if stop.wait(3):
                        break
                    continue
                logger.warning("rtu_tap %s: read failed — %s (opening it again)", self.port, e)
                try:
                    ser.close()
                except Exception:  # noqa: BLE001
                    pass
                with self._lock:
                    if self._serial is ser:
                        self._serial = None
                ser = None
                continue
            if isinstance(ser, _TcpSource) and data:
                self.open_error = ""
            self._ingest_bytes(data, time.monotonic())

    def _ingest_bytes(self, data: bytes, now: float) -> None:
        """One read: frame it and handle every frame in bus order (an empty
        read is silence — the framer resyncs through a junk head)."""
        for frame, dropped in self._framer.pull(data, now):
            self._on_frame(frame, now, dropped)

    # ── frame classification + request/response pairing ────────────────────
    def _take_request(self, unit: int, fc: int, nbytes: int, bits: bool, now: float,
                      prev, dropped_before: int):
        """The request a response answers, or None (TAP-PAIR-1): only the
        last complete FRAME before it on the bus, for the same unit/function
        and the byte count its count implies, and inside the window. Anything
        looser once paired a pack's response with an older request of the
        same shape and stored the window at the wrong address.

        Junk bytes in the request→response gap (line-turnaround glitches)
        do not break the pair — with a few junk bytes in every frame, refusing
        them would leave the packs dark. They are counted
        (``paired_across_junk``); a CRC-valid response that does not pair is
        counted as ``unpaired_responses``."""
        pair = None
        if prev is not None:
            p_unit, p_fc, addr, count, t = prev
            want = (count + 7) // 8 if bits else 2 * count
            if p_unit == unit and p_fc == fc and nbytes == want and now - t <= _RESPONSE_WINDOW_S:
                pair = (addr, count)
        if pair is None:
            self.unpaired_responses += 1
        elif dropped_before:
            self.paired_across_junk += 1
        return pair

    def _learn_shape(self, fc: int, nbytes: int, addr: int) -> None:
        """Teach the shape map (first write wins; a conflict poisons it)."""
        key = (fc, nbytes)
        if self._shape.get(key, addr) != addr:
            self._shape[key] = None               # ambiguous — never infer
        else:
            self._shape[key] = addr

    def _inferable(self, unit: int, fc: int, nbytes: int, dropped_before: int,
                   now: float) -> Optional[int]:
        """The learned address for an unpaired block of the bus MASTER — or
        None: a unit we have seen asked is a slave whose request was lost, and
        a block right after a resync may be junk that happens to pass CRC."""
        asked = self._asked.get(unit)
        if dropped_before or (asked is not None and now - asked <= _ASKED_S):
            return None
        return self._shape.get((fc, nbytes))

    # (what, when, words) of the write that was the LAST frame on the bus, not yet confirmed. Any
    # other frame clears it, as it clears _last_req: after a refusal the same write sent again is
    # a question again, not the slave's echo.
    _open_write = None
    # (what, when) of the single write a slave refused. FC6's echo is the question word for word, so
    # while the master keeps repeating a refused one, a repetition proves nothing (AUD5-R10).
    _refused_write = None

    @staticmethod
    def _taken(asked, what, now: float) -> bool:
        """This frame confirms the write asked for just before it."""
        return asked is not None and asked[0] == what and now - asked[1] <= 1.0      # a write may take a slave longer

    def _maybe_log_stats(self, now: float) -> None:
        if self._stats_log_mono is None:
            self._stats_log_mono = now
            return
        if now - self._stats_log_mono >= _STATS_LOG_S:
            self._stats_log_mono = now
            logger.info("rtu_tap %s: %d frames (crc_err %d, orphans %d, exc %d, "
                        "writes %d, inferred %d, resync %dB)", self.port, self.frames,
                        self.crc_errors, self.orphans, self.exceptions,
                        self.writes_seen, self.inferred, self._framer.dropped_bytes)

    def _on_frame(self, frame: bytes, now: float, dropped_before: int = 0) -> None:
        prev, self._last_req = self._last_req, None      # strict: one frame of memory
        asked, self._open_write = self._open_write, None
        if not frame_crc_ok(frame):
            self.crc_errors += 1
            return
        self.frames += 1
        self.last_frame_mono = now
        unit, fc = frame[0], frame[1]
        if self.frames == 1:
            logger.info("rtu_tap %s: first valid frame (unit %d, fc %d, %d bytes)",
                        self.port, unit, fc, len(frame))
        self._maybe_log_stats(now)
        body = frame[:-2]
        if fc & 0x80:
            self.exceptions += 1
            if fc == 0x86 and asked is not None and asked[0][:2] == (unit, 6):
                self._refused_write = (asked[0], now)
            self._note(now, unit, fc & 0x7F, kind='exception',
                       detail=f"code {body[2] if len(body) > 2 else '?'}")
            return
        if fc in (1, 2):
            # coil/discrete reads: the request counts BITS, the response packs
            # them 8 to a byte LSB-first. Dispatched in BIT-address space.
            # 17-24 bits come back in 3 bytes: that ANSWER is 8 bytes long too, and only the
            # question just before it tells the two apart (AUD-ACQ-9). The same frame again is the
            # question repeated (address 0x03xx, a silent slave), not an answer.
            answers = (prev is not None and prev[:2] == (unit, fc) and body[2] == 3
                       and (prev[3] + 7) // 8 == 3 and now - prev[4] <= _RESPONSE_WINDOW_S
                       and prev[2:4] != ((body[2] << 8) | body[3], (body[4] << 8) | body[5]))
            if len(frame) == 8 and not answers:            # request
                addr = (body[2] << 8) | body[3]
                count = (body[4] << 8) | body[5]
                self._last_req = (unit, fc, addr, count, now)
                self._asked[unit] = now
                self._note(now, unit, fc, kind='request', detail=f"@{addr} x{count} bits")
                return
            nbytes = body[2] if len(body) > 2 else -1
            pair = (self._take_request(unit, fc, nbytes, True, now, prev, dropped_before)
                    if len(frame) == 5 + nbytes else None)
            if pair is not None:
                addr, count = pair
                self._learn_shape(fc, nbytes, addr)
                bits = [(body[3 + i // 8] >> (i % 8)) & 1 for i in range(count)]
                self._note(now, unit, fc, kind='response', detail=f"@{addr} x{count} bits")
                self._dispatch_bits(unit, addr, bits, now, fc)
                return
            if len(frame) == 5 + nbytes and nbytes > 0:
                addr = self._inferable(unit, fc, nbytes, dropped_before, now)
                if addr is not None:       # the master's own unsolicited block
                    bits = [(body[3 + i // 8] >> (i % 8)) & 1 for i in range(nbytes * 8)]
                    self.inferred += 1
                    self._note(now, unit, fc, kind='inferred', detail=f"@{addr} x{len(bits)} bits")
                    self._dispatch_bits(unit, addr, bits, now, fc)
                    return
            self.orphans += 1
            self._note(now, unit, fc, kind='orphan')
            return
        if fc in (3, 4):
            if len(frame) == 8:                            # request
                addr = (body[2] << 8) | body[3]
                count = (body[4] << 8) | body[5]
                self._last_req = (unit, fc, addr, count, now)
                self._asked[unit] = now
                self._note(now, unit, fc, kind='request', detail=f"@{addr} x{count}")
                return
            nbytes = body[2] if len(body) > 2 else -1
            pair = (self._take_request(unit, fc, nbytes, False, now, prev, dropped_before)
                    if len(frame) == 5 + nbytes else None)
            if pair is not None:
                addr, count = pair
                self._learn_shape(fc, nbytes, addr)
                words = [(body[3 + 2 * i] << 8) | body[4 + 2 * i] for i in range(count)]
                self._note(now, unit, fc, kind='response', detail=f"@{addr} x{count}")
                self._dispatch(unit, addr, words, now, fc)
                return
            # unpaired response — the emitting unit may BE the bus master
            # (nobody asks it anything): infer the window from the shape the
            # other units' paired exchanges taught us
            if len(frame) == 5 + nbytes and nbytes > 0 and nbytes % 2 == 0:
                addr = self._inferable(unit, fc, nbytes, dropped_before, now)
                if addr is not None:
                    count = nbytes // 2
                    words = [(body[3 + 2 * i] << 8) | body[4 + 2 * i] for i in range(count)]
                    self.inferred += 1
                    self._note(now, unit, fc, kind='inferred', detail=f"@{addr} x{count}")
                    self._dispatch(unit, addr, words, now, fc)
                    return
            self.orphans += 1
            self._note(now, unit, fc, kind='orphan')
            return
        if fc == 6 and len(frame) == 8:                    # write single (req == echo)
            addr = (body[2] << 8) | body[3]
            value = (body[4] << 8) | body[5]
            # the slave repeats the request when it took it: only then is it the device's value. A
            # refused or unanswered write is not (AUD-ACQ-10)
            what = (unit, 6, addr, value)
            unproven = self._taken(self._refused_write, what, now)
            if unproven:
                self._refused_write = (what, now)          # as long as it goes on
            if self._taken(asked, what, now):
                if not unproven:
                    self._dispatch(unit, addr, [value], now, fc)
                return
            self._open_write = (what, now, [value])
            self.writes_seen += 1
            self._note(now, unit, fc, kind='write', detail=f"@{addr} = {value}")
            return
        if fc == 16 and len(body) >= 7 and len(frame) == 9 + body[6]:  # write-multi request
            addr = (body[2] << 8) | body[3]
            count = (body[4] << 8) | body[5]
            if body[6] == 2 * count:
                words = [(body[7 + 2 * i] << 8) | body[8 + 2 * i] for i in range(count)]
                self.writes_seen += 1
                self._note(now, unit, fc, kind='write', detail=f"@{addr} x{count}")
                self._open_write = ((unit, 16, addr, count), now, words)
            return
        if fc == 16 and len(frame) == 8:                   # …and the slave's word that it took it
            addr = (body[2] << 8) | body[3]
            self._note(now, unit, fc, kind='write', detail=f"@{addr} confirmed")
            if self._taken(asked, (unit, 16, addr, (body[4] << 8) | body[5]), now):
                self._dispatch(unit, addr, asked[2], now, fc)
            return
        self._note(now, unit, fc, kind='other')

    def stats(self) -> Dict[str, Any]:
        """The port's own counters — one bus, one set, whichever unit asks."""
        return {
            'port': self.port,
            'frames': self.frames,
            'writes_seen': self.writes_seen,
            'open_error': self.open_error,
            'crc_errors': self.crc_errors,
            'orphan_frames': self.orphans,
            'exception_responses': self.exceptions,
            'resync_dropped_bytes': self._framer.dropped_bytes,
            'inferred_windows': self.inferred,
            'paired_across_junk': self.paired_across_junk,
            'unpaired_responses': self.unpaired_responses,
            # what the resync threw away, newest last (TAP-DIAG-1)
            'junk_samples': list(self._framer.junk_samples),
        }

    def _note(self, now: float, unit: int, fc: int, kind: str, detail: str = "") -> None:
        self.recent.append({'t': time.time(), 'unit': unit, 'fc': fc,
                            'kind': kind, 'detail': detail})
        # every frame to whoever hears the whole bus (Listen for addresses,
        # bus_scan.py): observe(ALL_UNITS, watcher) — receive-only like any observer
        for w in list(self._observers.get(ALL_UNITS) or ()):
            try:
                w._heard(unit, fc, kind, detail, now)
            except Exception as e:  # noqa: BLE001 — a watcher's bug must not kill the reader
                logger.error("rtu_tap %s: a bus watcher failed — %s", self.port, e)

    def _dispatch(self, unit: int, addr: int, words: List[int], now: float, fc: int = 3) -> None:
        client = self._clients.get(unit)
        for c in ([client] if client else []) + list(self._observers.get(unit) or ()):
            try:
                c._ingest_window(addr, words, now, _FC_TABLE.get(fc, 'holding'))
            except Exception as e:  # noqa: BLE001 — a decode bug must not kill the reader
                logger.error("rtu_tap %s unit %d: ingest failed — %s", self.port, unit, e)

    def _dispatch_bits(self, unit: int, addr: int, bits: List[int], now: float, fc: int = 1) -> None:
        client = self._clients.get(unit)
        if client:
            try:
                client._ingest_coils(addr, bits, now, _FC_TABLE.get(fc, 'coil'))
            except Exception as e:  # noqa: BLE001 — a decode bug must not kill the reader
                logger.error("rtu_tap %s unit %d: coil ingest failed — %s", self.port, unit, e)


# which table a function code reads or writes: a window decodes only the
# rows of ITS table (coil 0, holding 0 and input 0 are three different things)
_FC_TABLE = {1: 'coil', 5: 'coil', 15: 'coil', 2: 'discrete',
             3: 'holding', 6: 'holding', 16: 'holding', 4: 'input'}


def _table_of(r) -> str:
    from multibus.core.config import normalize_register_type
    return normalize_register_type(getattr(r, 'register_type', '') or 'holding')


def _key(r) -> int:
    from multibus.core.config import store_key
    return store_key(r.address, getattr(r, 'register_type', '') or 'holding')


# one reader per port, shared by every tap device on it
class _TcpSource:
    """The bytes of a bus behind a bridge, read like a serial port: ``read``
    returns what arrived within 50 ms (b"" on a quiet bus), connecting first
    when needed. The tap only ever reads — it never writes to the bus."""

    def __init__(self, host: str, port: int, adapter: str = ""):
        self.host, self.port, self.adapter = host, port, adapter
        self._sock = None

    def read(self, n: int) -> bytes:
        import socket
        from multibus.transports.listening import notice_a_dead_peer, quiet
        from multibus.transports.serial import bridge_guard
        if self._sock is None:
            # through our serial bridge: only the bus this tap was bound to
            if not bridge_guard.allow(self):
                st = bridge_guard.state(self.host, self.port) or {}
                raise ConnectionError(st.get("detail") or "the bridge serves another adapter here")
            self._sock = socket.create_connection((self.host, self.port), timeout=5)
            notice_a_dead_peer(self._sock)
            self._sock.settimeout(0.05)
        try:
            data = self._sock.recv(n)
        except socket.timeout as e:
            if not quiet(e):
                raise
            return b""
        if not data:
            raise ConnectionError("the bridge closed the connection")
        return data

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None


_READERS: Dict[str, TapReader] = {}
_READERS_LOCK = threading.Lock()


def _reader_key(conn_cfg) -> str:
    # one line under several names (a by-id link, a udev alias) is one
    # reader: the tty opens once (ADR-0025, ADD-15)
    from multibus.transports.serial.bus_claims import canonical_serial
    sp = getattr(conn_cfg, 'serial_port', '') or ''
    if sp:
        return canonical_serial(sp)
    # a host in another case is the same bridge (the bus claims' key)
    host = str(getattr(conn_cfg, 'host', '') or '').strip().lower()
    return f"tcp:{host}:{int(getattr(conn_cfg, 'port', 0) or 0)}"


def reader_for(conn_cfg) -> TapReader:
    """The port's shared reader. An idle one (nobody attached) whose line
    settings no longer match is rebuilt — it was opened for devices that are
    gone, and an edited device may have changed its baud. Only on a MISMATCH:
    units are constructed before any of them connects, so "idle" alone would
    hand each its own reader, and the tty would be opened N times."""
    key = _reader_key(conn_cfg)
    with _READERS_LOCK:
        r = _READERS.get(key)
        if r is None or (not r._clients and not r._observers and r.line != TapReader.line_of(conn_cfg)):
            r = _READERS[key] = TapReader(conn_cfg)
        return r


class RtuTapClient:
    """ModbusClient-compatible facade for one OBSERVED unit on a tapped bus.

    No polling, no writes — values arrive when the bus's own master reads (or
    writes) them. Interface parity with the other drivers: connect /
    start_polling / update_registers / get_stats / data_health /
    publish_callback.
    """

    def __init__(self, conn_cfg, registers: list, poll_groups: dict = None,
                 byte_order: str = 'big', device_id: str = ''):
        self.conn = conn_cfg
        self.device_id = device_id
        self.unit_id = int(getattr(conn_cfg, 'unit_id', 1) or 1)
        self.registers = registers or []
        self.poll_groups = poll_groups or {}
        self.parser = RegisterParser(byte_order)
        self.publish_callback: Optional[Callable] = None
        self._registered = False
        self.windows = 0                      # paired windows dispatched to us
        self.table_mismatch: Optional[Dict] = None   # heard FC4, map says holding (or the reverse)
        self.updates = 0                      # register values stored
        self.implausible = 0                  # values outside their row's valid range, dropped
        self.implausible_windows = 0          # whole windows dropped as mis-paired
        self._implausible_log_mono = float('-inf')
        self.last_rx_mono: Optional[float] = None
        self._reader = reader_for(conn_cfg)
        self._sibling_raw: Dict[str, Any] = {}     # name -> raw (SunSpec SF refs)
        self._counter_filters: Dict[int, Any] = {}
        self._lock = threading.Lock()

    # ── lifecycle (ModbusClient-compatible) ────────────────────────────────
    @property
    def connected(self) -> bool:
        """Registered on a port that is open now: a port that opened after the
        start (or came back) counts — the reader opens it on its own."""
        r = self._reader
        return self._registered and (bool(r.host) or r._serial is not None) and not r.open_error

    def connect(self) -> bool:
        self._registered = True
        return self._reader.register(self.unit_id, self)

    def start_polling(self) -> None:
        """Nothing to start — the bus's own master sets the rhythm."""

    def disconnect(self) -> None:
        self._reader.unregister(self.unit_id)
        self._registered = False

    stop = disconnect

    def update_registers(self, registers: list, poll_groups: dict = None) -> None:
        registers = prepared(self, registers)
        with self._lock:
            self.registers = registers or []
            if poll_groups is not None:
                self.poll_groups = poll_groups

    def reload_registers(self) -> None:
        """No pollers to bounce — update_registers already took effect."""

    # ── data path ──────────────────────────────────────────────────────────
    def _ingest_window(self, addr: int, words: List[int], now: float, table: str = 'holding') -> None:
        with self._lock:
            regs = [r for r in self.registers if _table_of(r) == table]
            other = [r for r in self.registers if _table_of(r) in ('holding', 'input') and _table_of(r) != table]
        end = addr + len(words)
        hit = lambda r: addr <= r.address < end   # noqa: E731
        if not any(hit(r) for r in regs) and any(hit(r) for r in other):
            # the master reads these addresses in the OTHER table than the map
            # says — the commonest tap mistake; Test names it
            self.table_mismatch = {'heard': table, 'map': _table_of(next(r for r in other if hit(r))),
                                   'address': addr}
        # raw sibling values first, so a scale factor read in the SAME window
        # resolves for the registers that reference it
        in_window, raw_now = [], {}
        factors = {getattr(r, 'scale_from', '') for r in regs} - {'', None}
        for r in regs:
            n = self.parser.get_register_count(getattr(r, 'data_type', 'uint16') or 'uint16')
            if r.address >= addr and r.address + n <= end:
                raw_words = words[r.address - addr: r.address - addr + n]
                in_window.append((r, raw_words))
                if n == 1:
                    # as its row reads it: a scale factor of -1 is 65535 unsigned (AUD-ACQ-5)
                    v = self.parser.parse_value(raw_words, getattr(r, 'data_type', 'uint16') or 'uint16',
                                                nan=getattr(r, 'nan', None))
                    if r.name in factors:
                        raw_now[r.name] = scale_exponent(v, r)       # None: not available (SF-NAN-1)
                    elif isinstance(v, (int, float)) and not isinstance(v, bool):
                        raw_now[r.name] = v
        siblings = {**self._sibling_raw, **raw_now}
        parsed = []
        for r, raw_words in in_window:
            val = self.parser.parse_value(raw_words, getattr(r, 'data_type', 'uint16') or 'uint16',
                                          nan=getattr(r, 'nan', None))
            if val is not None:
                parsed.append((r, val))
        # plausibility first, statelessly (no counter filter advances): a row
        # outside its valid range is dropped; a window MOSTLY outside is not
        # this unit's data at all — a mis-paired frame — and is dropped whole
        # (TAP-PLAUS-1)
        guarded, bad = 0, set()
        for r, val in parsed:
            if getattr(r, 'valid_min', None) is None and getattr(r, 'valid_max', None) is None:
                continue
            guarded += 1
            info: Dict[str, str] = {}
            if (apply_corrections(val, r, info=info, siblings=siblings) is None
                    and info.get('stage') == 'implausible'):
                bad.add(id(r))
        if guarded >= _WINDOW_GUARD_MIN and 2 * len(bad) > guarded:
            self.implausible_windows += 1
            if now - self._implausible_log_mono >= 60:
                self._implausible_log_mono = now
                logger.warning("rtu_tap %s: discarded a window @%d x%d — %d of %d guarded "
                               "values implausible (a mis-paired frame?); %d so far",
                               self.device_id, addr, len(words), len(bad), guarded,
                               self.implausible_windows)
            return
        self.implausible += len(bad)
        self._sibling_raw.update(raw_now)
        self.windows += 1
        self.last_rx_mono = now
        if self.windows == 1:
            logger.info("rtu_tap %s: first paired window — unit %d @%d x%d "
                        "(callback %s)", self.device_id, self.unit_id, addr,
                        len(words), 'set' if self.publish_callback else 'MISSING')
        data = {}
        ts = time.time()
        for r, val in parsed:
            if id(r) in bad:
                continue
            cf = None
            if getattr(r, 'monotonic', False):
                cf = self._counter_filters.get(_key(r))
                if cf is None:
                    from multibus.codec.counter_filter import MonotonicFilter
                    cf = self._counter_filters[_key(r)] = MonotonicFilter()
            val = apply_corrections(val, r, counter_filter=cf,
                                    siblings=self._sibling_raw)
            if val is None:
                continue
            data[_key(r)] = {'value': val, 'register': r, 'ts': ts, 'mono': now}
        if data and self.publish_callback:
            if self.updates == 0:
                logger.info("rtu_tap %s: first %d values decoded from window @%d",
                            self.device_id, len(data), addr)
            self.updates += len(data)
            try:
                self.publish_callback('tap', data)
            except Exception as e:  # noqa: BLE001 — see mqtt_input: never kill the reader thread
                logger.error("rtu_tap fan-out failed for %s: %s", self.device_id, e)

    def _ingest_coils(self, addr: int, bits: List[int], now: float, table: str = 'coil') -> None:
        """A window of coils/discretes, in BIT-address space. A register with
        ``register_type: coil`` reads one bit (data_type bit/bool) or packs 16
        consecutive bits LSB-first into a word (data_type uint16) — the layout
        the Seplos PIC block and most alarm bitmaps use. mask/shift/enum then
        apply through the shared correction pipeline, so a status byte decodes
        to its label and a FET bit to ON/OFF exactly like any other register."""
        self.windows += 1
        self.last_rx_mono = now
        with self._lock:
            regs = [r for r in self.registers if _table_of(r) == table]
        end = addr + len(bits)
        data = {}
        ts = time.time()
        for r in regs:
            # uint16 packs 16 bits LSB-first; `mask: 1` marks a SINGLE-bit
            # register (the template validator has no bool type, and the
            # shared pipeline applies mask only inside enum decode)
            dt16 = str(getattr(r, 'data_type', '') or '').lower() == 'uint16'
            width = 1 if getattr(r, 'mask', None) == 1 else (16 if dt16 else 1)
            if not (addr <= r.address < end):
                continue
            off = r.address - addr
            take = min(width, end - r.address)   # high bits past the window read 0
            raw = sum(bits[off + i] << i for i in range(take))
            val = apply_corrections(raw, r, siblings=self._sibling_raw)
            if val is None:
                continue
            data[_key(r)] = {'value': val, 'register': r, 'ts': ts, 'mono': now}
        if data and self.publish_callback:
            if self.updates == 0:
                logger.info("rtu_tap %s: first %d coil values from window @%d",
                            self.device_id, len(data), addr)
            self.updates += len(data)
            try:
                self.publish_callback('tap', data)
            except Exception as e:  # noqa: BLE001
                logger.error("rtu_tap coil fan-out failed for %s: %s", self.device_id, e)

    # ── observability ──────────────────────────────────────────────────────
    def get_stats(self) -> Dict:
        age = age_s(self.last_rx_mono)
        bus = self._reader.stats()
        return {
            'connected': self.connected and not self._reader.open_error,
            'mode': 'rtu_tap (listen-only)',
            'successful_reads': self.windows,
            'failed_reads': 0,
            'updates': self.updates,
            'poll_rate': None,                 # push-driven: the master's rhythm
            'staleness_age_s': age,
            # wall time of the last window heard: "last seen", and what an episode
            # carried over a restart is closed by (ADR-0060 — a tap is not live
            # while it hears nothing, so it can open a device episode now)
            'last_success_ts': (None if self.last_rx_mono is None
                                else round(time.time() - (time.monotonic() - self.last_rx_mono), 3)),
            'last_latency_ms': None,
            'error_counts': {
                # the bus's counters, repeated here for the REST shape every
                # consumer reads; /metrics exports them once per bus instead
                # (the keys of `bus` below name them — TAP-METRIC-1)
                **{k: bus[k] for k in BUS_ERROR_KINDS},
                # this unit's own
                'implausible': self.implausible,
                'implausible_windows': self.implausible_windows,
            },
            # only what is THIS unit's: a view that lists units shows these, and
            # the bus's counters once per bus from `bus` (TAP-DIAG-2)
            'device_error_counts': {
                'implausible': self.implausible,
                'implausible_windows': self.implausible_windows,
            },
            'inferred_windows': self._reader.inferred,
            'table_mismatch': self.table_mismatch,
            'bus': bus,
        }

    def data_health(self, stale_threshold_s: float = 30) -> Dict:
        if self._reader.open_error or not self.connected:
            return health('down', reason=self._reader.open_error or 'not attached')
        bound = getattr(self.conn, 'stale_after_s', None) or stale_threshold_s
        if self.last_rx_mono is None:
            return health('stale', reason='no traffic observed yet')
        age = time.monotonic() - self.last_rx_mono
        if age > max(1, bound):
            return health('stale', reason=_why.reason('silent', age=_why.lasted(age)), staleness_age_s=round(age, 1))
        return health('ok')

    def recent_frames(self, limit: int = 50) -> List[Dict]:
        """The port's last decoded frames, newest last — the debug view."""
        return list(self._reader.recent)[-limit:]


def bus_stats() -> List[Dict[str, Any]]:
    """Every tapped bus's own counters, one row per reader — what /metrics
    exports as ``gateway_bus_*{bus=...}`` (TAP-METRIC-1)."""
    with _READERS_LOCK:
        readers = list(_READERS.values())
    return [r.stats() for r in readers]


def bus_activity() -> List[Dict[str, Any]]:
    """Every bus this gateway listens to: when a valid frame was last heard
    on it. On a standby that is its partner talking — the witness a take-over
    asks first."""
    now = time.monotonic()
    with _READERS_LOCK:
        readers = list(_READERS.values())
    return [{'port': r.port, 'frames': r.frames,
             'last_frame_age_s': None if r.last_frame_mono is None else round(now - r.last_frame_mono, 3),
             'listening_units': sorted(r._clients), 'open_error': r.open_error} for r in readers]
