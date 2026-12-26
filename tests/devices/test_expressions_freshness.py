# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""fresh(), count_fresh(), absent(), age() and steps(): what a formula can say
about the freshness of its inputs, and a step function — in the expression
language shared by calculated fields and rules."""
import time
from types import SimpleNamespace

import pytest

from multibus import expressions as ex

VALUES = {'a': 10.0, 'b': 20.0, 'c': 30.0}
STALE = {'c'}
AGES = {'a': 2.0, 'b': 7.5, 'c': 400.0}


def _ev(expr, values=VALUES, stale=STALE, ages=AGES):
    ok, err, _r = ex.validate_expression(expr)
    assert ok, err
    return ex.evaluate(expr, values.get,
                       stale=(lambda n: n in stale or n not in values) if stale is not None else None,
                       age=(lambda n: ages.get(n)) if ages is not None else None)


def test_fresh_says_whether_every_input_is_there_and_fresh():
    assert _ev("fresh(a)") == 1
    assert _ev("fresh(a + b)") == 1
    assert _ev("fresh(a + c)") == 0                 # c is stale
    assert _ev("fresh(nope)") == 0                  # not there at all


def test_count_fresh_counts_its_fresh_arguments():
    assert _ev("count_fresh(a, b, c)") == 2
    assert _ev("count_fresh(c, nope)") == 0


def test_absent_publishes_nothing_this_round():
    assert _ev("a if fresh(a) else absent()") == 10.0
    with pytest.raises(ex.MissingValue):
        _ev("c if fresh(c) else absent()")


def test_age_is_the_oldest_input():
    assert _ev("age(a)") == 2.0
    assert _ev("age(a + b)") == 7.5
    with pytest.raises(ex.MissingValue):
        _ev("age(a)", ages=None)                     # no measurement times known


def test_steps_takes_the_highest_threshold_reached():
    derate = "steps(soc, 0, 15, 30, 25, 50, 40, 75, 60, 100)"
    for soc, want in ((10, 0), (15, 30), (24.9, 30), (25, 50), (59, 75), (60, 100), (95, 100)):
        assert _ev(derate, values={'soc': soc}) == want, soc


def test_steps_is_checked_on_save():
    assert ex.validate_expression("steps(x, 0, 10)")[0] is False         # a threshold without a value
    ok, err, _ = ex.validate_expression("steps(x, 0, 20, 1, 10, 2)")
    assert not ok and 'rise' in err
    assert ex.validate_expression("fresh(a, b)")[0] is False
    assert ex.validate_expression("absent(1)")[0] is False
    assert ex.validate_expression("count_fresh()")[0] is False


def test_without_staleness_fresh_only_asks_for_a_value():
    assert _ev("fresh(c)", stale=None) == 1
    assert _ev("fresh(nope)", stale=None) == 0


def test_a_calculated_value_gated_on_fresh_does_not_inherit_a_stale_inputs_age():
    """A formula that skips a stale input must not be stamped with its time."""
    from multibus.calc_engine import CalcEngine, CALC_ADDR_BASE
    now = time.monotonic()
    store = {
        1: {'name': 'live', 'value': 5.0, 'timestamp': '2026-10-20T19:00:00', 'mono': now - 1, 'interval': 5},
        2: {'name': 'dead', 'value': 9.0, 'timestamp': '2020-01-01T00:00:00', 'mono': now - 3600, 'interval': 5},
    }
    cfg = SimpleNamespace(load_calculated=lambda d: [
        {'name': 'sum', 'expr': 'live + (dead if fresh(dead) else 0)'},
        {'name': 'n', 'expr': 'count_fresh(live, dead)'},
        {'name': 'live_age', 'expr': 'age(live)'},
    ])
    eng = CalcEngine(cfg, store_for=lambda d: store, publishers=lambda: (None, None))
    eng.load('dev')
    eng.run('dev', 'normal', store, topic_prefix='', bucket=None, device_tag=None,
            device_id='dev', mqtt_on=False, influx_on=False)
    by = {e['name']: e for e in store.values() if e.get('calculated')}
    assert by['sum']['value'] == 5.0 and by['sum']['timestamp'] == '2026-10-20T19:00:00'
    assert by['n']['value'] == 1
    assert 0.5 < by['live_age']['value'] < 5
    assert CALC_ADDR_BASE in store


# -- what a copy/paste brings (written as code points: the source stays ASCII) --

U = chr


@pytest.mark.parametrize('expr, says', [
    ('a ' + U(0x2212) + ' b', 'type -'),                         # typographic minus
    ('a' + U(0x00A0) + '+ b', 'a normal space'),                 # no-break space
    ('a' + U(0x200B) + '+b', 'invisible'),                       # zero-width space
    ('between(' + U(0x201C) + '10:00' + U(0x201D) + ', "16:00")', 'type "'),   # curly quotes
    ('a ' + U(0x00D7) + ' 2', 'type *'),
    ('a ' + U(0x2264) + ' 3', 'type <='),
    ('soc_' + U(0x0430) + ' > 5', 'not a plain letter'),         # Cyrillic a, looks Latin
    (U(0x021B) + 'int' + U(0x0103) + ' + 1', 'not a plain letter'),   # diacritics
])
def test_a_pasted_formula_says_which_character_and_what_to_type(expr, says):
    ok, err, _r = ex.validate_expression(expr)
    assert not ok and says in err and 'position' in err, err


def test_a_formula_on_several_lines_is_one_formula():
    assert ex.validate_expression("a +\n\tb")[0] is True
    assert ex.evaluate("a +\n\tb", {'a': 1, 'b': 2}.get) == 3


def test_topics_refuse_invisible_and_lookalike_spaces_but_keep_real_names():
    from multibus.text_check import topic_issue
    assert topic_issue("zigbee2mqtt/Buc" + U(0x0103) + "t" + U(0x0103) + "rie senzor") is None   # a real name
    assert 'invisible' in topic_issue("a/b" + U(0x200B))
    assert 'normal space' in topic_issue("a/b" + U(0x00A0) + "c")
    assert 'starts or ends' in topic_issue("a/b ")


def test_a_template_refuses_a_pasted_name_or_topic():
    from multibus.device_template import extra_errors
    t = {'device_template': {'schema_version': 1, 'id': 't_paste', 'name': 'T', 'protocol': {'transports': ['mqtt']},
                             'registers': [{'address': 1, 'name': 'soc_' + U(0x0430), 'data_type': 'float', 'topic': 'a/soc'},
                                           {'address': 2, 'name': 'p', 'data_type': 'float', 'topic': 'a/p' + U(0x200B)}]}}
    errs = ' | '.join(extra_errors(t))
    assert 'not a plain letter' in errs and 'invisible' in errs, errs


# -- audit 2026-12, CX-LOGIC-02: a value without a measurement time ----------

def _undated_engine(calcs):
    from multibus.calc_engine import CalcEngine
    now = time.monotonic()
    store = {
        1: {'name': 'cached', 'value': 100.0, 'timestamp': '2026-12-01T00:00:00', 'mono': None, 'interval': 5},
        2: {'name': 'backup', 'value': 40.0, 'timestamp': '2026-12-01T00:00:01', 'mono': now - 1, 'interval': 5},
    }
    eng = CalcEngine(SimpleNamespace(load_calculated=lambda d: calcs), store_for=lambda d: store,
                     publishers=lambda: (None, None))
    eng.load('dev')

    def run():
        eng.run('dev', 'normal', store, topic_prefix='', bucket=None, device_tag=None,
                device_id='dev', mqtt_on=False, influx_on=False)
        return {e['name']: e for e in store.values() if e.get('calculated')}
    return eng, store, run


def test_first_skips_an_undated_primary():
    eng, store, run = _undated_engine([{'name': 'p', 'expr': 'first(cached, backup)'},
                                       {'name': 'f', 'expr': 'fresh(cached)'},
                                       {'name': 'n', 'expr': 'count_fresh(cached, backup)'}])
    by = run()
    assert by['p']['value'] == 40.0
    assert by['f']['value'] == 0 and by['n']['value'] == 1
    r = eng.resolver(store)
    assert r.is_stale('cached') is True and r.age_of('cached') is None
    del store[2]                                     # nothing fresh: still the one value there is
    assert run()['p']['value'] == 100.0


def test_a_formula_with_an_undated_input_has_no_known_age():
    eng, store, run = _undated_engine([{'name': 's', 'expr': 'cached + backup'}])
    by = run()
    assert by['s']['value'] == 140.0 and by['s']['mono'] is None
    r = eng.resolver(store)
    assert r.is_stale('s') is True                   # and whoever reads it knows


def test_a_formula_that_measures_nothing_is_not_an_undated_measurement():
    eng, store, run = _undated_engine([{'name': 'k', 'expr': '2 * 3'}, {'name': 's', 'expr': 'k + backup'},
                                       {'name': 'p', 'expr': 'first(k, backup)'}])
    run()
    by = run()
    assert by['s']['value'] == 46.0 and by['s']['mono'] is not None
    assert by['p']['value'] == 6
    assert eng.resolver(store).is_stale('k') is False


def test_a_rule_signal_with_an_undated_input_is_stale():
    """The signal's age is its oldest input's: one of unknown age makes it unknown
    (the rule then does what its on_stale says), never the dated one's."""
    from multibus.control.rules_runtime import RulesRuntime
    eng, store, _run = _undated_engine([])
    rt = RulesRuntime.__new__(RulesRuntime)
    rt._resolver_factory = lambda s: eng.resolver(store)
    rt._mono = time.monotonic
    rule = SimpleNamespace(id='r', kind='steps', signal='dev.cached + dev.backup', when='', release=None)
    val, age, mono = rt._signal(rule, 0.0)
    assert val == 140.0 and age is None and mono is None
    rule.signal = 'dev.backup * 2'
    val, age, mono = rt._signal(rule, 0.0)
    assert val == 80.0 and age is not None and age < 5


