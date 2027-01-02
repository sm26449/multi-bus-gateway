# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Building a device's client — the ONE place that does it.

There used to be two: one in ``main.py`` for boot and one in ``api.py`` for a
device added or edited at runtime. They drifted, and the drift was invisible
until a restart, when a device would come back decoding with a different byte
order than it had a minute earlier. A test was written to pin the two copies
together; this module removes the need for it by removing the second copy.

Everything a device needs to start lives here: which driver each of its sources
wants, what registers and intervals that source polls, and the
:class:`~multibus.multi_source.MultiSourceClient` that fronts them all under one
identity. A single-source device — every device written before sources existed —
goes through exactly the same path, so production never runs a rarely-exercised
branch.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Tuple

from multibus.core.config import CAN_PROTOCOLS, MODBUS_PROTOCOLS, VIRTUAL_MAP_PROTOCOLS
from multibus.devices.day_memory import keeper

logger = logging.getLogger(__name__)

DRIVER_PROTOCOLS = MODBUS_PROTOCOLS + VIRTUAL_MAP_PROTOCOLS + ('http', 'mqtt') + CAN_PROTOCOLS

# a virtual-map protocol -> (absolute module, client class): each protocol
# lives in its own module and is picked by name only. The module path is
# ABSOLUTE so the table survives the module moving to another subpackage — a
# relative '.seplos_v2' would resolve against the importer's package and fail
# only when a device of that protocol starts (structure audit §5.3).
VIRTUAL_MAP_DRIVERS = {'seplos_v2': ('multibus.vendors.seplos_v2', 'SeplosV2Client'),
                       'seplos_v2-tcp': ('multibus.vendors.seplos_v2', 'SeplosV2Client')}


def virtual_map_driver(proto: str):
    import importlib
    mod, cls = VIRTUAL_MAP_DRIVERS[proto]
    return getattr(importlib.import_module(mod), cls)


GATEWAY_BROKER = '@gateway'


def gateway_broker(config, mqtt_cfg):
    """``broker: "@gateway"``: the source reads from the broker the gateway
    itself publishes to (host, port, credentials, TLS), so a device on the
    stack's own broker carries no copy of its password. No hostname contains
    an ``@``, so the word cannot shadow a real host."""
    if str(mqtt_cfg.get('broker', '')).strip() != GATEWAY_BROKER:
        return mqtt_cfg
    g = getattr(config, 'mqtt', None)
    out = dict(mqtt_cfg)
    out.update(broker=getattr(g, 'broker', '') or '', port=getattr(g, 'port', 1883) or 1883,
               username=getattr(g, 'username', '') or '', password=getattr(g, 'password', '') or '',
               tls=bool(getattr(g, 'tls_enabled', False)))
    return out


# an RTU bus this gateway polls it can also LISTEN to (rtu_tap): what a
# standby does with it, its partner being the master there
TAPPABLE = ('rtu', 'rtu-tcp')

