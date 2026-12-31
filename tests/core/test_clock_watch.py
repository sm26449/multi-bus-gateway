# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The clock (ADR-0080 C): one SNTP question against a fake server on loopback, what is accepted as
an answer, what is said of the difference, and that nothing here waits for it."""
import socket
import struct
import threading
import time

import pytest

from multibus.core import sntp
from tests.devices.test_devices import write_config
from tests.devices.test_devices_api import make_app, needs_tc

NTP = 2208988800
KEEP = object()


class FakeServer:
    """Answers like an NTP server whose clock is ``ahead`` seconds ahead of this machine's."""

    def __init__(self, ahead=0.0, first=0x24, stratum=2, origin=KEEP, sent=KEEP, size=48, junk=0, mute=False,
                 refid=bytes(4)):
        self.ahead, self.first, self.stratum, self.origin = ahead, first, stratum, origin
        self.sent, self.size, self.junk, self.mute = sent, size, junk, mute
        self.refid, self.questions = refid, []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('127.0.0.1', 0))
        self.sock.settimeout(0.05)
        self.port = self.sock.getsockname()[1]
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._over.set()
        self._thread.join(2)
        self.sock.close()

    def _run(self):
        while not self._over.is_set():
            try:
                q, peer = self.sock.recvfrom(1024)
            except socket.timeout:
                continue
            self.questions.append(q)
            if self.mute:
                continue
            for _ in range(self.junk):                     # a late answer to an earlier question
                self.sock.sendto(self._packet(b'\1' * 8), peer)
            self.sock.sendto(self._packet(q[40:48] if self.origin is KEEP else self.origin)[:self.size], peer)

    def _packet(self, origin):
        t = time.time() + self.ahead + NTP
        now = struct.pack('!II', int(t) % 2 ** 32, int((t % 1) * 2 ** 32))
        return (bytes([self.first, self.stratum, 0, 0]) + bytes(8) + self.refid + bytes(8) + origin + now
                + (now if self.sent is KEEP else self.sent))


def _ask(srv, timeout_s=0.4):
    return sntp.ask('127.0.0.1', port=srv.port, timeout_s=timeout_s)


@pytest.mark.parametrize('ahead', [0.0, 5.0, -3.5, 86400.0])
def test_the_difference_is_the_servers_time_minus_ours(ahead):
    with FakeServer(ahead) as srv:
        a = _ask(srv)
    assert a.offset_s == pytest.approx(ahead, abs=0.05)
    assert 0 <= a.delay_s < 0.4 and a.stratum == 2


def test_the_question_is_a_clients_and_says_nothing_of_this_machine():
    with FakeServer() as srv:
        _ask(srv)
        _ask(srv)
    first, second = srv.questions
    assert len(first) == 48 and first[0] == 0x23 and first[1:40] == bytes(39)
    assert first[40:48] != second[40:48]                   # random: an answer cannot be made up blind


def test_the_count_that_starts_again_in_2036_is_read():
    assert sntp._unix(0xFFFFFFFF, 0) + 1 == sntp._unix(0, 0) == 2085978496      # 2036-02-07T06:28:16Z


@pytest.mark.parametrize('how, code', [
    ({'first': 0x23}, 'ntp_bad'),                          # mode 3: a client, not a server
    ({'first': 0x25}, 'ntp_bad'),                          # broadcast
    ({'stratum': 0, 'refid': b'DENY'}, 'ntp_refuses'),
    ({'stratum': 0, 'refid': b'RATE', 'first': 0xE4}, 'ntp_refuses'),
    ({'stratum': 0, 'first': 0xE4}, 'ntp_unset'),          # chrony, before its first source
    ({'stratum': 16}, 'ntp_unset'),
    ({'first': 0xE4}, 'ntp_unset'),                        # leap 3: not synchronised
    ({'sent': bytes(8)}, 'ntp_unset'),
])
def test_an_answer_that_cannot_be_used_says_why(how, code):
    with FakeServer(**how) as srv, pytest.raises(sntp.BadAnswer) as e:
        _ask(srv)
    assert e.value.reason.code == code and '127.0.0.1' in e.value.reason


