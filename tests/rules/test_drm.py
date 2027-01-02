# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The grid operator's order for the whole plant (ADR-0099): inputs → one export limit → the ordinary export rule."""
import io
import json
import zipfile

import pytest
import yaml

from multibus.control import drm as D
from multibus.catalog.device_template import TemplateRegistry
from multibus.devices.device_seed import autoselect_template_registers
from multibus.lifecycle import bundle_stores as bs
from tests.devices.test_devices import write_config
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_recipes_limits import recipe
from tests.rules.test_rules_api import _Clock, _feed, _rt

YAML = """
security: { allow_writes: true }
devices:
  - id: pv
    name: Inverters
    template: fronius_sunspec_inverter
    connection: { protocol: tcp, host: 192.0.2.10, port: 502, unit_id: 1 }
    commands: [{ name: power_limit }]
  - id: io
    name: Relays
    template: waveshare_relay_8ch_di
    connection: { protocol: tcp, host: 192.0.2.14, port: 502, unit_id: 1 }
    commands: [{ name: relay_1 }]
  - { id: board-a, name: Board A, template: waveshare_relay_8ch_di, connection: { protocol: tcp, host: 192.0.2.11, port: 502, unit_id: 1 } }
  - { id: board-b, name: Board B, template: waveshare_relay_8ch_di, connection: { protocol: tcp, host: 192.0.2.12, port: 502, unit_id: 1 } }
"""


def inp(n, mode, percent, board='board-a', **more):
    return {'device': board, 'field': f'input_{n}', 'mode': mode, 'percent': percent, **more}


FOUR = [inp(1, 'reduce', 25), inp(2, 'maximum', 50), inp(3, 'maximum', 25), inp(4, 'maximum', 0)]


# ── the order alone ──────────────────────────────────────────────────────────

class Bench:
    def __init__(self, tmp_path, inputs, limit_kw=100):
        self.dir, self.values, self.dead, self.fired, self.events = tmp_path, {'meter.power_active_total': 0}, {}, [], []
        self.points, self.clock, self.ages = [('meter', limit_kw, 'import')], _Clock(), {}
        tmp_path.mkdir(exist_ok=True)
        store = D.DrmStore(tmp_path / 'drm.yaml')
        store.save({'meter': '', 'inputs': inputs})
        self.start()

    def start(self):
        bench = self

        class Alerts:
            def fire(self, severity, key, source, text, **_):
                bench.fired.append((severity, key, text))

        class Events:
            def add(self, *a):
                bench.events.append(a[-1])
        self.drm = D.Drm(D.Deps(read=lambda d, f: (self.values.get(f'{d}.{f}'), self.ages.get(d, 1.0) if f'{d}.{f}' in self.values else None),
                                board=self.dead.get, points=lambda: self.points, alerts=Alerts(), events=Events()),
                         D.DrmStore(self.dir / 'drm.yaml'), self.dir / 'drm_state.json', clock=self.clock, mono=self.clock)

    def close(self, *names, of=('board-a',), n=4):
        for b in of:
            for i in range(1, n + 1):
                self.values[f'{b}.input_{i}'] = 'ON' if (i in names or f'{b}.{i}' in names) else 'OFF'
        return self.run(3)

    def run(self, seconds):
        for _ in range(seconds):
            self.clock.t += 1
            self.drm.tick()
        return self.drm.totals()[0].get('export_limit_w')


def test_the_two_ways_are_percent_of_the_connection_limit_and_the_smallest_wins(tmp_path):
    b = Bench(tmp_path, FOUR)
    for closed, limit in ((), 100000), ((1,), 75000), ((2,), 50000), ((3,), 25000), ((4,), 0), ((1, 2), 50000), ((1, 2, 3, 4), 0), ((), 100000):
        assert b.close(*closed) == limit, closed


def test_the_connection_limit_is_never_written_down(tmp_path):
    b = Bench(tmp_path, FOUR)
    b.close(3)
    b.points = [('meter', 60, 'import')]
    assert b.run(1) == 15000                                   # no input moved
    b.points = []
    b.run(1)
    assert 'export_limit_w' not in b.drm.totals()[0] and b.drm.view()['missing'] == 'no_meter'      # a rule sees that it is missing


def test_two_receivers_of_four_contacts_give_eight_steps(tmp_path):
    rows = [inp(i, 'maximum', p, board) for board, ps in (('board-a', (90, 80, 70, 60)), ('board-b', (45, 30, 15, 0))) for i, p in enumerate(ps, 1)]
    b = Bench(tmp_path, rows)
    both = ('board-a', 'board-b')
    seen = [b.close(f'{board}.{i}', of=both) for board in both for i in (1, 2, 3, 4)]
    assert seen == [100000 * p / 100 for p in (90, 80, 70, 60, 45, 30, 15, 0)]
    assert D.validate_drm({'inputs': [inp(i, 'maximum', 100 - i) for i in range(40)]}) == []        # as many as there are


def test_an_input_may_be_closed_when_nothing_is_asked(tmp_path):
    b = Bench(tmp_path, [inp(1, 'maximum', 30, active=0)])
    assert b.close(1) == 100000 and b.close() == 30000


def test_a_contact_that_bounces_is_no_order(tmp_path):
    b = Bench(tmp_path, FOUR)
    b.close()
    for v in ('ON', 'OFF') * 5:
        b.values['board-a.input_4'] = v
        assert b.run(1) == 100000


def test_the_last_order_stands_while_the_board_is_silent_and_over_a_restart(tmp_path):
    b = Bench(tmp_path, FOUR)
    b.close(3)
    b.values.clear()
    b.values['meter.power_active_total'] = 0
    b.dead['board-a'] = 'does not answer'
    assert b.run(100) == 25000 and not b.fired
    assert b.run(30) == 25000 and [f[:2] for f in b.fired] == [('error', 'drm:board-a')]
    b.start()                                                 # the gateway starts again, the board still away
    assert b.run(5) == 25000 and b.drm.totals()[0]['order_known'] == 1
    assert b.drm.totals()[2] == b.clock.t                     # the order is of now, however old the contact
    b.dead.clear()
    assert b.close() == 100000


