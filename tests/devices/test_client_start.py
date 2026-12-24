# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""A started client is owned (ADR-0062 D6, CX-FLOW-02): one that was let go
before its background start got to run never starts polling."""
import threading
import time

from multibus.devices import client_start
from multibus.transports.modbus import modbus_client as mc


class Client:
    def __init__(self, gate=None):
        self.calls, self.gate = [], gate

    def connect(self):
        self.calls.append('connect')
        if self.gate:
            self.gate.wait(5)
        return True

    def start_polling(self):
        self.calls.append('poll')

    def disconnect(self):
        self.calls.append('disconnect')


def test_a_client_let_go_before_its_start_never_starts():
    c = Client()
    client_start.retire(c)
    assert client_start.start(c) is None
    assert c.calls == ['disconnect']


def test_a_client_let_go_while_it_connects_is_closed_again_and_never_polls():
    gate = threading.Event()
    c = Client(gate)
    t = threading.Thread(target=client_start.start, args=(c,), daemon=True)
    t.start()
    while 'connect' not in c.calls:
        time.sleep(0.005)
    client_start.retire(c)
    gate.set()
    t.join(5)
    assert 'poll' not in c.calls and c.calls[-1] == 'disconnect'


def test_a_client_that_started_is_stopped():
    c = Client()
    assert client_start.start(c) is True
    client_start.retire(c)
    assert c.calls == ['connect', 'poll', 'disconnect']


def _conn(host='192.0.2.50', unit=1):
    from multibus.core.config import ModbusConfig
    return mc.ModbusConnection(ModbusConfig(host=host, port=502, unit_id=unit))


class Sock:
    def __init__(self):
        self.open = True

    def connect(self):
        return True

    def close(self):
        self.open = False

    def is_socket_open(self):
        return self.open


def test_a_unit_gives_up_the_shared_socket_once(monkeypatch):
    """Design review 2: two releases of one unit took its sibling's claim, and
    the next device opened a second connection to the same master."""
    monkeypatch.setattr(mc.ModbusConnection, '_new_client', lambda self: Sock())
    a, b = _conn(unit=1), _conn(unit=2)
    assert b.connect() and a._tp is b._tp and a._tp.users == 2
    a.disconnect()
    a.disconnect()
    assert b._tp.users == 1 and b.connected and b.client.open
    c = _conn(unit=3)
    assert c._tp is b._tp
    # a unit that comes back (a standby made active) holds its share again
    assert a.connect() and a._tp is b._tp and b._tp.users == 3
    for x in (a, b, c):
        x.disconnect()
    assert mc.lane_key('192.0.2.50', 502, 0) not in mc._TRANSPORTS


def test_a_retired_connection_does_not_open_again(monkeypatch):
    opened = []
    monkeypatch.setattr(mc.ModbusConnection, '_new_client', lambda self: opened.append(1) or Sock())
    a = _conn('192.0.2.51')
    a._retired = True
    a.disconnect()
    assert a.connect() is False and opened == []
