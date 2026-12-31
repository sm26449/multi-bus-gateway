# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""How far this machine's clock is from an NTP server's (ADR-0080 C).

One SNTP question (RFC 4330 / RFC 5905, UDP 123) every quarter of an hour, asked
from a thread of its own: a server that does not answer never delays a poll. The
gateway only says the difference. It never sets a clock: the host does that.
"""
from __future__ import annotations

import logging
import os
import re
import socket
import struct
import threading
import time
from typing import Any, Callable, Dict, NamedTuple, Optional

from . import why

logger = logging.getLogger(__name__)

PORT = 123
EVERY_S = 15 * 60.0          # one question every 15 minutes
TIMEOUT_S = 3.0
WRONG_S = 2.0                # a difference worth a word: what the other devices say is then not comparable
SILENT_S = 3600.0            # no answer for this long: the difference is no longer known
_LOOK_S = 5.0                # how soon a changed setting is noticed
_PACKET = struct.Struct('!BBbb11I')
_ERA = 2 ** 32
_TO_1970 = 2208988800        # seconds from 1900 (NTP) to 1970 (Unix)
_HOST = re.compile(r'^(?=.{1,253}$)[A-Za-z0-9_]([A-Za-z0-9_-]{0,62})(\.[A-Za-z0-9_][A-Za-z0-9_-]{0,62})*\.?$')


class Answer(NamedTuple):
    offset_s: float          # the server's time minus this machine's: positive = this machine is behind
    delay_s: float           # there and back, without the time spent in the server
    stratum: int


class BadAnswer(Exception):
    """What came back cannot be used; ``reason`` says why, in words."""

    def __init__(self, reason: why.Reason):
        super().__init__(str(reason))
        self.reason = reason


def server_error(server: str) -> str:
    """Why a text cannot name an NTP server ('' = it can)."""
    if not server or (_HOST.match(server) and not re.fullmatch(r'[\d.]+', server)):
        return ''
    try:
        socket.inet_pton(socket.AF_INET6 if ':' in server else socket.AF_INET, server)
        return ''
    except OSError:
        return 'a host name or an IP address, without a port (NTP is always UDP 123)'


def _unix(sec: int, frac: int) -> float:
    """An NTP timestamp as Unix time. The 32-bit count starts again in 2036: a
    count with the top bit clear belongs to the era after that (RFC 4330 §3)."""
    return sec + (0 if sec & 0x80000000 else _ERA) - _TO_1970 + frac / _ERA


def _read(data: bytes, cookie: bytes, where: str) -> Optional[tuple]:
    """(stratum, received, sent) of an answer to this question; None = it is not
    the answer to it (late, or somebody else's); BadAnswer = it cannot be used."""
    if len(data) < _PACKET.size:
        return None
    f = _PACKET.unpack_from(data)
    if data[24:32] != cookie:                       # the origin timestamp gives our own back
        return None
    leap, mode, stratum = f[0] >> 6, f[0] & 7, f[1]
    if mode != 4:
        raise BadAnswer(why.reason('ntp_bad', where=where))
    # stratum 0 is either a "kiss" (its four letters say the server does not want
    # to answer: DENY, RSTR, RATE) or a server that has no time itself yet
    if stratum == 0 and data[12:16] in (b'DENY', b'RSTR', b'RATE'):
        raise BadAnswer(why.reason('ntp_refuses', where=where))
    if leap == 3 or not 1 <= stratum <= 15 or not (f[13] or f[14]):
        raise BadAnswer(why.reason('ntp_unset', where=where))
    return stratum, _unix(f[11], f[12]), _unix(f[13], f[14])


def _ask_one(family: int, address: tuple, where: str, timeout_s: float) -> Answer:
    cookie = os.urandom(8)                          # not our time: nobody needs it, and it cannot be guessed
    question = bytes([0x23]) + bytes(39) + cookie   # version 4, mode 3 (client)
    with socket.socket(family, socket.SOCK_DGRAM) as s:
        s.connect(address)                          # only this address is heard; a closed port is an error
        sent, started = time.time(), time.monotonic()
        s.send(question)
        while True:
            left = timeout_s - (time.monotonic() - started)
            if left <= 0:
                raise TimeoutError('timed out')
            s.settimeout(left)
            data = s.recv(1024)
            took = time.monotonic() - started       # a clock set meanwhile does not spoil the measure
            got = _read(data, cookie, where)
            if got:
                stratum, received, answered = got
                offset = ((received - sent) + (answered - (sent + took))) / 2
                return Answer(offset, max(0.0, took - (answered - received)), stratum)


def ask(server: str, *, port: int = PORT, timeout_s: float = TIMEOUT_S) -> Answer:
    """One question to one server. Raises OSError or BadAnswer."""
    found = socket.getaddrinfo(server, port, type=socket.SOCK_DGRAM)
    last: Exception = OSError('no address')
    for family, _type, _proto, _name, address in found[:3]:
        try:
            return _ask_one(family, address, server, timeout_s)
        except (OSError, BadAnswer) as e:
            last = e
    raise last


class ClockWatch:
    """Asks the configured server and remembers what it said.

    ``server`` is read before every step, so a setting changed in the interface,
    or by an import, needs no restart; what another server said is dropped."""

    def __init__(self, server: Callable[[], str], *, port: int = PORT, timeout_s: float = TIMEOUT_S,
                 every_s: float = EVERY_S, now: Callable[[], float] = time.monotonic):
        self._server, self._port, self._timeout_s = server, port, timeout_s
        self._every_s, self._now = every_s, now
        self._lock = threading.Lock()
        self._stop, self._wake = threading.Event(), threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._forget('')

    def _forget(self, server: str) -> None:
        self._of = server
        self._answer: Optional[Answer] = None
        self._answered = self._asked = self._since = None      # monotonic seconds
        self._why: Optional[why.Reason] = None

    def _name(self) -> str:
        try:
            return str(self._server() or '').strip()
        except Exception:  # noqa: BLE001 — a config being replaced: asked again at the next look
            return ''

    # ── the thread ────────────────────────────────────────────────────────
    def start(self) -> None:
        if self._thread is None:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name='clock-watch', daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        t, self._thread = self._thread, None
        if t is not None:
            t.join(timeout=1.0)

    def wake(self) -> None:
        """The setting changed: look now."""
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            self.step()
            self._wake.wait(_LOOK_S)
            self._wake.clear()

    def step(self) -> None:
        """Ask, when there is a server and its time has come."""
        server = self._name()
        with self._lock:
            if server != self._of:
                self._forget(server)
            now = self._now()
            if not server or (self._asked is not None and now - self._asked < self._every_s):
                return
            self._asked = now
            if self._since is None:
                self._since = now
        answer, bad = None, None
        try:
            answer = ask(server, port=self._port, timeout_s=self._timeout_s)
        except BadAnswer as e:
            bad = e.reason
        except Exception as e:  # noqa: BLE001 — a name that cannot even be written as one
            bad = why.said(e, server, missing='no_interface')
        with self._lock:
            if server != self._of:
                return
            if answer is not None:
                if self._why is not None:
                    logger.info("clock: %s answers again", server)
                self._answer, self._answered, self._why = answer, self._now(), None
            else:
                if self._why is None:
                    logger.warning("clock: no usable answer from the NTP server %s: %s", server, bad)
                self._why = bad

    # ── what is said ──────────────────────────────────────────────────────
    def status(self) -> Dict[str, Any]:
        """``state``: off · waiting (no answer yet) · ok · wrong (more than 2 s
        apart) · silent (no answer for an hour)."""
        server = self._name()
        if not server:
            return {'server': '', 'state': 'off'}
        with self._lock:
            if server != self._of:
                return {'server': server, 'state': 'waiting'}
            now, a = self._now(), self._answer
            out: Dict[str, Any] = {'server': server, 'state': 'waiting'}
            if self._asked is not None:
                out['asked_age_s'] = round(now - self._asked, 1)
            if a is not None:
                out.update({'offset_s': round(a.offset_s, 3), 'delay_ms': round(a.delay_s * 1000, 1),
                            'stratum': a.stratum, 'age_s': round(now - self._answered, 1),
                            'state': 'wrong' if abs(a.offset_s) > WRONG_S else 'ok'})
            if self._why is not None:
                out['error'], out['why'] = str(self._why), why.wire(self._why)
                if now - (self._answered if a is not None else self._since) >= SILENT_S:
                    out['state'] = 'silent'
            return out
