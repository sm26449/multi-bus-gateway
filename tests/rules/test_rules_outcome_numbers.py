# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What a rule asks for is judged as the command takes it: a time of day
("05:55"), a number written as text and another name of the parameter meet the
ceiling and the read-back like the number itself (RULE-CLOCK-1)."""
import pytest

from multibus.control.commands import parse_command_def
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules_api import _feed
from tests.rules.test_rules_recheck import ALWAYS, _drain, _fast, _limits, _plant  # noqa: F401
import tests.commands.test_command_binding as tcb


def _post(client, then, **over):
    body = {'id': 'slot', 'mode': 'armed', 'target': {'device': 'pv-u1', 'command': 'power_limit'},
            'kind': 'condition', 'when': ALWAYS, 'then': {'params': then}, 'else': None, 'params': {'revert_s': 0},
            'timing': {'every_s': 2, 'debounce': 1, 'min_interval_s': 0, 'reassert_s': 10}}
    body.update(over)
    r = client.put('/api/rules/slot', json=body) if client.get('/api/rules/slot').status_code == 200 \
        else client.post('/api/rules', json=body)
    assert r.status_code == 200, r.text


def _tick(app, ck, rt, held, n=1):
    for _ in range(n):
        _feed(app, ck, 'pv-u1', {'voltage_l1_n': 230, 'voltage_l2_n': 230, 'voltage_l3_n': 230,
                                 'power_limit_pct': held}, age=0.1)
        rt.tick(ck())
        _drain(rt)
        ck.t += 2


@pytest.fixture
def plant(tmp_path, monkeypatch):
    _cfg, app, client, ck, rt, invs = _plant(tmp_path, monkeypatch, interval=0, rule=False)
    return app, client, ck, rt, invs['pv-u1']


@pytest.fixture
def clocked(plant):
    """The limit of the plant, taken as a time of day: 00:55 is 55."""
    app, client, ck, rt, inv = plant
    real = rt._commands_for

    def commands(cfg):
        out = real(cfg)
        for c in out or []:
            if c['def'].name == 'power_limit':
                c['def'].params['value'].format = 'hhmm'
                c['def'].params['value'].aliases = ['at']
        return out
    rt._commands_for = commands
    return plant


@needs_tc
@pytest.mark.parametrize('then', [{'value': '00:55'}, {'value': '55'}, {'value': 55}, {'at': '00:55'}, {'at': 55}],
                         ids=str)
def test_the_ceiling_cuts_it_however_it_is_written(clocked, then):
    app, client, ck, rt, inv = clocked
    _post(client, then)
    assert client.post('/api/rules/slot/clamp', json={'max': 40}).status_code == 200
    _tick(app, ck, rt, 100, 2)
    assert _limits(inv) == [4000]


@needs_tc
@pytest.mark.parametrize('kind', ['condition', 'schedule'])
def test_a_drift_of_a_time_is_corrected(clocked, kind):
    app, client, ck, rt, inv = clocked
    if kind == 'condition':
        _post(client, {'value': '00:55'})
    else:
        _post(client, {}, kind='schedule', when='', schedule=[{'days': 'all', 'at': '00:00', 'params': {'value': '00:55'}}])
    _tick(app, ck, rt, 100)
    assert _limits(inv) == [5500]
    _tick(app, ck, rt, 55, 2)
    assert rt.decisions['slot'][0]['action'] in ('run', 'idle') and len(inv.writes) == 1
    _tick(app, ck, rt, 20, 8)                              # changed at the device: written again after reassert_s
    assert _limits(inv) == [5500, 5500]


@needs_tc
def test_the_definition_stays_as_it_was_written(clocked):
    """A save that changes only the label keeps the live state, and the editor
    shows the time, not its number."""
    app, client, ck, rt, inv = clocked
    _post(client, {'value': '00:55'})
    _tick(app, ck, rt, 100)
    st = rt.states[('slot', 'pv-u1')]
    assert client.get('/api/rules/slot').json()['then'] == {'params': {'value': '00:55'}}
    _post(client, {'value': '00:55'}, label='renamed')
    assert rt.states[('slot', 'pv-u1')] is st


@needs_tc
def test_two_times_a_minute_apart_are_two_values(clocked):
    app, client, ck, rt, inv = clocked
    real = rt._commands_for

    def commands(cfg):
        out = real(cfg)
        for c in out or []:
            for v in c['def'].verify or []:
                v.pop('tolerance', None)
        return out
    rt._commands_for = commands
    _post(client, {'value': '00:55'}, **{'else': {'params': {'value': '00:54'}}})
    assert rt.rules['slot'].tolerance == 0.5


@needs_tc
@pytest.mark.parametrize('carried', [True, False], ids=['another write carries it', 'nothing carries it'])
def test_a_ceiling_is_not_compared_with_another_parameters_register(plant, carried):
    """CLAMP-12: what is checked is the enable word; the limit has its own register, or none at all."""
    app, client, ck, rt, inv = plant
    real = rt._commands_for

    def commands(cfg):
        out = real(cfg)
        for c in out or []:
            d = c['def']
            if d.name == 'power_limit':
                d.verify = [{'read': 'power_limit_enabled', 'expect': 1}]
                if not carried:
                    d.writes = [dict(w, value=50 if w['register'] == 'power_limit_pct' else 1) if '${' in str(w.get('value')) and 'value' in str(w['value'])
                                else w for w in d.writes]
        return out
    rt._commands_for = commands
    _post(client, {'value': 80})
    assert client.post('/api/rules/slot/clamp', json={'max': 40}).status_code == 200
    _tick(app, ck, rt, 100)
    n = len(inv.writes)
    assert n
    _tick(app, ck, rt, 40, 12)                               # the device holds it: nothing is sent again
    assert len(inv.writes) == n and rt.decisions['slot'][0]['action'] == 'idle'


DEYE = """
security: { allow_writes: true }
devices:
  - id: inv
    template: deye_hybrid_1p
    connection: { protocol: tcp, host: 192.0.2.7, port: 502, unit_id: 1 }
    commands:
      - { name: set_tou_slot_1 }
