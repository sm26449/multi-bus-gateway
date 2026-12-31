# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The files of the page: one asked for under its stamp (``?v=``) is kept by the browser, so a
phone that opens the page again asks for none of the seventy scripts and sheets."""
from urllib.parse import parse_qs

from fastapi.staticfiles import StaticFiles

from multibus.api.ui_assets import KEEP


class KeptStatic(StaticFiles):
    async def get_response(self, path, scope):
        res = await super().get_response(path, scope)
        stamp = parse_qs((scope.get("query_string") or b"").decode("latin-1")).get("v", [""])[0]
        # only the stamp the file has now: an old page asking for a new file must not keep it as the old
        try:
            _full, st = self.lookup_path(path)
        except Exception:  # noqa: BLE001 — no such file: its own answer stands
            return res
        if st is not None and stamp == str(int(st.st_mtime)) and res.status_code in (200, 304):
            res.headers["Cache-Control"] = KEEP
        return res
