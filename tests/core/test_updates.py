# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""New versions are said, never installed (ADR-0081)."""
import http.client
import io
import json
import ssl
import threading
import urllib.error

import pytest

from multibus.core import updates
from multibus.core.updates import Release, UpdateWatch, newer, stable
from tests.devices.test_devices import write_config
from tests.devices.test_devices_api import make_app, needs_tc

DAY = updates.DAY_S


class Box:
    def __init__(self, tmp_path, running='3.106.0'):
        self.on, self.projects, self.t, self.asked, self.answer = True, ['gateway'], 1_800_000_000.0, [], Release('3.107.0', '2027-01-05')
        self.path, self.running = tmp_path / 'updates.json', running

    def ask(self, project):
        self.asked.append(project)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def watch(self):
        return UpdateWatch(lambda: self.on, lambda: self.projects, self.running, self.path,
                           ask=self.ask, now=lambda: self.t, spread=lambda: 60.0)


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


@pytest.mark.parametrize('latest,running,want', [
    ('3.107.0', '3.106.0', True), ('3.106.0', '3.106.0', False), ('3.105.1', '3.106.0', False), ('3.10.0', '3.9.9', True),
    ('4.0.0', '3.106.9', True), ('3.107.0', '3.107.0-rc1', True), ('3.107.0', '3.107.0rc1', True), ('3.107.0', 'dev', False), ('', '3.1.0', False)])
def test_which_version_comes_after_the_one_that_runs(latest, running, want):
    assert newer(latest, running) is want


@pytest.mark.parametrize('tag,want', [('v3.106.0', '3.106.0'), ('3.106.0', '3.106.0'), ('v3.107.0-rc1', ''), ('v3.1', ''), ('v3.1.0\n', ''), ('v3.1.٣', ''),
                                      ('"><script>', ''), (None, ''), (3, '')])
def test_only_a_stable_version_is_one(tag, want):
    assert stable(tag) == want


def test_off_asks_nothing_and_says_nothing(box):
    box.on = False
    w = box.watch()
    w.step()
    assert not box.asked and w.status() == {'on': False, 'projects': {}} and not box.path.exists()


def test_once_a_day_and_a_restart_asks_nothing_again(box):
    w = box.watch()
    w.step(); w.step()
    assert box.asked == ['gateway']
    said = w.status()['projects']['gateway']
    assert said['new'] and said['latest'] == '3.107.0' and said['running'] == '3.106.0' and not said['hidden']
    assert said['url'] == 'https://github.com/sm26449/multi-bus-gateway/releases/tag/v3.107.0'
    again = box.watch()
    again.step()
    assert len(box.asked) == 1 and again.status()['projects']['gateway'] == said
    box.t += DAY + 59
    again.step()
    assert len(box.asked) == 1
    box.t += 2
    again.step()
    assert len(box.asked) == 2


def test_a_clock_that_was_years_ahead_does_not_silence_it(box):
    box.t += 10 * 365 * DAY
    box.watch().step()
    box.t -= 10 * 365 * DAY
    box.watch().step()
    assert len(box.asked) == 2


def test_no_internet_is_said_keeps_what_was_known_and_is_asked_again_after_six_hours(box):
    w = box.watch()
    w.step()
    box.t += DAY + 61
    box.answer = urllib.error.URLError(TimeoutError('timed out'))
    w.step()
    said = w.status()['projects']['gateway']
    assert said['latest'] == '3.107.0' and said['new'] and said['why']['code'] == 'timed_out'
    box.t += updates.AGAIN_S - 1
    w.step()
    assert len(box.asked) == 2
    box.t += 2
    box.answer = Release('3.108.0', '')
    w.step()
    assert 'error' not in w.status()['projects']['gateway'] and w.status()['projects']['gateway']['latest'] == '3.108.0'


def test_not_now_hides_one_version_until_the_next_also_after_a_restart(box):
    w = box.watch()
    w.step()
    assert not w.hide('gateway', '3.106.5') and not w.hide('nodes', '3.107.0') and not w.hide('gateway', '')
    assert w.hide('gateway', '3.107.0')
    w = box.watch()
    assert w.status()['projects']['gateway']['hidden'] is True
    box.t += 2 * DAY
    box.answer = Release('3.108.0', '2027-02-01')
    w.step()
    assert w.status()['projects']['gateway']['hidden'] is False


def test_a_project_without_a_release_and_one_the_gateway_cannot_compare(box):
    box.projects, box.answer = ['gateway', 'nodes', 'else'], None
    w = box.watch()
    w.step()
    assert box.asked == ['gateway', 'nodes'] and 'latest' not in w.status()['projects']['gateway']
    box.t += 2 * DAY
    box.answer = Release('0.2.0', '')
    w.step()
    said = w.status()['projects']['nodes']
    assert said['latest'] == '0.2.0' and 'new' not in said and 'running' not in said


