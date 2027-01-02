# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Operations lot 5 (ADR-0060): what the gateway says about a device's health and
what it writes on its own must match what really happens.

- A2-01: a Modbus source that failed its first connect and then reconnected on
  its own (the pollers reconnect inside the transport) is connected, not
  ``degraded`` until the next restart.
- A2-03: a listen-only client that hears nothing (``stale``) is not live.
- A2-36: a setup invalidation never waits for a setup run (no lock-order deadlock
  with the transport lock), and one that lands during a run is not swallowed.
- A2-37: the setup writes obey a write lock set after the client was built.
"""
import threading

from multibus.config import PollGroup, SelectedRegister
from multibus.device_registry import client_is_live, health_verdict
from multibus.transports.modbus import device_setup
from multibus.transports.modbus.device_setup import SetupRunner


# ── A2-01 ────────────────────────────────────────────────────────────────────

def _modbus_client(host='192.0.2.81'):
    from multibus.config import ModbusConfig
    from multibus.modbus_client import ModbusClient
    reg = SelectedRegister(address=40072, name='w', label='W', unit='W', data_type='int16',
                           register_type='holding', poll_group='normal')
    return ModbusClient(ModbusConfig(host=host, port=502, unit_id=1),
                        registers=[reg], poll_groups={'normal': PollGroup(interval=5)})


def test_a_source_down_at_boot_reads_connected_once_its_transport_reconnects():
    client = _modbus_client('192.0.2.84')
    assert client.connected is False                 # the boot connect was refused
    # what ModbusConnection._ensure_connected() does when a poller reconnects
    client.connection.connected = True
    assert client.connected is True
    assert client.get_stats()['connected'] is True
    assert health_verdict(client.data_health(), client.connected) == ('ok', 'waiting')      # nothing read yet
    assert health_verdict({**client.data_health(), 'staleness_age_s': 1.0}, True) == ('ok', None)
    client.disconnect()                              # the last user lets the shared transport go


def test_letting_go_is_this_units_own_and_never_closes_a_shared_access_point():
    """Several units on one access point share one transport: the flag must not
    be written through, or one unit stopping would mark its siblings offline."""
    a, b = _modbus_client('192.0.2.83'), _modbus_client('192.0.2.83')
    assert a.connection._tp is b.connection._tp          # same host:port → one transport
    a.connection.connected = True
    assert a.connected is True and b.connected is True
    a.connected = False                                  # a lets go
    assert a.connected is False
    assert b.connected is True and b.connection.connected is True
    a.connection.connect = lambda: False                 # a refused connect…
    assert a.connect() is False
    assert a.connected is True                           # …is not a let-go: the flag follows the transport
    a.disconnect()
    b.disconnect()


# ── A2-03 ────────────────────────────────────────────────────────────────────

class _Tap:
    connected = True                     # the port is open

    def __init__(self, hv):
        self.hv = hv

    def data_health(self, stale_threshold_s=30):
        return self.hv


def test_a_tap_that_went_quiet_is_not_live():
    assert client_is_live(_Tap({'status': 'stale', 'reason': 'no traffic for 600s',
                                'staleness_age_s': 600})) is False


def test_a_tap_that_never_heard_its_unit_is_not_live():
    assert client_is_live(_Tap({'status': 'stale', 'reason': 'no traffic observed yet'})) is False


def test_a_quiet_can_listener_is_not_live():
    assert client_is_live(_Tap({'status': 'stale', 'reason': 'no frame heard yet'})) is False


def test_a_tap_reports_when_it_last_heard_its_unit():
    """An episode carried over a restart is closed by a ``last_success_ts`` after
    the boot; a tap that can open one must say when it last heard its unit."""
    import time as _t
    from types import SimpleNamespace

    from multibus.transports.modbus.rtu_tap import BUS_ERROR_KINDS, RtuTapClient
    c = RtuTapClient.__new__(RtuTapClient)
    c._reader = SimpleNamespace(stats=lambda: {k: 0 for k in BUS_ERROR_KINDS},
                                open_error=None, inferred=0, host='192.0.2.9', _serial=None)
    c._registered = True
    c.windows, c.updates, c.implausible, c.implausible_windows = 1, 1, 0, 0
    c.table_mismatch = None
    c.last_rx_mono = None
    assert c.get_stats()['last_success_ts'] is None          # never heard
    c.last_rx_mono = _t.monotonic() - 5
    assert abs(c.get_stats()['last_success_ts'] - (_t.time() - 5)) < 1


def test_a_tap_that_hears_its_unit_is_live():
    assert client_is_live(_Tap({'status': 'ok'})) is True


# ── A2-36 ────────────────────────────────────────────────────────────────────

STEPS = [{"name": "outdoor", "address": 6000, "values": [1, 2], "provides": {"from": 4, "to": 5}},
         {"name": "indoor", "address": 7000, "values": [3], "provides": {"from": 82, "to": 82}}]


class _LockedConn:
    """A connection whose write needs the transport lock, like ModbusConnection."""

    def __init__(self):
        self.transport = threading.Lock()
        self.writes = []
        self.in_write = threading.Event()
        self.release = threading.Event()

    def write(self, address, register_type="holding", values=None, **kw):
        self.in_write.set()
        self.release.wait(2)
        with self.transport:
            self.writes.append(address)
        return True, None


def test_an_invalidation_from_a_read_never_waits_for_a_setup_run(monkeypatch):
    monkeypatch.setattr(device_setup.time, "sleep", lambda s: None)
    conn = _LockedConn()
    r = SetupRunner(conn, STEPS, "hp")
    run = threading.Thread(target=r.ensure, daemon=True)
    run.start()
    assert conn.in_write.wait(2)                 # poller A is between its setup frames
    done = threading.Event()

    def poller_b():                              # a read under the transport lock → on_recovered
        with conn.transport:
            r.invalidate("returned from an outage", force=True)
        done.set()

    b = threading.Thread(target=poller_b, daemon=True)
    b.start()
    assert done.wait(2), "invalidate() blocked behind the setup run (A2-36 deadlock)"
    conn.release.set()
    run.join(2)
    assert not run.is_alive()


def test_an_invalidation_during_a_run_is_not_swallowed(monkeypatch):
    monkeypatch.setattr(device_setup.time, "sleep", lambda s: None)
    conn = _LockedConn()
    r = SetupRunner(conn, STEPS, "hp")
    r._done = True                               # a good run earlier
    r.invalidate("outage", force=True)
    run = threading.Thread(target=r.ensure, daemon=True)
    run.start()
    assert conn.in_write.wait(2)
    r.invalidate("outage again", force=True)     # the device dropped again mid-run
    conn.release.set()
    run.join(2)
    assert r.stats()['done'] is False            # the run cannot vouch for the newer state
    conn.writes.clear()
    assert r.ensure() is True and conn.writes == [6000, 7000]


# ── A2-37 ────────────────────────────────────────────────────────────────────

def test_setup_writes_obey_a_write_lock_set_after_the_client_was_built(tmp_path):
    from types import SimpleNamespace

    from multibus.devices import device_runtime
    dev = SimpleNamespace(id='hp', write_locked=False)
    live = {'hp': dev}
    config = SimpleNamespace(security=SimpleNamespace(allow_writes=True),
                             get_device=lambda i: live.get(i))
    gate = device_runtime.setup_gate_for(config, dev)
    assert gate() is None
    # set_write_locked rebuilds the DeviceConfig objects; the client keeps its gate
    live['hp'] = SimpleNamespace(id='hp', write_locked=True)
    assert gate() == "the device is write-locked"
    live['hp'] = SimpleNamespace(id='hp', write_locked=False)
    assert gate() is None
    live.pop('hp')                               # removed meanwhile: write nothing
    assert gate() == "the device was removed"


def test_the_setup_gate_still_follows_allow_writes():
    from types import SimpleNamespace

    from multibus.devices import device_runtime
    dev = SimpleNamespace(id='hp', write_locked=False)
    sec = SimpleNamespace(allow_writes=False)
    config = SimpleNamespace(security=sec, get_device=lambda i: dev)
    gate = device_runtime.setup_gate_for(config, dev)
    assert "writes are off" in gate()
    sec.allow_writes = True
    assert gate() is None


def test_a_forced_invalidation_skips_a_failed_runs_retry_pause(monkeypatch):
    """At boot the device is down and the run fails (retry in 60 s); when it
    comes back, the setup must go out at once, not a minute of refusals later."""
    monkeypatch.setattr(device_setup.time, "sleep", lambda s: None)
    now = [1000.0]
    monkeypatch.setattr(device_setup.time, "monotonic", lambda: now[0])

    class Conn:
        ok, writes = False, []

        def write(self, address, register_type="holding", values=None, **kw):
            self.writes.append(address)
            return (True, None) if self.ok else (False, "timeout")
    c = Conn()
    r = SetupRunner(c, STEPS, "hp")
    assert r.ensure() is False                  # failed: next try in RETRY_S
    c.ok = True
    now[0] += 5
    r.invalidate("device back after an outage", force=True)
    assert r.ensure() is True


def test_a_siblings_read_error_does_not_make_a_healthy_unit_reconnecting():
    """Review of ADR-0060: one unit's exception clears the SHARED transport flag;
    a sibling whose own last read succeeded is still connected."""
    a, b = _modbus_client('192.0.2.85'), _modbus_client('192.0.2.85')
    assert a.connection._tp is b.connection._tp
    a.connection.last_success_ts = 100.0          # pv-u1: read fine
    b.connection.last_success_ts = 90.0
    b.connection.last_failure_ts = 101.0          # pv-u4: timed out → clears the shared flag
    a.connection.connected = False
    assert a.connected is True
    assert b.connected is False
    a.disconnect()
    assert a.connected is False                   # letting go still wins
    b.disconnect()


def test_a_failing_run_does_not_overwrite_a_forced_invalidation(monkeypatch):
    monkeypatch.setattr(device_setup.time, "sleep", lambda s: None)
    now = [1000.0]
    monkeypatch.setattr(device_setup.time, "monotonic", lambda: now[0])
    holder = {}

    class Conn:
        def write(self, address, register_type="holding", values=None, **kw):
            # the device returns while the run's frames fail
            holder['r'].invalidate("device back after an outage", force=True)
            return False, "timeout"
    r = SetupRunner(Conn(), STEPS, "hp")
    holder['r'] = r
    assert r.ensure() is False
    assert r._next_try == 0.0                     # not pushed 60 s out by the failed run
