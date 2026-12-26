# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0078 / HIST-AVG-1: the mean is over time, not over points."""
import random

from multibus.core.history_windows import hold_for, silences, windows


def test_a_long_rest_weighs_as_long_as_it_lasted():
    pts = [(0, 0.0)] + [(3000 + i * 5, 600.0) for i in range(120)]      # 50 min at 0 W, 10 at 600
    got = windows(pts, 0, 3600, 3600, 7200)[0]
    assert round(got.mean, 6) == 100.0 and (got.low, got.high, got.last) == (0.0, 600.0, 600.0)
    assert got.secs == 3600


def test_a_steady_value_has_every_window_and_one_from_before_the_start_counts():
    got = windows([(-200, 7.0), (400, 7.0), (1000, 7.0)], 0, 1200, 300, 900)
    assert sorted(got) == [0, 300, 600, 900] and all(w == (7.0, 7.0, 7.0, 7.0, 300) for w in got.values())


def test_silence_is_not_the_last_value_for_ever():
    got = windows([(0, 5.0), (7200, 9.0)], 0, 7500, 300, 900)
    assert sorted(got) == [0, 300, 600, 7200]
    assert windows([(0, 5.0)], 0, 3600, 3600, 900)[0].secs == 900


def test_a_point_on_the_edge_belongs_to_the_window_it_opens():
    got = windows([(0, 1.0), (300, 2.0)], 0, 600, 300, 900)
    assert got[0][:4] == (1.0, 1.0, 1.0, 1.0) and got[300][:4] == (2.0, 2.0, 2.0, 2.0)


def test_two_points_at_one_moment_count_the_later():
    assert windows([(0, 1.0), (0, 3.0)], 0, 300, 300, 900)[0] == (3.0, 3.0, 3.0, 3.0, 300)


def test_against_a_second_by_second_walk():
    rnd = random.Random(7)
    for _ in range(20):
        times = sorted(rnd.sample(range(-900, 3600), 25))
        pts = [(t, float(rnd.randint(-50, 9000))) for t in times]
        got = windows(pts, 0, 3600, 300, 700)
        for w in range(0, 3600, 300):
            seen = []
            for s in range(w, w + 300):
                was = [p for p in pts if p[0] <= s]
                if was and s - was[-1][0] < 700:
                    seen.append(was[-1][1])
            if not seen:
                assert w not in got
                continue
            assert abs(got[w].mean - sum(seen) / len(seen)) < 1e-6
            assert (got[w].low, got[w].high, got[w].last, got[w].secs) == (min(seen), max(seen), seen[-1], len(seen))


def test_the_hold_follows_the_heartbeat():
    assert [hold_for(s, 5) for s in (0, 60, 600, 86400)] == [900, 900, 1260, 172860]
    assert hold_for(0, 3600, 5) == 7260


def test_not_known_from_here_on():
    assert windows([(0, 4.0), (100, None)], 0, 300, 300, 900)[0] == (4.0, 4.0, 4.0, 4.0, 100)
    assert silences([0, 10, 2000, 2010], 900) == [910]
