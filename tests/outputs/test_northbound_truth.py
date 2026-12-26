# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What leaves the gateway says what was read, and when (CX-NORTH-02…07, CX-FLOW-04)."""
import asyncio
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from multibus.devices.device_patch import rest_push_clean
from tests.devices.test_devices_api import make_app, needs_tc
from tests.outputs.test_http_output import _seed


class Space:
    """An OPC UA address space in memory with one device, synced by hand."""

    def __init__(self, tmp_path):
        from multibus.outputs.opcua.server import OpcUaServer
        self.row = {'name': 'v', 'value': False, 'ts': time.time(), 'mono': time.monotonic(), 'interval': 5}
        self.store, self.name, self.declared = {1: self.row}, 'Before', ()
        self.sink = OpcUaServer(None, devices=lambda: [('m', self.name, True, 'ok', self.store, {}, self.declared)],
                                authenticate=lambda *_: None, config_dir=tmp_path)

    async def __aenter__(self):
        from asyncua import Server, ua
        self.ua, self.server = ua, Server()
        await self.server.init()
        self.idx = await self.server.register_namespace('urn:test')
        await self.sync()
        return self

    async def __aexit__(self, *a):
        return False

    async def sync(self):
        await self.sink._sync(self.server, self.idx, self.server.nodes.objects, self.ua)

    async def read(self):
        got = await self.sink._nodes['m', 'v'][0].read_data_value(raise_on_bad_status=False)
        return got.Value.Value, got.StatusCode.value


def _opc(coro):
    pytest.importorskip('asyncua')
    return asyncio.run(coro)


def test_a_value_the_device_no_longer_has_is_not_good(tmp_path):
    async def go():
        async with Space(tmp_path) as s:
            code = s.ua.StatusCodes
            assert await s.read() == (False, code.Good)
            node = s.sink._nodes['m', 'v'][0]
            s.store.clear()
            await s.sync()
            assert await s.read() == (False, code.UncertainLastUsableValue)     # a reload empties it too
            s.sink._missing['m', 'v'] -= 61
            await s.sync()
            assert await s.read() == (None, code.BadDataUnavailable)       # a Bad answer carries no value
            s.declared = [('v', 'V', '', 'Boolean')]              # still in its map: only not computed yet
            await s.sync()
            assert await s.read() == (False, code.UncertainLastUsableValue)
            s.store[1] = {**s.row, 'value': True, 'mono': time.monotonic()}
            await s.sync()
            assert await s.read() == (True, code.Good) and s.sink._nodes['m', 'v'][0] is node
            assert not s.sink._missing
    _opc(go())


@pytest.mark.parametrize('sent,want', [('false', False), ('True', True), ('off', False), (1, True), (0, False),
                                       ('defrosting', None), (7, None)])
def test_a_boolean_node_never_guesses(tmp_path, sent, want):
    async def go():
        async with Space(tmp_path) as s:
            s.row['value'] = sent
            await s.sync()
            value, status = await s.read()
            assert (value, status) == (want, s.ua.StatusCodes.Good) if want is not None \
                else status == s.ua.StatusCodes.BadTypeMismatch
    _opc(go())


def test_a_renamed_device_is_renamed_in_place(tmp_path):
    async def go():
        async with Space(tmp_path) as s:
            node = s.sink._dev_nodes['m']
            s.name = 'After'
            await s.sync()
            assert (await node.read_display_name()).Text == 'After' and s.sink._dev_nodes['m'] is node
    _opc(go())


@needs_tc
def test_a_feed_is_as_old_as_its_own_values(tmp_path):
    _cfg, client = make_app(tmp_path)
    assert client.post('/api/devices/umg512/http-output', json={'enabled': True}).status_code == 200
    assert client.get('/api/meters/umg512').json()['ts'] is None
    old = datetime.now() - timedelta(hours=1)
    _seed(client.app, 'current_values', 'umg512', 1, 'a', 1, ts=old - timedelta(minutes=5))
    _seed(client.app, 'current_values', 'umg512', 2, 'b', 2, ts=old)
    got = client.get('/api/meters/umg512').json()
    assert got['ts'] == old.isoformat() and got['stale'] is True
    assert client.get('/api/meters').json()['meters'][0]['ts'] == old.isoformat()


@pytest.mark.parametrize('timeout', ['five', 0.2, -1, 500, [1]])
def test_a_wrong_push_timeout_is_a_field_error(timeout):
    clean, errs = rest_push_clean({'enabled': False, 'timeout': timeout}, {}, '***', lambda p, k, d: p.get(k, d))
    assert clean == {} and len(errs) == 1 and errs[0].startswith('timeout:')


def test_a_live_row_carries_when_it_was_read(tmp_path):
    from fastapi.testclient import TestClient
    from multibus.api import create_api
    from tests.devices.test_devices import write_config
    cfg = write_config(tmp_path)
    fake = SimpleNamespace(publish_callback=None, connected=False, disconnect=lambda: None)
    app, _ = create_api(cfg, fake, None, None, devices=[(d, fake) for d in cfg.devices])
    reg = SimpleNamespace(name='power', label='P', unit='W', address=1, register_type='holding', aggregates=None)
    with TestClient(app) as client, client.websocket_connect('/ws') as ws:
        assert ws.receive_json()['type'] == 'init'
        fake.publish_callback('normal', {1: {'value': 123, 'register': reg, 'ts': 1000.0, 'mono': 1.0, 'interval': 5}})
        msg = ws.receive_json()
    assert msg['values']['1']['ts'] == 1000.0 and msg['ts'] > 1000.0