def driver_for(config, template_registry, dev_cfg, src, regs, groups, allow_nonlan):
    """One real driver for one SOURCE of a unit.

    The transport comes from the SOURCE, never from the device: a unit can be
    reached over Modbus and over HTTP at once, and each way has its own address,
    template and rhythm.
    """
    proto = (src.protocol or 'tcp').lower()
    if proto == 'http':
        from multibus.transports.http.http_client import HttpClient
        return HttpClient(http_cfg=src.http, registers=regs, poll_groups=groups,
                          allow_nonlan=allow_nonlan)
    if proto == 'mqtt':
        from multibus.transports.mqtt.mqtt_input import MqttInputClient
        # the template knows the source's topic layout, so it may declare
        # how the source says it is alive; the connection's own word wins
        tpl = template_registry.get(src.template or dev_cfg.template)
        proto = (getattr(tpl, 'protocol', None) or {}) if tpl is not None else {}
        av = proto.get('availability')
        mqtt_cfg = dict(src.mqtt_in or {})
        if isinstance(av, dict) and not mqtt_cfg.get('availability'):
            mqtt_cfg['availability'] = av
        # the keepalive too; only when the connection says nothing about it,
        # so its `keepalive: false` turns the template's off
        if isinstance(proto.get('keepalive'), dict) and mqtt_cfg.get('keepalive') is None:
            mqtt_cfg['keepalive'] = proto['keepalive']
        mqtt_cfg = gateway_broker(config, mqtt_cfg)
        # one connection per device: its components read through their
        # parent's (mqtt_link.py)
        mqtt_cfg['link'] = getattr(dev_cfg, 'component_of', '') or dev_cfg.id
        return MqttInputClient(mqtt_cfg=mqtt_cfg, registers=regs,
                               poll_groups=groups)
    if proto in CAN_PROTOCOLS:
        # frames from a carrier, decoded by the template's signal rows;
        # listen-only by construction (transports/can/can_client.py, ADR-0020)
        from multibus.transports.can.can_client import CanClient
        tid = src.template or dev_cfg.template
        if tid and template_registry.get(tid) is None:
            raise ValueError(f"template {tid!r} is not loaded — not decoding CAN frames without its map")
        return CanClient(can_cfg=getattr(src, 'can', None) or {}, registers=regs, poll_groups=groups,
                         stale_after_s=getattr(src.connection, 'stale_after_s', 30) or 30,
                         device_id=dev_cfg.id)
    if proto in VIRTUAL_MAP_DRIVERS:
        # a non-Modbus bus decoded into a fixed virtual register map; the
        # template's byte order applies to the map's words as for Modbus
        tid = src.template or dev_cfg.template
        tpl = template_registry.get(tid) if tid else None
        if tid and tpl is None:
            raise ValueError(f"template {tid!r} is not loaded — not reading the bus without its map")
        conn_cfg = src.connection
        from multibus.catalog.device_template import template_listens_only
        if (tpl is not None and template_listens_only(tpl)
                and str(getattr(conn_cfg, 'mode', '') or '').lower() != 'listen'):
            # a map only ever heard listens, however the config got here
            # (an import, a restore, hand-edited YAML) — SV2-9
            logger.warning("device %s: template %s is listen-only — listening, not %r",
                           dev_cfg.id, tid, getattr(conn_cfg, 'mode', '') or 'poll')
            import copy
            conn_cfg = copy.copy(conn_cfg)
            conn_cfg.mode = 'listen'
        return virtual_map_driver(proto)(conn_cfg=conn_cfg, registers=regs,
                                         poll_groups=groups,
                                         byte_order=template_registry.byte_order_for(tid),
                                         device_id=dev_cfg.id)
    if proto in MODBUS_PROTOCOLS and proto != 'rtu_tap':
        from multibus.catalog.device_template import template_listens
        tid = src.template or dev_cfg.template
        tpl = template_registry.get(tid) if tid else None
        if tpl is not None and template_listens(tpl):
            # a map written for listening never polls, however the config got
            # here (an import, a restore, hand-edited YAML) — ADR-0025, ADD-8
            logger.warning("device %s: template %s only listens — starting it as rtu_tap, not %r",
                           dev_cfg.id, tid, proto)
            proto = 'rtu_tap'
    if proto == 'rtu_tap':
        # listen-only observer of a bus mastered by someone else — byte order
        # resolves from the template exactly like an active Modbus source
        from multibus.transports.modbus.rtu_tap import RtuTapClient
        tid = src.template or dev_cfg.template
        if tid and template_registry.get(tid) is None:
            raise ValueError(f"template {tid!r} is not loaded — "
                             "not decoding a tapped bus with a default byte order")
        return RtuTapClient(conn_cfg=src.connection, registers=regs,
                            poll_groups=groups,
                            byte_order=template_registry.byte_order_for(tid),
                            device_id=dev_cfg.id)
    from multibus.transports.modbus.modbus_client import ModbusClient
    # Decode order resolves from the SOURCE's template (falling back to the
    # device's), through the one resolver both boot and runtime use — so a
    # restart is byte-identical. A template the device DECLARES but the
    # registry could not load (file gone, parse error) must not fall back to
    # 'big' — a little-endian meter would then publish word-swapped garbage
    # as if it were fine (3.83.0); the source stays idle and says why.
    tid = src.template or dev_cfg.template
    if tid and template_registry.get(tid) is None:
        raise ValueError(f"template {tid!r} is not loaded (missing or failed to parse) — "
                         "not polling with a default byte order")
    bo = template_registry.byte_order_for(tid)
    multi = len(dev_cfg.sources or []) > 1
    tpl = template_registry.get(tid) if tid else None
    setup = list(getattr(tpl, 'setup', None) or [])

    setup_gate = setup_gate_for(config, dev_cfg)
    return ModbusClient(config=src.connection, registers=regs, poll_groups=groups,
                        byte_order=bo,
                        device_id=f'{dev_cfg.id}:{src.id}' if multi else dev_cfg.id,
                        setup_steps=setup, setup_gate=setup_gate if setup else None,
                        min_write_gap_s=float(((getattr(tpl, 'protocol', None) or {}).get('min_write_gap_s')) or 0),
                        max_read=int(((getattr(tpl, 'protocol', None) or {}).get('max_registers_per_read')) or 0),
                        single_writes=bool((getattr(tpl, 'protocol', None) or {}).get('single_register_writes')),
                        fc16_only=bool((getattr(tpl, 'protocol', None) or {}).get('fc16_only')),
                        connect_settle_s=float(((getattr(tpl, 'protocol', None) or {}).get('connect_settle_s')) or 0))


