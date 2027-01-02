# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""RP-1: a device that stopped by itself is stopped for its channel too: the start that follows waits for
the minimum stop time and counts as a start. Only a stop is learnt, and only from readings taken after
the channel's last write."""
import json

import pytest

from multibus.control.arbiter import ChannelState
from tests.endpoints.test_endpoints import needs_tc
from tests.rules.test_rules_arbiter import ALWAYS, _drive_app, _rule


@pytest.fixture(autouse=True)
def _utc():
    from multibus import clock
    clock.set_timezone('UTC')
    yield
    clock.set_now(None)


def _running(tmp_path, command, value, regs, pace, **timing):
    """An armed rule that started the drive at t0; `regs` is what the drive reads back."""
    app, client, rt, drive, ck = _drive_app(tmp_path)
    r = client.put("/api/devices/vfd1/channels/motor", json=pace)
    assert r.status_code == 200, r.text
    base = {'every_s': 2, 'debounce': 1, 'min_interval_s': 0, 'reassert_s': 10}
    r = client.post("/api/rules", json=_rule('r', 'schedule', ALWAYS, value, timing={**base, **timing},
                                             target={'device': 'vfd1', 'command': command}))
    assert r.status_code == 200, r.text
    read = {}
    rt._read_back = lambda cfg, reg: (regs.get(reg), ck.t - read['at'], 60.0) if read else (None, None, None)
    rt.tick(ck())
    assert rt._chan_state('vfd1', 'motor').on is True

    def go(s, fresh=True):
        ck.t += s
        if fresh:
            read['at'] = ck.t - 0.5
        return rt.tick(ck())[0]
    return rt, drive, go, rt._chan_state('vfd1', 'motor')


RUN = ('run', 1, {'command_word': 6.0})
RUN_AT = ('run_at', 30, {'frequency_command': 30.0, 'command_word': 6.0})


@needs_tc
@pytest.mark.parametrize('command, value, regs', [RUN, RUN_AT])
def test_the_start_after_a_stop_by_itself_waits_and_counts(tmp_path, command, value, regs):
    live = dict(regs)
    rt, drive, go, ch = _running(tmp_path, command, value, live, {'min_off_s': 60, 'max_starts_per_h': 30})
    go(5)
    n = len(drive.writes)
    live['command_word'] = 1.0                                       # stopped from its own keypad
    for _ in range(6):
        d = go(5)
    assert ch.on is False
    assert len(drive.writes) == n and 'minimum stop time' in d['reason'], d
    for _ in range(8):
        go(5)
    assert len(drive.writes) > n and ch.on is True
    assert ch.starts_last_h(rt._mono()) == 2                         # the second start is a start


@needs_tc
def test_a_stop_that_was_only_read_is_on_disk_at_once(tmp_path):
    """Not at the next save a minute later: a restart in between would start the motor again at once."""
    live = dict(RUN[2])
    rt, drive, go, ch = _running(tmp_path, 'run', 1, live, {'min_off_s': 60, 'max_starts_per_h': 30})
    go(5)
    live['command_word'] = 1.0

    def saved():
        return json.loads((tmp_path / 'rules_state.json').read_text())['_channels']['channels']['vfd1\tmotor']['on']
    assert saved() is True
    for _ in range(4):
        go(2.5)
    assert ch.on is False and saved() is False


@needs_tc
def test_starts_after_stops_by_itself_are_limited(tmp_path):
    rt, drive, go, ch = _running(tmp_path, *RUN, {'min_off_s': 0, 'max_starts_per_h': 2})
    rt._read_back = (lambda old: lambda cfg, reg: (1.0, *old(cfg, reg)[1:]))(rt._read_back)
    d = None
    for _ in range(30):
        d = go(5)                                                    # it never stays on
    assert ch.starts_last_h(rt._mono()) == 2 and 'starts in the last hour' in d['reason'], d


@needs_tc
def test_one_reading_or_one_from_before_the_write_teaches_nothing(tmp_path):
    rt, drive, go, ch = _running(tmp_path, *RUN, {'min_off_s': 60, 'max_starts_per_h': 30}, reassert_s=0)
    old = rt._read_back
    rt._read_back = lambda cfg, reg: (1.0, *old(cfg, reg)[1:])
    go(5)
    go(2, fresh=False)                                               # the same reading again
    assert ch.on is True
    ch.note(True, rt._mono())                                        # somebody writes: it is older than that
    go(2, fresh=False)
    go(2, fresh=False)
    assert ch.on is True
    go(5)
    go(5)
    assert ch.on is False


@needs_tc
def test_a_drive_that_reads_on_again_has_run_all_along(tmp_path):
    live = dict(RUN[2])
    rt, drive, go, ch = _running(tmp_path, 'run', 1, live, {'min_off_s': 600, 'max_starts_per_h': 30})
    since = ch.on_since
    go(5)
    live['command_word'] = 1.0                                       # a false reading, or a wall switch
    go(5)
    go(5)
    assert ch.on is False
    live['command_word'] = 6.0
    go(5)
    assert ch.on is False                                            # one reading is none
    go(5)
    assert ch.on is True and ch.on_since == since and ch.starts_last_h(rt._mono()) == 1


def test_a_stop_written_after_one_that_was_read_back_starts_the_rest_again():
    ch = ChannelState()
    ch.note(True, 100)
    ch.found_stopped(150)
    ch.note(False, 700)                                              # it had run again, unseen
    assert ch.off_since == 700 and 'minimum stop time' in ch.hold({'min_off_s': 600}, True, 1000)
    ch.note(False, 900)
    assert ch.off_since == 700                                       # a repeated stop does not


def test_what_was_read_back_travels_with_the_channel():
    ch = ChannelState()
    ch.note(True, 100)
    ch.found_stopped(150)
    c = ChannelState.from_mirror(ch.export_mirror(200), 1200)
    assert c.found_running() is True and c.on is True and c.on_since == 1100
    old = {k: v for k, v in ch.export_mirror(200).items() if k not in ('by_itself', 'ran_since')}
    assert ChannelState.from_mirror(old, 200).found_running() is False      # written by an older version


def test_only_a_known_running_channel_is_found_stopped():
    ch = ChannelState()
    assert ch.found_stopped(10) is False and ch.on is None
    ch.note(True, 100)
    assert ch.found_stopped(150) is True
    assert (ch.on, ch.on_since, ch.off_since, ch.last_write, len(ch.starts)) == (False, None, 150, 100, 1)
    assert ch.found_stopped(160) is False and ch.off_since == 150
    assert ch.hold({'min_on_s': 600, 'min_off_s': 60}, False, 160) is None
    assert 'minimum stop time' in ch.hold({'min_off_s': 60}, True, 160)
