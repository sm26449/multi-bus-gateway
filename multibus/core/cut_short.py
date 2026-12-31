# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A streamed answer that breaks off is seen to break off (ADR-0091).

Starlette's ``BaseHTTPMiddleware`` ends the answer properly when the stream behind it raised, and only
then raises: the client takes the half for the whole. This one stands outside all the others. A stream
that cannot go on calls ``cut(request)``, and the end of the answer is never sent: the connection
closes in the middle, which every client reports.
"""
from __future__ import annotations

KEY = 'mbg.cut_short'


class CutShort(Exception):
    pass


def cut(request) -> None:
    request.scope.get(KEY, {})['cut'] = True


class CutShortMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        said = scope[KEY] = {}

        async def careful(message):
            if said and message['type'] == 'http.response.body' and not message.get('more_body'):
                raise CutShort(f"{scope.get('path')}: the answer broke off, the connection is closed")
            await send(message)
        await self.app(scope, receive, careful)
