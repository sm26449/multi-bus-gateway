# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0053 D6: the episode ledger is the Klopot outbox — ordered ops per episode, every op
retried until it succeeds or cannot, two-level backoff, durable across a restart."""
import json
import os
import stat

import pytest

from multibus.outputs.alerting.episodes import REPEAT_S, EpisodeLedger, EpisodeSender

CTX = {"message": "down — not responding", "severity": "warning"}
OK_CTX = {"message": "recovered — connected", "severity": "info"}


def _open(led, key="mbg:s:dev:a", episode="dev:a"):
    return led.note_open(key, episode=episode, type="mbg_device", resolved_type="mbg_device_ok",
                         context=CTX)


class FakeKlopot:
    """``post(entry, op)`` like the client: a scripted answer per call, every call recorded."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, entry, op):
        self.calls.append((entry["key"], op["kind"]))
        a = self.answers.pop(0) if self.answers else "ok"
        if a == "ok":
            return {"ok": True, "status_code": 202, "transport": False}
        if a in ("sent", "partial", "pending", "suppressed", "failed"):    # Klopot's own status
            return {"ok": True, "status_code": 202, "transport": False, "status": a}
        if a == "transport":
            return {"ok": False, "status_code": None, "transport": True, "error": "timed out"}
        return {"ok": False, "status_code": int(a), "transport": False, "error": f"HTTP {a}"}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


# ── the ledger alone ─────────────────────────────────────────────────────────
def test_open_then_reopen_is_owned_not_a_second_op():
    led = EpisodeLedger()
    assert _open(led) == "new"
    assert _open(led) == "owned"
    assert [op["kind"] for op in led.entry("mbg:s:dev:a")["ops"]] == ["open"]


def test_a_resolve_needs_an_open_episode_and_happens_once():
    led = EpisodeLedger()
    assert led.note_resolve("mbg:s:dev:a", OK_CTX) is False          # nothing opened
    _open(led)
    led.op_done("mbg:s:dev:a", led.entry("mbg:s:dev:a")["ops"][0]["id"], "ok")
    assert led.note_resolve("mbg:s:dev:a", OK_CTX) is True
    assert led.note_resolve("mbg:s:dev:a", OK_CTX) is False          # second clear: nothing
    assert [op["kind"] for op in led.entry("mbg:s:dev:a")["ops"]] == ["resolve"]


def test_a_resolve_before_the_open_was_ever_tried_drops_both():
    led = EpisodeLedger()
    _open(led)
    assert led.note_resolve("mbg:s:dev:a", OK_CTX) is True
    assert led.entry("mbg:s:dev:a") is None


def test_the_bound_counts_open_episodes_and_refuses_only_openings():
    warned = []
    led = EpisodeLedger(max_open=2, on_warn=warned.append)
    assert _open(led, "k1", "dev:1") == "new"
    assert _open(led, "k2", "dev:2") == "new"
    assert _open(led, "k3", "dev:3") == "refused"
    assert warned and "ledger full" in warned[0]
    led.note_resolve("k1", OK_CTX)                     # a pending resolve does not count
    assert _open(led, "k3", "dev:3") == "new"


def test_counts_for_the_status_page():
    led = EpisodeLedger()
    _open(led, "k1", "dev:1")
    _open(led, "k2", "dev:2")
    led.op_done("k2", led.entry("k2")["ops"][0]["id"], "ok")
    led.note_resolve("k2", OK_CTX)
    assert led.counts() == {"open": 1, "pending_resolve": 1}


# ── persistence ──────────────────────────────────────────────────────────────
def test_no_state_dir_means_no_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    led = EpisodeLedger()
    _open(led)
    assert list(tmp_path.iterdir()) == []


def test_the_ledger_survives_a_restart_and_marks_entries_carried(tmp_path):
    p = tmp_path / "alertd_episodes.json"
    a = EpisodeLedger(path=p)
    _open(a)
    iid = a.instance_id
    b = EpisodeLedger(path=p)
    assert b.instance_id == iid and iid.startswith("i-")
    e = b.entry("mbg:s:dev:a")
    assert e and e["boot"] != b.boot and b.is_carried("mbg:s:dev:a")
    assert [op["kind"] for op in e["ops"]] == ["open"]
    assert _open(b) == "owned" and not b.is_carried("mbg:s:dev:a")


