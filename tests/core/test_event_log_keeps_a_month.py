# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The event log holds at least 30 days at a normal rate, within a size, and stays quick."""
import json
import time

from multibus.core.event_log import EventLog
from tests.devices.test_devices_api import needs_tc

DAY = 86400.0


def _write_month(path, per_day=900, days=31):
    start = time.time() - days * DAY
    with open(path, "w", encoding="utf-8") as f:
        for i in range(per_day * days):
            f.write(json.dumps({"ts": round(start + i * DAY / per_day, 1), "level": "info", "source": f"device {i % 13}",
                                "message": f"realtime: sweep took {i / 100} s, interval is 2 s", "kind": "overrun"}) + "\n")
    return start


def test_a_month_is_kept_and_survives_a_restart(tmp_path):
    p = tmp_path / "events.jsonl"
    start = _write_month(p)
    t0 = time.monotonic()
    log = EventLog(str(p))
    assert time.monotonic() - t0 < 10                              # a start does not wait for it
    log.add("info", "gateway", "started")
    for held in (log, EventLog(str(p))):
        got = held.recent(10 ** 6)
        assert len(got) == 900 * 31 + 1 and got[-1]["ts"] - start < 1
    t0 = time.monotonic()
    for _ in range(20):
        log.recent(300)
    assert (time.monotonic() - t0) / 20 < 0.25


def test_the_size_is_bounded_whatever_is_written(tmp_path):
    p = tmp_path / "events.jsonl"
    log = EventLog(str(p), max_bytes=200_000)
    for i in range(1500):
        log.add("error", "s", f"{i} " + "x" * 5000)
        if i % 50 == 0:
            assert p.stat().st_size < 300_000
    assert sum(len(json.dumps(e)) for e in log.recent(10 ** 6)) < 220_000
    assert log.recent(1)[0]["message"].startswith("1499 ")
    assert EventLog(str(p), max_bytes=200_000).recent(1)[0]["message"].startswith("1499 ")


def test_an_event_of_every_day_is_an_entry_of_every_day(tmp_path):
    """One entry with a count would say only the first and the last of thirty days."""
    log = EventLog(str(tmp_path / "e.jsonl"))
    for hour in range(0, 72, 6):
        log.add("info", "rule:x", "on", ts=1_000_000 + hour * 3600)
    got = log.recent()
    assert [e["count"] for e in got] == [4, 4, 4]
    assert EventLog(str(tmp_path / "e.jsonl")).recent() == got


def test_an_outage_of_days_is_still_one_entry(tmp_path):
    log = EventLog(str(tmp_path / "e.jsonl"))
    for hour in range(0, 72, 6):
        log.add("error", "em2", f"register {hour} failed", "batch_failed", ts=1_000_000 + hour * 3600)
    assert [e["count"] for e in log.recent()] == [12]


def test_two_events_of_one_moment_stay_two_after_a_restart(tmp_path):
    p = tmp_path / "e.jsonl"
    log = EventLog(str(p))
    log.add("info", "u1", "slow: every 120 s", "poll_started", ts=10)
    log.add("info", "u1", "normal: every 60 s", "poll_started", ts=10)
    log.add("info", "u1", "slow: every 120 s", "poll_started", ts=20)
    assert len(log.recent()) == 2 and EventLog(str(p)).recent() == log.recent()


@needs_tc
def test_the_api_pages_back_through_the_month(tmp_path):
    from tests.endpoints.test_endpoints import make_app
    _cfg, tc = make_app(tmp_path)
    log = tc.app.state.event_log
    for i in range(700):
        log.add("info", "s", f"e{i}", ts=1000 + i)
    first = tc.get("/api/events?limit=300").json()["events"]
    assert len(first) == 300 and first[0]["ts"] >= first[-1]["ts"]
    seen, page = {e["message"] for e in first}, first
    while True:
        page = tc.get(f"/api/events?limit=300&before={page[-1]['ts']}").json()["events"]
        if {e["message"] for e in page} <= seen:
            break
        seen |= {e["message"] for e in page}
    assert {f"e{i}" for i in range(700)} <= seen
