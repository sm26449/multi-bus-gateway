# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Template → register-selection seeding, shared by the API and the boot path.

Extracted from ``create_api()``'s ``_autoselect_template_registers`` closure so
endpoint-materialized devices can seed at BOOT too (main.py builds their clients
before the API exists — an endpoint unit with no selection file would otherwise
poll nothing until someone opened the UI). Behavior is identical to the
closure this replaces; the API keeps a thin wrapper.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from multibus.codec.can_signal import can_fields
from multibus.catalog.canonical_fields import measurement_for, mqtt_topic_for

logger = logging.getLogger(__name__)


def _seed_output(r):
    """MQTT topic + InfluxDB measurement + UI for a seeded register.
    Precedence: the template's explicit per-register ``defaults`` win;
    else derive from the canonical dictionary (name → hierarchical MQTT
    topic + InfluxDB measurement). A non-canonical name (e.g. a raw
    vendor map) leaves BOTH empty so the publisher owns the fallback
    uniformly — MQTT to the flat register name, InfluxDB to the
    name/unit heuristic in ``_get_measurement`` — instead of pinning the
    measurement to the raw ``category`` (often 'other'), which would
    shadow that heuristic and collapse every series into one measurement."""
    d = r.defaults or {}
    dm, di, du = d.get('mqtt') or {}, d.get('influxdb') or {}, d.get('ui') or {}
    return {
        'mqtt': {'enabled': dm.get('enabled', True),
                 'topic': dm.get('topic') or mqtt_topic_for(r.name) or ''},
        'influxdb': {'enabled': di.get('enabled', True),
                     'measurement': (di.get('measurement')
                                     or measurement_for(r.name) or ''),
                     'tags': di.get('tags') or {}},
        'ui': {'show_on_dashboard': du.get('show_on_dashboard', True),
               'widget': du.get('widget', 'value')},
    }


SEED_CAP = 300


def seeded_rows(tpl) -> list:
    """The template rows a new device starts with. Curated templates mark a
    recommended subset via per-register `defaults` (the Janitza map has 58 of
    4126) — only those. A template without defaults is taken whole, but
    capped so a huge map can't flood MQTT/InfluxDB with thousands of series
    on a single click: past SEED_CAP rows, none ([])."""
    rows = list(getattr(tpl, 'registers', None) or [])
    chosen = [r for r in rows if r.defaults]
    if chosen:
        return chosen
    return rows if len(rows) <= SEED_CAP else []


def seed_row(r) -> Dict[str, Any]:
    """One template row as a device's selection stores it: the seed of a
    new device, and the rows a read preview decodes with (preview.py)."""
    return {
        'address': r.address, 'name': r.name, 'label': r.label or r.name,
        'unit': r.unit, 'data_type': r.data_type,
        # what the template says about the row, so a unit starts identical to
        # it (and "Update from template" has nothing to offer a new unit)
        **({'description': r.description} if getattr(r, 'description', '') else {}),
        **({'category': r.category} if getattr(r, 'category', '') else {}),
        'poll_group': r.poll_group or 'normal', 'json_path': r.json_path,
        'topic': getattr(r, 'topic', ''), 'scale': r.scale,
        **({'offset': r.offset} if getattr(r, 'offset', 0) else {}),
        **({'scale_from': r.scale_from} if getattr(r, 'scale_from', '') else {}),
        'register_type': getattr(r, 'register_type', 'holding'),
        **({'nan': r.nan} if getattr(r, 'nan', None) is not None else {}),
        **({'monotonic': True} if getattr(r, 'monotonic', False) else {}),
        **{k: getattr(r, k) for k in ('enum', 'bits', 'mask', 'shift', 'format')
           if getattr(r, k, None) is not None},
        **{k: getattr(r, k) for k in
           ('device_class', 'state_class', 'entity_category', 'icon')
           if getattr(r, k, '')},
        **({'enabled_by_default': r.enabled_by_default}
           if getattr(r, 'enabled_by_default', None) is not None else {}),
        **({'suggested_display_precision': r.suggested_display_precision}
           if getattr(r, 'suggested_display_precision', None) is not None else {}),
        **({'aggregates': r.aggregates} if getattr(r, 'aggregates', None) else {}),
        **can_fields(r),
        **_seed_output(r),
    }