@pytest.mark.parametrize('text', ['', '[]', '{"gateway": 3}', '{"gateway": {"asked": "x", "next": true, "version": "<b>", "date": 5, "hidden": {}, "failed": [1]}}',
                                  '{"gateway": {"asked": 1e999, "next": NaN}}', '{"gateway": {"asked": 1' + '0' * 400 + ', "failed": {"code": "x"}}}'])
def test_a_damaged_file_is_asked_again(box, text):
    box.path.write_text(text)
    w = box.watch()
    w.step()
    assert box.asked == ['gateway'] and w.status()['projects']['gateway']['latest'] == '3.107.0'


def test_a_directory_that_cannot_be_written_stops_nothing(box, tmp_path):
    box.path = tmp_path / 'gone' / 'updates.json'
    w = box.watch()
    w.step(); w.step()
    assert len(box.asked) == 1 and w.status()['projects']['gateway']['new']


class Opener:
    def __init__(self, body):
        self.body, self.req = body, None

    def open(self, req, timeout):
        self.req = req
        if isinstance(self.body, Exception):
            raise self.body
        return io.BytesIO(self.body)


def _rel(tag='v3.107.0', **kw):
    return {'tag_name': tag, 'published_at': '2027-01-05T10:00:00Z', 'prerelease': False, 'draft': False, 'body': '', **kw}


def _body(*rows):
    return json.dumps(list(rows)).encode()


def test_the_question_says_nothing_about_this_installation():
    from multibus import __version__
    o = Opener(_body(_rel()))
    assert updates.ask('gateway', o) == Release('3.107.0', '2027-01-05', '')
    assert o.req.full_url == 'https://api.github.com/repos/sm26449/multi-bus-gateway/releases?per_page=30' and o.req.get_method() == 'GET'
    assert o.req.data is None and set(k.lower() for k in o.req.headers) == {'user-agent', 'accept'}
    assert __version__ not in str(o.req.headers) and o.req.get_header('User-agent') == 'multi-bus-gateway'


def test_a_redirect_is_refused():
    from multibus.core.http_safe import NO_REDIRECT_OPENER
    assert updates.ask.__defaults__ == (NO_REDIRECT_OPENER,)


@pytest.mark.parametrize('notes,want', [('Security: a login could be skipped', True), ('- **Security:** x', True), ('text\n**Security**: x', True),
                                        ('We take security: seriously', False), ('## Security notes', False), (None, False)])
def test_a_line_security_in_the_notes_marks_it(notes, want):
    assert updates.ask('gateway', Opener(_body(_rel(body=notes)))).security_in == ('3.107.0' if want else '')


def test_a_security_release_still_counts_after_an_ordinary_one(box):
    box.answer = updates.ask('gateway', Opener(_body(_rel('v3.108.0'), _rel('v3.107.0', body='Security: x'), _rel('v3.101.0', body='Security: y'))))
    assert box.answer == Release('3.108.0', '2027-01-05', '3.107.0')
    w = box.watch()
    w.step()
    assert w.status()['projects']['gateway']['security'] is True
    box.running = '3.107.0'
    assert box.watch().status()['projects']['gateway']['security'] is False


def test_the_latest_is_the_highest_and_never_a_candidate():
    got = updates.ask('gateway', Opener(_body(_rel('v3.9.1', published_at=None), _rel('v4.0.0-rc1'), _rel('v3.120.0', prerelease=True),
                                              _rel('v3.121.0', draft=True), _rel(), _rel('serial-bridge-1'))))
    assert got == Release('3.107.0', '2027-01-05', '')
    assert updates.ask('nodes', Opener(b'[]')) is None and updates.ask('nodes', Opener(_body(_rel('v0.2.0-rc1')))) is None


@pytest.mark.parametrize('answer,code', [
    (b'{"message": "blocked"}', 'no_values'), (b'[3]', 'no_values'), (b'{}', 'no_values'), (b'<html>a proxy</html>', 'not_json'),
    (b'\xff\xfe\x00', 'not_json'), (http.client.BadStatusLine('<b>odd</b>'), 'connect_failed'),
    (urllib.error.HTTPError('u', 404, 'x', {}, None), 'http_status'), (urllib.error.HTTPError('u', 403, 'x', {}, None), 'http_status'),
    (urllib.error.URLError(ssl.SSLCertVerificationError(1, 'self-signed')), 'tls')])
def test_an_odd_answer_is_a_failure_in_our_words_and_erases_nothing(box, answer, code):
    box.answer = Release('3.107.0', '2027-01-05', '3.107.0')
    w = box.watch()
    w.step()
    box.t += DAY + 61
    w._ask = lambda p: updates.ask(p, Opener(answer))
    w.step()
    for said in (w.status()['projects']['gateway'], box.watch().status()['projects']['gateway']):        # after a restart too
        assert said['why']['code'] == code and said['why']['where'] == 'api.github.com' and 'odd' not in said['error']
        assert said['latest'] == '3.107.0' and said['security'] is True


