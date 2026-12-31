# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Shared test fixtures."""
import threading

import pytest

_REAL_TIMER = threading.Timer          # before any test patches it


@pytest.fixture(autouse=True)
def _isolate_shared_endpoints():
    """Give every test a clean set of access points.

    The socket a master device fronts its units with is pooled per host:port
    and outlives the connection objects that borrow it — which is the whole
    point in production, and cross-contamination in a test file. Most tests
    build a connection from the default ModbusConfig, so without this they all
    land on one pooled socket and inherit whichever fake client the previous
    test happened to install.
    """
    from multibus import modbus_client as mc
    mc._TRANSPORTS.clear()
    mc._ARBITERS.clear()
    yield
    mc._TRANSPORTS.clear()
    mc._ARBITERS.clear()


@pytest.fixture(autouse=True)
def _no_day_total_of_another_test():
    from multibus.devices import day_memory
    day_memory._known.clear()
    yield
    day_memory._known.clear()


@pytest.fixture(autouse=True)
def _stop_leaked_rules_runtimes():
    """Stop every rules thread the test started (or leaked).

    The 9162777 flake's root cause was a leaked rules thread from an earlier
    test still sweeping its own units under random ordering; that fix
    immunized one victim — this closes the class: any runtime whose thread is
    still alive after the test is stopped before the next one runs.
    """
    yield
    try:
        from multibus.rules_runtime import RulesRuntime
        for rt in list(RulesRuntime._instances):
            try:
                rt.stop()
            except Exception:  # noqa: BLE001 — teardown must never fail a test
                pass
    except Exception:  # noqa: BLE001
        pass


@pytest.fixture(autouse=True)
def _stop_leaked_leases_and_lanes():
    """Stop every write-lease sweeper and command dispatcher the test made.

    Each create_api starts a lease sweeper; a test that armed a lease (90 s,
    600 s) and left its app behind had that lease fire minutes later, into
    whichever test ran then — a revert retried every 3 s against a dead
    app's devices, its log in another test's capture (cmd-dispatch full
    suite, 2026-10-25). No revert runs here: the app is gone, its leases with
    it. The lanes of its dispatcher end too.
    """
    yield
    try:
        from multibus.command_dispatch import CommandDispatcher
        from multibus.write_lease import WriteLeaseManager
        for lm in list(WriteLeaseManager._instances):
            try:
                lm.stop(revert_now=False)
                with lm._lock:
                    lm._leases.clear()
                    lm._ahead.clear()
            except Exception:  # noqa: BLE001 — teardown must never fail a test
                pass
        for cd in list(CommandDispatcher._instances):
            try:
                cd.stop()
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001
        pass


@pytest.fixture(autouse=True)
def _cancel_leaked_timers():
    """Cancel every threading.Timer a test left pending (RP-15).

    A command with revert_s arms a read-back series of real Timers (revert_s
    + 5 s, …); one left by an earlier test fired inside a later test that
    patches threading.Timer to count the series it arms — the next timer of
    the stale series landed in its list (`[15.0, 120.0, 125.0] == [125.0]`).
    """
    yield
    for t in threading.enumerate():
        if isinstance(t, _REAL_TIMER):
            try:
                t.cancel()
            except Exception:  # noqa: BLE001 — teardown must never fail a test
                pass


@pytest.fixture(autouse=True)
def _the_real_clock_again():
    """A test that sets the wall clock (``clock.set_now``) and does not put it back leaves
    every later test in 1970: a device silent for a day was "asleep" (TEST-CLOCK-1)."""
    yield
    from multibus.core import clock
    clock.set_now(None)


@pytest.fixture(autouse=True)
def _forget_device_ids():
    """create_api tells the expression engine which device ids exist (a
    process-wide provider); one test's devices must not shape another's."""
    yield
    from multibus import expressions
    expressions.set_device_ids_provider(None)


