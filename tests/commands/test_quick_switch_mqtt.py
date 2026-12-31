# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0082: a quick action that is a switch shows what its device says and is told on or off, never
"the other one"; one offered over MQTT has topics of its own, under the gates of every command."""
import json
import struct
import threading
import time
from types import SimpleNamespace

import pytest

from multibus.control import quick_actions as qa
from multibus.control.quick_mqtt import QuickMqtt, parse
from tests.commands.test_commands import _Inverter
from tests.commands.test_commands_api import _app, needs_tc

URL = '/api/quick-actions'
T = {'device': 'pv-u1', 'command': 'power_limit', 'params': {'value': 0, 'revert_s': 0}}
SWITCH = {'label': 'No export', 'type': 'switch', 'target': T, 'off': {'params': {'value': 100, 'revert_s': 0}}}
RAW = 40232                                            # WMaxLimPct, 10000 = 100 %


class Broker:
    """The publisher as quick_mqtt sees it."""
    def __init__(self, ha=False):
        self.connected, self.connects, self.fns, self.out, self.kept = True, 1, {}, [], {}
        self.config = SimpleNamespace(ha_discovery_enabled=ha, ha_discovery_prefix='homeassistant', topic_prefix='mbg/gw')
        self.client = self

    def publish(self, topic, payload, qos=0, retain=False):
        self.out.append((topic, payload, retain))
        if retain:
            self.kept[topic] = payload

    def publish_topic(self, topic, payload, retain=True):
        self.publish(topic, payload, 1, retain)
        return True

    def register_command(self, topic, fn):
        self.fns[topic] = fn

    def unregister_command(self, topic):
        self.fns.pop(topic, None)

    def clear_topics(self, topics):
        for t in topics:
            self.kept.pop(t, None)

    def results(self):
        return [json.loads(p) for t, p, _r in self.out if t.endswith('/result')]


def _plant(tmp_path, reading=None, **over):
    inv = _Inverter(sf=-2)
    _cfg, app, client = _app(tmp_path, {'pv-u1': inv, 'pv-u2': _Inverter(sf=-2)})
    q = app.state.quick_actions
    now = {'read': reading if reading is not None else (100.0, 1.0, 30.0)}
    q.d = q.d._replace(read=lambda dev, field: now['read'](dev) if callable(now['read']) else now['read'])
    r = client.post(URL, json={**SWITCH, **over})
    assert r.status_code == 200, r.text
    return inv, app, client, r.json()['quick_action']['id'], now


def _bridge(app, refused=None, ha=False):
    b = Broker(ha)
    m = QuickMqtt(app.state.quick_actions, app.state.quick_action_store.load, lambda: b, lambda: refused)
    m.sync()
    return m, b


# ── the definition ──

@pytest.mark.parametrize('over, word', [
    ({'type': 'slider'}, 'type'), ({'off': None}, 'off'), ({'off': {}}, 'off'), ({'off': {'params': {'value': '1'}}}, 'off'),
    ({'off': {'params': T['params']}}, 'off: it writes the same'), ({'duration_s': 60}, 'duration_s'), ({'off': {'device': 'x'}}, 'off'),
    ({'target': {'sequence': 's'}}, 'type'), ({'state': {'field': 'x'}}, 'state'), ({'state': {'field': 'x', 'on': 1, 'off': 1}}, 'state'),
    ({'state': {'field': 'x', 'on': True}}, 'state'), ({'type': 'button'}, 'off: only a switch'), ({'mqtt': 'yes'}, 'mqtt')])
def test_the_fields_of_a_switch_are_checked_in_words(over, word):
    raw = {k: v for k, v in {'id': 'a', **SWITCH, **over}.items() if v is not None}
    errs = qa.validate_quick_action(raw)
    assert any(e.startswith(word) for e in errs), errs
    assert qa.validate_quick_action({'id': 'a', **SWITCH}) == []


@needs_tc
def test_a_switch_whose_off_the_command_refuses_is_not_saved(tmp_path):
    _inv, _a, client, _id, _n = _plant(tmp_path)
    r = client.post(URL, json={**SWITCH, 'label': 'Bad', 'off': {'params': {'value': 101}}})
    assert r.status_code == 422 and 'off: ' in r.text and 'above the maximum' in r.text
    r = client.post(URL, json={**SWITCH, 'label': 'Bad', 'off': {'command': 'nothing'}})
    assert r.status_code == 422 and 'no longer offers' in r.text


# ── what it shows ──

@needs_tc
@pytest.mark.parametrize('reading, on, why', [
    ((0.0, 1.0, 30.0), True, None), ((100.0, 1.0, 30.0), False, None), ((40.0, 1.0, 30.0), None, 'other'),
    ((0.0, 31.0, 30.0), None, 'stale'), ((None, None, None), None, 'no_value'), (('On', 1.0, 30.0), None, 'other')])
def test_the_state_is_the_devices_reading(tmp_path, reading, on, why):
    _i, _a, client, aid, _n = _plant(tmp_path, reading, state={'field': 'limit', 'on': 0, 'off': 100})
    sw = client.get(f'{URL}/{aid}').json()['switch']
    assert (sw['on'], sw['why']) == (on, why)


@needs_tc
def test_without_a_named_reading_the_commands_own_check_tells(tmp_path):
    _i, app, client, aid, now = _plant(tmp_path)
    seen = client.get(f'{URL}/{aid}').json()['switch']
    assert seen['units'][0]['field'] and seen['on'] is not None or seen['why'] == 'other', seen


@needs_tc
def test_a_group_with_one_on_and_one_off_is_not_said_to_be_either(tmp_path):
    t = {'endpoint': 'pv', 'group': 'inverters', 'command': 'power_limit', 'params': {'value': 0}}
    _i, _a, client, aid, _n = _plant(tmp_path, lambda dev: (0.0 if dev.id == 'pv-u1' else 100.0, 1.0, 30.0), target=t,
                                     off={'params': {'value': 100}}, state={'field': 'x', 'on': 0, 'off': 100})
    sw = client.get(f'{URL}/{aid}').json()['switch']
    assert (sw['on'], sw['why'], [u['on'] for u in sw['units']]) == (None, 'mixed', [True, False])


# ── what it does ──

@needs_tc
def test_on_and_off_are_said_and_a_press_that_says_neither_writes_nothing(tmp_path):
    inv, _a, client, aid, now = _plant(tmp_path, state={'field': 'limit', 'on': 0, 'off': 100})
    for body in ({}, {'do': 'toggle'}):
        assert client.post(f'{URL}/{aid}/run', json=body).status_code == 422
    assert inv.writes == []
    r = client.post(f'{URL}/{aid}/run', json={'do': 'on'}).json()
    assert (r['status'], r['do'], inv.mem[RAW]) == ('done', 'on', 0)
    now['read'] = (100.0, 5.0, 30.0)                              # read before the press: the answer speaks until the next one
    assert client.get(f'{URL}/{aid}').json()['switch']['on'] is True
    time.sleep(0.02)
    now['read'] = (100.0, 0.0, 30.0)                              # somebody switched it back
    assert client.get(f'{URL}/{aid}').json()['switch']['on'] is False
    assert client.post(f'{URL}/{aid}/run', json={'do': 'on'}).json()['status'] == 'done'      # twice is once more the same
    assert client.post(f'{URL}/{aid}/run', json={'do': 'off'}).json()['status'] == 'done' and inv.mem[RAW] == 10000


@needs_tc
def test_a_press_that_ended_while_the_state_was_read_is_told_whole(tmp_path):
    """Seen on the simulators: "On" beside the failure of the press before it."""
    _i, app, client, aid, now = _plant(tmp_path, state={'field': 'limit', 'on': 0, 'off': 100})
    q, raw = app.state.quick_actions, app.state.quick_action_store.load()[0]
    q._last[aid] = {'status': 'failed', 'do': 'on', 'at': time.time() - 5, 'by': 'x', 'reason': 'no', 'code': 'no_answer'}
    assert q.view(raw)['state'] == 'failed'                       # off, and that press failed
    real = q._view

    def slow(r):
        out = real(r)
        q._last[aid] = {'status': 'done', 'do': 'on', 'at': time.time(), 'by': 'x', 'units': []}
        q._view = real
        return out
    q._view = slow
    assert (q.view(raw)['state'], q.view(raw)['last']['status']) == ('idle', 'done')


@needs_tc
def test_a_failure_goes_when_the_device_is_where_the_press_wanted_it(tmp_path):
    _i, app, _c, aid, now = _plant(tmp_path, state={'field': 'limit', 'on': 0, 'off': 100})
    q, raw = app.state.quick_actions, app.state.quick_action_store.load()[0]
    q._last[aid] = {'status': 'failed', 'do': 'on', 'at': time.time() - 5, 'by': 'x', 'reason': 'no', 'code': 'unsure'}
    now['read'] = (0.0, 1.0, 30.0)
    assert q.view(raw)['state'] == 'idle'


@needs_tc
def test_the_check_says_what_a_save_would_and_saves_nothing(tmp_path):
    inv, app, client, _aid, now = _plant(tmp_path)
    n = len(app.state.quick_action_store.load())
    r = client.post(f'{URL}/check', json={**SWITCH, 'state': {'field': 'limit', 'on': 0, 'off': 100}}).json()
    assert (r['errors'], r['switch']['on'], r['reading']) == ([], False, 100.0)
    assert client.post(f'{URL}/check', json={**SWITCH, 'off': {'params': {'value': 101}}}).json()['errors']
    assert client.post(f'{URL}/check', json={}).json()['errors']
    assert len(app.state.quick_action_store.load()) == n and inv.writes == []


@needs_tc
def test_units_that_differ_are_not_spoken_for_by_the_first(tmp_path):
    """CX-Q05: the tile and the question told the time and the safe value of the first unit only."""
    _i, app, client, _aid, _n = _plant(tmp_path)
    t = {'endpoint': 'pv', 'group': 'inverters', 'command': 'power_limit', 'params': {'value': 0}}
    aid = client.post(URL, json={'label': 'All', 'target': t, 'duration_s': 60}).json()['quick_action']['id']
    q = app.state.quick_actions
    assert client.get(f'{URL}/{aid}').json()['safe']['value'] == 100
    real = q.d.find_command

    def other(dev, name):
        c = real(dev, name)
        if c and dev.id == 'pv-u2':
            import dataclasses
            c = {**c, 'def': dataclasses.replace(c['def'], safe={**c['def'].safe, 'value': 50})}
        return c
    q.d = q.d._replace(find_command=other)
    d = client.get(f'{URL}/{aid}').json()
    assert d['safe'] is None and [u['safe']['value'] for u in d['plan']['units']] == [100, 50]


@needs_tc
def test_a_button_is_not_told_on(tmp_path):
    inv, _a, client, _aid, _n = _plant(tmp_path)
    b = client.post(URL, json={'label': 'Press', 'target': T}).json()['quick_action']['id']
    assert client.post(f'{URL}/{b}/run', json={'do': 'on'}).status_code == 422 and inv.writes == []


@needs_tc
def test_the_plan_says_both_ways_and_a_changed_off_refuses_an_old_press(tmp_path):
    inv, _a, client, aid, _n = _plant(tmp_path)
    d = client.get(f'{URL}/{aid}').json()
    val = lambda p: next(x['value'] for x in p['units'][0]['params'] if x['name'] == 'value')          # noqa: E731
    assert (val(d['plan']), val(d['plan_off'])) == (0, 100)
    r = client.put(f'{URL}/{aid}', json={**SWITCH, 'off': {'params': {'value': 90, 'revert_s': 0}}})
    assert r.status_code == 200, r.text
    r = client.post(f'{URL}/{aid}/run', json={'do': 'on', 'version': d['version']})
    assert (r.status_code, r.json()['code'], inv.writes) == (409, 'changed', [])


# ── over MQTT ──

@pytest.mark.parametrize('text, want', [
    ('ON', ('on', None, 'mqtt')), (' off ', ('off', None, 'mqtt')), ('PRESS', ('press', None, 'mqtt')), ('TOGGLE', (None, None, 'mqtt')),
    ('{"do": "on", "id": "press-0001", "source": "ha"}', ('on', 'press-0001', 'ha')), ('{', (None, None, 'mqtt')), ('1', (None, None, 'mqtt'))])
def test_a_message(text, want):
    do, pid, who, bad = parse(text)
    assert (do, pid, who) == want and bool(bad) is (do is None)


@needs_tc
def test_only_an_action_that_says_so_is_on_the_broker(tmp_path):
    _i, app, client, aid, _n = _plant(tmp_path)
    m, b = _bridge(app)
    assert b.fns == {} and b.out == []
    client.put(f'{URL}/{aid}', json={**SWITCH, 'mqtt': True})
    m.sync()
    assert list(b.fns) == [f'mbg/actions/{aid}/set'] and f'mbg/actions/{aid}/state' in b.kept
    client.put(f'{URL}/{aid}', json=SWITCH)
    m.take(aid, 'ON')                                             # one that was on its way
    assert b.results()[-1]['status'] == 'rejected'
    m.sync()
    assert b.fns == {} and b.kept == {}


@needs_tc
def test_on_over_mqtt_is_one_press_and_the_state_follows_the_device(tmp_path):
    inv, app, client, aid, now = _plant(tmp_path, mqtt=True, state={'field': 'limit', 'on': 0, 'off': 100})
    m, b = _bridge(app)
    state = lambda: json.loads(b.kept[f'mbg/actions/{aid}/state'])                                       # noqa: E731
    assert state()['state'] == 'OFF' and state()['available'] is True
    msg = json.dumps({'do': 'on', 'id': 'press-0001', 'source': 'ha'})
    m.take(aid, msg)
    n = len(inv.writes)
    m.take(aid, msg)                                              # the broker delivered it twice
    one, two = b.results()
    assert (one['status'], one['id'], one['by'], two['repeated'], len(inv.writes)) == ('done', 'press-0001', 'mqtt:ha', True, n)
    m.tick()
    assert state()['state'] == 'ON' and state()['last']['by'] == 'mqtt:ha'
    said = len(b.out)
    m.tick()
    assert len(b.out) == said                                     # nothing new, nothing said
    now['read'] = (None, None, None)
    m.sync()
    client.put(f'{URL}/{aid}', json={**SWITCH, 'mqtt': True, 'state': {'field': 'limit', 'on': 0, 'off': 100}})


@needs_tc
@pytest.mark.parametrize('payload, refused', [('ON', 'writes over MQTT are off'), ('PRESS', None), ('TOGGLE', None), ('{"do": 1', None)])
def test_what_is_refused_is_said_and_writes_nothing(tmp_path, payload, refused):
    inv, app, _c, aid, _n = _plant(tmp_path, mqtt=True)
    m, b = _bridge(app, refused)
    m.take(aid, payload)
    assert inv.writes == [] and b.results()[-1]['status'] == 'rejected' and b.results()[-1]['reason']
    assert json.loads(b.kept[f'mbg/actions/{aid}/state'])['available'] is (refused is None)


@needs_tc
def test_a_button_with_a_time_is_pressed_and_stopped(tmp_path):
    inv, app, client, _aid, _n = _plant(tmp_path)
    b_id = client.post(URL, json={'label': 'Half hour', 'target': {**T, 'params': {'value': 0}}, 'duration_s': 1800, 'mqtt': True}).json()['quick_action']['id']
    m, b = _bridge(app)
    topic = f'mbg/actions/{b_id}/state'
    m.take(b_id, 'PRESS')
    m.tick()
    got = json.loads(b.kept[topic])
    assert got['state'] == 'ON' and abs(got['ends_at'] - time.time() - 1800) < 5 and inv.mem[RAW] == 0
    said = len(b.out)
    m.tick()
    assert len(b.out) == said                                     # the time left is not a new state
    m.take(b_id, 'STOP')
    m.tick()
    assert json.loads(b.kept[topic])['state'] == 'OFF' and inv.mem[RAW] == 10000


@needs_tc
def test_home_assistant_finds_a_switch_and_a_button(tmp_path):
    _i, app, client, aid, _n = _plant(tmp_path, mqtt=True)
    client.post(URL, json={'label': 'Once', 'target': T, 'mqtt': True})
    m, b = _bridge(app, ha=True)
    sw = json.loads(b.kept[f'homeassistant/switch/mbg_actions/{aid}/config'])
    bt = json.loads(b.kept['homeassistant/button/mbg_actions/once/config'])
    assert (sw['payload_on'], sw['payload_off'], sw['optimistic']) == ('ON', 'OFF', False) and bt['payload_press'] == 'PRESS'
    assert sw['command_topic'] == f'mbg/actions/{aid}/set' in b.fns and 'pv-u1' not in json.dumps(sw)
    n = len(b.out)
    b.connects += 1                                               # the broker restarted and kept nothing
    m.tick()
    assert len(b.out) == n + 4
    b.config.ha_discovery_enabled = False
    m.tick()
    assert not [t for t in b.kept if t.startswith('homeassistant')]


@needs_tc
def test_a_standby_neither_answers_nor_writes(tmp_path, monkeypatch):
    inv, app, _c, aid, _n = _plant(tmp_path, mqtt=True)
    m, b = _bridge(app)
    n = len(b.out)
    monkeypatch.setattr('multibus.control.quick_mqtt.gateway_role.is_active', lambda: False)
    m.take(aid, 'ON')
    m.tick()
    assert inv.writes == [] and len(b.out) == n


# ── what the independent review found (QS-1 to QS-17) ──

ST = {'field': 'limit', 'on': 0, 'off': 100}
HALF_HOUR = {'label': 'Half hour', 'target': {**T, 'params': {'value': 0}}, 'duration_s': 1800, 'mqtt': True}


def _until(fn, s=8):
    end = time.time() + s
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.02)
    return False


def _held(app):
    """The equipment does not answer until the gate opens."""
    q, gate = app.state.quick_actions, threading.Event()
    real = q.d.submit

    def slow(*a, **k):
        gate.wait(8)
        return real(*a, **k)
    q.d = q.d._replace(submit=slow)
    return gate


@needs_tc
def test_an_off_that_comes_while_on_is_being_sent_is_sent_after_it(tmp_path):
    inv, app, _c, aid, _n = _plant(tmp_path, mqtt=True)
    m, b = _bridge(app)
    gate = _held(app)
    m._heard(aid, 'ON')
    assert _until(lambda: aid in app.state.quick_actions._sending)
    m._heard(aid, 'OFF')
    gate.set()
    assert _until(lambda: len(b.results()) == 2) and [r['do'] for r in b.results()] == ['on', 'off']
    assert inv.mem[RAW] == 10000 and _until(lambda: not m._turns)


@needs_tc
def test_of_the_messages_that_wait_the_last_one_is_sent(tmp_path):
    inv, app, _c, aid, _n = _plant(tmp_path, mqtt=True)
    m, b = _bridge(app)
    gate = _held(app)
    for i, do in enumerate(('ON', 'ON', 'OFF', 'ON', 'OFF')):
        m._heard(aid, json.dumps({'do': do, 'id': f'message-{i}'}))
    gate.set()
    assert _until(lambda: len(b.results()) == 5 and not m._turns)
    assert {r['id'][-1]: r['status'] for r in b.results()} == {'0': 'done', '1': 'sending', '2': 'superseded', '3': 'superseded', '4': 'done'}
    assert inv.mem[RAW] == 10000


@needs_tc
def test_an_off_waits_for_a_press_from_the_page(tmp_path):
    inv, app, client, aid, _n = _plant(tmp_path, mqtt=True)
    m, b = _bridge(app)
    gate = _held(app)
    page = threading.Thread(target=lambda: client.post(f'{URL}/{aid}/run', json={'do': 'on'}))
    page.start()
    assert _until(lambda: aid in app.state.quick_actions._sending)
    m._heard(aid, 'OFF')
    time.sleep(0.4)
    assert b.results() == []
    gate.set()
    page.join(8)
    assert _until(lambda: b.results()) and b.results()[0]['status'] == 'done' and inv.mem[RAW] == 10000


@needs_tc
def test_a_stop_is_not_overtaken_by_the_press_before_it(tmp_path):
    inv, app, client, _aid, _n = _plant(tmp_path)
    bid = client.post(URL, json=HALF_HOUR).json()['quick_action']['id']
    m, b = _bridge(app)
    q = app.state.quick_actions
    real = q.press

    def late(*a, **k):
        time.sleep(0.6)                                           # not at the gateway's lock yet
        return real(*a, **k)
    q.press = late
    m._heard(bid, 'PRESS')
    time.sleep(0.05)
    m._heard(bid, 'STOP')
    assert _until(lambda: len(b.results()) == 2 and not m._turns)
    assert inv.mem.get(RAW, 10000) == 10000 and not app.state.quick_actions.d.leases.runs(q._run_id(bid))


@needs_tc
def test_a_stop_takes_away_the_press_that_waits_and_is_never_short_of_room(tmp_path):
    inv, app, client, _aid, _n = _plant(tmp_path)
    ids = [client.post(URL, json={**HALF_HOUR, 'label': f'Half {i}'}).json()['quick_action']['id'] for i in range(10)]
    m, b = _bridge(app)
    m.take(ids[0], 'PRESS')
    assert inv.mem[RAW] == 0
    gate = _held(app)
    for i in ids[1:]:
        m._heard(i, 'PRESS')
    m._heard(ids[0], 'STOP')
    assert _until(lambda: any(r['do'] == 'stop' and r['status'] == 'stopped' for r in b.results())), b.results()
    gate.set()
    assert _until(lambda: not m._turns, 20)
    assert len([r for r in b.results() if r['do'] == 'press']) == 10


@needs_tc
def test_no_thread_to_be_had_leaves_the_action_free(tmp_path, monkeypatch):
    _i, app, _c, aid, _n = _plant(tmp_path, mqtt=True)
    m, b = _bridge(app)

    def none(self):
        raise RuntimeError("can't start new thread")
    monkeypatch.setattr(threading.Thread, 'start', none)
    m._heard(aid, 'ON')
    monkeypatch.undo()
    assert b.results()[-1]['status'] == 'rejected' and not m._turns


@needs_tc
@pytest.mark.parametrize('ago, every', [(7200, None), (None, None), (61, 5.0)])
def test_an_old_reading_or_one_of_unknown_age_is_not_a_state(tmp_path, ago, every):
    _i, app, client, aid, _n = _plant(tmp_path, state=ST)
    q = app.state.quick_actions
    q.d = q.d._replace(read=app.state.rules_runtime.read_back)
    app.state.registry.store_for('pv-u1')[999] = {
        'name': 'limit', 'value': 0.0, 'mono': None if ago is None else time.monotonic() - ago, 'interval': every, 'timestamp': None, 'ts': None}
    sw = client.get(f'{URL}/{aid}').json()['switch']
    assert (sw['on'], sw['why']) == (None, 'stale')


@needs_tc
def test_a_32_bit_float_is_the_number_it_stands_for(tmp_path):
    v = struct.unpack('>f', struct.pack('>f', 50.1))[0]
    _i, _a, client, aid, _n = _plant(tmp_path, (v, 1.0, 30.0), state={'field': 'limit', 'on': 50.1})
    assert client.get(f'{URL}/{aid}').json()['switch']['on'] is True


@needs_tc
def test_after_standby_everything_is_said_again(tmp_path, monkeypatch):
    _i, app, _c, aid, _n = _plant(tmp_path, mqtt=True, state=ST)
    m, b = _bridge(app)
    t, role = f'mbg/actions/{aid}/state', {'active': False}
    monkeypatch.setattr('multibus.control.quick_mqtt.gateway_role.is_active', lambda: role['active'])
    b.kept[t] = json.dumps({'state': 'ON'})                       # the partner's word
    m.tick()
    role['active'] = True
    m.tick()
    assert json.loads(b.kept[t])['state'] == 'OFF'


@needs_tc
def test_a_command_closed_to_mqtt_is_closed_to_its_action_too(tmp_path):
    inv, app, client, aid, _n = _plant(tmp_path, mqtt=True)
    dev = app.state.registry.find('pv-u1')[1]
    for c in dev.commands:
        if c.get('name') == 'power_limit':
            c['faces'] = {'api': True, 'mqtt': False, 'ha': False}
    m, b = _bridge(app)
    m.take(aid, 'ON')
    assert inv.writes == [] and 'mqtt face' in b.results()[-1]['reason']
    assert json.loads(b.kept[f'mbg/actions/{aid}/state'])['available'] is False
    r = client.post(URL, json={**SWITCH, 'label': 'Other', 'mqtt': True})
    assert r.status_code == 422 and 'mqtt' in r.text
    assert client.post(URL, json={**SWITCH, 'label': 'Other'}).status_code == 200
    assert client.put(f'{URL}/{aid}', json={**SWITCH, 'mqtt': True, 'label': 'Renamed'}).status_code == 200      # a name is not asked again


@needs_tc
def test_a_press_id_used_again_for_the_other_way_is_refused(tmp_path):
    inv, app, _c, aid, _n = _plant(tmp_path, mqtt=True)
    m, b = _bridge(app)
    m.take(aid, json.dumps({'do': 'on', 'id': 'wall-panel'}))
    m.take(aid, json.dumps({'do': 'off', 'id': 'wall-panel'}))
    assert b.results()[-1]['status'] == 'rejected' and 'id' in b.results()[-1]['reason'] and inv.mem[RAW] == 0


@needs_tc
def test_one_broken_row_does_not_silence_the_others(tmp_path):
    _i, app, _c, aid, now = _plant(tmp_path, mqtt=True, state=ST)
    rows = app.state.quick_action_store.load() + [{'id': 'bad', 'mqtt': True, 'target': T}, {'mqtt': True}, {'id': 'a/#', 'mqtt': True}]
    b = Broker(True)
    m = QuickMqtt(app.state.quick_actions, lambda: rows, lambda: b, lambda: None)
    m.sync()
    now['read'] = (0.0, 0.0, 30.0)
    m.tick()
    assert json.loads(b.kept[f'mbg/actions/{aid}/state'])['state'] == 'ON' and not [t for t in b.fns if '#' in t]


@needs_tc
def test_a_clear_still_owed_does_not_take_the_new_state(tmp_path):
    from multibus.core.config import MQTTConfig
    from multibus.outputs.mqtt_publisher import MQTTPublisher
    _i, app, client, aid, _n = _plant(tmp_path, mqtt=True, state=ST)
    pub, kept, t = MQTTPublisher(MQTTConfig(enabled=False), []), {}, f'mbg/actions/{aid}/state'

    class Client:
        def publish(self, topic, payload, qos=0, retain=False):
            if retain:
                kept.pop(topic, None)
                if payload:
                    kept[topic] = payload
            return SimpleNamespace(rc=0)

        def subscribe(self, *a):
            pass
        unsubscribe = subscribe
    pub.client, pub.connected = Client(), True
    m = QuickMqtt(app.state.quick_actions, app.state.quick_action_store.load, lambda: pub, lambda: None)
    try:
        m.sync()
        assert t in kept
        pub.connected = False
        for mqtt in (False, True):
            client.put(f'{URL}/{aid}', json={**SWITCH, 'state': ST, 'mqtt': mqtt})
            m.sync()
        pub.connects, pub.connected = 2, True
        m.tick()
        pub.settle_clears()
        assert t in kept
    finally:
        pub._stop_commands.set()


@needs_tc
def test_a_switch_defined_anew_is_not_told_by_its_old_press(tmp_path):
    _i, _a, client, aid, now = _plant(tmp_path, state=ST)
    now['read'] = (100.0, 50.0, 60.0)
    client.post(f'{URL}/{aid}/run', json={'do': 'on'})
    assert client.get(f'{URL}/{aid}').json()['switch']['on'] is True
    r = client.put(f'{URL}/{aid}', json={**SWITCH, 'target': {**T, 'params': {'value': 100, 'revert_s': 0}}, 'off': {'params': {'value': 0, 'revert_s': 0}},
                                         'state': {'field': 'limit', 'on': 0, 'off': 100}})
    assert r.status_code == 200, r.text
    assert client.get(f'{URL}/{aid}').json()['switch']['on'] is False


@needs_tc
def test_the_check_is_no_event_for_the_audit(tmp_path):
    _i, _a, client, _aid, _n = _plant(tmp_path)
    log = next(tmp_path.rglob('audit.jsonl'))
    n = len(log.read_text().splitlines())
    client.post(f'{URL}/check', json=SWITCH)
    assert len(log.read_text().splitlines()) == n


@needs_tc
def test_the_reading_a_switch_is_told_by_is_said_beside_its_live_state(tmp_path):
    """`state` is the live one in an answer, so the reading has a name of its own: the window that
    edits an action took "idle" for the reading, and no button could be made a switch (QS-18)."""
    _i, _a, client, sid, _n = _plant(tmp_path, state={'field': 'limit', 'on': 0, 'off': 100})
    a = client.get(f'{URL}/{sid}').json()
    assert a['reads'] == {'field': 'limit', 'on': 0, 'off': 100} and a['state'] == 'idle'
    b = client.post(URL, json={'label': 'Plain', 'target': T}).json()['quick_action']
    assert b['reads'] is None and b['state'] == 'idle'