def test_a_formula_about_its_inputs_ages_with_its_own_evaluation(monkeypatch):
    """Review S2: fresh(x) kept its last answer for ever as "never stale" once its
    own device stopped being read; prev(x) is a measurement of unknown age."""
    import multibus.devices.calc_engine as mod
    eng, store, run = _undated_engine([{'name': 'ok', 'expr': 'fresh(backup)'}, {'name': 'old', 'expr': 'age(backup)'},
                                       {'name': 'dflt', 'expr': 'first(absent, 0)'}, {'name': 'k', 'expr': '30'},
                                       {'name': 'was', 'expr': 'prev(backup)'}, {'name': 'sum', 'expr': 'backup + ok'}])
    run()
    by = run()
    r = eng.resolver(store)
    assert [n for n in ('ok', 'old', 'dflt', 'k') if r.is_stale(n)] == [] and r.is_stale('was') is True
    assert by['sum']['mono'] is not None                      # a flag does not make the sum undated
    assert 'timeless' not in by['ok'] and by['ok']['mono'] is None and by['k']['timeless'] is True
    now = time.monotonic()
    monkeypatch.setattr(mod.time, 'monotonic', lambda: now + 3600)
    assert r.is_stale('ok') and r.is_stale('dflt') and not r.is_stale('k')


