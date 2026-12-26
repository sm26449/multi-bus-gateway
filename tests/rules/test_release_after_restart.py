# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""AUD5-R11: a release a unit did not take outlives a restart — and is sent only where the unit still
holds what the rule set, read back after the start."""
import json

import pytest

from multibus.control import rules_runtime as rr
from tests.commands.test_commands_api import _app
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_disarm_never_refused import _driven, ids  # noqa: F401
from tests.rules.test_rules_api import _Clock, _feed, _rt


@pytest.fixture
def restarted(tmp_path, ids):  # noqa: F811
    """`h` left armed while pv-u1 did not answer (it stays at 60 %), then the gateway started again."""
    inv, (cfg, app), client, clock, rt = _driven(tmp_path, ids)
    inv.write_ok = False
    assert client.post("/api/rules/h/mode", json={'mode': 'shadow'}).status_code == 200
    assert rt.wait_released(10) and inv.mem[40232] == 6000
    rt.stop()
    inv.write_ok = True
    n = len(inv.writes)

    def start():
        _cfg, app2, client2 = _app(tmp_path, {'pv-u1': inv})
        ck = _Clock(5000.0)
        return inv, app2, client2, ck, _rt(app2, ck), n
    return start


def _run(app, ck, rt, pct=None, s=rr.RELEASE_RETRY_S + 1):
    """One tick now, one when the release is due — with a reading taken after the start, or none."""
    for _ in range(2):
        if pct is not None:
            _feed(app, ck, 'pv-u1', {'power_limit_pct': pct})
        rt.tick(ck())
        assert rt.wait_released(10)
        ck.t += s


@needs_tc
def test_the_release_goes_out_after_the_restart(restarted, tmp_path):
    inv, app, client, ck, rt, n = restarted()
    _run(app, ck, rt, 60)
    assert inv.mem[40232] == 10000 and len(inv.writes) == n + 1
    _run(app, ck, rt, 100)
    assert len(inv.writes) == n + 1                                  # once
    assert not json.loads((tmp_path / 'rules_state.json').read_text()).get('_releases')


@needs_tc
def test_without_a_reading_nothing_is_sent_and_one_is_asked_for(restarted):
    inv, app, client, ck, rt, n = restarted()
    asked = []
    rt._poll_now = lambda cfg, _client, group: asked.append((cfg.id, group))
    _run(app, ck, rt)
    _run(app, ck, rt)
    assert len(inv.writes) == n and ('pv-u1', 'controls') in asked
    _run(app, ck, rt, 60)
    assert inv.mem[40232] == 10000                                   # it still waits for one


@needs_tc
@pytest.mark.parametrize('pct', [50, 100])
def test_a_value_somebody_set_meanwhile_stays(restarted, pct, tmp_path):
    inv, app, client, ck, rt, n = restarted()
    said = []
    rt._alert = lambda sev, key, msg, **kw: said.append(key)
    _run(app, ck, rt, pct)
    _run(app, ck, rt, 60)                                            # and is not taken up again later
    assert len(inv.writes) == n
    assert ('rule:h:release' in said) is (pct == 50)                 # neither the rule's value nor safe: told
    assert not json.loads((tmp_path / 'rules_state.json').read_text()).get('_releases')


@needs_tc
def test_a_rule_deleted_before_the_restart_still_releases(tmp_path, ids):  # noqa: F811
    inv, (cfg, app), client, clock, rt = _driven(tmp_path, ids)
    inv.write_ok = False
    assert client.delete("/api/rules/h").status_code == 200
    assert rt.wait_released(10) and inv.mem[40232] == 6000
    rt.stop()
    inv.write_ok = True
    _cfg, app2, _client2 = _app(tmp_path, {'pv-u1': inv})
    ck = _Clock(5000.0)
    rt2 = _rt(app2, ck)
    _run(app2, ck, rt2, 60)
    assert inv.mem[40232] == 10000


@needs_tc
def test_an_unreadable_entry_does_not_stop_the_rules(restarted, tmp_path):
    p = tmp_path / 'rules_state.json'
    d = json.loads(p.read_text())
    assert d['_releases']
    d['_releases'] = ['x', {'rule': 'h'}, {**d['_releases'][0], 'device': 'gone'}, {**d['_releases'][0], 'held': None}]
    p.write_text(json.dumps(d))
    inv, app, client, ck, rt, n = restarted()
    assert 'h' in rt.rules and not rt.errors
    _run(app, ck, rt, 60)
    assert len(inv.writes) == n                                      # what it set is not known: nothing is sent
