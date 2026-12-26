# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Small readers for request bodies, shared by every route."""
from __future__ import annotations

import math
from typing import Any, Dict

from fastapi import HTTPException

_REQUIRED = object()


def number(payload: Dict[str, Any], key: str, default: Any = None, *, low: Any = None, high: Any = None,
           whole: bool = False) -> Any:
    """A finite number inside its bounds, or a 422 that names the field: a word, NaN or infinity was
    an internal error (500), or was stored and broke the next answer. Absent or null: ``default``."""
    v = payload.get(key)
    if v is None or v == '':
        return default
    try:
        n = float(v) if not isinstance(v, bool) else float('nan')
    except (TypeError, ValueError, OverflowError):
        n = float('nan')
    said = f"{key}: a {'whole ' if whole else ''}number"
    if low is not None and high is not None:
        said += f", {low} to {high}"
    elif low is not None:
        said += f", {low} or more"
    if (not math.isfinite(n) or (whole and n != int(n)) or (low is not None and n < low)
            or (high is not None and n > high)):
        raise HTTPException(status_code=422, detail={"errors": [said], "fields": {key: said}})
    return int(n) if whole else n


def flag(payload: Dict[str, Any], key: str, default: Any = _REQUIRED) -> bool:
    """A yes/no field as a JSON true/false — nothing else. ``bool("false")``
    is True in Python: a client sending the string once ENABLED what it
    meant to disable (a command, a rule). A missing key takes ``default``;
    with no default it is refused."""
    if key not in payload or payload[key] is None:
        if default is _REQUIRED:
            raise HTTPException(status_code=422, detail={
                "errors": [f"{key}: say true or false"], "fields": {key: "true or false"}})
        return default
    v = payload[key]
    if isinstance(v, bool):
        return v
    raise HTTPException(status_code=422, detail={
        "errors": [f"{key}: true or false (got {v!r})"], "fields": {key: "true or false"}})