def test_an_input_never_read_is_said_and_not_taken_for_no_order(tmp_path):
    b = Bench(tmp_path, FOUR)
    assert b.run(3) is None and b.drm.totals()[0]['order_known'] == 0         # not "100 kW allowed"
    assert b.drm.view()['export_limit_w'] is None and b.drm.view()['order_pct'] is None and b.drm.view()['connection_limit_w'] == 100000
    b.run(130)
    assert 'never read' in b.fired[0][2]
    assert Bench(tmp_path / 'none', []).run(3) == 100000                      # a plant without inputs is as it was


@pytest.mark.parametrize('points', [[('meter', None, 'import')], [], [('meter', 100, 'import'), ('other', 100, 'import')]])
def test_a_plant_without_its_limit_says_that_no_order_would_be_kept(tmp_path, points):
    b = Bench(tmp_path, FOUR)
    b.points = points
    b.close()
    b.run(110)
    assert not b.fired                                        # a start or a save in the middle is not a fault
    b.close(3)
    b.run(20)
    assert [f[:2] for f in b.fired] == [('error', 'drm:(limit)')] and 'would not be kept' in b.fired[0][2]
    assert b.drm.view()['order_active'] == 1 and b.drm.view()['export_limit_w'] is None
    b.points = [('meter', 100, 'import')]
    assert b.run(3) == 25000
    assert b.fired[-1][:2] == ('info', 'drm:(limit)')


def test_an_older_device_called_drm_is_said_because_formulas_read_it_first(tmp_path):
    b = Bench(tmp_path, FOUR)
    b.drm.d = b.drm.d._replace(taken=lambda: True)
    b.close(3)
    b.run(130)
    assert b.fired[0][1] == 'drm:(limit)' and "the id 'drm'" in b.fired[0][2]


def test_without_inputs_a_missing_limit_is_no_fault(tmp_path):
    b = Bench(tmp_path, [])
    b.points = []
    b.run(200)
    assert not b.fired


def test_a_damaged_file_does_not_lift_the_order(tmp_path):
    b = Bench(tmp_path, FOUR)
    b.close(4)
    (tmp_path / 'drm.yaml').write_text('drm: [')
    b.drm.reload()
    assert b.run(2) == 0 and b.drm.view()['error']


def test_the_log_says_who_asked_what_and_when_it_was_met(tmp_path):
    b = Bench(tmp_path, [inp(3, 'maximum', 25, label='Contact 3')])
    b.close()
    assert not b.drm.view()['log']                            # nothing was ever asked
    b.values['meter.power_active_total'] = -90000
    b.close(3)
    b.run(60)
    b.values['meter.power_active_total'] = -24000
    b.run(1)
    line = b.drm.view()['log'][0]
    assert (line['pct'], line['limit_w'], line['by'], line['export_w']) == (25, 25000, ['Contact 3'], 90000) and 60 <= line['met_s'] <= 63
    b.close()
    assert b.drm.view()['log'][0]['pct'] == 100 and len(b.events) == 2


@pytest.mark.parametrize('bad', [{'mode': 'zero'}, {'percent': 101}, {'percent': -1}, {'percent': True}, {'percent': None}, {'field': ''}, {'active': 2}, {'x': 1}])
def test_what_an_input_cannot_be(bad):
    assert D.validate_drm({'inputs': [{**inp(1, 'reduce', 25), **bad}]})


def test_the_same_input_twice_is_refused():
    assert D.validate_drm({'inputs': [inp(1, 'reduce', 25), inp(1, 'maximum', 0)]})


def test_a_word_or_a_number_is_a_level_and_anything_else_is_not():
    assert [D.level_of(v) for v in (1, 0, 1.0, True, 'ON', 'off', '1', 'closed')] == [1, 0, 1, 1, 1, 0, 1, 1]
    assert [D.level_of(v) for v in (None, '', 2, 'unavailable', 0.5)] == [None] * 5


def test_a_stop_stays_until_a_person_ends_it(tmp_path):
    rows = [*FOUR, {'device': 'board-b', 'field': 'input_1', 'mode': 'stop', 'active': 0, 'label': 'Stop button'},
            {'device': 'board-b', 'field': 'input_2', 'mode': 'disconnect'}]
    b = Bench(tmp_path, rows)
    b.values.update({'board-b.input_1': 'ON', 'board-b.input_2': 'OFF'})
    b.close()
    now = lambda: tuple(b.drm.totals()[0][k] for k in ('stop', 'disconnect'))  # noqa: E731
    assert now() == (0, 0) and b.drm.reset('me') == 'nothing is stopped'
    b.values['board-b.input_1'] = 'OFF'                       # pressed, or its wire broke
    b.run(3)
    assert now() == (1, 0) and 'Stop button' in b.drm.reset('me') and b.fired[-1][:2] == ('error', 'drm:stop')
    b.values['board-b.input_1'] = 'ON'                        # released
    b.run(60)
    assert now() == (1, 0)
    b.start()                                                 # …and the gateway started again
    b.run(3)
    assert now() == (1, 0) and b.drm.reset('me') is None and now() == (0, 0)
    b.values['board-b.input_2'] = 'ON'
    b.run(3)
    assert now() == (1, 1) and b.drm.view()['log'][0]['halt'] == 'disconnect'
    assert D.validate_drm({'inputs': [{'device': 'a', 'field': 'b', 'mode': 'stop', 'percent': 0}]})


# ── over MQTT ────────────────────────────────────────────────────────────────

class Broker:
    connected, connects = True, 1

    def __init__(self, ha=False):
        self.config = type('C', (), {'ha_discovery_enabled': ha, 'ha_discovery_prefix': 'homeassistant', 'topic_prefix': 'mbg'})()
        self.sent = []

    def publish_topic(self, topic, payload, retain=True):
        self.sent.append((topic, json.loads(payload), retain))
        return True


