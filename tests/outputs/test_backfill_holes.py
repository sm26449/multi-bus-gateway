# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A2-38 (ADR-0060): the backfill tried the EARLIEST interior hole on every run.
When the meter had no recording for it (2026-11-28 13:19–13:30) it wrote only the
pad points, the hole stayed, and the next run picked it again — 263 times, never
reaching a later hole, seven requests to the meter each time. Now every hole is
seen, a hole tried is remembered, and a run heals a bounded number."""
import json
import time

from multibus.vendors import backfill


def _setup(monkeypatch, tmp_path, holes, inside):
    """``inside[i]``: how many points the meter has strictly inside hole i."""
    monkeypatch.setattr(backfill, "INFLUX_TOKEN", "tok")
    monkeypatch.setattr(backfill, "STATE_PATH", str(tmp_path / "backfill_state.json"))
    now = time.time()
    monkeypatch.setattr(backfill, "influx_latest_voltage_utc", lambda: now - 5)
    monkeypatch.setattr(backfill, "influx_interior_gaps_utc", lambda m: list(holes))
    calls = []

    def times(s, e, dry, verbose, missing=None):
        calls.append((s, e))
        for i, (hs, he) in enumerate(holes):
            if s == hs - 120 and e == he + 120:
                assert missing == (hs, he)
                return [hs + 1 + k for k in range(inside[i])]
        return []
    monkeypatch.setattr(backfill, "backfill_times", times)
    return now, calls


def test_an_unhealable_hole_is_tried_once_and_a_later_hole_is_reached(monkeypatch, tmp_path, capsys):
    now = time.time()
    holes = [(now - 7200, now - 6600), (now - 3600, now - 3000)]
    _now, calls = _setup(monkeypatch, tmp_path, holes, inside=[0, 9])
    assert backfill.main([]) == 0
    assert calls == [(holes[0][0] - 120, holes[0][1] + 120), (holes[1][0] - 120, holes[1][1] + 120)]
    assert "no recording" in capsys.readouterr().out
    calls.clear()
    assert backfill.main([]) == 0          # the hole is still in Influx: not tried again
    assert calls == []


def test_a_run_heals_at_most_a_few_holes(monkeypatch, tmp_path):
    now = time.time()
    holes = [(now - 40000 + i * 3600, now - 39400 + i * 3600) for i in range(5)]
    _now, calls = _setup(monkeypatch, tmp_path, holes, inside=[0] * 5)
    backfill.main([])
    assert len(calls) == backfill.MAX_HOLES_PER_RUN
    calls.clear()
    backfill.main([])
    assert len(calls) == 5 - backfill.MAX_HOLES_PER_RUN


def test_a_dry_run_remembers_nothing(monkeypatch, tmp_path):
    now = time.time()
    holes = [(now - 7200, now - 6600)]
    _now, calls = _setup(monkeypatch, tmp_path, holes, inside=[0])
    backfill.main(["--dry-run"])
    backfill.main(["--dry-run"])
    assert len(calls) == 2
    assert not (tmp_path / "backfill_state.json").exists()


def test_old_entries_leave_the_state(monkeypatch, tmp_path):
    now = time.time()
    old = now - (backfill.MAX_LOOKBACK_H + 2) * 3600
    (tmp_path / "backfill_state.json").write_text(json.dumps(
        {"tried": {backfill.hole_key((old, old + 600)): {"inside": 0, "ts": old}}}))
    holes = [(now - 7200, now - 6600)]
    _setup(monkeypatch, tmp_path, holes, inside=[3])
    backfill.main([])
    tried = json.loads((tmp_path / "backfill_state.json").read_text())["tried"]
    assert list(tried) == [backfill.hole_key(holes[0])]


def test_backfill_still_returns_the_number_written(monkeypatch):
    monkeypatch.setattr(backfill, "backfill_times", lambda s, e, d, v, missing=None: [1.0, 2.0, 3.0])
    assert backfill.backfill(0.0, 10.0, False, False) == 3


def test_the_single_hole_helper_answers_the_first(monkeypatch):
    monkeypatch.setattr(backfill, "influx_interior_gaps_utc", lambda m: [(1.0, 2.0), (3.0, 4.0)])
    assert backfill.influx_interior_gap_utc(180) == (1.0, 2.0)
    monkeypatch.setattr(backfill, "influx_interior_gaps_utc", lambda m: [])
    assert backfill.influx_interior_gap_utc(180) is None


def test_a_hole_clipped_at_the_look_back_edge_keeps_its_key():
    assert backfill.hole_key((1000.0, 7200.0)) == backfill.hole_key((1060.0, 7230.0))


def test_a_failed_heal_is_not_remembered(monkeypatch, tmp_path):
    now = time.time()
    holes = [(now - 7200, now - 6600)]
    _now, calls = _setup(monkeypatch, tmp_path, holes, inside=[0])

    def boom(*a, **k):
        calls.append(a)
        raise OSError("meter unreachable")
    monkeypatch.setattr(backfill, "backfill_times", boom)
    assert backfill.main([]) == 0
    assert backfill.main([]) == 0
    assert len(calls) == 2                      # tried again: nothing was learned


def test_a_damaged_state_entry_is_dropped_not_fatal(monkeypatch, tmp_path):
    now = time.time()
    (tmp_path / "backfill_state.json").write_text(json.dumps(
        {"tried": {"x": {"end": "garbage"}, "y": "not a dict"}}))
    holes = [(now - 7200, now - 6600)]
    _now, calls = _setup(monkeypatch, tmp_path, holes, inside=[0])
    assert backfill.main([]) == 0
    assert len(calls) == 1
    tried = json.loads((tmp_path / "backfill_state.json").read_text())["tried"]
    assert list(tried) == [backfill.hole_key(holes[0])]


def test_a_hole_ends_where_the_first_bucket_with_data_starts(monkeypatch):
    """The first non-empty bucket is stamped by its window END; the meter's first
    real point after the hole must not count as "inside" it."""
    from datetime import datetime, timezone
    from types import SimpleNamespace

    every = max(60, int(backfill.MIN_GAP_SEC // 3))
    base = 1_800_000_000 - 1_800_000_000 % every
    counts = [5, 5, 0, 0, 0, 0, 5, 5]

    def rec(i, v):
        ts = datetime.fromtimestamp(base + i * every, timezone.utc)
        return SimpleNamespace(get_time=lambda ts=ts: ts, get_value=lambda v=v: v)

    class Client:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def query_api(self):
            return SimpleNamespace(query=lambda flux: [SimpleNamespace(
                records=[rec(i, v) for i, v in enumerate(counts)])])
    import influxdb_client
    monkeypatch.setattr(influxdb_client, "InfluxDBClient", Client)
    monkeypatch.setattr(backfill, "_ref_name", lambda: "u")
    holes = backfill.influx_interior_gaps_utc(backfill.MIN_GAP_SEC)
    assert holes == [(base + 1 * every, base + 5 * every)]
