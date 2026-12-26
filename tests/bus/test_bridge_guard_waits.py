# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A bridge that is off keeps only its own buses waiting (AUD-ACQ-8)."""
import threading
from types import SimpleNamespace

import pytest

from multibus.transports.serial import bridge_guard as bg


@pytest.fixture
def two_bridges(monkeypatch):
    bg.reset()
    release, asked, inside = threading.Event(), [], threading.Event()

    def fetch(url, token):
        asked.append(url)
        if '192.0.2.1:' in url:
            inside.set()
            release.wait(10)
            raise OSError('timed out')
        return [{'stable_id': 'B', 'tcp_port': 7001, 'status': 'ok'}]
    monkeypatch.setattr(bg, '_fetch', fetch)
    monkeypatch.setattr(bg, '_bridges', {h: {'url': f'http://{h}:7000', 'token': '', 'bridge': h}
                                         for h in ('192.0.2.1', '192.0.2.2')})
    yield SimpleNamespace(release=release, asked=asked, inside=inside)
    release.set()
    bg.reset()


def bus(host, adapter):
    return SimpleNamespace(host=host, port=7001, adapter=adapter)


def _run(fn):
    out = []
    t = threading.Thread(target=lambda: out.append(fn()), daemon=True)
    t.start()
    t.join(5)
    return out


def test_the_other_bridge_and_the_page_do_not_wait(two_bridges):
    slow = threading.Thread(target=lambda: bg.allow(bus('192.0.2.1', 'A')), daemon=True)
    slow.start()
    assert two_bridges.inside.wait(5)
    assert _run(lambda: bg.allow(bus('192.0.2.2', 'B'))) == [True]
    assert _run(bg.problems) == [[]]
    two_bridges.release.set()
    slow.join(5)
    assert [p['status'] for p in bg.problems()] == ['unverified']


def test_a_silence_is_remembered_from_its_end(two_bridges, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(bg, 'time', SimpleNamespace(monotonic=lambda: clock[0], time=lambda: 0.0))

    def fetch(url, token):
        two_bridges.asked.append(url)
        clock[0] += 3.0                                # the time-out itself
        raise OSError('timed out')
    monkeypatch.setattr(bg, '_fetch', fetch)
    for _ in range(4):
        assert bg.allow(bus('192.0.2.1', 'A')) is True
    assert len(two_bridges.asked) == 1
