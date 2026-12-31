# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The recipes of docs/rules.md for an outside limit and for loads that give way (§3.13 to §3.15), run as they are written there."""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from multibus import clock
from multibus.catalog.device_template import TemplateRegistry
from multibus.devices import calc_engine
from multibus.devices.device_seed import autoselect_template_registers
from tests.devices.test_devices import write_config
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules_api import _Clock, _feed, _rt

pytestmark = needs_tc
DOC = (Path(__file__).resolve().parents[2] / 'docs' / 'rules.md').read_text()
YAML = """
security: { allow_writes: true }
devices:
  - id: pv
    name: Inverter
    template: fronius_sunspec_inverter
    connection: { protocol: tcp, host: 192.0.2.10, port: 502, unit_id: 1 }
    commands: [{ name: power_limit }]
  - id: io
    name: Inputs and relays
    template: waveshare_relay_8ch_di
    connection: { protocol: tcp, host: 192.0.2.11, port: 502, unit_id: 1 }
    commands: [{ name: relay_1 }, { name: relay_2 }]
  - id: gen
    name: Generator board
    template: generator_transfer_esp
    connection: { protocol: tcp, host: 192.0.2.13, port: 502, unit_id: 1 }
  - { id: op, name: Operator, connection: { protocol: tcp, host: 192.0.2.12, port: 502, unit_id: 1 } }
"""


def recipe(section, nth=0):
    body = DOC.split(f'\n### {section} ', 1)[1].split('\n### ', 1)[0].split('\n## ', 1)[0]
    return yaml.safe_load(re.findall(r'```yaml\n(.*?)```', body, re.S)[nth])