def test_the_file_is_written_on_ops_and_a_first_attempt_not_on_retries(tmp_path):
    p = tmp_path / "alertd_episodes.json"
    led = EpisodeLedger(path=p)
    _open(led)
    clock = Clock()
    s = EpisodeSender(led, FakeKlopot("503", "503", "503"), clock=clock)
    s.step()                                          # first attempt: "sent" is written once
    assert '"sent": true' in p.read_text()
    m1 = p.stat().st_mtime_ns
    clock.t += 600
    s.step()
    clock.t += 1200
    s.step()
    assert p.stat().st_mtime_ns == m1
    assert "attempts" not in p.read_text() and "next_try" not in p.read_text()


def test_an_open_tried_before_a_restart_is_not_dropped_by_a_resolve(tmp_path):
    p = tmp_path / "alertd_episodes.json"
    led = EpisodeLedger(path=p)
    _open(led)
    EpisodeSender(led, FakeKlopot("transport"), clock=Clock()).step()   # Klopot may have it
    led2 = EpisodeLedger(path=p)
    assert led2.note_resolve("mbg:s:dev:a", OK_CTX) is True
    assert [op["kind"] for op in led2.entry("mbg:s:dev:a")["ops"]] == ["open", "resolve"]


def test_a_key_with_a_trailing_newline_is_sanitised():
    from multibus.outputs.alerting.episodes import episode_key
    assert "\n" not in episode_key("s", "dev:a\n")


def test_a_read_only_dir_degrades_to_memory_with_one_warning(tmp_path):
    d = tmp_path / "ro"
    d.mkdir()
    os.chmod(d, stat.S_IRUSR | stat.S_IXUSR)
    if os.access(d, os.W_OK):
        pytest.skip("running as root: the directory stays writable")
    warned = []
    led = EpisodeLedger(path=d / "alertd_episodes.json", on_warn=warned.append)
    _open(led, "k1", "dev:1")
    _open(led, "k2", "dev:2")
    assert len(warned) == 1 and "restart" in warned[0]
    assert led.is_open("k1")


def test_a_corrupt_file_starts_empty_and_says_so(tmp_path):
    p = tmp_path / "alertd_episodes.json"
    p.write_text("{not json")
    warned = []
    led = EpisodeLedger(path=p, on_warn=warned.append)
    assert led.entries() == [] and warned


def test_the_write_is_atomic_json(tmp_path):
    p = tmp_path / "alertd_episodes.json"
    led = EpisodeLedger(path=p)
    _open(led)
    doc = json.loads(p.read_text())
    assert doc["instance_id"] == led.instance_id and "mbg:s:dev:a" in doc["episodes"]
    assert not list(tmp_path.glob("*.tmp"))


# ── the sender ───────────────────────────────────────────────────────────────
def test_per_episode_order_a_new_outage_waits_for_the_pending_resolve():
    led, clock = EpisodeLedger(), Clock()
    k = FakeKlopot("ok", "503", "ok", "ok")
    s = EpisodeSender(led, k, clock=clock)
    _open(led)
    s.step()                                          # open → ok
    led.note_resolve("mbg:s:dev:a", OK_CTX)
    s.step()                                          # resolve → 503, retry later
    assert _open(led) == "new"                        # the device fails again
    s.step()                                          # nothing due yet: the open must not jump
    assert k.calls == [("mbg:s:dev:a", "open"), ("mbg:s:dev:a", "resolve")]
    clock.t += 3600
    s.step()
    s.step()
    assert k.calls[2:] == [("mbg:s:dev:a", "resolve"), ("mbg:s:dev:a", "open")]
    assert led.is_open("mbg:s:dev:a")


def test_a_failed_opening_is_retried():
    led, clock = EpisodeLedger(), Clock()
    k = FakeKlopot("503", "ok")
    s = EpisodeSender(led, k, clock=clock)
    _open(led)
    s.step()
    clock.t += 3600
    s.step()
    assert k.calls == [("mbg:s:dev:a", "open")] * 2
    assert led.entry("mbg:s:dev:a")["ops"] == []


