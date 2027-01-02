# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The motor's timers when nobody knows how a start or a stop ended: a lost reply (CMD-CHAN-1), a
gateway that restarted (CMD-CHAN-2)."""
import json

import pytest

from multibus.control.arbiter import ChannelState
from tests.commands.test_quick_actions_review import _again
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules_arbiter import _drive_app, _freqs
from tests.rules.test_rules_recheck import _fast  # noqa: F401

URL = '/api/devices/vfd1/commands/run_at'
WORD = 8192


def _post(client, value):
    return client.post(URL, json={'value': value, 'lease_s': 0})


def _loses_the_reply(drive, word):
    """The frame with this command word arrives; its answer does not."""
    real = drive.write

    def write(address, *a, **k):
        got = real(address, *a, **k)
        if address == WORD and drive.mem[WORD] == word:
            drive.last_write_unsure = True
            return False, 'no answer'
        drive.last_write_unsure = False
        return got
    drive.write = write
    return lambda: setattr(drive, 'write', real)


@needs_tc
def test_a_stop_whose_reply_was_lost_still_holds_the_next_start(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert _post(client, 25).status_code == 200
    found = _loses_the_reply(drive, 1)
    r = _post(client, 0)
    assert r.status_code == 502 and r.json()['maybe_applied'] is True
    found()
    r = _post(client, 25)
    assert r.status_code == 409 and 'minimum stop time' in r.json()['reason'], r.text
    assert _post(client, 0).status_code == 200                       # a stop is never held by it
    ck.t += 10
    assert _post(client, 25).status_code == 200
    assert rt._chan_state('vfd1', 'motor').starts_last_h(ck()) == 2


@needs_tc
def test_a_start_whose_reply_was_lost_counts_once(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    found = _loses_the_reply(drive, 6)
    assert _post(client, 25).status_code == 502
    found()
    assert _post(client, 25).status_code == 200                      # asked again: the same start
    assert rt._chan_state('vfd1', 'motor').starts_last_h(ck()) == 1


@needs_tc
def test_a_stop_the_device_refused_changes_nothing(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert _post(client, 25).status_code == 200
    real, drive.write = drive.write, lambda *a, **k: (False, 'exception 4')
    assert _post(client, 0).status_code == 502
    drive.write = real
    ch = rt._chan_state('vfd1', 'motor')
    assert ch.on is True and ch.pending is None and _post(client, 30).status_code == 200
    saved = json.loads((tmp_path / 'rules_state.json').read_text())['_channels']['channels']['vfd1\tmotor']
    assert saved['on'] is True and saved['pending'] is None


@needs_tc
def test_a_restart_right_after_a_stop_still_holds_the_next_start(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert _post(client, 25).status_code == 200 and _post(client, 0).status_code == 200
    app2, client2 = _again(app, drive, rt)                           # no periodic save came in between
    rt2 = app2.state.rules_runtime
    ch = rt2._chan_state('vfd1', 'motor')
    assert ch.on is False and ch.starts_last_h(rt2._mono()) == 1
    n = len(drive.writes)
    r = _post(client2, 25)
    assert r.status_code == 409 and 'minimum stop time' in r.json()['reason'] and len(drive.writes) == n
    was = rt2._mono
    rt2._mono = lambda: was() + 10                                   # and it starts again when its time has passed
    assert _post(client2, 25).status_code == 200 and _freqs(drive)[-1] == 25


@needs_tc
@pytest.mark.parametrize('first, then, held', [(25, 0, True), (None, 25, False)])
def test_a_gateway_that_dies_while_a_write_goes_out_knows_it_does_not_know(tmp_path, first, then, held):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    if first is not None:
        assert _post(client, first).status_code == 200
    real, state, at_frame = drive.write, tmp_path / 'rules_state.json', []

    def write(*a, **k):
        at_frame.append(state.read_text())
        return real(*a, **k)
    drive.write = write
    assert _post(client, then).status_code == 200
    drive.write = real
    state.write_text(at_frame[0])                                    # the disk as the power cut left it
    app2, client2 = _again(app, drive, rt)
    rt2 = app2.state.rules_runtime
    assert rt2._chan_state('vfd1', 'motor').starts_last_h(rt2._mono()) == 1
    assert _post(client2, 25).status_code == (409 if held else 200)


@needs_tc
def test_a_disk_that_takes_nothing_stops_no_stop(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert _post(client, 25).status_code == 200
    (tmp_path / 'rules_state.json.tmp').mkdir()
    assert _post(client, 0).status_code == 200 and _freqs(drive)[-1] == 0


def test_a_stop_that_did_not_arrive_is_taken_back_by_what_the_device_reads():
    ch, cfg = ChannelState(), {'min_on_s': 60, 'min_off_s': 30}
    ch.note(True, 100)
    ch.note_unsure(False, 200)
    assert 'minimum stop time' in ch.hold(cfg, True, 210) and ch.hold(cfg, False, 210) is None
    ch.note_unsure(False, 220)
    assert ch.off_since == 220
    assert ch.found_running() is True and ch.on_since == 100 and ch.starts_last_h(230) == 1


def test_a_write_under_way_travels_to_the_partner_as_unsure():
    ch = ChannelState()
    ch.note(True, 100)
    ch.pending = False
    c = ChannelState.from_mirror(ch.export_mirror(200), 1200)
    assert (c.on, c.off_since, c.by_itself, c.pending) == (False, 1200, True, None)
    old = {k: v for k, v in ch.export_mirror(200).items() if k != 'pending'}
    assert ChannelState.from_mirror(old, 1200).on is True            # written by an older version


# ── RSTATE-COPY-1: a state file that cannot be read ──────────────────────────

MAIN, COPY = 'rules_state.json', 'rules_state.bak.json'


def _stopped(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert _post(client, 25).status_code == 200 and _post(client, 0).status_code == 200
    assert (tmp_path / MAIN).read_text() == (tmp_path / COPY).read_text()
    assert (tmp_path / COPY).stat().st_mode & 0o777 == 0o600
    return app, drive, rt


@needs_tc
@pytest.mark.parametrize('how', ['{"cut', '[]', '{"_channels": {"channels": {"vfd1\\tmotor": 3}}}', None])
def test_a_damaged_state_is_taken_from_its_second_copy(tmp_path, how):
    app, drive, rt = _stopped(tmp_path)
    (tmp_path / MAIN).unlink() if how is None else (tmp_path / MAIN).write_text(how)
    app2, client2 = _again(app, drive, rt)
    rt2 = app2.state.rules_runtime
    ch = rt2._chan_state('vfd1', 'motor')
    assert ch.on is False and ch.starts_last_h(rt2._mono()) == 1
    assert _post(client2, 25).status_code == 409


@needs_tc
def test_with_neither_copy_a_start_waits_from_the_start_of_the_process(tmp_path):
    app, drive, rt = _stopped(tmp_path)
    (tmp_path / MAIN).write_text('{"cut')
    (tmp_path / COPY).write_text('')
    app2, client2 = _again(app, drive, rt)
    rt2 = app2.state.rules_runtime
    r = _post(client2, 25)
    assert r.status_code == 409 and 'minimum stop time' in r.json()['reason'], r.text
    assert _post(client2, 0).status_code == 200                      # a stop never waits
    was = rt2._mono
    rt2._mono = lambda: was() + 10
    assert _post(client2, 25).status_code == 200


@needs_tc
def test_a_new_installation_waits_for_nothing(tmp_path):
    app, client, rt, drive, ck = _drive_app(tmp_path)
    assert not (tmp_path / COPY).exists() and _post(client, 25).status_code == 200


def test_a_motor_found_running_has_no_stop_to_wait_for():
    ch = ChannelState()
    ch.off_since = 100
    assert ch.reconcile(True, 105) is True
    assert ch.off_since is None and ch.on_since == 105