@pytest.fixture(autouse=True)
def _no_role_left_behind():
    """create_api installs its gateway's role process-wide; one test that
    leaves a standby installed would silence every later test's wire,
    writes and announcements."""
    yield
    from multibus import role as gateway_role
    gateway_role.install(None)


@pytest.fixture(autouse=True)
def _reset_attribute_providers():
    """create_api installs process-wide providers (the plant's places and
    attributes for formulas, the sun for the aggregator) bound to that app's
    config: a later test must not read a dead app's files."""
    yield
    from multibus import endpoint_aggregator as _ea, expressions as _ex
    _ex.set_place_provider(None, None)
    _ex.set_attr_provider(None)
    _ex._SUN_CACHE.clear()
    _ea.set_sun_provider(None)
    _ea.set_sleeper_provider(None)
    _ea._asleep_ids.clear()
    _ea._last_fresh_elev.clear()


@pytest.fixture(autouse=True)
def _forget_preview_jobs():
    """The preview/scan job registry is process-wide (FLK-8): a job of an
    earlier test still counted as running made a later test's FIRST preview
    answer 429. Every job a test left is asked to stop and forgotten."""
    yield
    from multibus import preview
    with preview._LOCK:
        for job in preview._JOBS.values():
            job.cancel.set()
        preview._JOBS.clear()
        preview._BUSY.clear()


def stop_app_threads() -> None:
    """Stop the background threads an app built by create_api left running
    (FLK-9): its event harvester and its bridge poller — create_api starts
    both, only the lifespan's shutdown stops them, and most tests never run
    it — and an OPC UA server still up (FLK-7: one whose start outlived the
    test's wait served on for the rest of the run)."""
    from multibus import api
    from multibus.bridge_diag import BridgeDiag
    from multibus.opcua.server import OpcUaServer
    for ev in list(api._HARVESTER_STOPS):
        ev.set()
    for bd in list(BridgeDiag._instances):
        bd.stop()
    from multibus.outputs.alerting.episodes import EpisodeSender
    EpisodeSender.stop_all(timeout=2)              # the Klopot episode senders (ADR-0053)
    for srv in list(OpcUaServer._instances):
        if srv._thread is not None:
            srv.stop()
    # GATE-FLAKE-1: a REST pusher a test enabled pushes — and logs its failure to stderr —
    # every few seconds for the rest of the run; one still logging while the interpreter
    # finalizes crashed the process (exit 139) AFTER a fully green suite.
    from multibus.outputs.rest_push import RestPusher
    pushers = [t for t in threading.enumerate() if isinstance(t, RestPusher)]
    for t in pushers:
        t.stop()
    for t in pushers:
        # stop() only sets an event: a pusher waiting on it ends at once, one inside an HTTP
        # call ends when that returns. Wait for it, briefly — a pusher still logging while the
        # interpreter finalizes is the crash this is here to prevent (R2D-GATE-1).
        if t is not threading.current_thread() and t.is_alive():
            t.join(timeout=0.5)


@pytest.fixture(autouse=True)
def _stop_leaked_app_threads():
    """Each harvester + poller pair kept its app alive and woke every 5 s for
    the rest of the run: ~90 pairs by 6 % of a random-order suite, over a
    thousand threads by a third of it — the GIL so contended that a plain
    test took over 120 s, an OPC UA server missed its start window, and the
    process still burned 175 % CPU after the last test, its summary unwritten.

    Then every other gateway thread the test started (pollers, MQTT/InfluxDB loops, CAN and
    RTU-tap readers, MQTT-in links, socketserver fakes) is told to stop (TEST-THREADS-1): after
    the dedicated stops above, so the sweep only meets what they do not know."""
    from tests import thread_sweep
    try:
        snap = thread_sweep.snapshot()
    except Exception:  # noqa: BLE001 — setup must never fail a test either
        snap = None
    yield
    try:
        stop_app_threads()
    except Exception:  # noqa: BLE001 — teardown must never fail a test
        pass
    try:
        if snap is not None:
            thread_sweep.sweep(snap)
    except Exception:  # noqa: BLE001
        pass


