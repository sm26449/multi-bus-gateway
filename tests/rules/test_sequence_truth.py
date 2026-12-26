# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What a sequence believes, and what it leaves behind: an old value is not a yes, a paused rule has
its device back, a run cut short by a restart is closed and said."""
import json

import pytest

from multibus.sequences import parse_sequence
from tests.rules.test_sequences import START, _cmds, _Plant, _runner


class _Old(_Plant):
    """The valve's position was read long ago."""

    def resolver(self, _store):
        get = super().resolver(_store)

        def resolve(name):
            return get(name)
        resolve.is_stale = lambda name: name == 'valve1.position'
        return resolve


def test_a_condition_on_a_value_no_longer_read_is_not_true():
    plant = _Old()
    r = _runner(plant)
    r.start(parse_sequence(START), {}, who='ops', via='api', wait=True)
    run = r.view('start-pool')['last'][0]
    assert run['status'] == 'aborted' and 'not true after 30' in run['reason']
    assert ('vfd1', 'run_at', 30) not in _cmds(plant)


@pytest.mark.parametrize('current, status', [(1.2, 'done'), (0.1, 'aborted')])
def test_the_pauses_are_lifted_before_the_sequence_can_run_again(current, status):
    lifted = []
    r = _runner(_Plant(current=current), lift_pauses=lambda via: lifted.append((via, bool(r.view('start-pool')['running']))))
    r.start(parse_sequence(START), {}, who='ops', via='api', wait=True)
    assert r.view('start-pool')['last'][0]['status'] == status
    assert lifted == [('sequence:start-pool', True)]


def test_a_dry_run_lifts_nothing():
    lifted = []
    _runner(_Plant(), lift_pauses=lifted.append).start(parse_sequence(START), {}, who='ops', via='api', dry_run=True)
    assert lifted == []


def test_a_run_a_restart_cut_short_is_closed_and_writes_nothing(tmp_path):
    path, lifted, alerts = tmp_path / 'sequences_running.json', [], []

    class Dies(_Plant):
        left = None

        def run_command(self, device, name, params, **kw):
            if name == 'run_at' and self.left is None:
                self.left = path.read_text()                      # what a killed process leaves on disk
            return super().run_command(device, name, params, **kw)
    plant = Dies()
    first = _runner(plant, state_path=path)
    first.start(parse_sequence(START), {}, who='ops', via='api', wait=True)
    after = _runner(_Plant(), state_path=tmp_path / 'sequences_running.json')
    assert after.recover() == []                                  # it ended: nothing is left
    path.write_text(plant.left)
    new = _Plant()

    class Alerts:
        def fire(self, sev, key, *a, **k):
            alerts.append(key)
    r = _runner(new, state_path=path, lift_pauses=lifted.append, alert_mgr=Alerts())
    assert r.recover() == ['start-pool']
    run = r.view('start-pool')['last'][0]
    assert run['status'] == 'aborted' and run['reason'] and not r.view('start-pool')['running']
    assert new.writes == [] and lifted == ['sequence:start-pool'] and alerts
    assert json.loads(path.read_text() if path.exists() else '{}') in ({}, [], {'running': {}})
    assert _runner(_Plant(), state_path=path).recover() == []     # said once