def test_the_order_is_on_the_broker_and_is_said_again_after_a_new_connection(tmp_path):
    b, broker = Bench(tmp_path, FOUR), Broker(ha=True)
    b.drm.d = b.drm.d._replace(publisher=lambda: broker)
    b.close()
    b.close(3)
    said = [m for t, m, retain in broker.sent if t == D.TOPIC and retain]
    assert said[-1]['export_limit_w'] == 25000 and said[-1]['order_active'] == 1 and said[-1]['by'] == ['board-a.input_3']
    n = len(broker.sent)
    b.run(20)
    assert len(broker.sent) == n                              # only on a change
    broker.connects = 2
    b.run(1)
    assert len(broker.sent) == n + 4                          # the state and three entities


# ── in the gateway ───────────────────────────────────────────────────────────

def _read_inputs(cfg):
    for did in ('board-a', 'board-b', 'io'):                  # as when a person adds the board
        autoselect_template_registers(cfg, TemplateRegistry(), cfg.get_device(did))


def _answers(app, ck):
    """The boards of these tests have no driver: they answer as long as their inputs are fed."""
    app.state.drm._clock = app.state.drm._mono = ck
    app.state.drm.d = app.state.drm.d._replace(board=lambda _d: None)


@pytest.fixture
def gw(tmp_path):
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    cfg = write_config(tmp_path, extra_yaml=YAML)
    app, _ = create_api(cfg, None, None, None, devices=[(d, None) for d in cfg.devices])
    _read_inputs(cfg)
    ck = _Clock()
    _answers(app, ck)
    client = TestClient(app)
    got = client.put('/api/attributes/devices/umg512/grid_connection',
                     json={'role': 'connection_point', 'max_export_kw': 100, 'max_import_kw': 80, 'positive_is': 'import'})
    assert got.status_code == 200, got.text
    return app, client, _rt(app, ck), ck


@needs_tc
def test_the_api_keeps_the_inputs_and_what_reads_them_cannot_be_deleted(gw):
    app, client, _rt_, _ck = gw
    got = client.put('/api/drm', json={'inputs': FOUR})
    assert got.status_code == 200, got.text
    assert got.json()['connection_limit_w'] == 100000 and len(client.get('/api/drm').json()['inputs']) == 4
    assert client.put('/api/drm', json={'inputs': [inp(1, 'reduce', 25, 'nobody')]}).status_code == 422
    assert client.put('/api/drm', json={'inputs': [inp(1, 'reduce', 250)]}).status_code == 422
    no = client.delete('/api/devices/board-a')
    assert no.status_code == 409 and 'drm_input' in no.text
    app_drm = client.app.state.drm                            # 3.105 let a device take this id
    was, app_drm.d = app_drm.d, app_drm.d._replace(taken=lambda: True)
    no = client.put('/api/drm', json={'inputs': FOUR})
    assert no.status_code == 422 and "the id 'drm'" in no.text
    app_drm.d = was
    assert client.post('/api/devices', json={'id': 'drm', 'name': 'x', 'connection': {'protocol': 'tcp', 'host': '192.0.2.9', 'port': 502, 'unit_id': 1}}).status_code == 422


@needs_tc
def test_the_backup_holds_the_inputs_and_an_import_does_not_replace_them(gw, tmp_path):
    app, client, _rt_, _ck = gw
    client.put('/api/drm', json={'inputs': FOUR})
    cfg_dir = app.state.drm.store.path.parent
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        bs.write_control(z, cfg_dir)
    zf = zipfile.ZipFile(buf)
    assert yaml.safe_load(zf.read(bs.DRM))['drm']['inputs'] == FOUR
    assert bs.ControlPlan(zf, cfg_dir).said()['drm'] == {'result': 'same'}
    app.state.drm.store.save({'meter': '', 'inputs': FOUR[:1]})
    assert bs.ControlPlan(zf, cfg_dir).said()['drm'] == {'result': 'kept'}
    (tmp_path / 'new').mkdir()
    plan = bs.ControlPlan(zf, tmp_path / 'new')
    assert plan.said()['drm'] == {'result': 'added', 'inputs': 4} and 'drm.yaml' in plan.files


