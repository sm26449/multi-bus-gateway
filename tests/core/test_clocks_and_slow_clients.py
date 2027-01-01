# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Elapsed time where time elapses, and a bound on what one slow client may hold
(CX-NORTH-05, CX-RES-03/04/05/06, CX-CFG-05/06)."""
import asyncio
from types import SimpleNamespace

from tests.devices.test_devices import write_config


def test_a_repeated_alert_waits_real_seconds(monkeypatch):
    from multibus.outputs.alerting import alerts
    wall, mono = [10000.0], [50.0]
    monkeypatch.setattr(alerts, 'time', SimpleNamespace(time=lambda: wall[0], monotonic=lambda: mono[0]))
    mgr = alerts.AlertManager({'enabled': True, 'min_interval_s': 300})
    sent = lambda: len(mgr._recent)                                                    # noqa: E731
    mgr.fire('warn', 'k', 's', 'm')
    wall[0], mono[0] = 10000 + 7200, 50 + 10              # the clock jumps ahead: ten seconds passed
    mgr.fire('warn', 'k', 's', 'm')
    assert sent() == 1
    wall[0], mono[0] = 3101, 50 + 301                     # and back: five minutes passed
    mgr.fire('warn', 'k', 's', 'm')
    assert sent() == 2 and mgr._recent[-1]['ts'] == 3101


def test_the_process_is_never_younger_than_nothing(monkeypatch):
    from multibus.api import resources
    monkeypatch.setattr(resources, '_APP_START_MONO', 1000.0)   # whole seconds: start + 5 + 295 - start is 299.99… for some
    mono = [1005.0]
    monkeypatch.setattr(resources, 'time', SimpleNamespace(monotonic=lambda: mono[0], time=lambda: 0.0))
    resources._read_self_resources()
    mono[0] += 295
    got = resources._read_self_resources()
    assert got['uptime_s'] == 300 and got['cpu_pct'] is not None


def test_a_receiver_away_for_days_is_still_asked_every_five_minutes():
    from multibus.outputs.alerting.episodes import PAUSE_MAX_S, EpisodeLedger, EpisodeSender
    ledger = EpisodeLedger()
    ledger.note_open('k', episode='dev:k', type='down', resolved_type='up', context={})
    now = [0.0]
    sender = EpisodeSender(ledger, lambda *_: {'transport': True}, clock=lambda: now[0])
    sender._pause_level = 5000
    sender.step()
    assert sender._pause_until == now[0] + PAUSE_MAX_S


def test_a_slow_client_holds_a_bounded_number_of_messages():
    from multibus.api import WebSocketManager

    class Client:
        def __init__(self, stuck=False):
            self.got, self.gate, self.now, self.most, self.code = [], asyncio.Event(), 0, 0, None
            if not stuck:
                self.gate.set()

        async def send_text(self, d):
            self.now += 1
            self.most = max(self.most, self.now)
            await self.gate.wait()
            self.got.append(d)
            self.now -= 1

        async def close(self, code=1000):
            self.code = code

    async def run():
        m = WebSocketManager()
        quick, slow = Client(), Client(stuck=True)
        m.active_connections = {quick, slow}
        first = [asyncio.create_task(m.broadcast({'n': n})) for n in range(10)]
        await asyncio.sleep(0.01)
        assert len(quick.got) == 10 and slow.most == 1     # one send at a time, the other unhindered
        slow.gate.set()
        await asyncio.gather(*first)
        assert slow.got == quick.got == [f'{{"n": {n}}}' for n in range(10)]     # in order, none lost
        assert not m._pending
        slow.gate.clear()
        more = [asyncio.create_task(m.broadcast({'n': n})) for n in range(m.MAX_PENDING + 5)]
        await asyncio.sleep(0.01)
        assert m.active_connections == {quick, slow}       # a burst alone drops nobody
        m.STUCK_S = 0.0
        more.append(asyncio.create_task(m.broadcast({'n': -1})))
        await asyncio.sleep(0.01)
        assert slow not in m.active_connections and slow.code == 1011 and quick in m.active_connections
        slow.gate.set()
        await asyncio.gather(*more)
        assert len(quick.got) == 10 + m.MAX_PENDING + 6 and not m._pending and not m._sending
    asyncio.run(run())


def test_a_device_made_again_starts_its_own_time():
    from multibus.devices.device_registry import DeviceRegistry
    reg = DeviceRegistry('p', {})
    reg.state_since['m'] = ('ok', 1.0)
    reg.remove('m')
    assert reg.state_since == {}


def test_two_unreadable_files_are_not_a_recovery(tmp_path):
    from multibus.core.config import Config
    cfg = write_config(tmp_path)
    path = cfg.config_path
    path.with_suffix('.yaml.good').write_text(path.read_text())
    path.write_text('{')
    st = Config(str(path)).config_status()
    assert st['healed_from_snapshot'] is True and st['saves_disabled'] is True
    path.with_suffix('.yaml.good').write_text('{')
    st = Config(str(path)).config_status()
    assert st['healed_from_snapshot'] is False and st['saves_disabled'] is True and st['healthy'] is False


def test_a_timezone_that_could_not_be_saved_is_not_used(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    from multibus.core import clock
    cfg = write_config(tmp_path)
    fake = SimpleNamespace(publish_callback=None, connected=False, disconnect=lambda: None)
    app, _ = create_api(cfg, fake, None, None, devices=[(d, fake) for d in cfg.devices])
    client, before, asked = TestClient(app, raise_server_exceptions=False), cfg.ui.timezone, []
    monkeypatch.setattr(clock, 'set_timezone', asked.append)

    def full(*a, **k):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(cfg, 'save_yaml_config', full)
    assert client.post('/api/config/general', json={'timezone': 'Europe/Paris'}).status_code >= 500
    assert cfg.ui.timezone == before and asked == []


def test_a_client_that_is_only_slow_does_not_fall_behind_for_ever(monkeypatch):
    from multibus.api import WebSocketManager
    monkeypatch.setattr(WebSocketManager, 'BEHIND_S', 0.3)

    class Slow:
        got, code = 0, None

        async def accept(self):
            pass

        async def send_text(self, _d):
            await asyncio.sleep(0.05)
            self.got += 1

        async def close(self, code=1000):
            self.code = code

    async def go():
        m, c = WebSocketManager(), Slow()
        await m.connect(c)
        most, tasks = 0, []
        for i in range(150):
            tasks.append(asyncio.create_task(m.broadcast({'i': i})))
            await asyncio.sleep(0.005)
            most = max(most, len(m._pending.get(c) or ()))
        await asyncio.gather(*tasks)
        await asyncio.sleep(0)
        return m, c, most
    m, c, most = asyncio.run(go())
    assert c not in m.active_connections and c.code == 1011 and most < 100
