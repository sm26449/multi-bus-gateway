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
#
"""Helpers used by more than one route module (and, transitionally, by the
closure routes still living in api.py)."""
from __future__ import annotations

import contextlib
import hmac
from dataclasses import dataclass
from operator import attrgetter
from typing import Optional


def secrets_visible(request, auth_state, api_key: str) -> bool:
    """True when the caller may see URL-embedded secrets in a GET response.

    Mirrors the with-secrets export gate: a proven admin when login is on, or
    a presented valid API key when login is off. ``role is None`` (auth off)
    is NOT admin — on an API_KEY-"secured" box the key guards writes only, so
    an anonymous GET must receive the redacted form (the old
    ``role not in ("viewer", "operator")`` check handed it the secrets)."""
    if auth_state is not None and auth_state.enabled:
        return getattr(request.state, "role", None) == "admin"
    return bool(api_key) and hmac.compare_digest(
        request.headers.get("X-API-Key", ""), api_key)


def may_use_secrets(request, auth_state, api_key: str) -> bool:
    """True when the caller may have the stored secrets used or handed over:
    ``secrets_visible``, or a box with no login and no API key — it has
    nothing to hide behind (anyone may save a new host and keep the password)."""
    open_box = not (getattr(auth_state, "enabled", False) or api_key)
    return open_box or secrets_visible(request, auth_state, api_key)


def feeds_status(ctx, name: str, view) -> None:
    """Name a view as one of the Status page's feeds: ``/api/attention`` asks it
    too, under the name the page keeps its answer by (ADR-0080 A)."""
    feeds = getattr(ctx, 'status_feeds', None)
    if feeds is None:
        feeds = ctx.status_feeds = {}
    feeds[name] = view


@contextlib.contextmanager
def saved_or_undone(config, obj, *names: str):
    """Settings changed in memory and written in one step: a save that fails puts
    the old values back, so a GET never shows as stored what is not (ADR-0064).
    Not across a reload — what that loaded is newer (A5-08). A dotted name is an
    attribute of a section (``ui.timezone``): one save for more than one of them."""
    config._guard_apply()                         # before memory changes
    slots = [(attrgetter(s)(obj) if s else obj, n) for s, _, n in (x.rpartition('.') for x in names)]
    before, gen = [(o, n, getattr(o, n)) for o, n in slots], config.generation
    try:
        yield
        config.save_yaml_config()
    except Exception:
        if config.generation == gen:
            for o, n, v in before:
                setattr(o, n, v)
        raise


def blind_edit(request, auth_state, api_key: str, url: str, stored: str) -> str:
    """Why an address edited from its redacted form must not be stored ('' = it
    may): the credentials its editor could not see would be lost (ADR-0064)."""
    from ..core.redact import drops_userinfo, holds_mask
    if not url or not stored or url == stored:
        return ''
    if holds_mask(url) and not holds_mask(stored):
        return "it still holds the mask (***) in place of its secret — enter the whole address"
    # only a logged-in admin was shown the whole address for certain: with an API
    # key and no login the page's reads carry no key, its writes do
    saw_it = getattr(auth_state, "enabled", False) and getattr(request.state, "role", None) == "admin"
    if not saw_it and drops_userinfo(url, stored):
        return ("the stored address holds a user and password this page cannot show — enter them again "
                "(to remove them: save an empty address first)")
    return ''


def device_influx(config, device: str):
    """Resolve a device OR ENDPOINT id to its (bucket, device_tag) for InfluxDB
    reads. Primary / absent → (None, None) so queries hit the default bucket
    with no device filter (byte-identical to the single-device path).

    An endpoint resolves like a device: it writes its own aggregate series into the
    endpoint's bucket tagged ``device=<endpoint id>``, so an endpoint total charts
    exactly the way a unit's does.

    An id that is neither raises ``ValueError`` — returning (None, None) sent
    the query to the PRIMARY's bucket with no filter, so a typo answered with
    somebody else's data instead of saying it did not know the device.
    """
    if not device and not config.primary_id:
        # no device named and no primary (ADR-0024): the default bucket with no
        # device filter would answer with every device's series mixed
        raise ValueError("no device given, and this gateway has no primary device")
    if not device or device == config.primary_id:
        return None, None
    dev = config.get_device(device)
    if dev is not None:
        return dev.influxdb_bucket, dev.influxdb_device_tag
    endpoint = None
    if hasattr(config, "get_raw_endpoint"):
        endpoint = config.get_raw_endpoint(device)
    if endpoint is not None:
        from ..devices.endpoint_aggregator import endpoint_bucket
        return endpoint_bucket(endpoint, device), device
    raise ValueError(f"unknown device or endpoint: {device!r}")


@dataclass(frozen=True)
class HistorySource:
    """Where the history of a device or of an installation's totals is kept, and how it is read."""
    bucket: Optional[str]
    device_tag: Optional[str]
    aggregate: bool               # an installation's totals are fields of their own
    hold: float                   # how long a value stands with nothing after it (ADR-0078)


def history_source(config, device: str) -> HistorySource:
    """404 for an id that is neither a device nor an installation."""
    from fastapi import HTTPException
    from multibus.devices import history_buckets
    try:
        bucket, tag = device_influx(config, device)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    dev = config.get_device(device or config.primary_id) if (device or config.primary_id) else None
    hold = (history_buckets.device_hold(config, dev) if dev is not None
            else history_buckets.endpoint_hold(config, config.get_raw_endpoint(device) or {}))
    return HistorySource(bucket, tag, bool(device) and dev is None, hold)


def history_db(ctx):
    """The publisher history is read through; 503 when InfluxDB is off."""
    from fastapi import HTTPException
    pub = ctx.influxdb_publisher              # request-time (rebindable)
    if pub is None or not pub.config.enabled:
        raise HTTPException(status_code=503, detail="InfluxDB not enabled")
    return pub


def influx_failed(res: dict):
    """The refusal for a history read that came back with ``error``: 503 the database is off,
    502 it did not answer (``detail`` = ``{error, why}``, core/why.py), 400 the question is wrong."""
    from fastapi import HTTPException
    if res.get("why"):
        return HTTPException(status_code=502, detail={"error": res["error"], "why": res["why"]})
    return HTTPException(status_code=503 if "disabled" in res["error"] else 400, detail=res["error"])


def device_asleep(dev_cfg, client, get_template) -> bool:
    """What every page says of a device: asleep. A unit of an installation is judged by the
    installation's totals (the same rule), a device on its own here."""
    from multibus.core import clock
    from multibus.devices import endpoint_aggregator
    from multibus.devices.device_registry import client_is_live
    from multibus.outputs.alerting import sun_sleep
    ep = getattr(dev_cfg, "endpoint_id", "") or ""
    if ep:
        return dev_cfg.id in endpoint_aggregator.asleep_units(ep)
    if client is None or not sun_sleep.sleeps_with_sun(dev_cfg, get_template) or client_is_live(client):
        return False
    try:
        seen = (client.get_stats() or {}).get("last_success_ts")
    except Exception:  # noqa: BLE001 — not known: as one never read
        seen = None
    return sun_sleep.quiet_is_sleep(dev_cfg, get_template, None if seen is None else max(0.0, clock.now() - seen))
