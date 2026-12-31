# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Why a device is not read, in words.

One place turns what the system says ("[Errno 111]", errno 2 of a serial port)
into a sentence that names the place and what to look at. Test, the attention
list, the banner, the alarm and the event log all say what is made here.

A ``Reason`` is text (it goes wherever a string goes) that remembers its code
and values, so the page can say it in its own language.
"""
from __future__ import annotations

import errno
import json
import re
import socket
import ssl
import urllib.error
from typing import Any, Dict, Optional

TEXTS = {
    'refused': "connection refused by {where}: the address answers, but nothing serves that port",
    'no_route': "no route to {where}: check the address, the cable and the network",
    'timed_out': "{where} does not answer (timed out): check that it is powered and its address",
    'unknown_name': "the name of {where} cannot be resolved: check it, or use the IP address",
    'port_missing': "serial port {where} does not exist in the gateway's container: check the path, that the "
                    "adapter is plugged in and that it is mapped into the container",
    'no_interface': "interface {where} does not exist or is down",
    'no_permission': "no permission to open {where}",
    'busy': "{where} is busy: another program holds it",
    'closed': "{where} closed the connection",
    'connect_failed': "could not connect to {where}",
    'no_turn': "no turn on the shared bus {where} within {s} s: the other units on it keep it busy",
    'no_answer': "no Modbus answer from unit {unit} on {where} (timeout): check the unit id, the wiring and "
                 "the line settings",
    'exception': "unit {unit} on {where} answers, but refuses the read (Modbus exception {exc})",
    'short_answer': "unit {unit} on {where} answers with less data than was asked",
    'tls': "the certificate of {where} is not trusted here: check the clock of this machine, and whether a proxy or an "
           "antivirus answers in its place",
    'not_json': "{where} answers, but not with JSON",
    'http_status': "{where} answers with HTTP error {status}",
    'no_values': "{where} answers, but with none of the values read here",
    'broker_away': "not connected to the MQTT broker {where}",
    'says_offline': "the device says it is offline",
    'silent': "nothing heard for {age}",
    'db_login': "the database {where} refused the login: check the token and the organisation",
    'db_missing': "the database {where} has no such bucket or organisation",
    'db_failed': "the database {where} could not answer (the gateway's log says more)",
    'disk_full': "the disk is full, nothing can be saved in {where}: make room, then save again",
    'disk_readonly': "{where} cannot be written, so nothing can be saved: check the owner of the directory and that "
                     "it is mounted for writing",
    'ntp_bad': "what answers at {where} is not an NTP server",
    'ntp_refuses': "the NTP server {where} refuses to answer this gateway: check which addresses it allows",
    'ntp_unset': "the NTP server {where} answers, but its own clock is not set yet",
    'disk_low': "the disk is almost full: {mb} MB left for {where}",
}

# urllib3 (the InfluxDB client) says these in classes of its own, with no errno
_CLASSES = {'NameResolutionError': 'unknown_name', 'ConnectTimeoutError': 'timed_out', 'ReadTimeoutError': 'timed_out'}
_ERRNO = re.compile(r'\[Errno (-?\d+)\]')
_CODES = {
    errno.ECONNREFUSED: 'refused',
    errno.EHOSTUNREACH: 'no_route', errno.ENETUNREACH: 'no_route', errno.EHOSTDOWN: 'no_route',
    errno.ENETDOWN: 'no_route',
    errno.ETIMEDOUT: 'timed_out',
    errno.ENOENT: 'port_missing', errno.ENODEV: 'port_missing', errno.ENXIO: 'port_missing',
    errno.EACCES: 'no_permission', errno.EPERM: 'no_permission',
    errno.EBUSY: 'busy', errno.EAGAIN: 'busy', errno.EADDRINUSE: 'busy',
    errno.ECONNRESET: 'closed', errno.EPIPE: 'closed', errno.ECONNABORTED: 'closed', errno.ENOTCONN: 'closed',
}


class Reason(str):
    """A sentence, with the code and the values it was made of."""
    code: str
    params: Dict[str, Any]

    def __new__(cls, text: str, code: str = '', **params: Any) -> 'Reason':
        self = super().__new__(cls, text)
        self.code, self.params = code, params
        return self


def reason(code: str, text: Optional[str] = None, **params: Any) -> Reason:
    return Reason(text or TEXTS[code].format(**params), code, **params)


def said(e: Any, where: str = '', missing: str = 'port_missing') -> Reason:
    """What an error says, in words. One that is not a usual one keeps its own
    text, without its number."""
    where = str(where or '') or 'the device'
    seen, x = [], e
    while x is not None and len(seen) < 5 and x not in seen:      # an URLError holds the real one
        seen.append(x)
        inner = getattr(x, 'reason', None)
        x = inner if isinstance(inner, BaseException) else getattr(x, '__cause__', None)
    for x in seen:
        if isinstance(x, urllib.error.HTTPError):
            return reason('http_status', where=where, status=x.code)
        if isinstance(x, json.JSONDecodeError):
            return reason('not_json', where=where)
        if isinstance(x, ssl.SSLCertVerificationError):          # its errno is 1, the number of "no permission"
            return reason('tls', where=where)
        if isinstance(x, socket.gaierror):
            return reason('unknown_name', where=where)
        no = getattr(x, 'errno', None)
        if not isinstance(no, int):
            m = _ERRNO.search(str(x))
            no = int(m.group(1)) if m else None
        code = _CODES.get(no) if no is not None else _CLASSES.get(type(x).__name__)
        if code is None and isinstance(x, TimeoutError):
            code = 'timed_out'
        if code:
            if code == 'port_missing' or (code == 'no_route' and missing == 'no_interface'):
                code = missing
            return reason(code, where=where)
    if any(isinstance(x, urllib.error.URLError) or type(x).__module__.startswith('urllib3') for x in seen):
        return reason('connect_failed', where=where)          # a library's own words are not for people
    text = _ERRNO.sub('', str(e)).strip()
    return Reason(text or type(e).__name__)


def said_db(e: Any, where: str) -> Reason:
    """What a failed database question says, always in words (the raw text is for the log)."""
    status = getattr(e, 'status', None)
    if status in (401, 403):
        return reason('db_login', where=where)
    if status == 404:
        return reason('db_missing', where=where)
    r = said(e, where)
    return r if r.code else reason('db_failed', where=where)


def lasted(seconds: Any) -> str:
    """How long something lasted: '40 s', '12 min', '3 h 5 min', '2 d 4 h'."""
    s = max(0, int(seconds or 0))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    big, small, a, b = ((s // 3600, s % 3600 // 60, 'h', 'min') if s < 86400
                        else (s // 86400, s % 86400 // 3600, 'd', 'h'))
    return f"{big} {a} {small} {b}" if small else f"{big} {a}"


def wire(why: Any) -> Optional[Dict[str, Any]]:
    """What the page translates: ``{code, …values}``, or None for a text without a code."""
    code = getattr(why, 'code', '')
    return {'code': code, **why.params} if code else None