@pytest.fixture
def plant(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    cfg = write_config(tmp_path, extra_yaml=YAML)
    app, _ = create_api(cfg, None, None, None, devices=[(d, None) for d in cfg.devices])
    for did in ('io', 'gen'):                           # with their own fields: what is text stays text
        autoselect_template_registers(cfg, TemplateRegistry(), cfg.get_device(did))
        assert cfg.unit_registers(cfg.get_device(did))
    client, ck = TestClient(app), _Clock()
    got = client.put('/api/attributes/devices/umg512/grid_connection', json={'role': 'connection_point', 'max_export_kw': 100, 'positive_is': 'import'})
    assert got.status_code == 200, got.text
    rt = _rt(app, ck)
    monkeypatch.setattr(calc_engine, 'time', SimpleNamespace(monotonic=ck, time=ck))       # fresh() by the same clock

    class Plant:
        def add(self, section, **change):
            for r in recipe(section):
                for key, more in change.items():
                    r[key] += more
                if 'endpoint' in r['target']:                       # one inverter here, a group there
                    r['target'] = {'device': 'pv', 'command': r['target']['command']}
                got = client.post('/api/rules', json=r)
                assert got.status_code == 200, got.text
                assert not client.get(f"/api/rules/{r['id']}").json()['live']['error']

        def run(self, seconds, every=2, **values):
            """``device__field=value``, read again on every tick."""
            for _ in range(int(seconds / every)):
                for k, v in values.items():
                    dev, field = k.split('__')
                    _feed(app, ck, dev, {field: v}, interval=2)
                rt.tick(ck())
                ck.t += every

        def want(self, rule):
            unit, = client.get(f'/api/rules/{rule}').json()['live']['units'].values()
            return (unit.get('want') or {}).get('value')

        def state(self, rule):
            return client.get(f'/api/rules/{rule}').json()['live']['state']
    yield Plant()
    clock.set_now(None)


def contacts(*closed):
    return {f'io__input_{n}': int(n in closed) for n in (1, 2, 3, 4)}


def test_the_operators_contacts(plant):
    plant.add('3.13')
    for closed, limit in ((1,), 100), ((2,), 60), ((3,), 30), ((4,), 0), ((2, 3), 30), ((1,), 100):
        plant.run(12, pv__power_limit_pct=100, **contacts(*closed))
        assert plant.want('operator-limit') == limit, closed


def test_a_broken_wire_or_a_lost_module_keeps_the_last_order(plant):
    plant.add('3.13')
    plant.run(12, pv__power_limit_pct=100, **contacts(3))
    plant.run(120, pv__power_limit_pct=30, **contacts())            # no contact at all
    assert plant.want('operator-limit') == 30
    plant.run(120, pv__power_limit_pct=30)                          # the module does not answer
    assert plant.want('operator-limit') == 30 and plant.state('operator-limit') == 'stale'
    plant.run(12, pv__power_limit_pct=30, **contacts(1))
    assert plant.want('operator-limit') == 100


class Site:
    """150 kW of inverters that follow the limit, a load, an order every 30 s. The inverters are read every ``lag`` seconds, the meter every 2."""

    def __init__(self, plant, sun=150e3, lag=2):
        self.plant, self.sun, self.lag, self.limit, self.t, self.moves, self.seen = plant, sun, lag, 100.0, 0, 0, sun

    def run(self, seconds, order, load, meter=True):
        fed = []
        for _ in range(0, seconds, 2):
            used = load(self.t) if callable(load) else load
            made = min(self.sun, self.limit * 1500)
            fed.append(made - used)
            now = {'pv__power_limit_pct': self.limit}
            if self.t % self.lag == 0:
                now['pv__power_active_total'] = made
            if meter:
                now['umg512__power_active_total'] = used - made
            if order is not None and self.t % 30 == 0:
                now['op__feed_in_limit'] = order
            self.t += 2
            self.plant.run(2, **now)
            want = self.plant.want('operator-feed-in')
            if want is not None and want != self.limit:
                self.limit, self.moves = want, self.moves + 1
        return fed


@pytest.mark.parametrize('lag', [2, 10])
def test_an_order_in_watts_is_met_within_seconds_of_being_read(plant, lag):
    plant.add('3.14')
    s = Site(plant, lag=lag)
    assert max(s.run(120, 130000, 10000)[10:]) <= 100000            # the contract
    for order, load in ((20000, 10000), (0, 10000), (0, 0), (30000, 40000)):
        s.t = 0
        fed = s.run(240, order, load)
        assert max(fed[8:]) <= order, (order, load, max(fed[8:]))   # after 16 s
        assert min(fed[-10:]) > order - 0.12 * 150e3, 'far more taken off than asked'
    s.run(240, 30000, 40000)
    moves = s.moves
    s.run(900, 30000, 40000)
    assert s.moves == moves                                         # it settles: a cut does not change what it is worked out from
    s.run(300, 60000, 200000)
    assert s.limit == 100


def test_a_load_that_goes_up_and_down_on_a_step_does_not_hold_the_order_back(plant):
    plant.add('3.14')
    s = Site(plant)
    s.run(60, 100000, lambda t: 14900 if t % 4 else 15100)
    fed = s.run(120, 0, lambda t: 14900 if t % 4 else 15100)
    assert max(fed[20:]) <= 0 and s.moves < 6


def test_just_over_what_is_allowed_is_cut_too(plant):
    plant.add('3.14')
    s = Site(plant)
    assert max(s.run(60, 100000, 49500)[8:]) <= 100000


def test_no_order_and_no_meter(plant):
    plant.add('3.14')
    s = Site(plant)
    s.run(20, None, 0)
    assert s.limit == 10                                            # no order yet, as after a restart: the agreed 20 kW
    s.run(200, 60000, 0)
    assert s.limit == 30                                            # 60 of 150 kW is 40 %, just on a step: the one under it
    s.run(200, None, 0)                                             # the link of the orders is down
    assert plant.state('operator-feed-in') != 'stale' and s.limit == 10
    s.run(200, 60000, 0)
    s.run(100, 60000, 0, meter=False)
    assert plant.state('operator-feed-in') == 'stale' and s.limit == 0


def test_loads_give_way_in_order_and_come_back_in_reverse(plant):
    plant.add('3.15')
    on = lambda: (plant.want('shed-1-boiler'), plant.want('shed-2-charger'))  # noqa: E731
    plant.run(320, umg512__power_active_total=1000)
    assert on() in ((None, 1), (0, 1))                              # the charger's five minutes are over, the boiler's ten are not
    plant.run(320, umg512__power_active_total=5000)
    assert on() == (1, 1)
    plant.run(12, umg512__power_active_total=11000)
    assert on() == (0, 1)
    plant.run(60, umg512__power_active_total=8000)                  # the boiler off was enough
    assert on() == (0, 1)
    plant.run(30, umg512__power_active_total=11000)
    assert on() == (0, 0)
    plant.run(700, umg512__power_active_total=4000)                 # room for the boiler, not for the charger
    assert on() == (1, 0)
    plant.run(320, umg512__power_active_total=1500)
    assert on() == (1, 1)
    plant.run(60)                                                   # the meter is lost
    assert on() == (0, 0)


def test_loads_wait_while_the_generator_carries_the_house(plant):
    words = re.findall(r'`((?:and|or) state_is\(gen[^`]*)`', DOC)
    assert len(words) == 2
    plant.add('3.15', when=' ' + words[0], release=' ' + words[1])
    both = lambda s, w: plant.run(s, umg512__power_active_total=w, gen__transfer_state=state)  # noqa: E731
    on = lambda: (plant.want('shed-1-boiler'), plant.want('shed-2-charger'))  # noqa: E731
    state = 'on grid'
    both(700, 500)
    assert on() == (1, 1)
    for state, s in (('starting generator', 10), ('waiting to start again', 2), ('starting generator', 4), ('warming up', 12)):
        both(s, 0)
    assert on() == (0, 0)                                           # before anything is moved over
    state = 'on generator'
    both(1200, 500)
    assert on() == (0, 0)
    state = 'on grid'
    both(700, 500)
    assert on() == (1, 1)