@pytest.mark.parametrize('how', [{'origin': b'\7' * 8}, {'origin': bytes(8)}, {'size': 47}, {'mute': True}])
def test_what_is_not_the_answer_to_this_question_is_not_heard(how):
    with FakeServer(**how) as srv, pytest.raises(TimeoutError):
        _ask(srv, timeout_s=0.2)


def test_a_late_answer_does_not_hide_the_right_one():
    with FakeServer(5.0, junk=3) as srv:
        assert _ask(srv).offset_s == pytest.approx(5.0, abs=0.05)


def test_a_flood_of_wrong_answers_does_not_hold_the_question_open():
    with FakeServer(origin=b'\7' * 8, junk=2000) as srv:
        t0 = time.monotonic()
        with pytest.raises(TimeoutError):
            _ask(srv, timeout_s=0.3)
        assert time.monotonic() - t0 < 1.0


@pytest.mark.parametrize('name, good', [
    ('', True), ('192.0.2.1', True), ('fd00::1', True), ('pool.ntp.org', True), ('ntp', True), ('my_router.lan', True),
    ('192.0.2.1:123', False), ('192.0.2', False), ('1234', False), ('http://ntp.lan', False), ('a b', False),
    ('-x', False), ('a' * 300, False),
])
def test_what_names_a_server(name, good):
    assert (sntp.server_error(name) == '') is good


# ── what is remembered and said ──────────────────────────────────────────────

class Time:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _watch(monkeypatch, says, server='ntp.lan'):
    """A watch whose questions are answered by ``says`` (a value, or an exception)."""
    box = {'server': server, 'says': says, 'asked': []}

    def ask(name, **_k):
        box['asked'].append(name)
        if isinstance(box['says'], Exception):
            raise box['says']
        return sntp.Answer(box['says'], 0.004, 2)
    monkeypatch.setattr(sntp, 'ask', ask)
    now = Time()
    return sntp.ClockWatch(lambda: box['server'], now=now), box, now


def test_without_a_server_nothing_is_asked(monkeypatch):
    w, box, _ = _watch(monkeypatch, 0.0, server='')
    w.step()
    assert box['asked'] == [] and w.status() == {'server': '', 'state': 'off'}


def test_one_question_every_quarter_of_an_hour(monkeypatch):
    w, box, now = _watch(monkeypatch, 0.1)
    for _ in range(3600):                                  # five hours, looked at every five seconds
        w.step()
        now.t += 5
    assert len(box['asked']) == 20


@pytest.mark.parametrize('offset, state', [(0.0, 'ok'), (1.99, 'ok'), (-1.99, 'ok'), (2.01, 'wrong'), (-2.01, 'wrong')])
def test_more_than_two_seconds_is_wrong(monkeypatch, offset, state):
    w, _, now = _watch(monkeypatch, offset)
    w.step()
    now.t += 60
    s = w.status()
    assert (s['state'], s['offset_s'], s['age_s'], s['server']) == (state, offset, 60.0, 'ntp.lan')
    assert s['delay_ms'] == 4.0 and 'why' not in s


def test_a_server_that_stops_answering_is_silent_after_an_hour(monkeypatch):
    w, box, now = _watch(monkeypatch, 0.1)
    w.step()
    box['says'] = TimeoutError('timed out')
    said = []
    for _ in range(5):
        now.t += 900
        w.step()
        said.append(w.status()['state'])
    assert said == ['ok', 'ok', 'ok', 'silent', 'silent']
    assert w.status()['why'] == {'code': 'timed_out', 'where': 'ntp.lan'}
    assert w.status()['offset_s'] == 0.1                   # the last known, with its age
    box['says'] = 0.2
    now.t += 900
    w.step()
    assert w.status()['state'] == 'ok' and 'why' not in w.status()


def test_a_server_that_never_answered_is_silent_after_an_hour_too(monkeypatch):
    w, _, now = _watch(monkeypatch, socket.gaierror(-2, 'Name or service not known'))
    w.step()
    s = w.status()
    assert s['state'] == 'waiting' and s['why']['code'] == 'unknown_name' and 'offset_s' not in s
    now.t += 3600
    assert w.status()['state'] == 'silent'


