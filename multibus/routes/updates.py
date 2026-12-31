# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""New versions of our own projects: said here, installed by nobody (ADR-0081)."""
from __future__ import annotations

from typing import Dict

from fastapi import APIRouter, Body, HTTPException


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["system"])
    watch = ctx.app.state.update_watch

    @r.get("/api/updates")
    async def get_updates():
        """Whether the question is on, and for each project the latest stable release, its date and its page."""
        return watch.status()

    @r.post("/api/updates/hide")
    def hide_update(payload: Dict = Body(...)):
        """"Not now": ``{project, version}`` is not said again until the next version."""
        project, version = payload.get("project"), payload.get("version")
        if not isinstance(project, str) or not isinstance(version, str):
            raise HTTPException(status_code=422, detail="project and version: which one is not to be said again")
        if not watch.hide(project, version):
            raise HTTPException(status_code=409, detail="another version is the latest one by now: read the page again")
        return watch.status()

    return r
