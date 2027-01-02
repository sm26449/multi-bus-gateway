# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A stop asked by the grid operator is seen everywhere until a person ends it: /api/status, the alarm list, a standby."""
import pytest

from multibus.control.drm_rules import carried, readers
from multibus.control.rules import RuleState, parse_rule_def
from multibus.core import role as gateway_role
from multibus.outputs.alerting.alarms import AlarmList, about
from multibus.outputs.alerting.alerts import AlertManager
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_drm import FOUR, Bench, gw, inp  # noqa: F401 — gw is a fixture


def _stop(n, mode='stop', **more):
    return {'device': 'board-a', 'field': f'input_{n}', 'mode': mode, **more}


TWO = [_stop(1, label='Stop button'), _stop(2, label='Fire panel')]


def _listed(b):
    """The bench with a real alarm list."""
    b.drm.d = b.drm.d._replace(alerts=AlertManager())
    return b.drm.d.alerts.alarms


def test_nothing_is_said_where_no_input_is_set_up(tmp_path):
    b = Bench(tmp_path, [])
    b.run(3)
    assert b.drm.brief() is None


def test_the_brief_names_all_the_inputs_that_asked(tmp_path):
    b = Bench(tmp_path, TWO)
    b.close()
    assert b.drm.brief()['stop'] is None and b.drm.brief()['modes'] == ['stop']
    b.close(1)
    one = b.drm.brief()['stop']
    assert one['kind'] == 'stop' and one['by'] == ['Stop button'] and one['blocked'] == {'why': 'asked', 'inputs': ['Stop button']}
    b.close(1, 2)
    assert b.drm.brief()['stop']['by'] == ['Stop button, Fire panel'] and b.drm.brief()['stop']['since'] == one['since']
    b.close()                                                       # released: it stays, and now it can be ended
    assert b.drm.brief()['stop']['by'] == ['Stop button, Fire panel'] and b.drm.brief()['stop']['blocked'] is None
    b.start()                                                       # a restart forgets neither
    b.run(1)
    assert b.drm.brief()['stop']['by'] == ['Stop button, Fire panel']
    assert b.drm.reset('me') is None and b.drm.brief()['stop'] is None


def test_a_disconnect_is_told_apart_and_a_silent_board_says_why_it_cannot_be_ended(tmp_path):
    b = Bench(tmp_path, [_stop(1, 'disconnect', label='Operator')])
    b.close(1)
    b.close()
    b.dead['board-a'] = 'does not answer'
    b.run(1)
    got = b.drm.brief()['stop']
    assert got['kind'] == 'disconnect' and got['blocked']['why'] == 'not_seen' and 'Operator' in got['blocked']['inputs'][0]
    assert b.drm.view()['blocked'] == got['blocked']


def test_an_order_in_percent_is_no_stop(tmp_path):
    b = Bench(tmp_path, FOUR)
    b.close(2)
    got = b.drm.brief()
    assert got['stop'] is None and got['order_active'] == 1 and got['order_pct'] == 50 and got['export_limit_w'] == 50000
    assert got['modes'] == ['limit']


def test_the_alarm_of_a_stop_stands_after_it_was_seen_and_goes_when_the_stop_is_ended(tmp_path):
    b = Bench(tmp_path, TWO)
    a = _listed(b)
    b.close()
    b.close(1)
    row = a.view()['alarms'][0]
    assert row['key'] == 'drm:stop' and row['cleared'] is None and not row['event'] and row['about'] == {'type': 'drm', 'id': ''}
    a.acknowledge([row['id']], 'ana')
    b.run(3)
    row = a.view()['alarms'][0]
    assert row['cleared'] is None and row['ack']['by'] == 'ana' and a.counts() == {'active': 1, 'unacknowledged': 0, 'worst': 'error'}
    b.close(1, 2)                                                   # somebody else asks for it too: to be seen again
    row = a.view()['alarms'][0]
    assert 'Fire panel' in row['message'] and row['ack'] is None and row['count'] == 1
    a.acknowledge([row['id']], 'ana')
    b.close()
    assert a.view()['alarms'], 'released is not ended'
    assert b.drm.reset('me') is None
    assert not a.view()['alarms'] and a.view()['history'][0]['cleared_by'] == 'the stop was ended'


def test_a_limit_beside_the_stop_does_not_ask_to_be_seen_again(tmp_path):
    b = Bench(tmp_path, [TWO[0], inp(3, 'maximum', 30)])
    a = _listed(b)
    b.close()
    b.close(1)
    a.acknowledge([a.view()['alarms'][0]['id']], 'ana')
    b.close(1, 3)
    assert a.view()['alarms'][0]['ack'] and 'input_3' not in a.view()['alarms'][0]['message']


def test_the_list_agrees_with_the_stop_after_a_restart(tmp_path):
    """The list of an older version held it as something that only happened; a list that was lost held nothing."""
    b = Bench(tmp_path, TWO)
    b.close()
    b.close(1)
    b.start()
    a = _listed(b)
    b.run(1)
    assert [x['key'] for x in a.view()['alarms']] == ['drm:stop'] and not b.fired[1:]
    stale = AlarmList()
    stale.note('error', 'drm:stop', 'drm', 'the plant is to stop (x)', transition=True)
    c = Bench(tmp_path / 'other', TWO)
    _listed(c)
    c.drm.d.alerts.alarms = stale
    c.close()
    assert stale.view()['alarms'][0]['cleared'], 'nothing is stopped here: it is over'


