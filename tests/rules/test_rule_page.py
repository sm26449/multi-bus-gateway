# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What the page of one rule is built on (ADR-0088): its formulas taken apart
as they stand now, its decisions read back from InfluxDB, what it was before."""
import json
import threading
import time
from types import SimpleNamespace

from multibus.control import rule_now
from multibus.control.rule_versions import KEEP, KEEP_RULES, RuleVersions
from multibus.outputs.influxdb_publisher import InfluxDBPublisher
from tests.commands.test_commands import _Inverter
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules_api import OV, _feed, _rule_app


def _resolver(values):
    def make():
        def resolve(name):
            return values.get(name)
        resolve.age_of = lambda name: 5.0 if name in values else None
        resolve.is_stale = lambda name: name not in values
        return resolve
    return make


def _take(expr, values, memo=None):
    return rule_now.formula('when', expr, _resolver(values), lambda r: r, memo)


def test_a_formula_is_told_condition_by_condition():
    f = _take('hall.t < 25 and hp.on == 1', {'hall.t': 24.2, 'hp.on': 0})
    assert f['join'] == 'and' and f['value'] is False
    first, second = f['parts']
    assert (first['text'], first['value'], first['op'], first['left'], first['right'], first['limit']) == \
        ('hall.t < 25', True, '<', 24.2, 25, 'right')
    assert second['value'] is False and second['refs'] == ['hp.on']


def test_a_group_inside_a_formula_is_taken_apart_too():
    f = _take('(ret.t > 34 or buf.t > 40) and net.p > -3000', {'ret.t': 32, 'buf.t': 41, 'net.p': -1200})
    inner = f['parts'][0]
    assert f['join'] == 'and' and inner['join'] == 'or' and inner['value'] is True
    assert [(p['left_text'], p['right'], p['value']) for p in inner['parts']] == [('ret.t', 34, False), ('buf.t', 40, True)]


def test_what_cannot_be_told_is_not_told():
    f = _take('hall.t < 25 or hp.on == 1', {'hp.on': 1})
    assert f['join'] == 'or' and f['parts'][0]['value'] is None and f['parts'][0]['left'] is None
    assert f['parts'][1]['value'] is True
    assert _take('hall.t <', {}) is None
    # two values against each other: no side is a threshold
    assert _take('a.x > b.x', {'a.x': 2, 'b.x': 1})['parts'][0]['limit'] is None


def test_a_formula_the_rule_refuses_is_shown_not_an_error():
    for wrong in ('not a.x > 240', 'nosuch(a.x) > 1', 'ema(a.x) > 1', '(lambda: 1)() > a.x'):
        got = _take(wrong, {'a.x': 3})
        assert got['text'] == wrong and got['value'] is None


def test_looking_never_moves_what_the_rule_remembers():
    memo = {}
    _take('hysteresis(a.x, 1, 5)', {'a.x': 9}, memo)
    assert memo == {}
    kept = {'hysteresis@1:0': 1}
    assert _take('hysteresis(a.x, 1, 5)', {'a.x': 3}, kept)['value'] == 1 and kept == {'hysteresis@1:0': 1}


@needs_tc
def test_the_rule_now_names_its_values_with_age(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    _feed(app, clock, 'pv-u1', {'voltage_l1_n': 251.4, 'voltage_l2_n': 230, 'voltage_l3_n': 231})
    now = client.get("/api/rules/ov-inv1/now").json()
    assert now['formulas'][0]['in'] == 'signal' and now['formulas'][0]['value'] == 251.4
    by = {v['ref']: v for v in now['values']}
    assert by['pv-u1.voltage_l1_n']['value'] == 251.4 and by['pv-u1.voltage_l1_n']['age_s'] is not None
    assert client.get("/api/rules/nobody/now").status_code == 404


@needs_tc
def test_a_rule_that_cannot_run_still_has_its_page(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    path = tmp_path / 'rules.yaml'
    raw = client.get("/api/rules/ov-inv1").json()['raw']
    path.write_text(path.read_text().replace(raw['signal'], 'nosuch(pv-u1.voltage_l1_n)'))
    rt.load()
    assert client.get("/api/rules/ov-inv1").json()['live']['error']
    assert client.get("/api/rules/ov-inv1/now").status_code == 200
    # leaving goes round the checks; it is still the person's version
    assert client.post("/api/rules/ov-inv1/enable", json={'enabled': False}).status_code == 200
    top = client.get("/api/rules/ov-inv1/versions").json()['versions'][0]
    assert top['rule']['enabled'] is False and top['by'] and top['via'] == 'api'


@needs_tc
def test_what_the_rule_remembers_is_found_whatever_the_line_breaks(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    _feed(app, clock, 'pv-u1', {'voltage_l1_n': 3, 'voltage_l2_n': 230, 'voltage_l3_n': 231})
    text = 'hysteresis(pv-u1.voltage_l1_n, 1, 5)\n'
    rt.rules['ov-inv1'].signal = text
    seen = []
    keep, rule_now.formula = rule_now.formula, lambda *a: seen.append(a) or None
    try:
        rt.__dict__['_expr_memo'] = {('ov-inv1', text): {'here': 1}}
        rt.explain('ov-inv1')
    finally:
        rule_now.formula = keep
    assert seen[0][-1] == {'here': 1}


# ── versions ──────────────────────────────────────────────────────────────

@needs_tc
def test_each_save_is_a_version_with_who_made_it(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    body = client.get("/api/rules/ov-inv1").json()['raw']
    assert client.put("/api/rules/ov-inv1", json={**body, 'label': 'Two'}).status_code == 200
    assert client.put("/api/rules/ov-inv1", json={**body, 'label': 'Two'}).status_code == 200      # unchanged: none
    got = client.get("/api/rules/ov-inv1/versions").json()['versions']
    assert [v['rule'].get('label') for v in got] == ['Two', body.get('label')]
    assert all(v['by'] and v['via'] == 'api' for v in got)
    # a hand edit is a version too, and says it came from the file
    path = tmp_path / 'rules.yaml'
    path.write_text(path.read_text().replace('Two', 'Three'))
    rt.load()
    top = client.get("/api/rules/ov-inv1/versions").json()['versions'][0]
    assert top['rule']['label'] == 'Three' and (top['by'], top['via']) == ('', 'file')


def test_versions_survive_a_restart_and_a_broken_file_stops_nothing(tmp_path):
    p = tmp_path / 'rule_versions.json'
    v = RuleVersions(p)
    for i in range(KEEP + 5):
        v.seen({'a': {'id': 'a', 'n': i}}, 100.0 + i)
    assert v.flush()
    assert [x['rule']['n'] for x in RuleVersions(p).of('a')][:2] == [KEEP + 4, KEEP + 3] and len(v.of('a')) == KEEP
    p.write_text('{ torn')
    again = RuleVersions(p)
    assert again.of('a') == [] and (tmp_path / 'rule_versions.json.bad').exists()
    again.seen({'a': {'id': 'a'}}, 1.0)
    assert again.flush()
    assert len(json.loads(p.read_text())['a']) == 1


def test_a_strange_row_or_a_full_disk_never_reaches_the_rules(tmp_path):
    p = tmp_path / 'rule_versions.json'
    p.write_text(json.dumps({'a': [{'rule': {'id': 'a'}}, 7, {'ts': 1, 'rule': {'id': 'a', 'n': 1}}], 'b': 3}))
    v = RuleVersions(p)
    v.signed('a', 'ana', 'api', 0)
    assert [(x['rule']['n'], x['by']) for x in v.of('a')] == [(1, 'ana')]
    v._load = lambda: 1 / 0
    v.seen({'a': {'id': 'a'}}, 2.0)
    v.signed('a', 'ana', 'api', 0)


def test_the_same_id_after_a_delete_says_so(tmp_path):
    v = RuleVersions(tmp_path / 'rule_versions.json')
    v.seen({'a': {'id': 'a'}, 'b': {'id': 'b'}}, 1.0)
    v.seen({'b': {'id': 'b'}}, 2.0)
    v.seen({'a': {'id': 'a'}, 'b': {'id': 'b'}}, 3.0)
    assert [x.get('again', False) for x in v.of('a')] == [True, False] and len(v.of('b')) == 1


def test_versions_start_from_the_restore_points_once(tmp_path):
    one, two = "rules:\n- {id: a, n: 1}\n", "rules:\n- {id: a, n: 2}\n"
    points = [(10.0, '', 'baseline', one), (11.0, 'ana', 'PUT /api/config', one),
              (12.0, 'ana', 'PUT /api/rules/a', two), (13.0, 'ion', 'PUT /api/rules/ab', two), (14.0, '', 'x', ': [')]
    v = RuleVersions(tmp_path / 'rule_versions.json')
    v.seed(points)
    assert [(x['ts'], x['by'], x['rule']['n']) for x in v.of('a')] == [(12.0, 'ana', 2), (10.0, '', 1)]
    v.seed([(20.0, '', '', "rules:\n- {id: a, n: 9}\n")])
    assert len(v.of('a')) == 2


def test_a_slow_disk_never_holds_the_rules(tmp_path):
    # load() and a save tell the history under the lock every tick needs (RULE-PAGE-11)
    v, wait = RuleVersions(tmp_path / 'rule_versions.json'), threading.Event()
    keep, v._save = v._save, lambda: (wait.wait(10), keep())
    t0 = time.monotonic()
    v.seed((wait.wait(10), '', '', '') for _ in range(1))
    for i in range(50):
        v.seen({'a': {'id': 'a', 'n': i}}, float(i))
    v.signed('a', 'ana', 'api', 49)
    assert time.monotonic() - t0 < 1 and not v.flush(0.05)
    wait.set()
    assert v.flush() and (v.of('a')[0]['rule']['n'], v.of('a')[0]['by']) == (49, 'ana')


def test_the_history_has_a_limit_with_every_rule_alive(tmp_path):
    p = tmp_path / 'rule_versions.json'
    many = {f'r{i}': {'id': f'r{i}'} for i in range(KEEP_RULES + 5)}
    v = RuleVersions(p)
    v.seen(many, 1.0)
    v.seen(many, 2.0)
    assert v.flush() and len(json.loads(p.read_text())) == KEEP_RULES
    p.write_text(json.dumps({'a': [{'ts': i, 'rule': {'id': 'a', 'n': i}} for i in range(KEEP + 9)]}))
    assert len(RuleVersions(p).of('a')) == KEEP


# ── beside an armed rule ──────────────────────────────────────────────────

@needs_tc
def test_opening_the_page_never_touches_the_starts_the_rule_counts(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    st = rt.states[('ov-inv1', 'pv-u1')]
    now = rt._mono()
    st._starts.extend([now - 3600.5, now - 10])          # one a tick a moment earlier still counts
    assert rt._rule_stat('ov-inv1', 'starts_last_h') == 1 and len(st._starts) == 2


@needs_tc
def test_a_force_the_command_refuses_is_not_taken(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    got = client.post("/api/rules/ov-inv1/force", json={'value': 100000, 'seconds': 60})
    assert got.status_code == 422 and 'maximum' in str(got.json())
    assert all(st.forced is None for st in rt.states.values())


@needs_tc
def test_what_is_confirmed_is_the_version_on_screen(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    first = client.get("/api/rules/ov-inv1")
    old, body = {'If-Match': first.headers['ETag']}, first.json()['raw']
    assert client.put("/api/rules/ov-inv1", json={**body, 'label': 'Another'}).status_code == 200
    assert client.post("/api/rules/ov-inv1/mode", json={'mode': 'armed'}, headers=old).status_code == 412
    assert client.post("/api/rules/ov-inv1/force", json={'value': 50, 'seconds': 60}, headers=old).status_code == 412
    assert client.post("/api/rules/ov-inv1/enable", json={'enabled': True}, headers=old).status_code == 412
    # what stops a rule is never held up by a stale page
    assert client.post("/api/rules/ov-inv1/mode", json={'mode': 'shadow'}, headers=old).status_code == 200
    assert client.post("/api/rules/ov-inv1/enable", json={'enabled': False}, headers=old).status_code == 200


@needs_tc
def test_a_stop_is_never_undone_by_an_arming_that_began_before_it(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    client.post("/api/rules/ov-inv1/mode", json={'mode': 'shadow'})
    check = rt.validate

    def disabled_meanwhile(raw, **kw):
        rt.validate = check
        assert rt.set_enabled('ov-inv1', False, who='ion') == []
        return check(raw, **kw)
    rt.validate = disabled_meanwhile
    assert 'meanwhile' in rt.set_mode('ov-inv1', 'armed', who='ana')[0]
    assert (rt.rules['ov-inv1'].mode, rt.rules['ov-inv1'].enabled) == ('shadow', False)


@needs_tc
def test_a_force_nobody_saw_does_not_go_out_with_the_arming(tmp_path):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    client.post("/api/rules/ov-inv1/mode", json={'mode': 'shadow'})
    assert client.post("/api/rules/ov-inv1/force", json={'value': 50, 'seconds': 600}).status_code == 200
    until = rt.states[('ov-inv1', 'pv-u1')].forced['until']
    assert client.post("/api/rules/ov-inv1/mode", json={'mode': 'armed', 'forced_until': 0}).status_code == 409
    assert rt.rules['ov-inv1'].mode == 'shadow'
    assert client.post("/api/rules/ov-inv1/mode", json={'mode': 'armed', 'forced_until': until}).status_code == 200


@needs_tc
def test_a_ceiling_nobody_saw_does_not_change_what_the_arming_sends(tmp_path):
    """F05: the ceiling cuts a force too, so the one on screen is part of what is confirmed."""
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    client.post("/api/rules/ov-inv1/mode", json={'mode': 'shadow'})
    arm = lambda top: client.post("/api/rules/ov-inv1/mode", json={'mode': 'armed', 'ceiling': top}).status_code     # noqa: E731
    assert client.post("/api/rules/ov-inv1/clamp", json={'max': 40, 'expires_s': 7200}).status_code == 200
    assert arm(None) == arm(60) == 409 and arm('x') == 422 and rt.rules['ov-inv1'].mode == 'shadow'
    assert arm(40) == 200
    client.post("/api/rules/ov-inv1/mode", json={'mode': 'shadow'})
    client.delete("/api/rules/ov-inv1/clamp")
    assert arm(40) == 409 and arm(None) == 200


@needs_tc
def test_a_decision_keeps_what_it_drove(tmp_path):
    """F09: the rule may drive another command, in another unit, when the decision is read."""
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    for _ in range(3):
        _feed(app, clock, 'pv-u1', {'voltage_l1_n': 252.6, 'voltage_l2_n': 230, 'voltage_l3_n': 231, 'power_limit_pct': 100})
        rt.tick(clock())
        clock.t += 2
    d = client.get("/api/rules/ov-inv1/decisions").json()['decisions'][0]
    assert (d['device'], d['command'], d['param'], d['unit']) == ('pv-u1', 'power_limit', 'value', '%')


def test_a_write_that_failed_is_made_with_the_next_change(tmp_path):
    v = RuleVersions(tmp_path / 'none' / 'rule_versions.json')
    v.seen({'a': {'id': 'a', 'n': 1}}, 1.0)
    assert v.flush()
    (tmp_path / 'none').mkdir()
    v.signed('nobody', 'x', 'api', 0)
    assert v.flush() and json.loads(v.path.read_text())['a'][0]['rule']['n'] == 1


# ── history ───────────────────────────────────────────────────────────────

class _Influx:
    config = SimpleNamespace(enabled=True, bucket='b')

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def query_rule_events(self, rule, tag, hours, bucket=None, limit=500):
        self.asked.append((rule, tag, hours))
        return self.answer


def test_the_history_query_escapes_its_names_and_says_when_there_is_more():
    pub = InfluxDBPublisher.__new__(InfluxDBPublisher)
    pub.config = SimpleNamespace(enabled=True, bucket='b')
    asked = []
    pub._run_pq_query = lambda flux, row, key: asked.append(flux) or {key: [{'ts': i} for i in range(3)]}
    got = pub.query_rule_events('a"b', 'u1', 24, limit=2)
    assert len(got['events']) == 2 and got['more'] is True and got['before'] == {'ts': 0}
    # a tag named in the row key fails the query when one point lacks it (a decision that sent nothing
    # has no `result`), and `result` is a column of the answer itself: both seen on InfluxDB 2.7
    assert 'pivot(rowKey: ["_time"]' in asked[0] and 'outcome' in asked[0] and 'drop(columns: ["result"])' in asked[0]
    assert 'a\\"b' in asked[0] and 'start: -24h' in asked[0] and 'stop: -24h' in asked[1]
    pub._run_pq_query = lambda *a, **k: {'error': 'down'}
    assert pub.query_rule_events('a', 'u1', 24) == {'error': 'down'}


@needs_tc
def test_the_history_route_asks_for_each_unit(tmp_path, monkeypatch):
    cfg, app, client, clock, rt = _rule_app(tmp_path, {'pv-u1': _Inverter(sf=-2)})
    assert client.get("/api/rules/ov-inv1/history").status_code == 503          # no InfluxDB here
    assert rt.places('ov-inv1') == [('pv-u1', 'pv-u1', None)] or rt.places('ov-inv1')[0][0] == 'pv-u1'
    assert OV['id'] == 'ov-inv1'
