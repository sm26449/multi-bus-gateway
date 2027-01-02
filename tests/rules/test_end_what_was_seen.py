# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A person ends the stop, the force or the pause they were shown, not another one that took its place meanwhile; a
force goes out under the ceiling its form showed. Asked under the lock of what is ended, and only when ``seen`` is given."""
from tests.commands.test_commands import _Inverter
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_drm import Bench, gw  # noqa: F401 — gw is a fixture
from tests.rules.test_drm_seen import _stop
from tests.rules.test_rules_api import _rule_app

ID = 'ov-inv1'


# ── the stop of the plant (D01) ──────────────────────────────────────────────

def _bench(tmp_path):
    return Bench(tmp_path, [_stop(1, label='Stop button'), _stop(2, 'disconnect', label='Operator')])


def test_a_stop_latched_after_the_question_is_not_ended_by_it(tmp_path):
    b = _bench(tmp_path)
    b.close(1)
    b.close()
    seen = b.drm.brief()['stop']['id']
    assert seen and b.drm.view()['stop_id'] == seen
    assert b.drm.reset('another person', seen) is None
    assert b.drm.view()['stop_id'] is None
    b.close(2)
    b.close()                                                  # released: only the identity stands in the way
    assert 'changed' in b.drm.reset('me', seen) and b.drm.brief()['stop']['by'] == ['Operator']
    assert b.drm.reset('me', b.drm.brief()['stop']['id']) is None


def test_the_identity_moves_with_a_new_asker_and_a_new_demand_and_with_nothing_else(tmp_path):
    b = _bench(tmp_path)
    b.close(1)
    first = b.drm.brief()['stop']['id']
    b.close()
    b.run(60)
    b.start()                                                  # a restart is no new stop
    b.run(3)
    assert b.drm.brief()['stop']['id'] == first
    b.close(1)                                                 # the same button once more
    again = b.drm.brief()['stop']['id']
    assert again != first
    b.close(1, 2)
    assert b.drm.brief()['stop']['id'] not in (first, again)


def test_a_partner_gateway_gives_the_same_stop_the_same_identity(tmp_path):
    a, b = _bench(tmp_path / 'a'), _bench(tmp_path / 'b')
    a.close(1)
    a.close()
    b.drm.import_mirror(a.drm.export_mirror())
    assert b.drm.view()['stop_id'] == a.drm.view()['stop_id']


def test_without_a_name_the_stop_ends_as_before(tmp_path):
    b = _bench(tmp_path)
    b.close(1)
    b.close()
    assert b.drm.reset('a script') is None


@needs_tc
def test_the_api_refuses_an_older_stop_and_says_which_stands(gw):  # noqa: F811
    app, client, _rt_, ck = gw
    assert client.put('/api/drm', json={'inputs': [_stop(1, label='Stop button')]}).status_code == 200
    app.state.drm._latched = {'stop': {'at': ck(), 'by': 'Stop button'}}
    app.state.drm.d = app.state.drm.d._replace(read=lambda _d, _f: (0, 1.0))
    for _ in range(3):
        ck.t += 1
        app.state.drm.tick()
    stop = client.get('/api/drm').json()['stop_id']
    assert client.get('/api/status').json()['drm']['stop']['id'] == stop
    for other in ('another', None):
        no = client.post('/api/drm/reset', json={'seen': other})
        assert no.status_code == 409 and no.json()['detail']['stop']['id'] == stop and no.json()['detail']['errors'], no.text
    assert client.get('/api/drm').json()['stop'] == 1
    assert client.post('/api/drm/reset', json={'seen': stop}).status_code == 200
    assert client.get('/api/drm').json()['stop'] == 0
    no = client.post('/api/drm/reset')                         # no body: as before
    assert no.status_code == 409 and 'nothing is stopped' in no.text


# ── a force and a pause (R01) ────────────────────────────────────────────────

def _held(client):
    return client.get(f'/api/rules/{ID}').json()['live']


@needs_tc
def test_a_force_that_took_the_place_of_the_one_seen_stays(tmp_path):
    _cfg, _app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)}, mode='armed')
    url = f'/api/rules/{ID}/force'
    assert client.post(url, json={'value': 35, 'seconds': 300}).status_code == 200
    seen = _held(client)['force_id']
    clock.t += 60
    assert client.post(url, json={'value': 20, 'seconds': 240}).status_code == 200     # ends at the same second
    no = client.delete(url, params={'seen': seen})
    assert no.status_code == 409 and no.json()['detail']['now'] == _held(client)['force_id'], no.text
    assert '20' in no.json()['detail']['errors'][0]
    assert client.post(url, json={'seconds': 0, 'seen': seen}).status_code == 409
    assert rt.states[(ID, 'pv-u1')].forced['params'] == {'value': 20}
    assert client.delete(url, params={'seen': _held(client)['force_id']}).status_code == 200
    assert rt.states[(ID, 'pv-u1')].forced is None and _held(client)['force_id'] is None
    assert client.delete(url, params={'seen': seen}).status_code == 200                # over already: nothing to take away
    assert client.post(url, json={'value': 35, 'seconds': 300}).status_code == 200
    assert client.delete(url).status_code == 200                                       # a script


@needs_tc
def test_a_pause_that_was_made_longer_stays(tmp_path):
    _cfg, _app, client, _clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)}, mode='armed')
    url = f'/api/rules/{ID}/override'
    client.post(url, json={'seconds': 600})
    seen = _held(client)['pause_id']
    client.post(url, json={'seconds': 1800})
    until = rt.states[(ID, 'pv-u1')].paused_until
    no = client.post(url, json={'seconds': 0, 'seen': seen})
    assert no.status_code == 409 and no.json()['detail']['now'] == _held(client)['pause_id'], no.text
    assert client.post(url, json={'seconds': 0, 'seen': None}).status_code == 409      # the page showed none
    assert rt.states[(ID, 'pv-u1')].paused_until == until
    assert client.post(url, json={'seconds': 0, 'seen': _held(client)['pause_id']}).status_code == 200
    assert rt.states[(ID, 'pv-u1')].paused_until is None
    client.post(url, json={'seconds': 600})
    assert client.post(url, json={'seconds': 0}).status_code == 200


@needs_tc
def test_the_identity_is_of_all_the_units(tmp_path):
    _cfg, _app, client, _clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)}, mode='armed')
    client.post(f'/api/rules/{ID}/force', json={'value': 35, 'seconds': 300})
    from multibus.control.rules import RuleState
    st = rt.states[(ID, 'pv-u1')]
    other = rt.states[(ID, 'pv-u2')] = RuleState(st.rule)
    other.force({'value': 50}, st.forced['until'])
    seen = rt.live(ID)['force_id']
    other.force({'value': 60}, st.forced['until'])
    assert rt.live(ID)['force_id'] != seen
    assert client.delete(f'/api/rules/{ID}/force', params={'seen': seen}).status_code == 409
    assert st.forced and other.forced


@needs_tc
def test_a_pause_of_a_quick_action_that_joined_is_another_pause(tmp_path):
    _cfg, _app, client, _clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)}, mode='armed')
    client.post(f'/api/rules/{ID}/override', json={'seconds': 1800})
    seen = _held(client)['pause_id']
    rt.override(ID, 60, via='quick:x', device='pv-u1')         # shorter: the end of the pause is the same
    assert client.post(f'/api/rules/{ID}/override', json={'seconds': 0, 'seen': seen}).status_code == 409


# ── the ceiling a force was asked under (R02) ────────────────────────────────

@needs_tc
def test_a_force_goes_out_only_under_the_ceiling_that_was_shown(tmp_path):
    _cfg, _app, client, _clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)}, mode='armed')
    url, top = f'/api/rules/{ID}/force', f'/api/rules/{ID}/clamp'
    client.post(top, json={'max': 40, 'expires_s': 7200})
    client.delete(top)
    no = client.post(url, json={'value': 85, 'seconds': 3600, 'ceiling': 40})
    assert no.status_code == 409 and no.json()['detail']['ceiling'] is None and no.json()['detail']['effective'] == 85, no.text
    assert rt.states[(ID, 'pv-u1')].forced is None
    client.post(top, json={'max': 60})
    no = client.post(url, json={'value': 85, 'seconds': 3600, 'ceiling': None})
    assert no.status_code == 409 and no.json()['detail']['ceiling'] == 60 and no.json()['detail']['effective'] == 60
    assert client.post(url, json={'value': 85, 'seconds': 3600, 'ceiling': 'x'}).status_code == 422
    assert client.post(url, json={'value': 85, 'seconds': 3600, 'ceiling': 60}).status_code == 200
    assert client.delete(url).status_code == 200
    assert client.post(url, json={'value': 85, 'seconds': 3600}).status_code == 200    # a script


# ── how long it still lasts (R05) ────────────────────────────────────────────

@needs_tc
def test_the_answer_says_how_long_each_still_lasts(tmp_path):
    _cfg, _app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)}, mode='armed')
    unit = lambda: _held(client)['units']['pv-u1']  # noqa: E731
    keys = ('forced_left_s', 'paused_left_s', 'clamp_left_s')
    assert [unit()[k] for k in keys] == [None] * 3
    client.post(f'/api/rules/{ID}/force', json={'value': 35, 'seconds': 300})
    client.post(f'/api/rules/{ID}/override', json={'seconds': 600})
    client.post(f'/api/rules/{ID}/clamp', json={'max': 60, 'expires_s': 7200})
    clock.t += 100
    assert [unit()[k] for k in keys] == [200, 500, 7100]
    clock.t += 250
    assert unit()['forced_left_s'] == 0 and _held(client)['force_id'] is None
    client.post(f'/api/rules/{ID}/clamp', json={'max': 60})
    assert unit()['clamp_left_s'] is None                       # until it is cleared