def test_a_changed_server_is_asked_at_once_and_the_old_answer_is_dropped(monkeypatch):
    w, box, now = _watch(monkeypatch, 9.0)
    w.step()
    box['server'] = 'other.lan'
    assert w.status() == {'server': 'other.lan', 'state': 'waiting'}      # not what ntp.lan said
    box['says'] = 0.0
    w.step()
    assert box['asked'] == ['ntp.lan', 'other.lan'] and w.status()['state'] == 'ok'


def test_the_thread_asks_and_stops(monkeypatch):
    with FakeServer(5.0) as srv:
        box = {'server': ''}
        w = sntp.ClockWatch(lambda: box['server'], port=srv.port, timeout_s=0.3)
        w.start()
        try:
            box['server'] = '127.0.0.1'
            w.wake()
            end = time.monotonic() + 3
            while w.status()['state'] == 'waiting' and time.monotonic() < end:
                time.sleep(0.02)
            assert w.status()['state'] == 'wrong'
        finally:
            w.stop()
    assert not [t for t in threading.enumerate() if t.name == 'clock-watch']


# ── the setting, Status and the metrics ──────────────────────────────────────

def test_the_setting_is_read_and_a_file_without_it_stays_as_it_was(tmp_path):
    cfg = write_config(tmp_path)
    assert cfg.ntp.server == ''
    cfg.save_yaml_config()
    assert '\nntp:' not in (tmp_path / 'config.yaml').read_text()
    cfg.ntp.server = 'ntp.lan'
    cfg.save_yaml_config()
    from multibus.config import Config
    assert Config(str(tmp_path / 'config.yaml')).ntp.server == 'ntp.lan'


@needs_tc
def test_the_setting_is_checked_saved_and_kept(tmp_path):
    cfg, client = make_app(tmp_path)
    post = lambda **b: client.post('/api/config/general', json={'timezone': 'Europe/Paris', **b})  # noqa: E731
    assert client.get('/api/config/general').json()['ntp_server'] == ''
    r = post(ntp_server='192.0.2.1:123')
    assert r.status_code == 422 and 'ntp_server' in str(r.json())
    assert post(ntp_server=' 192.0.2.1 ').json()['ntp_server'] == '192.0.2.1'
    assert post().status_code == 200 and cfg.ntp.server == '192.0.2.1'       # not sent: kept
    assert client.get('/api/status').json()['ntp'] == {'server': '192.0.2.1', 'state': 'waiting'}
    assert post(ntp_server='').status_code == 200 and cfg.ntp.server == ''
    assert client.get('/api/status').json()['ntp'] == {'server': '', 'state': 'off'}


@needs_tc
def test_a_setting_that_could_not_be_saved_is_not_in_effect(tmp_path, monkeypatch):
    cfg, client = make_app(tmp_path)

    def full(*_a, **_k):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(cfg, 'save_yaml_config', full)
    assert client.post('/api/config/general', json={'timezone': 'Europe/Paris', 'ntp_server': 'x.lan'}).status_code >= 500
    assert cfg.ntp.server == ''


@needs_tc
def test_the_metrics_say_the_difference_only_while_it_is_known(tmp_path, monkeypatch):
    cfg, client = make_app(tmp_path)
    monkeypatch.setattr('multibus.routes.metrics.metrics_peer_allowed', lambda *_a: True)
    assert 'gateway_clock' not in client.get('/metrics').text
    said = {'server': 'x', 'state': 'wrong', 'offset_s': -3.25, 'age_s': 12.0}
    monkeypatch.setattr(client.app.state.clock_watch, 'status', lambda: dict(said))
    assert 'gateway_clock_offset_seconds -3.25' in client.get('/metrics').text
    said['state'] = 'silent'
    text = client.get('/metrics').text
    assert 'gateway_clock_offset_seconds' not in text and 'gateway_clock_answer_age_seconds 12\n' in text