def pytest_sessionfinish(session, exitstatus):
    """Name any non-daemon thread still alive at the end: one would keep
    the process from exiting after its summary (FLK-7/FLK-9)."""
    try:
        stop_app_threads()                    # the last test's leftovers, before the summary
    except Exception:  # noqa: BLE001
        pass
    from tests import thread_sweep
    try:
        thread_sweep.sweep(thread_sweep.snapshot_empty())
        alive = thread_sweep.census()
    except Exception:  # noqa: BLE001
        alive = []
    if alive:                                 # named, not failed: a census can flake (TEST-THREADS-1)
        tr1 = session.config.pluginmanager.get_plugin("terminalreporter")
        if tr1 is not None:
            tr1.write_line(f"gateway threads still alive at the end ({len(alive)}): "
                           + ", ".join(alive[:40]) + (" …" if len(alive) > 40 else ""), yellow=True)
    from multibus.outputs.rest_push import RestPusher
    still = [t.name for t in threading.enumerate() if isinstance(t, RestPusher) and t.is_alive()]
    if still:
        tr0 = session.config.pluginmanager.get_plugin("terminalreporter")
        if tr0 is not None:
            tr0.write_line("REST pushers still alive at the end (GATE-FLAKE-1): "
                           + ", ".join(still), yellow=True)
    left = [t for t in threading.enumerate()
            if t is not threading.main_thread() and not t.daemon and t.is_alive()]
    if left:
        tr = session.config.pluginmanager.get_plugin("terminalreporter")
        msg = "non-daemon threads still alive at the end: " + ", ".join(t.name for t in left)
        if tr is not None:
            tr.write_line(msg, yellow=True)


# ── GATE-FLAKE-1: a quiet interpreter exit ───────────────────────────────────
def quiet_exit() -> None:
    """Silence every stderr writer a leftover thread has: logging (pytest's handlers are gone,
    so a warning lands on ``logging.lastResort`` = stderr) and the thread excepthook (a fake
    server's socket closed under it). A daemon thread caught writing to stderr while CPython
    finalizes kills the process with exit 139 after a green suite (GATE-FLAKE-1)."""
    import logging
    import sys
    logging.disable(logging.CRITICAL)
    logging.lastResort = None
    logging.raiseExceptions = False
    threading.excepthook = lambda args: None
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:  # noqa: BLE001
            pass


def pytest_addoption(parser):
    parser.addoption("--thread-census", default=None, metavar="FILE",
                     help="write every thread still alive at the end of the session, and every "
                          "thread's stack if the interpreter dies at shutdown, to FILE "
                          "(GATE-FLAKE-1 diagnostics)")


_CENSUS = {}


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    """The session's very last word: the optional thread census, then a quiet exit."""
    path = config.getoption("--thread-census", default=None)
    if path:
        import faulthandler
        import sys
        import traceback
        f = _CENSUS["f"] = open(path, "w", buffering=1)   # kept open for faulthandler
        frames = sys._current_frames()
        alive = [t for t in threading.enumerate() if t is not threading.main_thread()]
        f.write(f"== threads alive at the end of the session: {len(alive)}\n")
        for t in alive:
            tgt = getattr(t, "_target", None)
            f.write(f"-- {t.name} daemon={t.daemon} class={type(t).__module__}.{type(t).__qualname__} "
                    f"target={getattr(tgt, '__module__', '')}.{getattr(tgt, '__qualname__', tgt)}\n")
            fr = frames.get(t.ident)
            if fr is not None:
                f.write("".join(traceback.format_stack(fr)[-8:]))
        f.write("== faulthandler armed (all threads) for the interpreter shutdown\n")
        faulthandler.enable(file=f, all_threads=True)
    quiet_exit()
