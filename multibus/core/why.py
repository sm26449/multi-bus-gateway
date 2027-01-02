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
    # a rule that left armed: what was not returned to its safe value (rules_runtime._release)
    'rel_no_target': "its target {device} is not here: nothing was sent back to safe — check the device and send "
                     "'{command}' by hand if needed",
    'rel_no_command': "its command cannot be sent ({error}): nothing was sent back to safe — check the device and "
                      "send '{command}' by hand if needed",
    'rel_left': "{device} left to rule {rule} (it drives the same channel; nothing was written over it)",
    'rel_override': "{device} left to the override (paused until {until}; another source set it; nothing was written)",
    'rel_writes_off': "writes are not allowed on this gateway (security.allow_writes, or it is the standby): "
                      "{devices} not sent back to safe — send '{command}' by hand if needed",
    # what a scan of a bus says beside its answer (commissioning/bus_scan.py)
    'scan_slow': "the scan shares the line with {devices}: each of their reads may wait up to {wait} s for a question "
                 "of the scan — a poll cycle of {reads} read(s) up to {worst} s slower",
    'scan_slow_rules': "the scan shares the line with {devices}: each of their reads may wait up to {wait} s for a "
                       "question of the scan — a poll cycle of {reads} read(s) up to {worst} s slower (armed rule(s) "
                       "{rules}: confirmed)",
    'scan_opened': "opened {where} although {said} (confirm_open)",
    'scan_line': "read through {holder}'s connection: its line ({line}) and timeout ({timeout} s) were used",
    'scan_no_connection': "no connection to {where} (or no turn on the shared bus) — the scan stopped at unit {unit}",
    'scan_bus_unwell': "{device} on this bus is missing answers — scan stopped at unit {unit}; retry when it reads again",
    'scan_deadline': "the scan ran out of time — it stopped",
    'scan_standby': "the gateway became standby — the scan stopped (its partner is on the wire)",
    'scan_listen_error': "{where}: {error}",
    'scan_silent': "{where} was silent for {s} s — master off? A/B swapped? the line?",
    'scan_no_unit': "{where} is live, but no frame named a unit address",
    # what a check of a connection says beside its values (commissioning/preview.py)
    'pv_no_rows': "template '{template}' has no rows a new device would read (pick registers after saving)",
    'pv_all_zero': "every value read is 0 — check the model, the unit address or the byte order",
    'pv_odd': "some values look wrong: byte order or scale? Compare them with the device's own display",
    'pv_standby': "the gateway became standby — the preview stopped (its partner is on the wire)",
    'pv_deadline': "the preview ran out of time — it stopped",
    'pv_no_connection': "no connection to {where} (or no turn on the shared bus within {s} s) — nothing more was "
                        "asked",
    'pv_no_answer': "no answer from unit {unit} on {where} — check the address; the preview stopped after one "
                    "silent request",
    'pv_bus_unwell': "{where} is already missing answers — the preview does not add to it; nothing was sent",
    'pv_budget': "{asked} of {total} reads were made within the budget of {max} request(s) (Settings → "
                 "preview.max_requests): the rest is shown as not read in this check",
    'pv_skipped': "{n} row(s) not read by a preview: {reasons}",
    'pv_skip_bits': "a coil or discrete input: the preview reads registers only (FC3/FC4)",
    'pv_skip_setup': "exists only after the template's setup write, which a preview never sends",
    'pv_skip_long': "{n} registers: longer than one read ({max})",
    'pv_no_pack': "no answer from pack {unit} on {where} — check the address; the preview stopped after one "
                  "silent request",
    'pv_budget_cmds': "{asked} of {total} commands were asked within the budget of {max} request(s)",
    'pv_silent_pack': "{where} was silent for {s} s — master pack off? A/B swapped? the line?",
    'pv_not_asked': "the bus is live but the master did not ask unit {unit} within {s} s",
    'pv_can_mode': "{where} is no longer in listen-only mode — closed before anything was read",
    'pv_can_silent': "{where}: no frame in {s} s — the bus idle, the bitrate, the wiring?",
    'pv_can_errors': "{n} error or remote frame(s) on {where}",
    'pv_unreached': "{where} could not be reached within {s} s",
    'pv_keepalive': "sent the template's keepalive to the broker ({topic}), as the running device would — it asks"
                    " the device to publish, it changes nothing",
    'pv_keepalive_failed': "the template's keepalive could not be sent: {error}",
    'pv_no_value': "no value on the template's topics within {s} s — the topic, the variables, retained-only "
                   "messages (accept_retained is off)?",
    'pv_guard': "refused by the preview's guard: {error}",
    'pv_stuck': "the preview did not finish within {s} s — stopped (a request is stuck on {where}); the bus "
                "was left to its devices",
    'client_no_bridge': "{where} is not a bridge this gateway knows, so whether another program is connected to it "
                        "cannot be asked",
    'client_unsaid': "bridge '{bridge}' ({type}) cannot say which client it serves",
    'client_diag_off': "bridge '{bridge}' was not asked: its diagnostics are not running",
    'client_diag_unread': "bridge '{bridge}': its diagnostics could not be read",
    'client_not_asked': "bridge '{bridge}' was not asked yet about port {port}",
    'client_old': "bridge '{bridge}''s last answer about port {port} is {s} s old",
    'port_held': "{where} is open in another process ({who})",
    'seplos_mode': "connection.mode {mode} is not poll or listen — not started",
    'seplos_unit': "connection.unit_id {unit} is not a pack address 0..255 — not started",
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


def wires(said: Any) -> list:
    """``wire`` of each sentence, for a page: a value that is a sentence with a code itself (or a list
    of them) goes with its text and its code, so that it is translated too."""
    def deep(v: Any) -> Any:
        if isinstance(v, (list, tuple)):
            return [deep(x) for x in v]
        code = wire(v)
        if code:
            return {'text': str(v), **{k: deep(x) for k, x in code.items()}}
        return v if v is None or isinstance(v, (int, float, str)) else str(v)
    return [(code := wire(w)) and {k: deep(v) for k, v in code.items()} for w in said]
