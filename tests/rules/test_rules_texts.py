# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What a rule's card says (rules texts review, 2026-12).

- RULE-REASON-STICKY-1: the card shows the last RECORDED decision, and only a
  change of action was recorded — "read-back 1 ≠ want 0, watching", taken a
  second before a command settled, stayed on the card for up to an hour after
  the heat pump obeyed. The read-back coming back to the want is recorded.
- RULE-TIE-TEXT-1: a rule yielding on a min/max channel to one that asks the
  same value said "value 100 is lower".
"""
from multibus.rules import Decision
from tests.commands.test_commands import _Inverter
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules_api import _rule_app
from tests.rules.test_rules_arbiter import ALWAYS


@needs_tc
def test_the_read_back_coming_back_to_the_want_is_recorded(tmp_path):
    inv = _Inverter(sf=-2)
    cfg, app, client, clock_, rt = _rule_app(tmp_path, {'pv-u1': inv}, mode='armed')
    rt.tick(clock_())
    rule = rt.rules['ov-inv1']
    dev_cfg, dev_client = rt._targets(rule)[0]
    st = rt.states[('ov-inv1', 'pv-u1')]
    want = {'value': 100}
    st.drift_since = clock_()
    rt._act(rule, dev_cfg, dev_client, st,
            Decision(clock_(), 'idle', 'read-back 80 ≠ want 100, watching', st.state, 0.0, want, 80.0), clock_())
    assert rt.decisions['ov-inv1'][0]['reason'].endswith('watching')
    st.drift_since = None
    rt._act(rule, dev_cfg, dev_client, st,
            Decision(clock_() + 10, 'idle', 'read-back matches', st.state, 0.0, want, 100.0), clock_() + 10)
    assert rt.decisions['ov-inv1'][0]['reason'] == 'read-back matches'
    assert rt.live('ov-inv1')['last']['reason'] == 'read-back matches'      # what the card and MQTT show
    n = len(rt.decisions['ov-inv1'])
    rt._act(rule, dev_cfg, dev_client, st,
            Decision(clock_() + 20, 'idle', 'read-back matches', st.state, 0.0, want, 100.0), clock_() + 20)
    assert len(rt.decisions['ov-inv1']) == n                                # a steady match is not logged again


@needs_tc
def test_a_tie_on_a_min_channel_is_not_called_lower(tmp_path):
    inv = _Inverter(sf=-2)
    cfg, app, client, clock_, rt = _rule_app(tmp_path, {'pv-u1': inv})
    client.delete("/api/rules/ov-inv1")
    base = {'mode': 'armed', 'target': {'device': 'pv-u1', 'command': 'power_limit'}, 'kind': 'condition',
            'when': ALWAYS, 'else': None, 'params': {'revert_s': 0},
            'timing': {'every_s': 2, 'debounce': 1, 'min_interval_s': 0, 'reassert_s': 0}}
    assert client.post("/api/rules", json=dict(base, id='export', then={'params': {'value': 100}})).status_code == 200
    assert client.post("/api/rules", json=dict(base, id='ov', then={'params': {'value': 100}})).status_code == 200
    for _ in range(3):
        rt.tick(clock_())
        clock_.t += 2
    reasons = [d['reason'] for rid in ('export', 'ov') for d in rt.decisions.get(rid, []) if d['action'] == 'yield']
    assert reasons, "one of the two yields on the channel"
    assert all('asks the same value 100' in r and 'lower' not in r for r in reasons)
