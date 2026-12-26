# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The fields a formula cannot compute with: a register decoded to text.

An ``enum``/``bits`` register stores its word ("Running"), not its number, and
a formula reads numbers only — it saw the field as missing for ever, with
nothing said (UC-G1). A save that adds such a read is refused with this
sentence; a rule or a formula already stored is left as it is.
"""
from __future__ import annotations

import logging
from typing import Dict, Iterable, List, Optional, Set

from multibus.codec.value_decode import is_textual
from multibus.core import expressions

logger = logging.getLogger(__name__)


def text_fields(config, device_id: str, calculated: Optional[Iterable[Dict]] = None) -> Set[str]:
    """The names ``device_id`` stores as text. ``calculated``: its calculated
    fields as a save would leave them (default: the stored ones)."""
    dev = config.get_device(device_id)
    if dev is None:                       # an installation, or no such device: nothing known
        return set()
    try:
        out = {r.name for r in config.unit_registers(dev, shared=True)
               if is_textual(r) or str(getattr(r, 'data_type', '') or '').lower().startswith('string')}
    except Exception as e:  # noqa: BLE001 — registers that cannot be read say nothing of a formula
        logger.debug("text fields of %s not known: %s", device_id, e)
        out = set()
    calcs = config.load_calculated(device_id) if calculated is None else calculated
    return out | {str(c.get('name', '')) for c in calcs if isinstance(c, dict) and c.get('enum')}


def text_reads(config, expr: str, own: str = '', own_calculated: Optional[Iterable[Dict]] = None) -> List[str]:
    """The references of ``expr`` whose value is text. A bare name is a field
    of ``own`` (a calculated field's device); a rule always names the device."""
    known: Dict[str, Set[str]] = {}
    out = []
    for ref in expressions.value_refs(expr):
        dev, dot, name = ref.partition('.')
        if not dot:
            dev, name = own, ref
        if not dev:
            continue
        if dev not in known:
            known[dev] = text_fields(config, dev, own_calculated if dev == own else None)
        if name in known[dev]:
            out.append(ref)
    return out


def sentence(ref: str) -> str:
    return (f"reads '{ref}', which is decoded to text — a formula works with numbers only; "
            f"read a numeric field of the device instead (fresh(), age() and count_fresh() may name it)")