def test_the_mirror_carries_when_a_formula_was_evaluated():
    from multibus.lifecycle import state_mirror
    store = {1: {'name': 'ok', 'value': 1, 'ts': 5.0, 'mono': None, 'evaluated': time.monotonic() - 40}}
    got = {}
    dev = SimpleNamespace(id='d', enabled=True, sources=[], protocol='tcp', primary=False)
    reg = SimpleNamespace(store_for=lambda _d: store, ensure_store=lambda _d: got)
    cfg = SimpleNamespace(devices=[dev])
    out = state_mirror.export_values(cfg, reg)
    assert out, 'the fake device is not exported'
    assert 'evaluated' not in out['d']['1'] and 39 < out['d']['1']['evaluated_age_s'] < 45
    state_mirror.import_values(cfg, reg, out)
    assert got[1]['mono'] is None and 39 < time.monotonic() - got[1]['evaluated'] < 45


def test_a_formula_of_a_formula_does_not_become_a_measurement():
    """Second review 2: b = a * 1 made a measured value of a default, and kept a
    meter up with 0; a constant's constant did so in two steps."""
    eng, store, run = _undated_engine([{'name': 'a', 'expr': 'first(absent, 0)'}, {'name': 'b', 'expr': 'a * 1'},
                                       {'name': 'c', 'expr': 'b + a'}, {'name': 'k', 'expr': '30'},
                                       {'name': 'k2', 'expr': 'k'}, {'name': 'k3', 'expr': 'k2 + k'},
                                       {'name': 'm', 'expr': 'backup + a + k2'}, {'name': 'u', 'expr': 'cached + a'}])
    for _ in range(3):
        by = run()
    assert [n for n in by if by[n]['mono'] is not None] == ['m']
    assert [n for n in by if by[n].get('timeless')] == ['k', 'k2', 'k3']
    assert [n for n in by if by[n].get('evaluated')] == ['a', 'b', 'c']
    assert by['b']['evaluated'] <= by['a']['evaluated']            # as old as what it read
    assert eng.resolver(store).is_stale('u') is True


