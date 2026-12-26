# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later

"""A fake serial port opened the way a listener opens a real one: built without a path, its RTS
and DTR lowered, and only then opened (multibus/transports/listening.py)."""


def opened_late(make):
    """``make(port=…, **settings)``, called at open() — and only with both lines already low."""
    class Port:
        def __init__(self, port=None, **kw):
            self.__dict__.update(port=port, _kw=kw, _real=None, rts=True, dtr=True)
            if port is not None:
                self.open()

        def open(self):
            assert self.rts is False and self.dtr is False, 'the port was opened with a line that may drive the bus'
            self.__dict__['_real'] = make(port=self.port, **self._kw)

        def __getattr__(self, name):
            return getattr(self.__dict__['_real'], name)
    return Port
