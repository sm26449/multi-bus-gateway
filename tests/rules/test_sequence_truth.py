# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What a sequence believes, and what it leaves behind: an old value is not a yes, a paused rule has
its device back, a run cut short by a restart is closed and said."""
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from multibus.sequences import parse_sequence, validate_sequence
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


# ── the audit of 2027-01-01: C09, C10, P10, P11 ──────────────────────────────

LAST = {**START, 'steps': [START['steps'][2]], 'on_abort': START['on_abort'][:1], 'max_duration_s': 5}


@pytest.mark.parametrize('what, status', [('cancel', 'cancelled'), ('late', 'aborted')])
def test_a_cancel_or_the_end_of_the_time_during_the_last_command_still_undoes(what, status):
    """C09: it was accepted, the run said 'done' and the motor went on."""
    plant = _Plant()
    r = _runner(plant)
    real, said = plant.run_command, []

    def send(*a, **kw):
        out = real(*a, **kw)
        if len(plant.writes) == 1:
            if what == 'cancel':
                said.append(r.cancel('start-pool', who='me'))
            else:
                plant.t += 10
        return out
    r._run_command = send
    _code, run = r.start(parse_sequence(LAST), {}, who='ops', via='api', wait=True)
    assert run['status'] == status and said == ([True] if what == 'cancel' else [])
    assert _cmds(plant) == [('vfd1', 'run_at', 30), ('vfd1', 'run_at', 0)]


def test_a_cancel_after_the_last_step_says_there_is_nothing_to_cancel():
    plant = _Plant()
    said = []
    r = _runner(plant, lift_pauses=lambda via: said.append(r.cancel('start-pool', who='me')))
    _code, run = r.start(parse_sequence(LAST), {}, who='ops', via='api', wait=True)
    assert run['status'] == 'done' and said == [False]


def test_two_starts_at_once_are_one_run():
    """C10: both asked "is it free?", both heard yes, both wrote."""
    plant = _Plant()
    r = _runner(plant)
    asked, gate = r.busy_with, threading.Event()

    def slow(seq):
        why = asked(seq)
        gate.wait(0.3)                                            # the other start comes now
        return why
    r.busy_with = slow
    hold, real = threading.Event(), plant.run_command

    def send(*a, **kw):
        hold.wait(1.0)
        return real(*a, **kw)
    r._run_command = send
    other = parse_sequence({**LAST, 'id': 'other'})
    with ThreadPoolExecutor(2) as pool:
        got = [pool.submit(r.start, s, {'speed': v}, who='ops', via='api', wait=True) for s, v in ((parse_sequence(LAST), 20), (other, 40))]
        codes = sorted(f.result()[0] for f in got)
    assert codes == [202, 409] and len(_cmds(plant)) == 1


def _no_answer(plant, name='open', status='unverified'):
    real = plant.run_command

    def send(device, cmd, params, **kw):
        code, res = real(device, cmd, params, **kw)
        return (code, {'status': status, 'reason': 'no read-back arrived'}) if cmd == name else (code, {**res, 'after': {'x': 1}})
    plant.run_command = send
    return plant


def _without_wait(**step):
    return {**START, 'steps': [{**START['steps'][0], **step}, *START['steps'][2:]]}


def _run(plant, raw):
    return _runner(plant).start(parse_sequence(raw), {}, who='ops', via='api', wait=True)[1]


def test_nothing_runs_on_a_command_that_nobody_confirmed():
    """P10: the pump started after a valve that never answered, and the run ended green."""
    plant = _no_answer(_Plant(valve_opens=False))
    run = _run(plant, _without_wait())
    assert run['status'] == 'aborted' and 'step 2 was not run' in run['reason'] and 'valve1 open' in run['reason']
    assert ('vfd1', 'run_at', 30) not in _cmds(plant) and _cmds(plant)[-1] == ('valve1', 'close', None)
    assert run['steps'][0]['ok'] is False


def test_a_condition_on_that_device_confirms_it():
    run = _run(_no_answer(_Plant()), START)                       # the same valve, seen open by its own wait
    assert run['status'] == 'done' and run['warnings'] and 'unverified' in run['warnings'][0]
    other = {**START, 'steps': [START['steps'][0], {'check': 'vfd1.output_current < 99'}, *START['steps'][2:]]}
    assert _run(_no_answer(_Plant()), other)['status'] == 'aborted'          # another device says nothing about the valve


def test_a_step_may_say_that_it_goes_on_unconfirmed_and_the_run_says_it_did():
    raw = _without_wait(unverified='continue')
    assert validate_sequence(raw, devices=lambda d: ['open', 'close', 'run_at']) == []
    run = _run(_no_answer(_Plant()), raw)
    assert run['status'] == 'done' and 'unverified' in run['warnings'][0]
    bad = validate_sequence(_without_wait(unverified='maybe'), devices=lambda d: ['open', 'close', 'run_at'])
    assert bad and 'steps[0].unverified' in bad[0]


def test_a_command_that_has_no_read_back_runs_and_says_so():
    plant = _Plant()                                              # its answers carry no 'after'
    run = _run(plant, _without_wait())
    assert run['status'] == 'done' and ('vfd1', 'run_at', 30) in _cmds(plant)
    assert 'it has no read-back' in run['warnings'][0] and 'it has no read-back' in run['steps'][0]['detail']


def test_a_wait_that_ran_out_is_not_noted_as_passed():
    """P11."""
    raw = {**START, 'steps': [START['steps'][0], {**START['steps'][1], 'else': 'continue'}, *START['steps'][2:]]}
    run = _run(_Plant(valve_opens=False), raw)
    step = run['steps'][1]
    assert run['status'] == 'done' and step['what'] == 'wait_until' and step['ok'] is False
    assert 'not true after 30 s' in step['detail'] and any('not true after 30 s' in w for w in run['warnings'])
    plant = _no_answer(_Plant(valve_opens=False))                 # and it confirms nothing
    assert _run(plant, raw)['status'] == 'aborted' and ('vfd1', 'run_at', 30) not in _cmds(plant)