# -- CALC-FRESH-1: a unit read two ways has one name at two addresses --------

@pytest.mark.parametrize('order', [(1, 2), (2, 1)])
def test_the_newest_of_two_entries_of_one_name_is_the_value(order):
    """The way that lost leaves its old entry behind: it hid the live one until a restart."""
    from multibus.devices.calc_engine import CalcEngine
    now = time.monotonic()
    entries = {
        1: {'name': 'power', 'value': 3000.0, 'timestamp': '2026-12-21T10:00:00', 'mono': now - 1, 'interval': 5},
        2: {'name': 'power', 'value': 12.0, 'timestamp': '2026-12-21T07:00:00', 'mono': now - 9000, 'interval': 60},
    }
    unit, store = {k: entries[k] for k in order}, {}
    eng = CalcEngine(SimpleNamespace(load_calculated=lambda d: [
        {'name': 'pv', 'expr': 'pv-u1.power if fresh(pv-u1.power) else absent()'},
        {'name': 'n', 'expr': 'count_fresh(pv-u1.power)'}]),
        store_for=lambda d: unit if d == 'pv-u1' else store, publishers=lambda: (None, None))
    eng.load('dev')
    eng.run('dev', 'normal', store, topic_prefix='', bucket=None, device_tag=None,
            device_id='dev', mqtt_on=False, influx_on=False)
    by = {e['name']: e['value'] for e in store.values() if e.get('calculated')}
    assert by == {'pv': 3000.0, 'n': 1}


@pytest.mark.parametrize('order', [(1, 2), (2, 1)])
def test_every_reader_by_name_takes_the_newest_entry(order):
    """The energy overview, a virtual meter and a Virtual BMS took the first one: old, or nothing."""
    from multibus.devices.energy_overview import entry_of
    from multibus.outputs.virtual_meter_manager import _lookup
    from multibus.vbms.vbms_wiring import make_read_value
    now = time.monotonic()
    entries = {1: {'name': 'power', 'value': 3000.0, 'mono': now - 1, 'interval': 5},
               2: {'name': 'power', 'value': 12.0, 'mono': now - 9000, 'interval': 5}}
    store = {k: entries[k] for k in order}
    assert entry_of(store, 'power')['value'] == 3000.0
    assert _lookup(store, 'power')[0] == 3000.0
    assert make_read_value(SimpleNamespace(store_for=lambda d: store))('pv-u1', 'power') == 3000.0


def test_an_entry_without_a_measurement_time_never_hides_a_dated_one():
    dated, undated = {'name': 'p', 'value': 1, 'mono': 5.0}, {'name': 'p', 'value': 2, 'mono': None}
    assert ex.newest_of({1: dated, 2: undated}, 'p') is dated
    assert ex.newest_of({1: undated, 2: dated}, 'p') is dated
    assert ex.newest_of({1: undated}, 'p') is undated and ex.newest_of(None, 'p') is None