def autoselect_template_registers(config: Any, template_registry: Any,
                                  dev_cfg: Any, source: Any = None,
                                  topics_must_match: bool = False) -> None:
    """Seed a device — or ONE of its sources — with its template's registers.

    A source has its own template and therefore its own map: the SunSpec view of
    an inverter reads holding registers, the Solar API view reads JSON paths.
    Seeding per source keeps each one editable on its own terms and writes to
    the source's own file, so adding a second way of reaching a unit never
    disturbs the first one's selection.

    With no ``source`` this behaves exactly as it always did, which is what
    every device written before sources existed still wants.
    """
    # Which map to seed from. With an explicit source, its template wins. With
    # none, the device's own — and failing that, its FIRST source's: a group
    # that declares one way of being read puts the template on that source, and
    # the device itself may carry none at all. Missing this left a
    # single-source group with zero registers and no error, which is the worst
    # shape a failure can take.
    template_id = (getattr(source, 'template', '') or dev_cfg.template) if source \
        else (dev_cfg.template
              or next((s.template for s in (dev_cfg.sources or []) if s.template), ''))
    if not template_id or (dev_cfg.primary and source is None):
        return
    tpl = template_registry.get(template_id)
    if tpl is None or not tpl.registers:
        return
    existing, _g = config.load_device_registers(dev_cfg, source=source)
    stale_file = False
    if existing:
        # A kept file from a PREVIOUS device at this id may belong to a
        # different template — reusing it would decode against the wrong
        # map. Keep it only if it still fits (any selected name is in the
        # assigned template); otherwise fall through and re-seed.
        tpl_names = {r.name for r in tpl.registers}
        # ``topics_must_match``: a component added at an id an earlier device
        # used. Its kept rows may carry that device's topics (another
        # template's variables), which would never receive a value.
        tpl_topics = {r.name: getattr(r, 'topic', '') for r in tpl.registers}
        drifted = topics_must_match and any(
            getattr(r, 'name', None) in tpl_topics
            and (getattr(r, 'topic', '') or '') != tpl_topics[r.name] for r in existing)
        if not drifted and any(getattr(r, 'name', None) in tpl_names for r in existing):
            return
        logger.warning(f"device {dev_cfg.id}: kept registers don't match "
                       f"template {tpl.id} — re-seeding from the template")
        # a previous device's file: its formulas, Energy selection and poll
        # intervals belong to that device, not to this one
        stale_file = True
    chosen = seeded_rows(tpl)
    if not chosen:
        logger.warning(f"device {dev_cfg.id}: template {tpl.id} has "
                       f"{len(tpl.registers)} registers and no curated defaults — "
                       "auto-selecting none (pick registers in the UI)")
        return

    reg_list = [seed_row(r) for r in chosen]
    tpg = {n: {'interval': g.get('interval', 5), 'description': g.get('description', '')}
           for n, g in (tpl.poll_groups or {}).items()} or None
    config.save_device_registers(dev_cfg.id, reg_list, poll_groups=tpg,
                                 source_id=getattr(source, 'id', '') if source else '',
                                 replace=stale_file)
    # Derived measurements ship WITH the map. A template that decodes its own
    # status word or derives an alarm hands every device seeded from it the
    # same output — instead of each unit of an endpoint needing the formula
    # retyped, which is exactly how two devices of one family end up speaking
    # differently.
    calcs = [c.to_dict() for c in (getattr(tpl, 'calculated', None) or [])]
    if calcs and source is None:
        # Derived measurements belong to the UNIT, not to one way of reaching
        # it: a formula over `operating_state` must run once, on the merged
        # store, whichever source delivered the word.
        config.save_calculated(dev_cfg.id, calcs)
    _who = f"{dev_cfg.id}" + (f" source {source.id}" if source else "")
    logger.info(f"device {_who}: auto-selected {len(reg_list)} template "
                f"registers" + (f" + {len(calcs)} derived" if calcs and not source else ""))


def seed_devices_at_boot(config: Any, template_registry: Any) -> None:
    """At boot, give each device written straight into config.yaml the
    registers of its template, as the API's create does.

    - **Installation units**, per source: each way of reaching a unit has
      its own template and its own file, so adding a second source never
      disturbs the first one's selection.
    - **A device of its own** with a template and no selection file yet. It
      used to start with no registers and no error. A file that exists, even
      one emptied on purpose, is the user's and is never re-seeded.

    Seeding never blocks the boot: a failure is logged."""
    for device in config.devices:
        if not (device.endpoint_id and device.enabled):
            continue
        for src in (device.sources or []):
            if not (src.enabled and (src.template or device.template)):
                continue
            try:
                autoselect_template_registers(config, template_registry, device,
                                              source=src if len(device.sources) > 1 else None)
            except Exception as e:  # noqa: BLE001
                logger.warning(f"device {device.id} source {src.id}: template seeding failed: {e}")
    for device in config.devices:
        if device.endpoint_id or device.primary or not device.enabled or not device.template:
            continue
        if config.device_registers_path(device.id).exists():
            continue
        try:
            autoselect_template_registers(config, template_registry, device)
            logger.info(f"device {device.id}: registers seeded from template {device.template}")
        except Exception as e:  # noqa: BLE001
            logger.warning(f"device {device.id}: template seeding failed: {e}")
