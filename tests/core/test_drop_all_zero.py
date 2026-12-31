# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Data-readiness gate: an all-zero frame (a sleepy inverter answering a read)
is dropped so 0 V/0 W never reads as real data. Off by default; needs >=2
numeric values all exactly zero."""
from types import SimpleNamespace
from unittest.mock import MagicMock

from multibus.config import SelectedRegister
from multibus.modbus_client import RegisterPoller
from multibus.register_parser import RegisterParser


def _regs(n, dt="uint16"):
    return [SelectedRegister(address=a, name=f"r{a}", label="", unit="V",
                             data_type=dt, poll_group="realtime") for a in range(n)]


def _poller(regs, drop_all_zero=False):
    conn = MagicMock()
    conn.config = SimpleNamespace(drop_all_zero=drop_all_zero, max_gap=10,
                                  illegal_registers=[])
    return RegisterPoller("realtime", 1, regs, conn, RegisterParser(),
                          publish_callback=lambda *a: None)


def test_all_zero_frame_dropped_when_enabled():
    p = _poller(_regs(3), drop_all_zero=True)
    p.connection.read_registers.return_value = [0, 0, 0]      # asleep
    assert p._poll_registers() == {}


def test_any_nonzero_publishes_normally():
    p = _poller(_regs(3), drop_all_zero=True)
    p.connection.read_registers.return_value = [0, 230, 0]    # voltage present → awake
    out = p._poll_registers()
    assert set(out) == {0, 1, 2} and out[1]["value"] == 230


def test_off_by_default_keeps_zeros():
    p = _poller(_regs(3), drop_all_zero=False)
    p.connection.read_registers.return_value = [0, 0, 0]
    out = p._poll_registers()
    assert set(out) == {0, 1, 2}                              # published as-is


def test_single_register_zero_is_not_dropped():
    # a lone legitimate 0 (a single-register group) must not be withheld
    p = _poller(_regs(1), drop_all_zero=True)
    p.connection.read_registers.return_value = [0]
    assert set(p._poll_registers()) == {0}


def test_a_sleeping_devices_zeros_never_reach_the_scale_factors():
    """SF-SLEEP-1: the cache is the whole device's: a group that wakes first read 7500 for 75."""
    for sentinel in (None, [0]):
        regs = _regs(2) + [SelectedRegister(address=2, name="sf", label="", unit="", data_type="int16", poll_group="slow",
                                            nan=sentinel)]
        fast = SelectedRegister(address=9, name="w", label="", unit="W", data_type="uint16", poll_group="fast", scale_from="sf")
        slow_p, fast_p = _poller(regs, drop_all_zero=True), _poller([fast], drop_all_zero=True)
        slow_p._sf_refs = fast_p._sf_refs = {"sf"}
        slow_p._sf_last_good = fast_p._sf_last_good
        slow_p.connection.read_registers.return_value = [230, 1, 0xFFFE]
        slow_p._poll_registers()
        fast_p.connection.read_registers.return_value = [7500]
        assert fast_p._poll_registers()[9]["value"] == 75
        slow_p.connection.read_registers.return_value = [0, 0, 0]         # asleep
        slow_p._poll_registers()
        assert fast_p._poll_registers()[9]["value"] == 75, sentinel
        slow_p.connection.read_registers.return_value = [230, 1, 0]       # awake, and it says 0
        slow_p._poll_registers()
        got = fast_p._poll_registers()
        assert (got[9]["value"] == 7500) if sentinel is None else (got == {})


def test_config_round_trip(tmp_path):
    import yaml
    from multibus.config import Config
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(yaml.safe_dump({"modbus": {"host": "1.2.3.4", "drop_all_zero": True}}))
    c = Config(str(cfg_path))
    assert c.modbus.drop_all_zero is True
    assert c.to_dict()["modbus"]["drop_all_zero"] is True