def setup_gate_for(config, dev_cfg):
    """The template's setup writes obey the same switches as any write — read
    when the setup runs, not when the client was built (A2-37, ADR-0060): a
    write lock set afterwards (or F20's lock-all after a restore) rebuilds the
    DeviceConfig objects but keeps the client, and the old object said
    "unlocked" for ever."""
    def gate():
        if not getattr(config.security, 'allow_writes', False):
            return "writes are off (Settings → Security → allow writes)"
        live = config.get_device(dev_cfg.id)
        if live is None:
            return "the device was removed"
        if getattr(live, 'write_locked', False):
            return "the device is write-locked"
        return None
    return gate


def apply_template_hygiene(regs, template):
    """Counter hygiene comes from the template, not from the day the device was
    created.

    ``monotonic`` and ``daily`` were added to the bundled templates after many
    device register sets had already been written to disk; a selection made
    before the flag existed keeps ``False`` forever, so the filter the
    template promises never runs (Site.E_Day kept falling at sunset
    after 3.77.0 shipped it). A flag the template
    sets is applied to the matching selected register (same name, or same
    address when the names differ); a flag the selection already sets is
    kept. The plausibility range (``valid_min``/``valid_max``) follows the
    same rule, as one unit: a selection with no range takes the template's.
    Returns the list it was given, mutated, plus the names it changed."""
    tregs = list(getattr(template, 'registers', None) or []) if template else []
    if not tregs:
        return regs, []
    by_name = {t.name: t for t in tregs if getattr(t, 'name', None)}
    from multibus.core.config import store_key
    by_addr = {store_key(t.address, getattr(t, 'register_type', '') or 'holding'): t
               for t in tregs if getattr(t, 'address', None) is not None}
    # the map's name of a counter → the selection's. By its place first: a rule is about a
    # register of the device, whatever the row is called
    def place(reg):
        return (by_addr.get(store_key(reg.address, getattr(reg, 'register_type', '') or 'holding'))
                or by_name.get(reg.name))
    mine = {t.name: reg.name for reg in regs if (t := place(reg)) is not None}
    changed = []
    for reg in regs:
        t = by_name.get(reg.name) or by_addr.get(store_key(reg.address, getattr(reg, 'register_type', '') or 'holding'))
        if t is None:
            continue
        for flag in ('monotonic', 'daily'):
            if getattr(t, flag, False) and not getattr(reg, flag, False):
                setattr(reg, flag, True)
                changed.append(f"{reg.name}:{flag}")
        # the plausibility range likewise (TAP-PLAUS-1): a selection that
        # declares none takes the template's; one that declares its own keeps it
        tmin, tmax = getattr(t, 'valid_min', None), getattr(t, 'valid_max', None)
        # in another unit with another scale the range would refuse every reading
        other_unit = ((getattr(reg, 'unit', '') or '') != (getattr(t, 'unit', '') or '')
                      and (getattr(reg, 'scale', 1) or 1) != (getattr(t, 'scale', 1) or 1))
        if ((tmin is not None or tmax is not None) and not other_unit
                and getattr(reg, 'valid_min', None) is None and getattr(reg, 'valid_max', None) is None):
            reg.valid_min, reg.valid_max = tmin, tmax
            changed.append(f"{reg.name}:valid_range")
        rule = getattr(place(reg), 'part_of', None)
        if rule:
            # the template's word, by the names THIS selection gives those counters (it may have
            # renamed them since); one it does not read: no rule
            named = [mine.get(n) for n in (rule['total'], *rule['others'])]
            rule = {'total': named[0], 'others': named[1:]} if all(named) else None
            if rule != getattr(reg, 'part_of', None):
                reg.part_of = rule
                changed.append(f"{reg.name}:part_of")
    return regs, changed