class Plant:
    """150 kW of inverters that take the limit ``lag`` seconds after it is asked for, a load, and maybe a battery that charges
    from the surplus while an order stands, ramping, and stops when it is full. Meter every 2 s, inverters every 6."""

    def __init__(self, gw, sun=130e3, load=6e3, battery=0.0, lag=20, installed=150e3, rule=None):
        self.app, self.client, self.rt, self.ck = gw
        self.sun, self.load, self.battery, self.lag = sun, load, battery, lag
        self.installed, self.moves = installed, 0
        self.limit, self.asked, self.charge, self.made, self.t, self.trace = 100.0, [], 0.0, sun, 0, []
        r = recipe('3.16')[0]
        r.update(rule or {}, target={'device': 'pv', 'command': 'power_limit'})
        got = self.client.post('/api/rules', json=r)
        assert got.status_code == 200, got.text
        live = self.client.get('/api/rules/export-limit').json()['live']
        assert not live['error'], live
        assert self.client.put('/api/drm', json={'inputs': FOUR}).status_code == 200

    def run(self, seconds, *closed, board=True, meter=True, sign=-1):
        out = []
        for _ in range(seconds // 2):
            for at, v in self.asked:
                self.limit = v if at <= self.t else self.limit
            self.asked = [x for x in self.asked if x[0] > self.t]
            self.made = min(self.sun, self.limit / 100 * self.installed)
            order = self.app.state.drm.totals()[0].get('order_active') if self.app.state.drm.totals() else 0
            room = max(0.0, self.made - self.load) if order else 0.0
            self.charge += max(-self.installed / 18, min(self.installed / 18, min(self.battery, room) - self.charge))
            export = self.made - self.load - self.charge
            out.append(export)
            if meter:
                _feed(self.app, self.ck, 'umg512', {'power_active_total': sign * export}, interval=2)
            if self.t % 6 == 0:
                _feed(self.app, self.ck, 'pv', {'power_limit_pct': self.limit, 'power_limit_enabled': int(self.limit < 100)}, interval=6)
            if board:
                _feed(self.app, self.ck, 'board-a', {f'input_{i}': int(i in closed) for i in (1, 2, 3, 4)}, interval=2)
            self.app.state.drm.tick()
            self.rt.tick(self.ck())
            unit, = self.client.get('/api/rules/export-limit').json()['live']['units'].values()
            want = (unit.get('want') or {}).get('value')
            if want is not None and want != (self.asked[-1][1] if self.asked else self.limit):
                self.asked.append((self.t + self.lag, want))
                self.moves += 1
            self.t += 2
            self.ck.t += 2
        self.trace = out
        return out


def under(trace, limit, every=2):
    """After how many seconds the export stays at or under the limit (with 5 % of the plant's own noise)."""
    last = max((i for i, v in enumerate(trace) if v > limit * 1.05 + 500), default=-1)
    return (last + 1) * every


@needs_tc
def test_without_a_battery_the_plant_goes_under_the_order_and_comes_back(gw):
    p = Plant(gw)
    p.run(300)
    assert max(p.trace[-30:]) <= 100000 * 1.05                 # no order: the connection limit, by the same rule
    down = under(p.run(420, 3), 25000)
    print('from', 100000, 'to', 25000, 'W in', down, 's')
    assert down <= 240 and min(p.trace[-60:]) > 12000         # under it, and not far under it
    back = p.run(600)
    assert min(back[-30:]) > 85000 and max(back) <= 100000 * 1.1


@needs_tc
def test_with_a_battery_the_inverters_give_what_it_takes_and_go_down_when_it_is_full(gw):
    p = Plant(gw, battery=48000)
    p.run(300)
    p.run(700, 3)
    assert max(p.trace[-60:]) <= 25000 * 1.05 + 500 and p.charge > 47000 and p.made > 66000
    p.battery = 0.0                                           # full: it stops taking
    over = under(p.run(420, 3), 25000)
    print('battery full: over the order for', over, 's, at most', max(p.trace), 'W')
    assert over <= 240 and p.made < 33000


@needs_tc
def test_a_stop_brings_the_inverters_down_first_and_then_opens_the_contactor(gw):
    app, client, rt, ck = gw
    stop, leave = recipe('3.16', 1)
    stop['target'], leave['target'] = {'device': 'pv', 'command': 'power_limit'}, {'device': 'io', 'command': 'relay_1'}
    for r in (stop, leave):
        assert client.post('/api/rules', json=r).status_code == 200
    client.put('/api/drm', json={'inputs': [{'device': 'board-b', 'field': 'input_1', 'mode': 'disconnect'}]})
    want = lambda rid: (list(client.get(f'/api/rules/{rid}').json()['live']['units'].values())[0].get('want') or {}).get('value')  # noqa: E731

    def run(seconds, pressed):
        for _ in range(seconds // 2):
            _feed(app, ck, 'board-b', {'input_1': pressed}, interval=2)
            _feed(app, ck, 'pv', {'power_limit_pct': 100}, interval=6)
            app.state.drm.tick()
            rt.tick(ck())
            ck.t += 2
    run(20, 0)
    assert (want('plant-stop'), want('leave-the-grid')) == (None, None)
    run(10, 1)
    assert (want('plant-stop'), want('leave-the-grid')) == (0, None)
    run(40, 0)                                                # the button is released
    assert (want('plant-stop'), want('leave-the-grid')) == (0, 1)
    assert client.post('/api/drm/reset').status_code == 200
    run(40, 0)
    assert (want('plant-stop'), want('leave-the-grid')) == (None, None)      # neither starts the plant nor closes the contactor


@needs_tc
def test_zero_is_zero_and_a_restart_or_a_silent_board_lifts_nothing(gw):
    p = Plant(gw)
    p.run(300)
    p.run(420, 4)
    assert max(p.trace[-30:]) <= 0 + 500
    app = gw[0]
    old = app.state.drm
    app.state.registry.ensure_store('board-a').clear()
    fresh = D.Drm(old.d, old.store, old.state_path, clock=gw[3], mono=gw[3])     # as after a restart
    from multibus.devices.endpoint_aggregator import provide_totals
    provide_totals('drm', fresh.totals)
    app.state.drm = fresh
    assert max(p.run(300, board=False)) <= 500
    assert fresh.view()['order_active'] == 1


def test_a_damaged_file_lifts_no_order_over_a_restart_either(tmp_path):
    b = Bench(tmp_path, FOUR)
    b.close(3)
    for text in ('drm:', '', 'drm: {inputs: 5}', 'drm: {}', 'drm: {meter: meter}', '[1'):
        (tmp_path / 'drm.yaml').write_text(text)
        b.drm.reload()
        assert b.run(2) == 25000 and b.drm.view()['error'], text
        b.start()
        assert b.run(2) == 25000 and b.drm.view()['error'], text


def test_a_field_that_is_no_longer_read_is_said_while_its_board_answers(tmp_path):
    b = Bench(tmp_path, FOUR)
    b.close(3)
    del b.values['board-a.input_3']
    assert b.run(130) == 25000 and 'input_3 is not read' in b.fired[-1][2]


def test_the_topic_goes_with_the_last_input_also_when_nothing_was_ever_ordered(tmp_path):
    b, sent = Bench(tmp_path, FOUR), []

    class Pub:
        connected, connects = True, 1
        config = type('C', (), {'ha_discovery_enabled': False})

        def publish_topic(self, topic, body, retain=False):
            sent.append((topic, body))
            return True
    pub = Pub()
    b.drm.d = b.drm.d._replace(publisher=lambda: pub)
    b.close()
    assert sent and sent[-1][1]
    b.drm.store.save({'meter': '', 'inputs': []})
    b.drm.reload()
    b.run(2)
    assert sent[-1] == (D.TOPIC, '')


def test_an_input_taken_out_is_forgotten(tmp_path):
    b = Bench(tmp_path, FOUR)
    b.close(4)
    b.values.clear()
    b.drm.store.save({'meter': '', 'inputs': FOUR[:3]})
    b.drm.reload()
    b.drm.store.save({'meter': '', 'inputs': FOUR})
    b.drm.reload()
    assert b.run(1) is None and b.drm.view()['order_known'] == 0


def test_a_standby_knows_a_stop_and_that_it_was_ended(tmp_path, monkeypatch):
    (tmp_path / 'a').mkdir()
    (tmp_path / 'b').mkdir()
    rows = [{'device': 'board-a', 'field': 'input_1', 'mode': 'stop'}]
    a, b = Bench(tmp_path / 'a', rows), Bench(tmp_path / 'b', rows)
    a.close(1)
    a.close()
    b.close()                                                 # the standby missed the press
    b.drm.import_mirror(json.loads(json.dumps(a.drm.export_mirror())))
    assert b.drm.totals()[0]['stop'] == 1
    b.start()
    b.run(1)
    assert b.drm.totals()[0]['stop'] == 1
    monkeypatch.setattr(D.gateway_role, 'is_active', lambda: False)
    assert 'standby' in b.drm.reset('x') and b.drm.totals()[0]['stop'] == 1
    monkeypatch.undo()
    assert a.drm.reset('x') is None
    b.drm.import_mirror(a.drm.export_mirror())
    b.run(2)
    assert b.drm.totals()[0]['stop'] == 0


@needs_tc
def test_armed_the_stop_writes_zero_and_the_export_limit_brings_the_plant_back(tmp_path):
    """The real write path: two rules on one command, on inverters that answer."""
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    from tests.commands.test_commands import _Inverter
    from tests.commands.test_commands_api import _Facade
    from multibus import auth
    cfg = write_config(tmp_path, extra_yaml=YAML)
    cfg.ui.auth_enabled, cfg.ui.auth_username, cfg.ui.auth_password = True, 'admin', auth.hash_password('pw')
    inv = _Inverter()
    _read_inputs(cfg)
    app, _ = create_api(cfg, None, None, None, devices=[(d, _Facade(inv) if d.id == 'pv' else None) for d in cfg.devices])
    ck = _Clock()
    _answers(app, ck)
    client = TestClient(app)
    client.post('/api/auth/login', json={'username': 'admin', 'password': 'pw'})
    client.put('/api/attributes/devices/umg512/grid_connection', json={'role': 'connection_point', 'max_export_kw': 100, 'max_import_kw': 80, 'positive_is': 'import'})
    rt = _rt(app, ck)
    limit, stop = recipe('3.16')[0], recipe('3.16', 1)[0]
    for r in (limit, stop):
        r.update(target={'device': 'pv', 'command': 'power_limit'}, mode='armed')
        got = client.post('/api/rules', json=r)
        assert got.status_code == 200, got.text
    assert client.put('/api/drm', json={'inputs': [{'device': 'board-b', 'field': 'input_1', 'mode': 'stop'}]}).status_code == 200
    asked = []

    def run(seconds, pressed):
        for _ in range(seconds // 2):
            pct = inv.mem[40232] / 100
            asked.append(pct)
            _feed(app, ck, 'umg512', {'power_active_total': -(1500 * pct - 6000)}, interval=2)
            _feed(app, ck, 'board-b', {'input_1': pressed}, interval=2)
            _feed(app, ck, 'pv', {'power_limit_pct': pct}, interval=6)
            app.state.drm.tick()
            rt.tick(ck())
            ck.t += 2
        return asked[-1]
    before = run(200, 0)
    assert 58 <= before <= 71                                 # 100 kW of 150, and 6 of its own
    assert run(20, 1) == 0
    assert run(900, 0) == 0                                   # released: still stopped
    assert client.post('/api/drm/reset').status_code == 200
    asked.clear()
    print('after the stop', run(60, 0), asked)
    assert max(asked) <= 71                                   # back to the limit it had, not to full
    assert 58 <= run(300, 0) <= 71


@needs_tc
@pytest.mark.parametrize('limit_kw,installed_kw', [(8, 10), (60, 100), (100, 200), (200, 200), (300, 1000)])
def test_the_same_rule_fits_a_plant_of_any_size(gw, limit_kw, installed_kw):
    """No number of the recipe is in watts: it settles under the limit, and stays there without hunting."""
    gw[1].put('/api/attributes/devices/umg512/grid_connection', json={'role': 'connection_point', 'max_export_kw': limit_kw, 'positive_is': 'import'})
    p = Plant(gw, sun=0.95 * installed_kw * 1000, load=0.04 * limit_kw * 1000, installed=installed_kw * 1000)
    for closed, share in (((), 1.0), ((3,), 0.25)):
        p.run(600, *closed)
        p.moves = 0
        tail = p.run(300, *closed)
        print(limit_kw, installed_kw, share, 'min', min(tail) / limit_kw / 10, 'max', max(tail) / limit_kw / 10, 'moves', p.moves)
        if 0.95 * installed_kw - 0.04 * limit_kw > limit_kw * share:
            assert max(tail) <= limit_kw * 1000 * (share + 0.03), (max(tail), closed)
            assert min(tail) >= limit_kw * 1000 * (share - 0.15), (min(tail), closed)
        assert p.moves <= 3


@needs_tc
@pytest.mark.parametrize('limit_kw', [10, 100, 1000])
def test_the_order_is_met_the_same_way_whatever_the_size(gw, limit_kw):
    """10 kW, 100 kW and 1 MW with the same proportions: the same limits in percent, one after the other."""
    gw[1].put('/api/attributes/devices/umg512/grid_connection', json={'role': 'connection_point', 'max_export_kw': limit_kw, 'positive_is': 'import'})
    w = limit_kw * 1000
    p = Plant(gw, sun=1.3 * w, load=0.06 * w, installed=1.5 * w)
    held = []
    for closed, share in (((), 1.0), ((2,), 0.5), ((3,), 0.25), ((4,), 0.0), ((), 1.0)):
        p.run(600, *closed)
        assert p.app.state.drm.totals()[0]['export_limit_w'] == w * share
        assert max(p.trace[-60:]) <= w * share + 1, closed
        held.append(round(p.limit))
    assert held == [70, 37, 16, 4, 66]


@needs_tc
@pytest.mark.parametrize('limits,gain', [((80, 120), None), ((50, 65), 0.3)])
def test_the_plain_export_cap_reads_its_limit_from_the_meter_too(gw, limits, gain):
    r = recipe('3.12')[0]
    r['gain'] = gain or r['gain']                             # the manual: over three times the limit
    p = Plant(gw, sun=190e3, installed=200e3, rule={k: r[k] for k in ('signal', 'above', 'below', 'step', 'gain')})
    for kw in limits:
        gw[1].put('/api/attributes/devices/umg512/grid_connection', json={'role': 'connection_point', 'max_export_kw': kw, 'positive_is': 'import'})
        p.run(600)
        tail = p.run(120)
        assert 0.85 * kw * 1000 <= min(tail) and max(tail) <= kw * 1000, (kw, min(tail), max(tail))


@needs_tc
def test_only_the_digital_inputs_of_a_board_can_be_chosen(gw):
    app, client, _rt_, _ck = gw
    boards = {b['device']: [x['field'] for x in b['inputs']] for b in client.get('/api/drm?boards=true').json()['boards']}
    assert boards == {d: [f'input_{i}' for i in range(1, 9)] for d in ('board-a', 'board-b', 'io')}     # no inverter, no meter, no relay
    for device, field in (('pv', 'power_limit_enabled'), ('board-a', 'relay_1'), ('umg512', 'power_active_total'), ('board-a', 'nothing')):
        no = client.put('/api/drm', json={'inputs': [{'device': device, 'field': field, 'mode': 'stop'}]})
        assert no.status_code == 422 and 'digital input' in no.text, (device, field)
    app.state.drm.store.save({'meter': '', 'inputs': [{'device': 'pv', 'field': 'old', 'mode': 'stop'}]})
    app.state.drm.reload()
    assert client.put('/api/drm', json={'inputs': [{'device': 'pv', 'field': 'old', 'mode': 'stop'}, FOUR[0]]}).status_code == 200      # what is there stays


# ── the audit of 2027-01-01 ──────────────────────────────────────────────────

OWN = 'floor(100 * (drm.export_limit_w + umg512.power_active_total) / max(drm.connection_limit_w, 1000))'      # a rule made before 3.120.1


def _sign(client, positive_is):
    got = client.put('/api/attributes/devices/umg512/grid_connection', json={'role': 'connection_point', 'max_export_kw': 100, 'positive_is': positive_is})
    assert got.status_code == 200, got.text


@needs_tc
def test_the_rule_follows_the_sign_of_the_meter(gw):
    """P01: a meter set the other way made the rule raise the inverters over the limit."""
    p = Plant(gw)
    p.run(420, 3)
    assert max(p.trace[-30:]) <= 25000
    _sign(gw[1], 'export')
    p.sun, was = 145e3, p.limit
    p.run(420, 3, sign=1)
    assert max(p.trace[-30:]) <= 25000 and abs(p.limit - was) < 5


@needs_tc
def test_a_rule_with_the_wrong_sign_written_in_it_is_told_apart(gw):
    Plant(gw, rule={'signal': OWN})
    rule = lambda: gw[1].get('/api/drm').json()['rules'][0]  # noqa: E731
    assert (rule()['own_sign'], rule()['sign_wrong']) == ('import', False)
    _sign(gw[1], 'export')
    gw[0].state.drm.tick()
    assert rule()['sign_wrong'] is True
    gw[1].put('/api/rules/export-limit', json={**recipe('3.16')[0], 'target': {'device': 'pv', 'command': 'power_limit'}})
    assert (rule()['own_sign'], rule()['sign_wrong'], rule()['reads']) == (None, False, ['room_pct'])


@needs_tc
def test_the_meter_silent_during_an_order_takes_the_plant_to_zero(gw):
    """C11: the limit of a while ago was held, and the order of 0 % came while nobody looked."""
    p = Plant(gw)
    p.run(300)
    held = p.limit
    p.run(200, meter=False)
    assert p.limit == held                                    # nothing is asked: it holds
    p.run(260, 4, meter=False)
    assert p.limit == 0
    fired = [a for a in p.app.state.drm._alerted]
    assert D.METER in fired
    p.run(600)                                                # the order ends, the meter is back
    assert 85000 <= min(p.trace[-30:]) <= max(p.trace[-30:]) <= 100000 and D.METER not in p.app.state.drm._alerted


def test_the_room_has_the_age_of_the_meter_and_a_start_is_no_silence(tmp_path):
    b = Bench(tmp_path, FOUR)
    b.values['meter.power_active_total'], b.ages['meter'] = -40000, 7.0
    b.close()
    told, _wall, mono, _every, own = b.drm.totals()
    assert told['room_pct'] == 60 and told['export_w'] == 40000 and own['room_pct'][1] == mono - 7
    b.close(3)
    b.values.pop('meter.power_active_total')
    b.start()                                                 # the order is remembered; the meter was not read yet
    assert b.run(20) == 25000 and 'room_pct' not in b.drm.totals()[0]
    b.run(20)
    assert b.drm.totals()[0]['room_pct'] == -100 and [f[1] for f in b.fired] == ['drm:(meter)']
    b.values['meter.power_active_total'], b.ages['meter'] = -20000, 1.0
    b.run(2)
    assert b.drm.totals()[0]['room_pct'] == 5 and b.fired[-1][:2] == ('info', 'drm:(meter)')


@needs_tc
@pytest.mark.parametrize('rule', [None, {'signal': OWN}])
def test_nothing_rises_while_an_order_is_not_known(gw, rule):
    """P04: the new rule, and one that works the room out by itself."""
    p = Plant(gw, rule=rule)
    p.limit = 10
    p.run(200, board=False)
    assert p.limit == 10
    p.limit = 100                                             # over the connection limit it still goes down
    p.run(300, board=False)
    assert max(p.trace[-30:]) <= 100000
    p.sun = 60e3                                              # clouds: room, and still nothing rises
    low = p.limit
    p.run(200, board=False)
    assert p.limit <= low
    p.sun = 130e3
    p.limit = 10
    p.run(600)                                                # read: no order
    assert min(p.trace[-30:]) > 80000


def test_a_known_order_is_kept_while_another_input_is_not_known(tmp_path):
    b = Bench(tmp_path, FOUR)
    b.values.update({'board-a.input_3': 'ON', 'meter.power_active_total': -60000})
    b.run(3)
    assert b.drm.totals()[0]['export_limit_w'] == 25000 and b.drm.totals()[0]['room_pct'] == -35
    b.values['meter.power_active_total'] = -5000
    b.run(3)
    assert 'export_limit_w' not in b.drm.totals()[0] and b.drm.totals()[0]['room_pct'] == 0
    assert b.drm.view()['export_limit_w'] == 25000            # at most that


def test_an_old_reading_lifts_no_order_the_partner_told_of(tmp_path):
    """C12."""
    rows = [*FOUR, {'device': 'board-a', 'field': 'input_5', 'mode': 'disconnect'}]
    a, b = Bench(tmp_path / 'a', rows), Bench(tmp_path / 'b', rows)
    a.close(4, 5, n=5)
    b.close(n=5)
    b.dead['board-a'], b.ages['board-a'] = 'offline', 3600
    b.drm.import_mirror(json.loads(json.dumps(a.drm.export_mirror())))
    assert b.run(10) == 0
    b.dead.clear()                                            # its board answers, with nothing read since
    b.ages['board-a'] = 3600
    assert b.run(10) == 0 and b.drm.reset('me')
    b.ages.clear()
    assert b.close(n=5) == 100000 and b.drm.totals()[0]['disconnect'] == 1
    assert b.drm.reset('me') is None


def test_a_stop_is_ended_only_when_its_contact_is_seen_released(tmp_path):
    b = Bench(tmp_path, [{'device': 'board-a', 'field': 'input_1', 'mode': 'stop'}])
    b.close(1)
    b.close()
    b.dead['board-a'] = 'does not answer'
    assert 'does not answer' in b.drm.reset('me') and b.drm.totals()[0]['stop'] == 1
    b.dead.clear()
    b.values.clear()
    assert 'not read' in b.drm.reset('me')
    b.drm.store.save({'meter': '', 'inputs': []})             # the board is gone for good: its input is taken out
    b.drm.reload()
    assert b.drm.totals()[0]['stop'] == 1 and b.drm.reset('me') is None


HALT = [inp(1, 'maximum', 0), {'device': 'board-a', 'field': 'input_2', 'mode': 'stop'}]


@pytest.mark.parametrize('broken', [('drm_state.json',), ('drm_state.json', 'drm_state.bak.json'), ('drm_state.bak.json',)])
@pytest.mark.parametrize('how', ['{', '', '{}', '[]'])
def test_damage_lifts_no_stop(tmp_path, broken, how):
    """P02."""
    b = Bench(tmp_path, HALT)
    b.close(1, 2)
    b.close(1)
    for name in broken:
        (tmp_path / name).write_text(how)
    b.values.clear()
    b.start()
    b.run(3)
    assert b.drm.totals()[0]['stop'] == 1 and b.drm.totals()[0].get('export_limit_w', 0) == 0
    b.close()
    assert b.drm.reset('me') is None and b.run(3) == 100000
    b.start()
    assert b.run(3) == 100000 and b.drm.totals()[0]['stop'] == 0


def test_a_lost_state_stops_no_plant_that_has_no_stop_input(tmp_path):
    b = Bench(tmp_path, FOUR)
    b.close(4)
    for p in tmp_path.glob('drm_state*.json'):
        p.write_text('{')
    b.values.clear()
    b.start()
    assert b.run(3) is None and b.drm.totals()[0]['stop'] == 0                # not known: nothing rises


def test_the_state_of_an_older_version_is_read_and_it_reads_ours(tmp_path):
    (tmp_path / 'drm_state.json').write_text(json.dumps({
        'levels': {'board-a.input_3': {'level': 1, 'at': 5.0}}, 'latched': {}, 'ha': [], 'config': {'meter': '', 'inputs': FOUR},
        'log': [{'at': 5.0, 'halt': None, 'pct': 25, 'limit_w': 25000, 'by': ['board-a.input_3'], 'export_w': 0, 'met_s': None}]}))
    b = Bench(tmp_path, FOUR)
    b.values.update({f'board-a.input_{i}': 'OFF' for i in (1, 2, 4)})
    b.run(3)
    assert b.drm.view()['export_limit_w'] == 25000 and len(b.drm.view()['log']) == 1       # the same order, not said again
    doc = json.loads((tmp_path / 'drm_state.json').read_text())
    assert set(doc) == {'levels', 'latched', 'log', 'ha', 'config'} and set(doc['levels']['board-a.input_3']) == {'level', 'at'}


def test_the_configuration_gone_lifts_nothing_and_an_empty_one_does(tmp_path):
    """P03."""
    b = Bench(tmp_path, FOUR)
    b.close(4)
    (tmp_path / 'drm.yaml').unlink()
    b.drm.reload()
    assert b.run(2) == 0 and b.drm.view()['gone']
    b.start()
    assert b.run(2) == 0 and b.drm.view()['gone'] and len(b.drm.view()['inputs']) == 4
    b.run(130)
    assert ('error', 'drm:(file)') in [f[:2] for f in b.fired]
    b.drm.store.save({'meter': '', 'inputs': []})
    b.drm.reload()
    assert b.run(2) == 100000 and not b.drm.view()['error']
    b.start()
    assert b.run(2) == 100000 and not b.drm.view()['error']
    assert not Bench(tmp_path / 'new', []).drm.view()['error']


def test_both_files_are_flushed_to_the_disk(tmp_path, monkeypatch):
    """P18a."""
    synced, real = [], D.os.fsync
    monkeypatch.setattr(D.os, 'fsync', lambda fd: (synced.append(fd), real(fd))[1])
    b = Bench(tmp_path, FOUR)
    saved = len(synced)
    b.close(3)
    assert saved >= 2 and len(synced) >= saved + 4            # the file and its directory; the state and its copy


def _log(b):
    return b.drm.view()['log']


@pytest.mark.parametrize('pct, over, under', [(0, 1, 0), (25, 25001, 25000)])
def test_met_means_at_or_under_the_limit_and_nothing_more(tmp_path, pct, over, under):
    """P05: two percent of the connection were given to it."""
    b = Bench(tmp_path, [inp(1, 'maximum', pct)])
    b.values['meter.power_active_total'] = -over
    b.close(1)
    b.run(30)
    assert _log(b)[0]['met_s'] is None and b.drm.view()['over'] is True
    b.values['meter.power_active_total'] = -under
    b.run(1)
    assert _log(b)[0]['met_s'] >= 30 and _log(b)[0]['met_w'] == under and b.drm.view()['over'] is False


@pytest.mark.parametrize('point', [('meter', 400, 'import'), ('meter', 100, 'export')])
def test_an_order_is_judged_by_its_own_terms(tmp_path, point):
    """C15, P06: the line of 25 kW was met by the limit of 100 kW that came after it."""
    b = Bench(tmp_path, [inp(3, 'maximum', 25)])
    b.values['meter.power_active_total'] = -80000
    b.close(3)
    b.points = [point]
    b.run(3)
    new, old = _log(b)
    assert old['limit_w'] == 25000 and old['met_s'] is None
    assert new['met_s'] is not None and new['positive_is'] == point[2]
    b.points = []                                             # not known for a moment: no line of its own
    b.run(2)
    b.points = [point]
    b.run(2)
    assert len(_log(b)) == 2


def test_a_reading_from_before_the_order_proves_nothing(tmp_path):
    """P07."""
    b = Bench(tmp_path, [inp(1, 'maximum', 25)])
    b.values['meter.power_active_total'] = -8000
    at, real = b.clock.t, b.drm.d.read
    b.drm.d = b.drm.d._replace(read=lambda d, f: (-8000, b.clock.t - at) if d == 'meter' else real(d, f))
    b.close(1)
    b.run(20)
    assert _log(b)[0]['met_s'] is None
    b.drm.d = b.drm.d._replace(read=real)
    b.run(1)
    assert _log(b)[0]['met_s'] is not None


def test_a_contact_that_asks_for_all_of_it_is_in_the_log_too(tmp_path):
    """P21a."""
    b = Bench(tmp_path, [inp(1, 'maximum', 100, label='Full'), inp(2, 'maximum', 25)])
    b.close()
    assert not _log(b)
    b.close(1)
    assert (_log(b)[0]['pct'], _log(b)[0]['by']) == (100, ['Full']) and b.drm.view()['order_active'] == 0
    b.close(2)
    b.close()
    assert [(x['pct'], x['by']) for x in _log(b)] == [(100, []), (25, ['board-a.input_2']), (100, ['Full'])]


@needs_tc
def test_a_save_that_acts_at_once_is_confirmed(gw):
    """F03: one Save made a closed contact into "leave the grid"."""
    app, client, _rt_, ck = gw

    def run(*closed):
        for _ in range(4):
            _feed(app, ck, 'board-a', {f'input_{i}': int(i in closed) for i in (1, 2, 3, 4)}, interval=2)
            app.state.drm.tick()
            ck.t += 2
    was = {'inputs': [inp(1, 'maximum', 100, label='One')]}
    assert client.put('/api/drm', json=was).status_code == 200
    run(1)
    leave = {'inputs': [{'device': 'board-a', 'field': 'input_1', 'mode': 'disconnect', 'label': 'One'}]}
    no = client.put('/api/drm', json=leave)
    assert no.status_code == 409 and no.json()['detail']['effects'] == {'disconnect': ['One']}
    assert client.get('/api/drm').json()['stop'] == 0 and client.get('/api/drm').json()['inputs'][0]['mode'] == 'maximum'
    less = {'inputs': [*was['inputs'], inp(2, 'maximum', 60)]}
    assert client.put('/api/drm', json=less).status_code == 200                # the new contact is open: nothing moves
    run(1, 2)
    less['inputs'][1]['percent'] = 20
    no = client.put('/api/drm', json=less).json()['detail']['effects']
    assert no == {'pct': [60, 20], 'limit_w': [60000, 20000]}
    assert client.put('/api/drm', json={**less, 'accept': {'disconnect': ['One']}}).status_code == 409       # something else was confirmed
    assert client.put('/api/drm', json={**less, 'accept': no}).json()['export_limit_w'] == 20000
    assert client.put('/api/drm', json={**leave, 'accept': {**{'disconnect': ['One']}, 'pct': [20, 100], 'limit_w': [20000, 100000]}}).json()['disconnect'] == 1


@needs_tc
def test_a_form_from_before_another_save_changes_nothing(gw):
    """F04: it put back 60 % over a correction to 20 %."""
    client = gw[1]
    first = client.put('/api/drm', json={'inputs': [inp(1, 'maximum', 30), inp(2, 'maximum', 60)]}).json()['revision']
    mine = {'inputs': [inp(1, 'maximum', 30), inp(2, 'maximum', 20)]}
    assert client.put('/api/drm', json=mine, headers={'If-Match': f'"{first}"'}).status_code == 200
    no = client.put('/api/drm', json={'inputs': [inp(1, 'maximum', 30, label='x'), inp(2, 'maximum', 60)]}, headers={'If-Match': f'"{first}"'})
    assert no.status_code == 412 and no.json()['detail']['current']['inputs'] == mine['inputs']
    assert client.get('/api/drm').json()['inputs'][1]['percent'] == 20
    assert client.put('/api/drm', json=mine, headers={'If-Match': no.json()['detail']['revision']}).status_code == 200


@needs_tc
def test_the_names_the_order_gives_are_known_to_the_rules_also_without_a_value(gw):
    app = gw[0]
    app.state.drm.tick()
    assert 'room_pct' not in app.state.drm.totals()[0]
    assert app.state.rules_runtime._fields_of('drm') == set(D.NAMES)


def test_256_inputs_and_not_one_more():
    """P22: the texts said "as many as you need"."""
    assert D.validate_drm({'inputs': [inp(i, 'maximum', 25) for i in range(256)]}) == []
    assert D.validate_drm({'inputs': [inp(i, 'maximum', 25) for i in range(257)]})
