# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The protocols a device may speak and the register-type machinery — the few
constants and pure helpers that `transports/*`, `codec/*`, `catalog/*` and the
config loader all read. They name no device and hold no state, so they live
below config with no dependency of their own."""
import re
from typing import Any, Dict, Optional

_INPUT_REGISTER_ALIASES = {'3x', 'input', 'inputregister', 'inputregisters', 'ir', 'fc4', '4'}
_COIL_ALIASES = {'coil', 'coils', 'fc1', 'fc5', '1'}
_HOLDING_ALIASES = {'holding', 'holdingregister', 'holdingregisters', 'hr', '4x'}
_DISCRETE_ALIASES = {'discrete', 'discreteinput', 'discreteinputs', 'di', 'fc2', '2'}


# Modbus transports, in one place — every check and builder reads these:
#   tcp        Modbus TCP (MBAP)                udp        Modbus TCP frames over UDP
#   rtu        RTU on a serial port here        ascii      ASCII on a serial port here
#   rtu-tcp    RTU frames through a TCP socket  ascii-tcp  ASCII frames through a TCP socket
#   rtu_tap    listen-only (rtu_tap.py)
SERIAL_PROTOCOLS = ('rtu', 'ascii')                 # a serial port on this host
BUS_OVER_TCP_PROTOCOLS = ('rtu-tcp', 'ascii-tcp')   # a serial bus reached through a socket
NETWORK_PROTOCOLS = ('tcp', 'udp') + BUS_OVER_TCP_PROTOCOLS
MODBUS_PROTOCOLS = NETWORK_PROTOCOLS + SERIAL_PROTOCOLS + ('rtu_tap',)
# Buses that are not Modbus, read by their own driver into a fixed virtual
# register map (input table), so templates use the normal register machinery:
#   seplos_v2      Seplos V2 BMS ASCII protocol on a serial port here (seplos_v2.py)
#   seplos_v2-tcp  the same frames through a TCP socket to a serial bridge
# `connection.mode` is poll (the gateway asks) or listen (it never transmits).
# They are read-only: the driver has no write path.
VIRTUAL_MAP_SERIAL = ('seplos_v2',)
VIRTUAL_MAP_OVER_TCP = ('seplos_v2-tcp',)
VIRTUAL_MAP_PROTOCOLS = VIRTUAL_MAP_SERIAL + VIRTUAL_MAP_OVER_TCP
# a protocol's register-map family: a template is written for one of them
VIRTUAL_MAP_FAMILY = {'seplos_v2': 'seplos_v2', 'seplos_v2-tcp': 'seplos_v2'}
# every protocol whose template is a register map read by address
REGISTER_MAP_PROTOCOLS = MODBUS_PROTOCOLS + VIRTUAL_MAP_PROTOCOLS
# nothing can be written through these (they listen, or their driver is read-only)
# CAN (can_client.py): frames from a carrier, listen-only by construction
CAN_PROTOCOLS = ('can',)
READ_ONLY_PROTOCOLS = ('rtu_tap',) + VIRTUAL_MAP_PROTOCOLS + CAN_PROTOCOLS
# how the frames look on the wire (the bus monitor decodes by this)
WIRE_FRAMING = {'tcp': 'tcp', 'udp': 'tcp', 'rtu': 'rtu', 'rtu-tcp': 'rtu', 'rtu_tap': 'rtu',
                'ascii': 'ascii', 'ascii-tcp': 'ascii'}


def _can_kwargs(reg: Dict) -> Dict[str, Any]:
    """A selection row's CAN fields as SelectedRegister keywords ({} for a
    row that is not a CAN signal)."""
    from multibus.codec.can_signal import parse_can_id
    cid = parse_can_id(reg.get('can_id'))
    if cid is None:
        return {}
    out: Dict[str, Any] = {'can_id': cid, 'can_id_extended': bool(reg.get('can_id_extended', False)),
                           'byte_order': str(reg.get('byte_order') or '').lower()}
    for k in ('start_bit', 'bit_length'):
        try:
            out[k] = int(reg[k]) if reg.get(k) is not None else None
        except (TypeError, ValueError):
            out[k] = None
    return out


def protocol_family(protocol: str) -> str:
    """The template family a device protocol reads: 'http', 'mqtt', a
    virtual-map family ('seplos_v2'), else 'modbus'."""
    p = str(protocol or '').lower()
    if p in ('http', 'mqtt', 'none') + CAN_PROTOCOLS:
        return p
    return VIRTUAL_MAP_FAMILY.get(p, 'modbus')


# The live store keys a value by its address — and a Modbus device may hold
# the SAME address in several tables (coil 0, holding 0, input 0 are three
# different things). The key adds a per-table offset: holding keeps its bare
# address (every existing store, URL and dashboard key stays as it was), the
# others move above the 16-bit address space and stay below the calculated
# fields (calc_engine.CALC_ADDR_BASE).
REGISTER_TYPE_KEY_OFFSET = {'holding': 0, 'input': 100_000, 'coil': 200_000, 'discrete': 300_000}


def store_key(address: int, register_type: str = 'holding') -> int:
    """The live-store key of a register: its address in its own table."""
    return int(address) + REGISTER_TYPE_KEY_OFFSET[normalize_register_type(register_type)]


def known_register_type(v) -> str:
    """The table a caller named, or ValueError: a question about a table nobody knows must not be
    answered out of the holding registers (CX-BUS-01)."""
    s = str(v or 'holding').strip().lower().replace(' ', '').replace('_', '').replace('-', '')
    got = _table_named(s)
    if got is None:
        raise ValueError(f"register_type {v!r}: one of holding, input, coil, discrete")
    return got


_FUNCTION_CODES = {1: 'coil', 5: 'coil', 15: 'coil', 2: 'discrete', 4: 'input', 3: 'holding', 6: 'holding', 16: 'holding'}
_CODE = re.compile(r'(?:fc|function|functioncode)?(?:0x)?0*([1-9]\d?)')


def _table_named(v) -> Optional[str]:
    """The table a word or a function code names (``04``, ``FC04``, ``Input Register``), or None."""
    s = re.sub(r'[^a-z0-9]', '', str(v or '').lower())
    for table, names in (('coil', _COIL_ALIASES), ('discrete', _DISCRETE_ALIASES), ('input', _INPUT_REGISTER_ALIASES),
                         ('holding', _HOLDING_ALIASES)):
        if s in names:
            return table
    code = _CODE.fullmatch(s)
    return _FUNCTION_CODES.get(int(code.group(1))) if code else None


def table_of_cell(text: str) -> str:
    """The one table a cell of a vendor's table names (``03/06/16``: the codes that read and write it);
    ValueError when it names none, or two."""
    found = {_table_named(x) for x in re.split(r'[/,;+&|]|\band\b', str(text).lower()) if x.strip()}
    if len(found) != 1 or None in found:
        raise ValueError(f"table {text!r} is not one of holding (FC3), input (FC4), coil (FC1), discrete (FC2)")
    return found.pop()


_WORD_ORDERS = {
    'big': ('abcd', 'big', 'bigendian', 'be', 'highwordfirst', 'mswfirst', 'msw', 'msbfirst', '1234'),
    'little': ('cdab', 'wordswap', 'wordswapped', 'swappedwords', 'lowwordfirst', 'lswfirst', 'lsw', '3412'),
    'badc': ('badc', 'byteswap', 'byteswapped', '2143'),
    'dcba': ('dcba', '4321'),
}
ORDER_LETTERS = {'big': 'ABCD', 'little': 'CDAB', 'badc': 'BADC', 'dcba': 'DCBA'}


def word_order_named(text: str) -> str:
    """The word order a vendor's table names; ValueError for one it does not know. "Little endian" is
    refused: one vendor means CDAB by it, another DCBA."""
    s = re.sub(r'[^a-z0-9]', '', str(text).lower())
    for order, names in _WORD_ORDERS.items():
        if s in names:
            return order
    raise ValueError(f"word order {text!r}: write ABCD, CDAB, BADC or DCBA")


def normalize_register_type(v) -> str:
    """Normalize a register-type to one of holding (FC3) / input (FC4) /
    coil (FC1/FC5) / discrete (FC2). Unknown/empty -> 'holding' (the Modbus
    default and the Janitza's type). Coils are writable; input/discrete are not."""
    return _table_named(v) or 'holding'
