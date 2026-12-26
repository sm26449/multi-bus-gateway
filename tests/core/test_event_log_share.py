# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""One dead device does not flush the event log (live audit H5)."""
import json

from multibus.core.event_log import EventLog
from multibus.outputs.alerting.link_alerts import LinkAlertTracker


def test_the_same_event_again_is_one_entry_with_a_count(tmp_path):
    p = tmp_path / "e.jsonl"
    log = EventLog(str(p), maxlen=50)
    log.add("info", "mqtt", "connected", "transition", ts=10)
    for i in range(400):
        log.add("error", "em2", f"{i % 7} registers at {i} failed after 3 attempt(s)", "batch_failed", ts=100 + i)
    got = log.recent()
    assert len(got) == 2
    assert got[0]["count"] == 400 and got[0]["first_ts"] == 100 and got[0]["ts"] == 499
    assert "count" not in got[1]
    again = EventLog(str(p), maxlen=50).recent()               # what the file says after a restart
    assert again == got
    assert len(p.read_text().splitlines()) < 110 and json.loads(p.read_text().splitlines()[-1])["count"] == 400


def test_another_message_and_another_outage_are_other_entries(tmp_path):
    log = EventLog(str(tmp_path / "e.jsonl"))
    log.add("warn", "a", "x", "k", ts=1)
    log.add("warn", "a", "y", "k", ts=2)
    log.add("warn", "b", "x", "k", ts=3)
    log.add("error", "a", "1 registers at 5 failed", "batch_failed", ts=4)
    log.add("info", "a", "connected again after 5 min", "transition", ts=5)
    log.add("error", "a", "1 registers at 5 failed", "batch_failed", ts=6)
    assert len(log.recent()) == 6


def test_a_source_holds_no_more_than_its_share(tmp_path):
    log = EventLog(str(tmp_path / "e.jsonl"), maxlen=30)
    for i in range(5):
        log.add("info", "mqtt", f"m{i}", ts=i)
        log.add("info", "em1", f"o{i}", ts=i)
    for i in range(500):
        log.add("error", "em2", f"another {i}", ts=100 + i)
    by = [e["source"] for e in log.recent(100)]
    assert len(by) == 30 and by.count("mqtt") == 5 and by.count("em1") == 5
    for i in range(500):
        log.add("error", "em1", f"another {i}", ts=1000 + i)
    by = [e["source"] for e in log.recent(100)]
    assert by.count("mqtt") == 5 and by.count("em2") >= 10 and by.count("em1") >= 10


def test_the_end_of_an_outage_is_one_line_with_its_length(tmp_path):
    now, fired = [0.0], []
    log = EventLog(str(tmp_path / "e.jsonl"))
    t = LinkAlertTracker(lambda *a, **k: fired.append(a[3]), log, clock=lambda: now[0])

    def look(live, at, why=""):
        now[0] = at
        t.update("dev:em2", "em2", live, "device", True, why=why)
    look(True, 0)
    look(False, 10, "connection refused by h:502")
    look(False, 100, "connection refused by h:502")
    look(True, 11110)
    said = [e["message"] for e in reversed(log.recent())]
    assert said == ["disconnected — connection refused by h:502", "connected again after 3 h 5 min"]
    assert fired[0] == "down — connection refused by h:502"