def hygiene_of(template_registry, tid):
    """What a source's selection goes through before its driver gets it: the template as it is then."""
    def prepare(regs):
        return apply_template_hygiene(regs, template_registry.get(tid) if tid else None)[0]
    return prepare


def build_device_client(config, template_registry, dev_cfg, allow_nonlan=False):
    """The client for one device, or None when it has nothing to run.

    Returns a :class:`MultiSourceClient` even for the ordinary one-source
    device, so identity, provenance and health follow the same rules everywhere.
    """
    if not dev_cfg.enabled:
        logger.info("Device '%s' disabled — skipping", dev_cfg.id)
        return None
    if (dev_cfg.protocol or '').lower() == 'none':
        # a device that IS its meters: nothing to read, alive when they are
        from .meter_only import MeterOnlyClient
        return MeterOnlyClient(config, dev_cfg.id)

    srcs = [s for s in (dev_cfg.sources or []) if s.enabled]
    unknown = [s for s in srcs if (s.protocol or 'tcp').lower() not in DRIVER_PROTOCOLS]
    for s in unknown:
        logger.warning("Device '%s' source '%s': unknown protocol %r — idle",
                       dev_cfg.id, s.id, s.protocol)
    srcs = [s for s in srcs if s not in unknown]
    if not srcs:
        return None

    parts: List[Tuple[Any, Any]] = []
    taps: Dict[str, Any] = {}
    for src in srcs:
        try:
            if dev_cfg.primary and not getattr(src, 'poll_groups', None):
                # The primary's selection is already loaded and IS the legacy
                # one; going to disk here would change a byte of it.
                regs, groups = config.selected_registers, config.poll_groups
            else:
                regs, groups = config.load_device_registers(dev_cfg, source=src)
            tpl = template_registry.get(src.template or dev_cfg.template) \
                if (src.template or dev_cfg.template) else None
            regs, hygiene = apply_template_hygiene(regs, tpl)
            if hygiene:
                logger.info("Device '%s' source '%s': counter hygiene from the template — %s",
                            dev_cfg.id, src.id, ', '.join(hygiene))
            driver = driver_for(config, template_registry, dev_cfg, src, regs, groups, allow_nonlan)
            # the same when its selection is replaced while it runs (HYG-RELOAD-1)
            driver.prepare_registers = hygiene_of(template_registry, src.template or dev_cfg.template)
            # a day's total outlives its poller (ADR-0085)
            driver.day_known = keeper(dev_cfg.id, src, template_registry.byte_order_for(src.template or dev_cfg.template))
            parts.append((src, driver))
            if (src.protocol or '').lower() in TAPPABLE:
                # what this source does while the gateway is standby: listen
                # to the bus its partner masters (the same port, the same map)
                def _tap(src=src, regs=regs, groups=groups):
                    from multibus.transports.modbus.rtu_tap import RtuTapClient
                    return RtuTapClient(conn_cfg=src.connection, registers=regs, poll_groups=groups,
                                        byte_order=template_registry.byte_order_for(src.template or dev_cfg.template),
                                        device_id=dev_cfg.id)
                taps[src.id] = _tap
            where = ((src.http or {}).get('url')
                     or (getattr(src, 'can', None) or {}).get('channel')
                     or src.connection.bus)
            logger.info("Device '%s' source '%s': %s, %d registers, %s",
                        dev_cfg.id, src.id, src.protocol, len(regs), where)
        except Exception as e:  # noqa: BLE001 — one bad source must not cost the
            # unit its other sources, nor the boot its other devices
            logger.warning("Device '%s' source '%s': not started — %s",
                           dev_cfg.id, src.id, e)
    if not parts:
        return None
    from .multi_source import MultiSourceClient
    return MultiSourceClient(dev_cfg.id, parts, tap_factories=taps)
