# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Bridges on the Devices page: the boxes a serial bus is reached through.

A bridge lists its buses (ports) and the devices on each; its health is the
box's own (our bridge answers /health) or, for a converter that has no API,
what its devices see. Adding one, the gateway says what to set on the box —
or, for our container, gives the exact command to start it on the host.
"""
from __future__ import annotations

import logging
import secrets
import threading
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, HTTPException, Request

from multibus.core import why
from multibus.core.redact import same_address
from multibus.devices.device_registry import client_verdict
from multibus.transports.serial.bridges import (FRAMING_PROTOCOL, TYPES, _crc16, _exchange, _mbap_ok,  # noqa: F401 — _crc16 is used by tests
                       _mbap_read, _rtu_ok, _rtu_read, public_view, validate_bridge)
from multibus.transports.serial import bridge_diag, bridge_guard
from multibus.transports.modbus import modbus_client
from multibus.transports.serial import bridges as bridge_api
from ..payload import flag, number
from ._shared import feeds_status, may_use_secrets

logger = logging.getLogger(__name__)

# keys the API adds to a bridge's port that are never the bridge's settings
_PORT_VIEW_KEYS = frozenset({"devices", "guard", "busy", "tapped", "wire", "diag", "stats"})


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["bridges"])
    config, registry = ctx.config, ctx.registry
    _health_cache: Dict[str, Any] = {}
    # line + transport health of every bus on our bridges, polled in the
    # background and served from its cache (bridge_diag.py, ADR-0017)
    diag = bridge_diag.BridgeDiag(
        config, registry, alert_mgr=getattr(ctx, "alert_mgr", None),
        publishers=lambda: (getattr(ctx, "mqtt_publisher", None),
                            getattr(ctx, "influxdb_publisher", None)))
    app = getattr(ctx, "app", None)
    if app is not None:
        app.state.bridge_diag = diag
        diag.start()

    def _bridge(bid: str) -> Dict:
        b = config.get_raw_bridge(bid)
        if b is None:
            raise HTTPException(status_code=404, detail="bridge not found")
        return b

    _control_url = bridge_api.control_url
    _api_get = bridge_api.api_get

    def _device_health(dev_id: str) -> str:
        for d, c in registry:
            if d.id == dev_id:
                if not d.enabled:
                    return "disabled"
                return client_verdict(c)[0]              # the word every page shows (ADR-0054)
        return "idle"

    _checking: set = set()

    def _refresh_health(b: Dict) -> None:
        if b["id"] in _checking:
            return
        _checking.add(b["id"])

        def run():
            try:
                h = _api_get(b, "/health", timeout=3)
                warn = h.get("warnings")            # a stale device-rule slot (ADR-0016)
                if isinstance(warn, int):
                    warn = [f"{warn} warning(s) — see the bridge's log"]
                st = {"status": "online" if h.get("status") == "ok" and not warn else "degraded",
                      "detail": h.get("reason") or "; ".join(warn or []),
                      "version": h.get("version", ""), "source": "bridge",
                      "update": bridge_api.update_for(b.get("type"), h.get("version"))}
            except Exception as e:  # noqa: BLE001
                logger.debug("bridge %s: %s", b["id"], e)
                said = why.said(e, b["host"])
                st = {"status": "offline", "detail": str(said), "why": why.wire(said), "source": "bridge"}
            _health_cache[b["id"]] = (time.monotonic(), st)
            _checking.discard(b["id"])
        threading.Thread(target=run, daemon=True, name=f"bridge-health-{b['id']}").start()

    def _status(b: Dict, devs: List) -> Dict:
        """The box's own word when it has an API; otherwise what its devices
        see — online if any reads, offline when every one of them fails."""
        t = TYPES.get(b.get("type"), {})
        if t.get("health") == "api":
            # asked in the background: a bridge that does not answer must not
            # hold up the Devices page (3 s per dead bridge, every refresh)
            hit = _health_cache.get(b["id"])
            if not hit or time.monotonic() - hit[0] >= 10:
                _refresh_health(b)
            return hit[1] if hit else {"status": "checking", "detail": "", "source": "bridge"}
        hs = [_device_health(d.id) for d in devs if d.enabled]
        if not hs:
            return {"status": "unknown", "detail": "no device reads through it yet", "source": "devices"}
        if any(h in ("ok", "degraded") for h in hs):
            return {"status": "online", "detail": "", "source": "devices"}
        return {"status": "offline", "detail": "none of its devices answers", "source": "devices"}

    def _busy_share(dev_id: str) -> Optional[float]:
        """How much of the bus this device took in the last minute: the time
        its transactions held the wire ÷ the window (0..1), as MEASURED —
        never the time it waited for its turn behind the others (D21)."""
        for d, c in registry:
            if d.id != dev_id or c is None or not d.enabled:
                continue
            try:
                return (c.get_stats() or {}).get("bus_occupancy")
            except Exception:  # noqa: BLE001
                return None
        return None

    def _bus_busy(devlist: List[Dict], polled: List) -> Optional[Dict]:
        """One value per bus: the wire time of its lane(s) over the last
        minute — taken once per lane, so N slaves never count the wire N
        times (buses.load_view, the same words /api/buses serves)."""
        from ..devices.buses import load_view
        occ = None
        for d in polled:
            host = getattr(d.connection, "host", None)
            if host:
                occ = modbus_client.bus_occupancy(host, int(d.connection.port))
                break
        return load_view(occ, [x.get("bus_share") for x in devlist],
                         devices=sum(1 for x in devlist if not x.get("tap")))

    def _tap_wire(dev_id: str) -> Optional[Dict]:
        """What a tap hears on its bus: frames, CRC errors, the link."""
        for d, c in registry:
            if d.id == dev_id and c is not None and hasattr(c, "get_stats"):
                try:
                    st = c.get_stats() or {}
                except Exception:  # noqa: BLE001
                    return None
                bus = st.get("bus") or {}
                # the shared reader's counters: the BUS's, the same for every
                # tap on it — read once, never summed over them (TAP-DIAG-2)
                return {"frames": bus.get("frames", 0),
                        "crc_errors": bus.get("crc_errors",
                                              (st.get("error_counts") or {}).get("crc_errors", 0)),
                        "error": bus.get("open_error", ""),
                        **{k: bus.get(k, 0) for k in ("orphan_frames", "exception_responses",
                                                      "resync_dropped_bytes", "unpaired_responses",
                                                      "paired_across_junk")}}
        return None

    def _bus(bridge_id: str, port: int) -> str:
        host = str((config.get_raw_bridge(bridge_id) or {}).get("host", "") or "").strip().lower()
        return f"{host}:{int(port)}"

    def _listened(bus: str) -> List[str]:
        """The enabled devices only listening on this bus (bus_claims.py,
        ADR-0025): the one claim every transmitting path asks."""
        from multibus.transports.serial.bus_claims import listeners
        return listeners(config, bus, getattr(ctx, "template_registry", None))

    def _other_protocol(bus: str) -> List[str]:
        """Devices reading this bus in another protocol through the bridge's
        host and port: a Seplos V2 bus, where a Modbus frame is noise to the packs."""
        from multibus.transports.serial.bus_claims import bus_of, same_bus
        from ..core.config import VIRTUAL_MAP_OVER_TCP
        return [d.id for d in config.devices
                if d.protocol in VIRTUAL_MAP_OVER_TCP and same_bus(bus_of(d.protocol, d.connection), bus)]

    def _refuse_if_tapped(bridge_id: str, port: int, what: str) -> None:
        from multibus.transports.serial.bus_claims import refusal_detail
        bus = _bus(bridge_id, port)
        taps = _listened(bus)
        if taps:
            raise HTTPException(status_code=409, detail=refusal_detail(what, bus, taps))
        other = _other_protocol(bus)
        if other:
            raise HTTPException(status_code=409, detail={"errors": [
                f"{what} would transmit on a bus read in another protocol ({', '.join(other)}): "
                f"a Modbus question there is noise to its devices"]})

    def _diag_brief(bridge_id: str, port: int) -> Optional[Dict]:
        """The bus's diagnosis and the few numbers the card shows (the whole
        story is GET /api/bridges/<id>/diagnostics)."""
        v = diag.port_view(bridge_id, port)
        if v is None:
            return None
        st = v.get("stats") or {}
        return {"diagnosis": v["diagnosis"], "rates": v.get("rates") or {},
                "client": (st.get("client") or {}).get("address") if st.get("client") else None,
                "silent_s": st.get("silent_s"), "connects_10min": st.get("connects_10min"),
                "line": st.get("line"), "line_note": st.get("line_note", ""),
                "sampled_ts": v.get("sampled_ts"), "supported": v.get("supported"),
                "error": v.get("error", ""), "error_why": v.get("error_why")}

    def _view(b: Dict, deep: bool = False) -> Dict:
        devs = config.bridge_devices(b["id"])
        t = TYPES.get(b.get("type"), {})
        ports = {int(p["port"]): dict(p) for p in (b.get("ports") or []) if p.get("port")}
        on: Dict[int, List[Dict]] = {}
        for d in devs:
            on.setdefault(int(d.connection.port), []).append(
                {"id": d.id, "name": d.name, "unit_id": d.connection.unit_id,
                 "endpoint_id": d.endpoint_id, "health": _device_health(d.id),
                 "tap": d.protocol == "rtu_tap",
                 "bus_share": None if d.protocol == "rtu_tap" else _busy_share(d.id)})
        for p in on:
            ports.setdefault(p, {"port": p})
        out = public_view(b)
        out["type_name"] = t.get("name", b.get("type"))
        out["protocol"] = FRAMING_PROTOCOL.get(t.get("framing"), "")
        polled_on: Dict[int, List] = {}
        for d in devs:
            # every polled device of the bus names the same lane(s): host:port
            if d.protocol != "rtu_tap":
                polled_on.setdefault(int(d.connection.port), []).append(d)

        def busy(p, devlist):
            return _bus_busy(devlist, polled_on.get(p, []))
        def wire(devlist):
            # a tapped bus: the reader is shared, so any of its taps tells
            taps = [x for x in devlist if x.get("tap")]
            return _tap_wire(taps[0]["id"]) if taps else None
        out["ports"] = [{**ports[p], "devices": sorted(on.get(p, []), key=lambda x: x["unit_id"]),
                         "guard": bridge_guard.state(str(b.get("host", "")), p),
                         "diag": _diag_brief(b["id"], p),
                         "busy": busy(p, on.get(p, [])),
                         "tapped": any(x.get("tap") for x in on.get(p, [])),
                         "wire": wire(on.get(p, []))}
                        for p in sorted(ports)]
        out["devices"] = len(devs)
        out["state"] = _status(b, devs)
        return out

    # ── bus diagnostics (ADR-0017) ─────────────────────────────────────────
    @r.get("/api/bridges/{bridge_id}/diagnostics")
    def bridge_diagnostics(bridge_id: str):
        """Every bus of one bridge: the bridge's line and transport numbers,
        the gateway's own counters over the same window, the diagnosis, the
        bridge's recent events. From the poller's cache — never a fetch."""
        b = _bridge(bridge_id)
        if TYPES.get(b.get("type"), {}).get("discovery") != "api":
            raise HTTPException(status_code=422, detail={"errors": [
                "this kind of bridge has no API to report its line health"]})
        v = diag.bridge_view(bridge_id)
        return v or {"fetched_ts": None, "error": "", "supported": None, "ports": {},
                     "events": [], "poll_s": bridge_diag.POLL_S}

    # ── the bus guard: a bus whose adapter moved is not read ────────────────
    @r.get("/api/bridge-guard")
    def guard_problems():
        """Every bus the guard keeps off the wire now, with where its adapter
        went (bridge_guard.py)."""
        return {"problems": bridge_guard.problems()}

    @r.post("/api/bridge-guard/follow")
    def guard_follow(payload: Dict = Body(...)):
        """Follow the adapters of one bridge: every bus whose adapter is now
        on another port moves there, all at once (two swapped buses swap), and
        its devices restart on the right bus."""
        host = str(payload.get("host") or "")
        moves = bridge_guard.moves(host)
        if not moves:
            raise HTTPException(status_code=409, detail={"errors": [
                "nothing to follow: no bus of that bridge has its adapter on another port now"]})
        try:
            moved = config.follow_bus_adapters(host, moves)
        except ValueError as e:
            raise HTTPException(status_code=409, detail={"errors": [str(e)]})
        bridge_guard.forget(host)
        restart = getattr(ctx, "restart_devices", None)
        if moved and restart:
            restart(moved)
        return {"moved": {str(k): v for k, v in moves.items()}, "devices": moved}

    # ── types ────────────────────────────────────────────────────────────────
    @r.get("/api/bridge-types")
    def bridge_types():
        return {"types": list(TYPES.values())}

    # ── the bridges ──────────────────────────────────────────────────────────
    @r.get("/api/bridges")
    def list_bridges():
        return {"bridges": [_view(b) for b in config.bridges]}
    feeds_status(ctx, "bridges", list_bridges)

    # ── moving bridges between gateways ──────────────────────────────────────
    @r.get("/api/bridges/export")
    def export_bridges(request: Request):
        """Every bridge as YAML. Tokens ride along only for an admin (or a box
        with no login and no API key) — anyone holding one drives that bridge."""
        import yaml
        from fastapi import Response
        keep = may_use_secrets(request, ctx.auth_state, ctx.api_key)
        out = [{k: v for k, v in b.items() if keep or k != "token"} for b in config.bridges]
        body = ("# Multi-Bus Gateway bridges — import with Devices → Import bridges\n"
                + ("" if keep else "# tokens left out: re-enter them, or export as an admin\n")
                + yaml.safe_dump({"bridges": out}, sort_keys=False, allow_unicode=True))
        return Response(content=body, media_type="application/x-yaml",
                        headers={"Content-Disposition": 'attachment; filename="bridges.yaml"'})

    @r.post("/api/bridges/import")
    def import_bridges(payload: Dict = Body(...)):
        """``{yaml, apply, replace}``: every bridge checked first (new /
        replace / exists / invalid, with the reason); valid ones saved on
        apply. A bridge here that devices use keeps the buses they are on."""
        import yaml
        try:
            doc = yaml.safe_load(str(payload.get("yaml") or ""))
        except yaml.YAMLError as e:
            raise HTTPException(status_code=422, detail={"errors": [f"invalid YAML: {e}"]})
        items = doc.get("bridges") if isinstance(doc, dict) and "bridges" in doc else doc
        if isinstance(items, dict):
            items = [items]
        if not isinstance(items, list) or not items:
            raise HTTPException(status_code=422, detail={"errors": ["expected a `bridges:` list, or one bridge"]})
        apply, replace = flag(payload, "apply", False), flag(payload, "replace", False)
        out = []
        for i, raw in enumerate(items):
            if not isinstance(raw, dict):
                out.append({"id": f"#{i + 1}", "status": "invalid", "errors": ["not a mapping"]})
                continue
            bid = str(raw.get("id") or f"#{i + 1}")
            here = config.get_raw_bridge(bid)
            entry = {"id": bid, "name": raw.get("name", ""), "type": raw.get("type", "")}
            if here and not replace:
                out.append({**entry, "status": "exists", "errors": ["already here — tick replace to overwrite it"]})
                continue
            errs = validate_bridge(raw)
            if not errs and here:
                used = {int(d.connection.port) for d in config.bridge_devices(bid)}
                new_ports = {int(p["port"]) for p in (raw.get("ports") or []) if p.get("port")}
                lost = sorted(used - new_ports) if TYPES.get(raw.get("type"), {}).get("discovery") == "manual" else []
                if lost:
                    errs = [f"devices here use bus :{', :'.join(map(str, lost))}, which the file drops"]
            if errs:
                out.append({**entry, "status": "invalid", "errors": errs})
                continue
            if apply:
                try:
                    _save(dict(raw), here, imported=True)
                except HTTPException as e:
                    det = e.detail if isinstance(e.detail, dict) else {"errors": [str(e.detail)]}
                    errs = list(det.get("errors") or [])
                    if e.status_code == 409 and "leases" in det:
                        # a file cannot say "go on without it": the bridge's own edit can
                        errs[-1:] = ["nothing was changed — try again, or edit this bridge itself, where you can go on "
                                     "without the confirmation"]
                    out.append({**entry, "status": "invalid", "errors": errs})
                    continue
                out.append({**entry, "status": "replaced" if here else "created", "errors": []})
            else:
                out.append({**entry, "status": "replace" if here else "new", "errors": []})
        ok = sum(1 for x in out if x["status"] in ("new", "replace", "created", "replaced"))
        return {"applied": apply, "bridges": out, "ok": ok, "total": len(out)}

    @r.post("/api/bridges/discover")
    def discover_bridges(payload: Dict = Body(...)):
        """Look for bridges on a LAN range: our bridge by its /health, a
        converter by an open port of the kinds' ``lan_discovery`` lists, then
        one register asked of a unit (default 1) as RTU and as Modbus TCP.
        Hosts already added are listed, not knocked on."""
        from ..commissioning import discovery
        from multibus.transports.serial.bridges import discover
        try:
            hosts = discovery.hosts_from_cidr(str(payload.get("cidr", "") or ""),
                                              allow_nonlan=config.security.allow_nonlan_http_devices)
            unit = int(payload.get("unit_id", 1))
        except (TypeError, ValueError, OverflowError) as e:
            raise HTTPException(status_code=422, detail={"errors": [str(e)]})
        from multibus.transports.serial.bridges import lan_ports
        known = {str(b.get("host", "")).strip().lower(): b["id"] for b in config.bridges}
        # a host:port a device only listens to is not knocked on (ADR-0025)
        skipped = [{"host": h, "port": p, "listeners": ids} for h in hosts if h.lower() not in known
                   for p in lan_ports() for ids in [_listened(f"{h.lower()}:{p}")] if ids]
        found = discover(hosts, known=known, unit_id=unit,
                         skip={(s["host"].lower(), s["port"]) for s in skipped})
        return {"scanned": len(hosts), "found": found, **({"skipped": skipped} if skipped else {})}

    @r.get("/api/bridges/{bridge_id}")
    def get_bridge(bridge_id: str):
        return _view(_bridge(bridge_id))

    def _rewired(bridge_id: str, existing: Optional[Dict], raw: Dict, moves: Dict[int, int]) -> List[str]:
        """The devices this change takes to another wire, their components with
        them: their safe return would write to whatever answers there."""
        if not existing:
            return []
        whole = any(existing.get(k) != raw.get(k, existing.get(k)) for k in ("host", "type"))

        def ports(d):
            for c in [d.connection] + [s.connection for s in (d.sources or []) if getattr(s, "connection", None)]:
                try:
                    yield int(c.port)
                except (AttributeError, TypeError, ValueError):
                    pass
        out = {d.id for d in config.bridge_devices(bridge_id) if whole or any(p in moves for p in ports(d))}
        return sorted(out | {d.id for d in config.devices if d.component_of and d.component_of in out})

    def _save(raw: Dict, existing: Optional[Dict], imported: bool = False, force: bool = False) -> Dict:
        raw = {k: v for k, v in raw.items() if k not in ("state", "devices", "has_token",
                                                        "type_name", "protocol")}
        # what _view adds to a port is the gateway's own runtime view, never
        # the bridge's settings: the edit form sends the ports back as it got
        # them, and these must not land in config.yaml (FINDINGS BR-E1b-1)
        raw["ports"] = [{k: v for k, v in (p or {}).items() if k not in _PORT_VIEW_KEYS}
                        for p in (raw.get("ports") or [])]
        if (existing and not raw.get("token") and existing.get("token")
                and (not imported or (same_address(raw, existing)
                                      and str(raw.get("control_port", existing.get("control_port")))
                                      == str(existing.get("control_port"))))):
            # the form never sees it; the token is the bridge's own secret, so
            # it follows the bridge (by id) when its IP changes. An imported
            # file keeps the same-peer rule: it may move the bridge (ADR-0056 §4)
            raw["token"] = existing["token"]
        if existing:
            # which adapter each bus is (bridge_guard.py): the form never
            # carries it, an edit must not drop it; a bus whose port is
            # renumbered by hand is a different bus — re-learned, not carried
            had = {int(p["port"]): p for p in existing.get("ports") or [] if p.get("port")}
            for p in raw["ports"]:
                try:
                    n = int(p.get("port"))
                except (TypeError, ValueError, OverflowError):
                    continue
                # the bus's adapter and its own alert thresholds: the form
                # carries neither, an edit must not drop them
                for k in ("adapter", "alerts"):
                    if k not in p and n in had and had[n].get(k):
                        p[k] = had[n][k]
            if "alerts" not in raw and existing.get("alerts"):
                raw["alerts"] = existing["alerts"]
        t = TYPES.get(raw.get("type"), {})
        if t.get("serial_config") == "api" and not raw.get("token"):
            raw["token"] = secrets.token_urlsafe(24)   # made here, shown once in the setup
        errs = validate_bridge(raw)
        if errs:
            raise HTTPException(status_code=422, detail={"errors": errs})
        if existing and t.get("framing", "rtu") != "rtu" \
                and TYPES.get(existing.get("type"), {}).get("framing", "rtu") == "rtu":
            # a listened bus keeps its RTU framing (ADR-0025, ADD-7): its tap
            # would hear nothing, and another master owns that bus
            heard: Dict[str, int] = {}
            for p in existing.get("ports") or []:
                if p.get("port"):
                    for did in _listened(_bus(existing["id"], p["port"])):
                        heard.setdefault(did, int(p["port"]))
            if heard:
                one = len(heard) == 1
                raise HTTPException(status_code=409, detail={"errors": [
                    f"a {t.get('name', raw.get('type'))} frames {t.get('framing')}, not RTU — "
                    f"{', '.join(f'{d} (:{p})' for d, p in heard.items())} only "
                    f"{'listens' if one else 'listen'} on this bridge; disable or delete "
                    f"{'it' if one else 'them'} first, or keep the type"],
                    "listeners": list(heard)})
        # a bus renumbered in place (same row, new port) takes its devices
        # along; a bus that is gone while devices use it is refused
        moves: Dict[int, int] = {}
        if existing and t.get("discovery") == "manual":
            old = [int(p["port"]) for p in (existing.get("ports") or []) if p.get("port")]
            new = [int(p["port"]) for p in (raw.get("ports") or []) if p.get("port")]
            for i, o in enumerate(old):
                if o not in new and i < len(new) and new[i] not in old:
                    moves[o] = new[i]
            used = {}
            for d in config.bridge_devices(raw["id"]):
                used.setdefault(int(d.connection.port), []).append(d.id)
            orphan = {p: ids for p, ids in used.items() if p not in new and p not in moves}
            if orphan:
                raise HTTPException(status_code=409, detail={"errors": [
                    f"bus :{p} is used by {', '.join(ids)} — move or delete those devices, "
                    f"or keep the bus" for p, ids in orphan.items()]})
        with ctx.mutation_lock:                 # never inside a restore's reload (A5-08)
            # those that end up on another wire are returned to safe on the one
            # they still have (ADR-0062)
            with ctx.safe_return.leaving(_rewired(raw["id"], existing, raw, moves),
                                         f"saving bridge '{raw['id']}'", force) as left:
                config.upsert_raw_bridge(raw, port_moves=moves)
                _health_cache.pop(raw["id"], None)
                # devices on it follow a changed host / port / connection limit now
                moved = [d.id for d in config.bridge_devices(raw["id"])]
                restart = getattr(ctx, "restart_devices", None)
                if moved and restart:
                    restart(moved)
        return left.tell({**_view(config.get_raw_bridge(raw["id"])), "restarted": moved})

    @r.post("/api/bridges")
    def create_bridge(payload: Dict = Body(...)):
        if config.get_raw_bridge(str(payload.get("id") or "")):
            raise HTTPException(status_code=409, detail={"errors": [f"bridge '{payload.get('id')}' exists"]})
        return _save(dict(payload), None)

    @r.put("/api/bridges/{bridge_id}")
    def update_bridge(bridge_id: str, payload: Dict = Body(...), force: bool = False):
        """409 with `leases` when a device it moves did not return to safe;
        `force=true` goes on without it (ADR-0062)."""
        existing = _bridge(bridge_id)
        return _save({**dict(payload), "id": bridge_id}, existing, force=force)

    @r.delete("/api/bridges/{bridge_id}")
    def delete_bridge(bridge_id: str):
        _bridge(bridge_id)
        try:
            config.delete_bridge(bridge_id)
        except ValueError as e:
            raise HTTPException(status_code=409, detail={"errors": [str(e)]})
        return {"status": "deleted"}

    # ── its buses ────────────────────────────────────────────────────────────
    @r.get("/api/bridges/{bridge_id}/scan")
    def scan_bridge(bridge_id: str, request: Request):
        """The buses the box has now: asked of our bridge, declared for a
        converter (which cannot be asked)."""
        b = _bridge(bridge_id)
        t = TYPES.get(b.get("type"), {})
        if t.get("discovery") != "api":
            return {"source": "declared", "ports": b.get("ports") or []}
        try:
            data = _api_get(b, "/adapters")
        except Exception as e:  # noqa: BLE001
            said = why.said(e, b["host"])
            raise HTTPException(status_code=502, detail={"errors": [
                f"the bridge did not answer: {said} — is it running, "
                "is the control port open to the gateway, is the token right?"], "why": why.wire(said)})
        ports = []
        for a in data.get("adapters") or []:
            # every port the bridge lists, the ones it cannot serve too (a HAT
            # channel the container may not open, a console): shown with the
            # reason, never offered as a bus (no port)
            served = bool(a.get("tcp_port")) and a.get("status", "ok") == "ok"
            ports.append({"port": int(a["tcp_port"]) if served else None,
                          "key": a.get("stable_id") or "",
                          "label": a.get("label") or " ".join(
                              x for x in (a.get("model"), a.get("serial")) if x) or a.get("dev", ""),
                          "dev": a.get("dev", ""),
                          "kind": a.get("kind") or "usb",
                          "status": a.get("status") or ("ok" if served else
                                                        "excluded" if a.get("excluded") else "busy"),
                          "reason": a.get("reason", ""), "fix": a.get("fix", ""),
                          "serial_params": a.get("serial_params") or {},
                          "serial_text": a.get("serial_text", ""),
                          "rs485": bool(a.get("rs485")),
                          "needs_enable": bool(a.get("needs_enable")),
                          "enabled": bool(a.get("enabled")),
                          "available": served and a.get("available", True),
                          "excluded": a.get("excluded", False),
                          # line + transport health, as the bridge reports it now
                          "stats": a.get("stats") if served else None,
                          "diag": _diag_brief(b["id"], int(a["tcp_port"])) if served else None})
        # a bus in use that has no adapter recorded yet learns it here (the
        # bridge guard checks it from now on); a recorded one is never overwritten
        used = {int(d.connection.port) for d in config.bridge_devices(b["id"])}
        used |= {int(p["port"]) for p in b.get("ports") or [] if p.get("port")}
        for p in ports:
            # looking is anyone's, recording is not: a viewer's GET stores nothing (AUD-SEC-5)
            if p["port"] in used and p["key"] and getattr(request.state, "role", None) in (None, "admin"):
                try:
                    config.record_bus_adapter(str(b.get("host", "")), p["port"], p["key"])
                except Exception:  # noqa: BLE001 — a failed save is retried next scan
                    logger.warning("could not record bus %s:%s", b.get("host"), p["port"], exc_info=True)
        return {"source": "bridge", "hostname": data.get("hostname", ""),
                "version": data.get("version", ""), "ports": ports,
                "warnings": data.get("warnings") or []}

    def _api_bridge(bridge_id: str) -> Dict:
        b = _bridge(bridge_id)
        if TYPES.get(b.get("type"), {}).get("serial_config") != "api":
            raise HTTPException(status_code=422, detail={"errors": [
                "this kind of bridge is set up in its own web page — the gateway cannot change it"]})
        return b

    @r.post("/api/bridges/{bridge_id}/ports/{key}/serial")
    def set_port_serial(bridge_id: str, key: str, payload: Dict = Body(...)):
        """Baud / parity / data / stop bits of one bus, set on our bridge."""
        b = _api_bridge(bridge_id)
        fields = {k: payload.get(k) for k in ("baud", "parity", "databits", "stopbits")
                  if payload.get(k) is not None}
        if isinstance(payload.get("rs485"), bool):    # the bridge validates it too
            if payload["rs485"]:
                # RS-485 mode is for a board UART: a USB chip switches by
                # itself, and most refuse it — ser2net could not open the port
                try:
                    kinds = {a.get("stable_id"): a.get("kind") for a in
                             (_api_get(b, "/adapters").get("adapters") or [])}
                except Exception as e:  # noqa: BLE001
                    said = why.said(e, b["host"])
                    raise HTTPException(status_code=502, detail={"errors": [str(said)], "why": why.wire(said)})
                if kinds.get(key) != "board":
                    raise HTTPException(status_code=422, detail={"errors": [
                        "RS-485 mode is only for a board UART (an RS-485 HAT channel); "
                        "a USB adapter switches direction by itself"]})
            fields["rs485"] = payload["rs485"]
        return _post_to_bridge(b, key, "serial", fields)

    @r.post("/api/bridges/{bridge_id}/ports/{key}/enable")
    def enable_port(bridge_id: str, key: str, payload: Dict = Body(...)):
        """Serve (or stop serving) one of the board's own UARTs on our bridge —
        opt-in, since a program using it without a lock cannot be seen."""
        b = _api_bridge(bridge_id)
        if not isinstance(payload.get("enabled"), bool):
            raise HTTPException(status_code=422, detail={"errors": ["enabled: true or false"]})
        return _post_to_bridge(b, key, "enable", {"enabled": payload["enabled"]})

    def _post_to_bridge(b: Dict, key: str, what: str, fields: Dict) -> Dict:
        try:
            return bridge_api.api_post(b, key, what, fields)
        except bridge_api.BridgeApiError as e:
            raise HTTPException(status_code=e.status, detail={"errors": [str(e.text)], "why": why.wire(e.text)})

    # ── scan a bus: which slaves answer, and what they probably are ──────────
    @r.post("/api/bridges/{bridge_id}/ports/{port}/scan")
    def scan_bus(bridge_id: str, port: int, request: Request, payload: Dict = Body(default={})):
        """Start sweeping unit ids on one bus: the generic bus scan
        (``POST /api/bus-scan``, bus_scan.py) on this bridge port — through
        the shared transport, reads only, refused on a listened bus.
        ``{from, to, timeout, fc43, confirm_open}`` (default 1-247, 0.3 s per
        unit). Poll GET /api/bus-scan/{job}."""
        from .bus_scan import launch
        b = _bridge(bridge_id)
        body = dict(payload or {})
        body.setdefault("from", 1)
        body.setdefault("to", 247)
        body.setdefault("timeout", 0.3)
        job = launch(ctx, request, body, conn={"bridge": b["id"], "bridge_port": int(port)}, edited=set())
        return {"job": job.id, "total": job.total, "transport": job.plan.transport,
                "shared_with": job.plan.shared_with, **({"confirm_open": True} if job.plan.confirm_open else {})}

    @r.get("/api/bridges/{bridge_id}/setup")
    def bridge_setup(bridge_id: str, request: Request):
        """What to run on the host for our bridge (with its token), or what to
        set on a converter."""
        b = _bridge(bridge_id)
        t = TYPES.get(b.get("type"), {})
        out = {"type": t.get("id"), "steps": t.get("setup", [])}
        if t.get("serial_config") == "api":
            # the token goes to an admin only — anyone holding it drives the
            # bridge (a box with no login and no API key has nothing to hide behind)
            if not may_use_secrets(request, ctx.auth_state, ctx.api_key):
                b = {**b, "token": "<ask an admin>"}
            img = "ghcr.io/sm26449/multi-bus-gateway-serial-bridge:latest"
            ctrl = int(b.get("control_port") or 7000)
            out["docker_run"] = (
                "docker run -d --name mbg-serial-bridge --restart unless-stopped \\\n"
                f"  -e BRIDGE_TOKEN='{b.get('token', '')}' \\\n"
                "  -e BRIDGE_PORT_LOW=7001 -e BRIDGE_PORT_HIGH=7016 \\\n"
                "  -v /dev:/dev:ro -v /etc/hostname:/etc/host-hostname:ro \\\n"
                "  -v serial-bridge-data:/data \\\n"
                "  --device-cgroup-rule='c 188:* rmw' --device-cgroup-rule='c 166:* rmw' \\\n"
                "  --device-cgroup-rule='c 204:* rmw' \\\n"
                "  --cap-drop ALL --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add FOWNER \\\n"
                "  --cap-add SETUID --cap-add SETGID --cap-add SYS_PTRACE \\\n"
                "  --security-opt no-new-privileges:true \\\n"
                f"  -p {ctrl}:7000 -p 7001-7016:7001-7016 \\\n"
                f"  {img}")
            out["compose"] = "serial-bridge/docker-compose.bridge.yml (set BRIDGE_TOKEN to the value above)"
            out["token"] = b.get("token", "")
            hit = _health_cache.get(b["id"])
            old = (hit[1].get("update") if hit else None)
            if old:
                out["update"] = {**old,
                                 "compose": "docker compose -f docker-compose.bridge.yml pull\n"
                                            "docker compose -f docker-compose.bridge.yml up -d",
                                 "docker": f"docker pull {img}\ndocker rm -f mbg-serial-bridge"}
        return out

    @r.post("/api/bridges/{bridge_id}/probe")
    def probe_bridge(bridge_id: str, payload: Dict = Body(...)):
        """Which language a bus port speaks: ask one register of one slave as
        an RTU frame, then as Modbus TCP. Opens its OWN connection — a
        converter that takes one client drops the gateway's for a moment."""
        b = _bridge(bridge_id)
        t = TYPES.get(b.get("type"), {})
        port = number(payload, "port", None, low=1, high=65535, whole=True) \
            or int((b.get("ports") or [{}])[0].get("port") or t.get("default_port", 502))
        unit = number(payload, "unit_id", 1, low=0, high=255, whole=True)
        addr = number(payload, "address", 0, low=0, high=65535, whole=True)
        _refuse_if_tapped(b["id"], port, "Check mode")
        res: Dict[str, Any] = {"port": port, "unit_id": unit, "configured_as": t.get("framing")}
        try:
            got = _exchange(b["host"], port, _rtu_read(unit, addr))
            res["rtu"] = "answers" if _rtu_ok(got, unit) else ("garbage" if got else "silent")
            if res["rtu"] != "answers":
                got2 = _exchange(b["host"], port, _mbap_read(unit, addr))
                fn = _mbap_ok(got2)
                res["modbus_tcp"] = ("answers" if fn == 3 else f"exception {got2[8]:#04x}"
                                     if fn and fn & 0x80 and len(got2) > 8 else
                                     "garbage" if got2 else "silent")
            else:
                res["modbus_tcp"] = "not tried"
        except OSError as e:
            res["error"] = str(why.said(e, f"{b['host']}:{port}"))
            res["verdict"] = "The box does not accept connections on that port — check its IP, port and that it is on."
            return res
        speaks = "rtu" if res["rtu"] == "answers" else \
                 "modbus_tcp" if str(res.get("modbus_tcp", "")).startswith(("answers", "exception")) else ""
        res["speaks"] = speaks
        if speaks and speaks == t.get("framing"):
            res["verdict"] = "It speaks the way this bridge is set up."
            if str(res.get("modbus_tcp", "")).startswith("exception 0x0b"):
                res["verdict"] = ("Gateway mode, but the slave did not answer in time (0x0B): check the unit id, "
                                  "the wiring and the converter's response timeout.")
        elif speaks == "modbus_tcp":
            res["verdict"] = ("It answers Modbus TCP: the converter is in GATEWAY mode ('Modbus TCP to RTU'). "
                              "Change this bridge's type to Modbus TCP gateway, or set the converter to transparent.")
        elif speaks == "rtu":
            res["verdict"] = ("It answers raw RTU: the converter is in TRANSPARENT mode. Change this bridge's "
                              "type to transparent, or set the converter to 'Modbus TCP to RTU'.")
        elif res["rtu"] == "garbage":
            res["verdict"] = ("Bytes came back but not a valid frame: baud/parity on the converter differ from "
                              "the bus, or its packet interval cuts frames in two.")
        else:
            res["verdict"] = ("No answer either way: wrong unit id, slave off or miswired (A/B swapped), or "
                              "the converter's serial settings do not match the bus.")
        return res

    return r
