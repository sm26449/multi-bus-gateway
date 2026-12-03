# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""ADR-0053 D7/D7a/D8: carried episodes close on positive evidence only; any open episode
closes when its object leaves the configuration, its signal is off or the gateway is standby;
runtime absences close nothing."""
from types import SimpleNamespace as NS

import pytest

from multibus.outputs.alerting.episode_probes import probe
from multibus.outputs.alerting.episode_reconcile import EpisodeReconciler
from multibus.outputs.alerting.episodes import EpisodeLedger

CTX = {"message": "down", "severity": "warning"}
REMOVED_MSG = "removed from the configuration"


class FakeAM:
    """The AlertManager surface the reconciler uses."""

    def __init__(self, ledger):
        self.episodes = ledger


def _ledger_with(tmp_path, *episodes, carried=True):
    p = tmp_path / "alertd_episodes.json"
    led = EpisodeLedger(path=p)
    for ep, ctx in episodes:
        led.note_open(f"mbg:s:{ep}", episode=ep, type="t", resolved_type="t_ok", context=ctx)
        led.op_done(f"mbg:s:{ep}", led.entry(f"mbg:s:{ep}")["ops"][0]["id"], "ok")
    return EpisodeLedger(path=p) if carried else led


def _resolves(led):
    return {e["episode"]: e["ops"][-1]["context"]["message"] for e in led.entries()
            if e["ops"] and e["ops"][-1]["kind"] == "resolve"}


# ── the reconciler ───────────────────────────────────────────────────────────
def test_a_carried_episode_with_evidence_is_resolved(tmp_path):
    led = _ledger_with(tmp_path, ("dev:a", CTX))
    EpisodeReconciler(FakeAM(led), lambda e: ("good", "recovered — connected")).run_once()
    assert _resolves(led) == {"dev:a": "recovered — connected"}
    assert led.entry("mbg:s:dev:a")["ops"][-1]["context"]["severity"] == "info"


def test_without_evidence_a_carried_episode_stays_open(tmp_path):
    led = _ledger_with(tmp_path, ("dev:a", CTX))
    EpisodeReconciler(FakeAM(led), lambda e: ("keep", "")).run_once()
    assert led.is_open("mbg:s:dev:a")


def test_evidence_never_closes_an_owned_episode(tmp_path):
    led = _ledger_with(tmp_path, ("dev:a", CTX), carried=False)
    EpisodeReconciler(FakeAM(led), lambda e: ("good", "recovered")).run_once()
    assert led.is_open("mbg:s:dev:a")                  # its tracker closes it


@pytest.mark.parametrize("verdict", ["gone", "off", "standby"])
def test_removal_off_or_standby_closes_an_owned_episode_and_forgets_the_tracker(tmp_path, verdict):
    led = _ledger_with(tmp_path, ("dev:a", CTX), carried=False)
    forgot = []
    EpisodeReconciler(FakeAM(led), lambda e: (verdict, "why"), forget=forgot.append).run_once()
    assert _resolves(led) == {"dev:a": "why"}
    assert [e["episode"] for e in forgot] == ["dev:a"]


def test_evidence_closes_an_owned_episode_its_tracker_dropped(tmp_path):
    led = _ledger_with(tmp_path, ("vmeter:em24:not_serving", CTX), carried=False)
    EpisodeReconciler(FakeAM(led), lambda e: ("good", "serving again"),
                      held=lambda e: False).run_once()
    assert _resolves(led) == {"vmeter:em24:not_serving": "serving again"}


def test_evidence_leaves_an_owned_episode_its_tracker_holds(tmp_path):
    led = _ledger_with(tmp_path, ("vmeter:em24:not_serving", CTX), carried=False)
    EpisodeReconciler(FakeAM(led), lambda e: ("good", "serving again"),
                      held=lambda e: True).run_once()
    assert led.is_open("mbg:s:vmeter:em24:not_serving")


def test_a_gone_sink_is_closed_but_its_tracker_not_rearmed(tmp_path):
    led = _ledger_with(tmp_path, ("sink:influx", CTX), carried=False)
    led._eps["mbg:s:sink:influx"]["family"] = "sink"
    forgot = []
    EpisodeReconciler(FakeAM(led), lambda e: ("gone", REMOVED_MSG), forget=forgot.append).run_once()
    assert _resolves(led) == {"sink:influx": REMOVED_MSG} and forgot == []


def test_a_refire_between_the_evidence_and_the_close_wins(tmp_path):
    led = _ledger_with(tmp_path, ("dev:a", CTX))

    def racing_probe(entry):
        led.note_open(entry["key"], episode="dev:a", type="t", resolved_type="t_ok", context=CTX)
        return ("good", "recovered")
    EpisodeReconciler(FakeAM(led), racing_probe).run_once()
    assert led.is_open("mbg:s:dev:a") and not _resolves(led)


def test_a_probe_error_is_a_keep(tmp_path):
    led = _ledger_with(tmp_path, ("dev:a", CTX))

    def boom(entry):
        raise RuntimeError("template reload")
    EpisodeReconciler(FakeAM(led), boom).run_once()
    assert led.is_open("mbg:s:dev:a")


def test_standby_closes_go_first_in_a_round(tmp_path):
    led = _ledger_with(tmp_path, ("dev:a", CTX), ("rules:stalled", CTX))
    seen = []

    def p(entry):
        seen.append(entry["episode"])
        return ("standby", "standby — judged by the partner gateway")
    EpisodeReconciler(FakeAM(led), p).run_once()
    assert set(_resolves(led)) == {"dev:a", "rules:stalled"}


# ── the probes, per family ───────────────────────────────────────────────────
BOOT_WALL = 1_000_000.0


class Client:
    def __init__(self, last=None, connected=True):
        self._s = {"last_success_ts": last, "connected": connected}

    def get_stats(self):
        return dict(self._s)


def ctx(**kw):
    base = dict(active=True, boot_wall=BOOT_WALL, boot_mono=100.0, now_mono=400.0,
                signals={"device": True, "sink": True, "alarm": True, "bridge": True,
                         "vmeter": True, "rules": True},
                device_config=lambda did: NS(id=did, enabled=True),
                device_client=lambda did: None, client_is_live=lambda c: True,
                sink_configured=lambda s: True, sink_stats=lambda s: None,
                alarm_declared=lambda did, f: True, alarm_now=lambda did, f: None,
                vmeter_manager=None, vmeter_limits=lambda s: {"not_serving_s": 30, "held_s": 20,
                                                              "consumer_idle_s": 120},
                bridge_diag=None, rules=None)
    base.update(kw)
    return NS(**base)


def E(episode, **ctxv):
    return {"episode": episode, "key": "mbg:s:" + episode, "context": dict(CTX, **ctxv),
            "family": episode.split(":", 1)[0]}


def test_device_recovered_needs_a_real_read_after_boot():
    assert probe(E("dev:a"), ctx(device_client=lambda d: Client(BOOT_WALL + 5)))[0] == "good"
    assert probe(E("dev:a"), ctx(device_client=lambda d: Client(BOOT_WALL - 5)))[0] == "keep"
    assert probe(E("dev:a"), ctx(device_client=lambda d: Client(None, connected=True)))[0] == "keep"
    assert probe(E("dev:a"), ctx())[0] == "keep"                         # no client yet


def test_a_carried_device_answering_but_not_live_stays_open():
    assert probe(E("dev:a"), ctx(device_client=lambda d: Client(BOOT_WALL + 5),
                                 client_is_live=lambda c: False))[0] == "keep"


def test_a_sink_is_judged_here_even_on_a_standby():
    assert probe(E("sink:mqtt"), ctx(active=False, sink_stats=lambda s: {"connected": False}))[0] == "keep"


def test_device_removed_or_disabled_is_gone_but_not_built_yet_is_not():
    assert probe(E("dev:a"), ctx(device_config=lambda d: None))[0] == "gone"
    assert probe(E("dev:a"), ctx(device_config=lambda d: NS(id=d, enabled=False)))[0] == "gone"


def test_signal_off_and_standby():
    off = ctx(signals={"device": False})
    assert probe(E("dev:a"), off)[0] == "off"
    assert probe(E("dev:a"), ctx(active=False))[0] == "standby"
    assert probe(E("rules:stalled"), ctx(active=False))[0] == "standby"


def test_sinks():
    assert probe(E("sink:mqtt"), ctx(sink_stats=lambda s: {"connected": True}))[0] == "good"
    assert probe(E("sink:mqtt"), ctx(sink_stats=lambda s: {"connected": False}))[0] == "keep"
    assert probe(E("sink:influx"), ctx(sink_configured=lambda s: False))[0] == "gone"


def test_alarms_good_only_on_a_fresh_value():
    ep = E("alarm:hp:err@5", device_id="hp", field="err", value=5)
    assert probe(ep, ctx(alarm_now=lambda d, f: (True, None)))[0] == "good"      # fresh, inactive
    assert probe(ep, ctx(alarm_now=lambda d, f: (True, 7)))[0] == "good"         # another code
    assert probe(ep, ctx(alarm_now=lambda d, f: (True, 5)))[0] == "keep"         # same code
    assert probe(ep, ctx(alarm_now=lambda d, f: (False, None)))[0] == "keep"     # stale
    assert probe(ep, ctx(alarm_now=lambda d, f: None))[0] == "keep"              # unknown


def test_an_alarm_no_longer_declared_only_when_the_template_resolved():
    ep = E("alarm:hp:err@5", device_id="hp", field="err", value=5)
    assert probe(ep, ctx(alarm_declared=lambda d, f: False))[0] == "gone"
    assert probe(ep, ctx(alarm_declared=lambda d, f: None))[0] == "keep"         # unresolved


class VMgr:
    def __init__(self, configured, samples):
        self._c, self._s = configured, samples

    def configured(self):
        return dict(self._c)

    def alert_samples(self):
        return list(self._s)


def test_vmeters():
    ep = E("vmeter:em24:held")
    m = lambda serving, idle=1.0, en=True: VMgr({"em24": en}, [{"id": "em24", "serving": serving,  # noqa: E731
                                                               "idle_s": idle, "alerts": {}}])
    assert probe(ep, ctx())[0] == "keep"                                   # no manager yet
    assert probe(ep, ctx(vmeter_manager=m("ok")))[0] == "good"
    assert probe(ep, ctx(vmeter_manager=m("not_serving")))[0] == "keep"
    assert probe(ep, ctx(vmeter_manager=m("ok", en=False)))[0] == "gone"
    assert probe(ep, ctx(vmeter_manager=VMgr({}, [])))[0] == "gone"
    c = E("vmeter:em24:consumer")
    assert probe(c, ctx(vmeter_manager=m("ok", idle=None)))[0] == "keep"   # nobody polled yet
    assert probe(c, ctx(vmeter_manager=m("ok", idle=5.0)))[0] == "good"
    assert probe(c, ctx(vmeter_manager=m("ok", idle=500.0)))[0] == "keep"
    zero = ctx(vmeter_manager=m("ok", idle=500.0), vmeter_limits=lambda s: {"consumer_idle_s": 0,
                                                                            "held_s": 20,
                                                                            "not_serving_s": 30})
    assert probe(c, zero)[0] == "off"


class BDiag:
    def __init__(self, evidence, monitored=True):
        self.e, self.m = evidence, monitored

    def alert_evidence(self, bid, port, kind):
        return self.e

    def monitored(self, bid, port=None):
        return self.m


def test_bridges():
    ep = E("bridge:pi:7001:line")
    assert probe(ep, ctx())[0] == "keep"
    assert probe(ep, ctx(bridge_diag=BDiag(True)))[0] == "good"
    assert probe(ep, ctx(bridge_diag=BDiag(False)))[0] == "keep"
    assert probe(ep, ctx(bridge_diag=BDiag(None)))[0] == "keep"
    assert probe(ep, ctx(bridge_diag=BDiag(True, monitored=False)))[0] == "gone"


def test_rules():
    ep = E("rules:stalled")
    ticked = NS(started=True, last_tick_mono=150.0)
    stale = NS(started=True, last_tick_mono=50.0)
    assert probe(ep, ctx(rules=ticked))[0] == "good"
    assert probe(ep, ctx(rules=stale))[0] == "keep"
    assert probe(ep, ctx(rules=NS(started=False, last_tick_mono=None)))[0] == "gone"   # 300 s > 120
    assert probe(ep, ctx(rules=NS(started=False, last_tick_mono=None), now_mono=150.0))[0] == "keep"
    assert probe(ep, ctx())[0] == "keep"