@pytest.mark.parametrize("code", ["400", "403", "404", "422"])
def test_a_permanent_refusal_is_given_up_and_frees_the_next_op(code):
    led, clock = EpisodeLedger(), Clock()
    results = []
    k = FakeKlopot(code, "ok")
    s = EpisodeSender(led, k, clock=clock, on_result=lambda e, op, r: results.append(r))
    _open(led)
    s.step()
    assert led.entry("mbg:s:dev:a")["ops"] == []
    assert led.note_resolve("mbg:s:dev:a", OK_CTX) is True
    s.step()
    assert k.calls[-1] == ("mbg:s:dev:a", "resolve")
    assert results[0]["ok"] is False


@pytest.mark.parametrize("code", ["500", "503", "429", "401"])
def test_a_temporary_refusal_backs_off_per_op(code):
    led, clock = EpisodeLedger(), Clock()
    k = FakeKlopot(code, "ok", "ok")
    s = EpisodeSender(led, k, clock=clock)
    _open(led, "k1", "dev:1")
    s.step()
    _open(led, "k2", "dev:2")
    s.step()                                          # k2 goes at once; k1 waits its backoff
    assert k.calls == [("k1", "open"), ("k2", "open")]


def test_a_dead_klopot_costs_a_probe_not_one_timeout_per_op():
    led, clock = EpisodeLedger(), Clock()
    k = FakeKlopot(*["transport"] * 1000)
    s = EpisodeSender(led, k, clock=clock)
    for i in range(200):
        _open(led, f"k{i}", f"dev:{i}")
    s.step()
    assert len(k.calls) == 1                          # one transport error pauses the sender
    s.step()
    assert len(k.calls) == 1                          # still paused
    clock.t += 3600
    s.step()
    assert len(k.calls) == 2                          # one probe per backoff step


def test_after_the_pause_a_first_opening_goes_before_resolve_retries():
    led, clock = EpisodeLedger(), Clock()
    k = FakeKlopot("ok", "503")
    s = EpisodeSender(led, k, clock=clock)
    _open(led, "old", "dev:old")
    s.step()
    led.note_resolve("old", OK_CTX)
    s.step()                                          # resolve 503 → retry later
    clock.t += 3600
    _open(led, "new", "dev:new")
    s.step()
    assert k.calls[2][0] == "new"


def test_retries_wait_while_klopot_is_not_configured():
    led, clock = EpisodeLedger(), Clock()
    k = FakeKlopot()
    active = {"on": False}
    s = EpisodeSender(led, k, clock=clock, active=lambda: active["on"])
    _open(led)
    s.step()
    assert k.calls == []
    active["on"] = True
    s.step()
    assert k.calls == [("mbg:s:dev:a", "open")]


def test_after_a_restart_every_op_is_due_at_once(tmp_path):
    p = tmp_path / "alertd_episodes.json"
    led, clock = EpisodeLedger(path=p), Clock()
    s = EpisodeSender(led, FakeKlopot("503"), clock=clock)
    _open(led)
    s.step()
    led2 = EpisodeLedger(path=p)
    k = FakeKlopot()
    EpisodeSender(led2, k, clock=Clock()).step()
    assert k.calls == [("mbg:s:dev:a", "open")]


# ── an opening nobody was told of (KLOPOT-EP-9) ──────────────────────────────
def _said_again(sender, clock, after=REPEAT_S):
    sender.step()                                     # sees the muted episode, starts its wait
    clock.t += after
    return sender.step()


@pytest.mark.parametrize("held", ["suppressed", "failed"])
def test_an_opening_nobody_was_told_of_is_repeated_until_it_is_announced(held):
    led, clock = EpisodeLedger(), Clock()
    k = FakeKlopot(held, held, "sent")
    s = EpisodeSender(led, k, clock=clock)
    _open(led)
    s.step()
    assert _said_again(s, clock, REPEAT_S - 1) == 0   # not before its time
    clock.t += 1
    assert s.step() == 1 and s.step() == 0            # still held: once per REPEAT_S
    clock.t += REPEAT_S
    assert s.step() == 1                              # nothing mutes it any more: announced
    for _ in range(5):
        clock.t += REPEAT_S
        assert s.step() == 0                          # and never said again
    assert k.calls == [("mbg:s:dev:a", "open"), ("mbg:s:dev:a", "repeat"), ("mbg:s:dev:a", "repeat")]


