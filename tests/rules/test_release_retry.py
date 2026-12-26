# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A unit that did not take its safe values is asked again until it does — unless it is somebody
else's by then."""
import pytest

from multibus.control import rules_runtime as rr
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_disarm_never_refused import H, _driven, ids  # noqa: F401


@pytest.fixture
def left(tmp_path, ids):  # noqa: F811
    """`h` put in shadow while pv-u1 does not answer: it stays at 60 %."""
    inv, (cfg, app), client, clock, rt = _driven(tmp_path, ids)
    inv.write_ok = False
    assert client.post("/api/rules/h/mode", json={'mode': 'shadow'}).status_code == 200
    assert rt.wait_released(10) and inv.mem[40232] == 6000
    assert [a[1] for a in rt.alerts] == ['rule:h:release:pv-u1']
    return inv, app, client, clock, rt


def _later(clock, rt, s=rr.RELEASE_RETRY_S + 1):
    clock.t += s
    rt.tick(clock())
    assert rt.wait_released(10)


@needs_tc
def test_it_is_sent_again_until_it_is_taken(left):
    inv, app, client, clock, rt = left
    _later(clock, rt)
    n = len(inv.writes)
    _later(clock, rt, 2)
    assert len(inv.writes) == n                                    # not at every look
    inv.write_ok = True
    _later(clock, rt)
    assert inv.mem[40232] == 10000 and len(rt.alerts) == 1         # said once
    n = len(inv.writes)
    _later(clock, rt)
    assert len(inv.writes) == n


@needs_tc
def test_not_over_a_value_somebody_set_since(left):
    inv, app, client, clock, rt = left
    inv.write_ok = True
    r = client.post("/api/devices/pv-u1/commands/power_limit", json={'value': 50})
    assert r.status_code == 200, r.text
    _later(clock, rt)
    _later(clock, rt)
    assert inv.mem[40232] == 5000


@needs_tc
def test_it_goes_on_when_the_rule_is_armed_on_another_unit(left):
    inv, app, client, clock, rt = left
    r = client.put("/api/rules/h", json={**H, 'target': {'device': 'pv-u2', 'command': 'power_limit'}})
    assert r.status_code == 200, r.text
    inv.write_ok = True
    _later(clock, rt)
    assert inv.mem[40232] == 10000


@needs_tc
def test_a_device_that_refuses_for_now_is_asked_again(left, monkeypatch):
    inv, app, client, clock, rt = left
    real, said = rt._run_command, []
    monkeypatch.setattr(rt, '_run_command', lambda *a, **k: said.append(1) or (
        409, {'status': 'rejected', 'command': 'power_limit', 'reason': 'the source has sent nothing lately'}))
    _later(clock, rt)
    assert said
    monkeypatch.setattr(rt, '_run_command', real)
    inv.write_ok = True
    _later(clock, rt)
    assert inv.mem[40232] == 10000


@needs_tc
def test_a_gateway_that_became_the_standby_leaves_it_to_its_partner(left, monkeypatch):
    inv, app, client, clock, rt = left
    inv.write_ok = True
    with monkeypatch.context() as m:
        m.setattr(rr.gateway_role, 'wire_allowed', lambda: False)
        rt._retry_releases()
    _later(clock, rt)
    assert inv.mem[40232] == 6000
