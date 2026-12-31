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
import re
from typing import Dict, Iterable, List, Optional, Set

from multibus.codec.value_decode import format_of, is_textual
from multibus.core import expressions

logger = logging.getLogger(__name__)


def bit_number(dev, reg) -> bool:
    """A coil or a discrete input that the gateway polls is 1 or 0, whatever words its map has for them
    (BITS-NUM-1). A listen-only tap decodes them to those words."""
    table = str(getattr(reg, 'register_type', '') or '').lower()
    if table not in ('coil', 'discrete'):
        return False
    return str(getattr(getattr(dev, 'connection', None), 'protocol', '') or '').lower() != 'rtu_tap'


def text_fields(config, device_id: str, calculated: Optional[Iterable[Dict]] = None) -> Set[str]:
    """The names ``device_id`` stores as text; a number that is only shown as
    text (``format``) is still a number here. ``calculated``: its calculated
    fields as a save would leave them (default: the stored ones)."""
    dev = config.get_device(device_id)
    if dev is None:                       # an installation, or no such device: nothing known
        return set()
    try:
        out = {r.name for r in config.unit_registers(dev, shared=True)
               if (is_textual(r) and not format_of(r) and not bit_number(dev, r)) or str(getattr(r, 'data_type', '') or '').lower().startswith('string')}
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


def state_problems(config, expr: str, own: str = '', own_calculated: Optional[Iterable[Dict]] = None) -> List[str]:
    """What state_is() asks that its field can never say: a number, or a state
    its map does not have. A field that is not here is said elsewhere
    (input_check); a string register may say anything."""
    out = []
    for ref, states in expressions.state_reads(expr):
        dev, dot, name = ref.partition('.')
        if not dot:
            dev, name = own, ref
        cfg = config.get_device(dev) if dev else None
        if cfg is None:
            continue
        try:
            reg = next((r for r in config.unit_registers(cfg, shared=True) if r.name == name), None)
        except Exception as e:  # noqa: BLE001
            logger.debug("states of %s not known: %s", ref, e)
            continue
        calcs = config.load_calculated(dev) if own_calculated is None or dev != own else own_calculated
        calc = next((c for c in calcs if isinstance(c, dict) and c.get('name') == name), None)
        if calc is not None:
            words = calc.get('enum')
        elif reg is not None:
            words = None if bit_number(cfg, reg) else getattr(reg, 'enum', None) or getattr(reg, 'bits', None)
            if not words and str(getattr(reg, 'data_type', '') or '').lower().startswith('string'):
                continue
        else:
            continue
        if not words:
            out.append(f"state_is(): '{ref}' is a number, not a state — compare it with a number")
            continue
        known = [str(w) for w in words.values()]
        for s in states:
            if s not in known and not re.fullmatch(r'unknown \(-?\d+\)', s):      # what an unmapped code reads
                shown = ', '.join(dict.fromkeys(known[:12])) + (', …' if len(known) > 12 else '')
                out.append(f"state_is(): '{ref}' never says '{s}' — its states: {shown}")
    return out


def sentence(ref: str) -> str:
    return (f"reads '{ref}', which is decoded to text — a formula works with numbers only; "
            f"read a numeric field of the device instead, or ask for its state: state_is({ref}, \"…\")")