def test_a_standby_lists_it_sends_nothing_and_says_where_to_end_it(tmp_path, monkeypatch):
    active, standby = Bench(tmp_path / 'a', TWO), Bench(tmp_path / 'b', TWO)
    active.close(1)
    monkeypatch.setattr(gateway_role, 'is_active', lambda: False)
    sent = list(standby.fired)
    a = _listed(standby)
    monkeypatch.setattr(standby.drm.d.alerts, 'fire', lambda *x, **k: sent.append(x))
    standby.drm.import_mirror(active.drm.export_mirror())
    assert standby.drm.brief()['stop']['blocked'] == {'why': 'standby', 'inputs': []}
    assert a.view()['alarms'][0]['key'] == 'drm:stop' and not sent
    standby.drm.import_mirror({'levels': {}, 'latched': {}})
    assert standby.drm.brief()['stop'] is None and a.view()['alarms'][0]['cleared']


@pytest.mark.parametrize('key', ['drm:stop', 'drm:(limit)', 'drm:board-a'])
def test_every_alarm_of_the_order_leads_to_its_page(key):
    assert about(key) == {'type': 'drm', 'id': ''}


# ── who carries it out ───────────────────────────────────────────────────────

def _row(reads, **more):
    return {'id': 'r', 'label': 'R', 'armed': True, 'held': False, 'reads': reads, **more}


@pytest.mark.parametrize('rows, modes, want', [
    ([], ['stop', 'limit'], {'stop': 'none', 'limit': 'none'}),
    ([_row(['stop'])], ['stop'], {'stop': 'armed'}),
    ([_row(['stop'], armed=False)], ['stop'], {'stop': 'none'}),
    ([_row(['stop'], held=True)], ['stop'], {'stop': 'held'}),
    ([_row(['stop'], held=True), _row(['stop'])], ['stop'], {'stop': 'armed'}),
    ([_row(['stop'])], ['stop', 'disconnect'], {'stop': 'armed', 'disconnect': 'none'}),
    ([_row(['disconnect'])], ['disconnect'], {'disconnect': 'armed'}),
    ([_row(['room_pct'])], ['limit', 'stop'], {'limit': 'armed', 'stop': 'none'}),
    ([_row(['order_active'])], ['limit'], {'limit': 'none'}),
])
def test_only_an_armed_rule_that_is_left_to_work_carries_it_out(rows, modes, want):
    assert carried(rows, modes) == want


RULE = {'id': 'plant-stop', 'label': 'Stop the plant', 'kind': 'condition', 'mode': 'shadow', 'enabled': True,
        'target': {'device': 'pv', 'command': 'power_limit'}, 'when': 'drm.stop == 1', 'then': {'params': {'value': 0, 'revert_s': 0}}, 'else': None,
        'timing': {'every_s': 2}, 'stale_after_s': 30, 'on_stale': 'hold', 'on_disable': 'hold'}


@needs_tc
def test_the_status_of_every_page_has_it(gw):  # noqa: F811
    app, client, *_ = gw
    assert client.get('/api/status').json()['drm'] is None
    assert client.put('/api/drm', json={'inputs': [_stop(1, label='Stop button')]}).status_code == 200
    got = client.get('/api/status').json()['drm']
    assert got['stop'] is None and got['carried'] == {'stop': 'none'}
    assert client.post('/api/rules', json=RULE).status_code == 200, client.post('/api/rules', json=RULE).text
    assert client.get('/api/status').json()['drm']['carried'] == {'stop': 'none'}                  # in shadow it does nothing
    rt = app.state.rules_runtime
    rt.rules['plant-stop'].mode = 'armed'
    assert client.get('/api/status').json()['drm']['carried'] == {'stop': 'armed'}
    assert client.get('/api/drm').json()['carried'] == {'stop': 'armed'}
    rt.errors['plant-stop'] = 'its device is gone'
    assert client.get('/api/drm').json()['carried'] == {'stop': 'none'}
    rt.errors.clear()
    rt.states[('plant-stop', 'pv')] = RuleState(rt.rules['plant-stop'])
    assert client.post('/api/rules/plant-stop/override', json={'seconds': 600}).status_code == 200
    assert client.get('/api/drm').json()['carried'] == {'stop': 'held'} and client.get('/api/drm').json()['rules'][0]['held']


def test_a_rule_that_reads_the_stop_through_a_calculated_value_counts():
    rule = parse_rule_def({**RULE, 'when': 'io.halt == 1', 'mode': 'armed'})
    rows = readers({'plant-stop': rule}, {}, {}, {'io.halt': {'stop'}}, {}, 0.0)
    assert rows[0]['reads'] == ['stop'] and rows[0]['armed']


def test_an_input_that_disconnects_asks_for_a_stop_too(tmp_path):
    """Both must be carried out: the inverters go down before the contactor opens (D02)."""
    b = Bench(tmp_path, [_stop(1, 'disconnect', label='Operator')])
    b.close()
    assert b.drm.brief()['modes'] == ['stop', 'disconnect']
    b.close(1)
    assert b.drm.brief()['modes'] == ['stop', 'disconnect']
    assert carried([_row(['disconnect'])], b.drm.brief()['modes']) == {'stop': 'none', 'disconnect': 'armed'}


@needs_tc
def test_each_rule_that_reads_the_order_says_what_it_drives(gw):  # noqa: F811
    _app, client, *_ = gw
    client.put('/api/drm', json={'inputs': [_stop(1)]})
    assert client.post('/api/rules', json=RULE).status_code == 200
    row = client.get('/api/drm').json()['rules'][0]
    assert row['target'] == RULE['target'] and row['drives'] == {'name': 'Inverters', 'command': 'Active power limit'}