"""


@needs_tc
def test_the_slot_time_of_a_deye_inverter(tmp_path):
    """The bundled map: its time of day is read back as text with a number behind."""
    from multibus.codec.value_decode import decode_hhmm
    from tests.rules.test_rules_api import _Clock, _rt
    _cfg, app, client = tcb._yaml_app(tmp_path, DEYE, {})
    ck = _Clock(1792465200.0)
    rt = _rt(app, ck)
    r = client.post('/api/rules', json={
        'id': 'tou', 'mode': 'shadow', 'target': {'device': 'inv', 'command': 'set_tou_slot_1', 'param': 'time'},
        'kind': 'condition', 'when': ALWAYS, 'then': {'params': {'time': '05:55', 'soc': 80, 'power': 1000}},
        'else': None, 'timing': {'every_s': 2, 'debounce': 1, 'min_interval_s': 0, 'reassert_s': 10}})
    assert r.status_code == 200, r.text
    store = app.state.registry.ensure_store('inv')

    def tick(held):
        store[250] = {'value': decode_hhmm(held), 'name': 'tou_time_1', 'timestamp': 'x', 'ts': ck() - 0.1,
                      'mono': ck() - 0.1, 'interval': 300}
        out = rt.tick(ck())[0]
        ck.t += 20
        return out
    assert tick(100)['want'] == {'time': 555, 'soc': 80, 'power': 1000}
    d = tick(555)
    assert d['action'] == 'idle' and d['actual'] == 555 and 'matches' in d['reason']
    assert client.post('/api/rules/tou/clamp', json={'max': 500}).status_code == 200
    assert tick(555)['want']['time'] == 500


def test_only_what_is_given_is_taken_and_nothing_is_added():
    from multibus.control.commands import plain_params
    cmd = parse_command_def('c', {'params': {'time': {'format': 'hhmm', 'aliases': ['at'], 'required': True},
                                             'soc': {'default': 5, 'max': 100}},
                                  'writes': [{'register': 'r', 'value': '${time}'}]})
    given = {'time': 555.0, 'soc': 7}
    assert plain_params(cmd, given) is given
    assert plain_params(cmd, {'at': '05:55'}) == {'time': 555}
    assert plain_params(cmd, {'at': '05:55', 'time': 100}) == {'time': 100}       # the name itself wins, as when it is sent
    assert plain_params(cmd, {'soc': '7', 'time': 'noon', 'x': 'y'}) == {'soc': 7, 'time': 'noon', 'x': 'y'}


@needs_tc
def test_the_name_wins_over_an_alias_across_params_and_outcome(plant):
    """`limit_pct` is another name of `value`: 50 is what the save judged, and what was sent before 3.120.0."""
    app, client, ck, rt, inv = plant
    _post(client, {'limit_pct': 100}, params={'value': 50, 'revert_s': 0})
    _tick(app, ck, rt, 100, 2)
    assert _limits(inv) == [5000] and rt.states[('slot', 'pv-u1')].want['value'] == 50


@needs_tc
def test_a_parameter_left_out_is_judged_by_its_default(plant):
    app, client, ck, rt, inv = plant
    _post(client, {'value': 70}, params={}, target={'device': 'pv-u1', 'command': 'power_limit', 'param': 'revert_s'})
    cfg = app.state.registry.find('pv-u1')[1]
    ask = rt._recheck_for(rt.rules['slot'], cfg, {'value': 70}, False, None)
    assert ask() is None
    assert client.post('/api/rules/slot/clamp', json={'max': 60}).status_code == 200
    assert ask()[0] == 'capped'                            # its default is 600
    _tick(app, ck, rt, 100)
    assert rt.states[('slot', 'pv-u1')].want == {'value': 70, 'revert_s': 60}


@needs_tc
def test_a_ceiling_that_is_no_time_of_day_is_refused(clocked):
    app, client, ck, rt, inv = clocked
    _post(client, {'value': '00:55'})
    r = client.post('/api/rules/slot/clamp', json={'max': 75})
    assert r.status_code == 422 and 'HHMM' in r.text
    assert client.post('/api/rules/slot/clamp', json={'max': 45}).status_code == 200


def test_the_precedence_is_the_one_of_the_command():
    from multibus.control.commands import normalize_params, plain_params
    cmd = parse_command_def('c', {'params': {'v': {'aliases': ['a', 'b']}}, 'writes': [{'register': 'r', 'value': '${v}'}]})
    for given in ({'a': 1, 'b': 2}, {'b': 2, 'a': 1}, {'a': 1, 'v': None}, {'v': 3, 'a': 1}, {'a': None, 'b': '2'}, {'a': None}):
        assert plain_params(cmd, given) == normalize_params(cmd, given), given