def test_a_slow_disk_holds_up_nobody(box, monkeypatch):
    w, writing, go = box.watch(), threading.Event(), threading.Event()
    replace = updates.os.replace
    monkeypatch.setattr(updates.os, 'replace', lambda *a: (writing.set(), go.wait(5), replace(*a)))
    t = threading.Thread(target=w.step)
    t.start()
    try:
        assert writing.wait(3) and w._lock.acquire(timeout=1)
        w._lock.release()
        assert w.status()['projects']['gateway']['new']
    finally:
        go.set()
        t.join(5)


def test_stopped_while_it_waits_for_an_answer_it_ends(box):
    waiting, go = threading.Event(), threading.Event()
    box.ask = lambda p: (waiting.set(), go.wait(5), Release('9.9.9', ''))[2]
    w = box.watch()
    w.start()
    old = w._thread
    assert waiting.wait(3)
    w.stop()
    w.start()
    try:
        assert w._thread is not old
        go.set()
        old.join(5)
        assert not old.is_alive() and w._thread.is_alive()
    finally:
        w.stop()


def test_the_thread_asks_when_switched_on_and_ends(box):
    box.on, seen = False, threading.Event()
    ask = box.ask
    box.ask = lambda p: (seen.set(), ask(p))[1]
    w = box.watch()
    w.start()
    try:
        assert not seen.wait(0.2)
        box.on = True
        w.wake()
        assert seen.wait(3)
    finally:
        w.stop()
    assert not [t for t in threading.enumerate() if t.name == 'update-watch']


# ── the setting and the API ──────────────────────────────────────────────────

def test_the_setting_is_read_and_a_file_without_it_stays_as_it_was(tmp_path):
    cfg = write_config(tmp_path)
    assert cfg.updates.check is False
    cfg.save_yaml_config()
    assert '\nupdates:' not in (tmp_path / 'config.yaml').read_text()
    cfg.updates.check = True
    cfg.save_yaml_config()
    from multibus.config import Config
    assert Config(str(tmp_path / 'config.yaml')).updates.check is True


@needs_tc
def test_the_setting_is_strict_saved_and_kept(tmp_path):
    cfg, client = make_app(tmp_path)
    post = lambda **b: client.post('/api/config/general', json={'timezone': 'Europe/Paris', **b})  # noqa: E731
    assert client.get('/api/config/general').json()['updates_check'] is False
    assert client.get('/api/updates').json() == {'on': False, 'projects': {}} == client.get('/api/status').json()['updates']
    assert post(updates_check='false').status_code == 422 and cfg.updates.check is False
    assert post(updates_check=True).json()['updates_check'] is True
    assert post().status_code == 200 and cfg.updates.check is True             # not sent: kept
    assert client.get('/api/updates').json()['on'] is True


@needs_tc
def test_not_now_over_the_api(tmp_path):
    cfg, client = make_app(tmp_path)
    cfg.updates.check, watch = True, client.app.state.update_watch
    watch._ask = lambda p: Release('99.0.0', '2027-01-05', '99.0.0')
    watch.step()
    said = client.get('/api/status').json()['updates']['projects']['gateway']
    assert said['new'] and said['security'] and not said['hidden']
    hide = lambda **b: client.post('/api/updates/hide', json=b)  # noqa: E731
    assert hide(project='gateway', version='98.0.0').status_code == 409
    assert hide(project='gateway').status_code == 422 and hide(project={}, version='99.0.0').status_code == 422
    assert hide(project='gateway', version='99.0.0').json()['projects']['gateway']['hidden'] is True


@needs_tc
def test_the_esp_nodes_service_only_where_it_is_used(tmp_path):
    cfg, client = make_app(tmp_path)
    watch = client.app.state.update_watch
    assert watch._projects() == ['gateway']
    cfg.modules = [{'id': 'nodes', 'name': 'ESP nodes', 'icon': 'usb-plug', 'url': '/nodes/'}]
    assert watch._projects() == ['gateway', 'nodes']
    cfg.modules, cfg.ui.nodes_url = [], '/nodes/'
    assert watch._projects() == ['gateway', 'nodes']


@needs_tc
def test_the_app_starts_wakes_and_stops_it(tmp_path, monkeypatch):
    cfg, client = make_app(tmp_path)
    watch, seen = client.app.state.update_watch, []
    for name in ('start', 'stop', 'wake'):
        monkeypatch.setattr(watch, name, lambda name=name: seen.append(name))
    with client:
        assert seen == ['start']
        assert client.post('/api/config/general', json={'timezone': 'Europe/Paris', 'updates_check': True}).status_code == 200
    assert seen == ['start', 'wake', 'stop']


@needs_tc
def test_a_setting_that_could_not_be_saved_is_not_in_effect(tmp_path, monkeypatch):
    cfg, client = make_app(tmp_path)

    def full(*_a, **_k):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(cfg, 'save_yaml_config', full)
    assert client.post('/api/config/general', json={'timezone': 'Europe/Paris', 'updates_check': True}).status_code >= 500
    assert cfg.updates.check is False