@pytest.mark.parametrize("told", ["sent", "partial", "pending", "ok"])
def test_an_announced_opening_is_never_repeated(told):
    # somebody may have closed the incident in Klopot since: a repeat would open and
    # announce a second one to a person who already knows
    led, clock = EpisodeLedger(), Clock()
    k = FakeKlopot(told)
    s = EpisodeSender(led, k, clock=clock)
    _open(led)
    s.step()
    assert _said_again(s, clock) == 0 and len(k.calls) == 1


def test_a_muted_episode_that_ends_is_closed_and_not_repeated():
    led, clock = EpisodeLedger(), Clock()
    k = FakeKlopot("suppressed")
    s = EpisodeSender(led, k, clock=clock)
    _open(led)
    s.step()
    led.note_resolve("mbg:s:dev:a", OK_CTX)
    s.step()
    assert _said_again(s, clock) == 0
    assert k.calls == [("mbg:s:dev:a", "open"), ("mbg:s:dev:a", "resolve")] and led.entries() == []


def test_many_muted_episodes_go_one_per_step_and_after_what_is_new():
    led, clock = EpisodeLedger(), Clock()
    k = FakeKlopot("suppressed", "suppressed", "suppressed")
    s = EpisodeSender(led, k, clock=clock)
    for i in range(3):
        _open(led, f"k{i}", f"dev:{i}")
    s.step()
    s.step()
    clock.t += REPEAT_S
    _open(led, "new", "dev:new")
    s.step()
    assert k.calls[3:] == [("new", "open")]
    s.step()
    assert k.calls[4:] == [("k0", "repeat")]


def test_a_repeat_that_cannot_be_sent_pauses_the_sender_and_stays_owed():
    led, clock = EpisodeLedger(), Clock()
    k = FakeKlopot("suppressed", "transport", "sent")
    s = EpisodeSender(led, k, clock=clock)
    _open(led)
    s.step()
    assert _said_again(s, clock) == 1 and s.step() == 0
    clock.t += REPEAT_S
    assert s.step() == 1 and led.muted() == []


def test_a_repeat_refused_for_good_is_given_up():
    led, clock = EpisodeLedger(), Clock()
    s = EpisodeSender(led, FakeKlopot("suppressed", "403"), clock=clock)
    _open(led)
    s.step()
    assert _said_again(s, clock) == 1 and led.muted() == [] and led.is_open("mbg:s:dev:a")


def test_with_alerts_off_nothing_muted_is_said_again():
    led, clock, on = EpisodeLedger(), Clock(), {"v": False}
    k = FakeKlopot("suppressed")
    s = EpisodeSender(led, k, clock=clock, may_open=lambda: on["v"])
    _open(led)
    s.step()
    assert _said_again(s, clock) == 0
    on["v"] = True
    assert s.step() == 1


def test_a_muted_episode_survives_a_restart(tmp_path):
    p = tmp_path / "alertd_episodes.json"
    led = EpisodeLedger(path=p)
    _open(led)
    EpisodeSender(led, FakeKlopot("suppressed"), clock=Clock()).step()
    led2, clock, k = EpisodeLedger(path=p), Clock(), FakeKlopot("sent")
    assert _said_again(EpisodeSender(led2, k, clock=clock), clock) == 1
    assert k.calls == [("mbg:s:dev:a", "repeat")] and EpisodeLedger(path=p).muted() == []


def test_the_thread_starts_flushes_and_stops():
    led = EpisodeLedger()
    k = FakeKlopot()
    s = EpisodeSender(led, k, interval=0.01)
    s.start()
    try:
        _open(led)
        s.wake()
        assert s.flush(timeout=5)
        assert k.calls == [("mbg:s:dev:a", "open")]
    finally:
        s.stop(timeout=5)
    assert not s.is_alive()
