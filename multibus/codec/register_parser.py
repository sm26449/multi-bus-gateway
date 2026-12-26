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
"""Register parser for Janitza UMG 512-PRO Modbus data."""

import re
import struct
from typing import List, Optional, Any


# every way a data type is written (a CSV map, a query), and the one the parser reads
DATA_TYPE_ALIASES = {
    'float': 'float', 'float32': 'float', 'real': 'float', 'real32': 'float', 'ieee754': 'float', 'f32': 'float',
    'double': 'double', 'float64': 'double', 'real64': 'double', 'f64': 'double',
    'int16': 'int16', 's16': 'int16', 'short': 'int16', 'int': 'int16', 'sint': 'int16',
    'uint16': 'uint16', 'u16': 'uint16', 'word': 'uint16', 'ushort': 'uint16', 'uint': 'uint16',
    'int32': 'int32', 's32': 'int32', 'long': 'int32', 'dint': 'int32', 'long32': 'int32',
    'uint32': 'uint32', 'u32': 'uint32', 'dword': 'uint32', 'udint': 'uint32', 'ulong': 'uint32',
    'int64': 'int64', 's64': 'int64', 'long64': 'int64', 'lint': 'int64',
    'uint64': 'uint64', 'u64': 'uint64', 'ulint': 'uint64',
    'string': 'string', 'str': 'string', 'char': 'string', 'ascii': 'string',
    # signed-magnitude (3.17.0): sign bit + magnitude, decoded by RegisterParser
    'sm16': 'sm16', 'sm32': 'sm32', 'signmagnitude16': 'sm16', 'signmagnitude32': 'sm32',
}


def known_data_type(v) -> str:
    """The data type a caller named, as the parser knows it, or ValueError: an unknown name would be
    read as a 2-word float and answer a plausible wrong number (CX-BUS-02)."""
    s = str(v or 'float').strip().lower()
    if s in RegisterParser.REGISTER_COUNTS or re.fullmatch(r'string(:[1-9]\d{0,2})?', s):
        return s
    got = DATA_TYPE_ALIASES.get(s.replace(' ', '').replace('_', '').replace('-', ''))
    if got is None:
        raise ValueError(f"data_type {v!r}: one of {', '.join(RegisterParser.REGISTER_COUNTS)}, string:<words>")
    return got


class RegisterParser:
    """
    Parser for Janitza Modbus register data.

    Supports various data types:
    - float (32-bit IEEE 754)
    - int32 (signed 32-bit)
    - uint32 (unsigned 32-bit)
    - int16 (signed 16-bit)
    - uint16 (unsigned 16-bit)
    - int64/long64 (signed 64-bit)
    - double (64-bit IEEE 754)
    """

    # Number of 16-bit registers per data type
    REGISTER_COUNTS = {
        'float': 2,
        'float32': 2,
        'int32': 2,
        'uint32': 2,
        'int16': 1,
        'uint16': 1,
        'short': 1,
        'int64': 4,
        'long64': 4,
        'uint64': 4,
        'double': 4,
        'float64': 4,
        # signed-magnitude: the top bit is a sign flag, not two's complement
        # (some meters encode a direction bit this way, e.g. reactive power)
        'sm16': 1,
        'sm32': 2,
    }

    # byte-order name -> (byteswap_within_word, word_swap). Each 16-bit register is
    # big-endian on the Modbus wire; "byteswap" swaps the two bytes inside a word,
    # "word_swap" reverses the word order. The four combinations cover the classic
    # ABCD / CDAB / BADC / DCBA orderings. 'big'/'little' keep the historical
    # word-only meaning (big=ABCD, little=CDAB) for byte-for-byte back-compat.
    # NOTE: 'le'/'littleendian' are deliberately NOT aliases. They read as
    # "opposite of big" (DCBA) to some and "little-endian words" (CDAB) to
    # others — the classic Modbus ordering footgun. Only unambiguous names are
    # accepted; unknown → big (safe default). Use 'little'/'cdab' or 'dcba'.
    _ORDER_MAP = {
        'big': (False, False), 'abcd': (False, False), 'be': (False, False), 'bigendian': (False, False),
        'little': (False, True), 'cdab': (False, True), 'wordswap': (False, True),
        'badc': (True, False), 'byteswap': (True, False),
        'dcba': (True, True),
    }

    @classmethod
    def resolve_order(cls, byte_order: str):
        """Return (byteswap, word_swap) for a byte-order name; unknown -> big-endian."""
        key = str(byte_order or 'big').lower().replace('-', '').replace('_', '').replace(' ', '')
        return cls._ORDER_MAP.get(key, (False, False))

    def __init__(self, byte_order: str = 'big'):
        """
        Initialize parser.

        Args:
            byte_order: 'big'/'abcd' (default), 'little'/'cdab', 'badc', or 'dcba'.
        """
        self.byte_order = byte_order
        self._byteswap, self._word_swap = self.resolve_order(byte_order)

    def _canon(self, registers: List[int]) -> List[int]:
        """Normalize a value's registers to canonical big-endian, high word first,
        so every decode below is a plain big-endian read."""
        regs = [int(r) & 0xffff for r in registers]
        if self._byteswap:
            regs = [((r & 0xff) << 8) | ((r >> 8) & 0xff) for r in regs]
        if self._word_swap:
            regs.reverse()
        return regs

    def get_register_count(self, data_type: str) -> int:
        """Get number of 16-bit registers needed for a data type. A string
        carries its length in the type — ``string:7`` = 7 registers (14 bytes)."""
        dt = str(data_type).lower()
        if dt.startswith('string'):
            m = re.search(r'(\d+)', dt)
            return int(m.group(1)) if m else 1
        return self.REGISTER_COUNTS.get(dt, 2)

    def _parse_string(self, registers: List[int]) -> Optional[str]:
        """Decode an ASCII string from consecutive registers (2 bytes/register,
        big-endian on the wire, read in natural order — NOT word/byte swapped,
        which is a numeric concern only). Non-printable bytes are dropped and the
        result is whitespace-stripped; empty → None."""
        b = bytearray()
        for r in registers:
            r = int(r) & 0xFFFF
            b.append((r >> 8) & 0xFF)
            b.append(r & 0xFF)
        s = ''.join(chr(c) for c in b if 32 <= c < 127)
        return s.strip() or None

    # SunSpec "not implemented" / vendor "not available" sentinel per data type
    # (the type's max/min). A register that decodes to this is unavailable, NOT
    # a real reading — publishing the raw -32768 / 65535 / … pollutes MQTT/
    # InfluxDB and can feed a downstream ESS a garbage value. Opt-in per register
    # (`nan`), because for a raw counter/status 65535 CAN be legitimate. Float
    # NaN/Inf is always dropped (in _parse_float) — it's never a valid reading.
    _NOT_IMPLEMENTED = {
        'int16': -32768, 'short': -32768, 'uint16': 65535,
        'int32': -2147483648, 'uint32': 4294967295,
        'int64': -(2 ** 63), 'long64': -(2 ** 63), 'uint64': 2 ** 64 - 1,
    }

    def _is_sentinel(self, value, data_type: str, nan) -> bool:
        """True if ``value`` is the register's not-available sentinel. ``nan`` is
        True (use the standard sentinel for the type), a number, or a list."""
        if nan is True:
            s = self._NOT_IMPLEMENTED.get(data_type)
            return s is not None and value == s
        if isinstance(nan, (list, tuple, set)):
            return value in nan
        if isinstance(nan, (int, float)) and not isinstance(nan, bool):
            return value == nan
        return False

    def parse_value(self, registers: List[int], data_type: str,
                    nan=None) -> Optional[Any]:
        """
        Parse register values according to data type.

        Args:
            registers: List of 16-bit register values
            data_type: Data type string
            nan: optional not-available sentinel — True (standard for the type),
                 a raw value, or a list; a match returns None (register missing)

        Returns:
            Parsed value or None if parsing fails / the value is a sentinel
        """
        if not registers:
            return None

        data_type = data_type.lower()

        try:
            if data_type in ('float', 'float32'):
                val = self._parse_float(registers)
            elif data_type in ('double', 'float64'):
                val = self._parse_double(registers)
            elif data_type == 'int32':
                val = self._parse_int32(registers)
            elif data_type == 'uint32':
                val = self._parse_uint32(registers)
            elif data_type in ('int16', 'short'):
                val = self._parse_int16(registers)
            elif data_type == 'uint16':
                val = self._parse_uint16(registers)
            elif data_type in ('int64', 'long64'):
                val = self._parse_int64(registers)
            elif data_type == 'uint64':
                val = self._parse_uint64(registers)
            elif data_type == 'sm16':
                val = self._parse_sm16(registers)
            elif data_type == 'sm32':
                val = self._parse_sm32(registers)
            elif data_type.startswith('string'):
                return self._parse_string(registers)   # sentinels are numeric only
            else:
                val = self._parse_float(registers)      # default to float
        except Exception:
            return None

        if (nan is not None and nan is not False and isinstance(val, (int, float))
                and self._is_sentinel(val, data_type, nan)):
            return None                                 # not-available → missing
        return val

    def _parse_float(self, registers: List[int]) -> Optional[float]:
        """Parse 32-bit IEEE 754 float from 2 registers."""
        if len(registers) < 2:
            return None
        r = self._canon(registers[:2])
        value = struct.unpack('>f', struct.pack('>HH', r[0], r[1]))[0]
        if value != value or abs(value) == float('inf'):   # NaN / Inf
            return None
        return value

    def _parse_double(self, registers: List[int]) -> Optional[float]:
        """Parse 64-bit IEEE 754 double from 4 registers."""
        if len(registers) < 4:
            return None
        r = self._canon(registers[:4])
        value = struct.unpack('>d', struct.pack('>HHHH', r[0], r[1], r[2], r[3]))[0]
        if value != value or abs(value) == float('inf'):
            return None
        return value

    def _parse_int32(self, registers: List[int]) -> Optional[int]:
        """Parse signed 32-bit integer from 2 registers."""
        if len(registers) < 2:
            return None
        r = self._canon(registers[:2])
        return struct.unpack('>i', struct.pack('>HH', r[0], r[1]))[0]

    def _parse_uint32(self, registers: List[int]) -> Optional[int]:
        """Parse unsigned 32-bit integer from 2 registers."""
        if len(registers) < 2:
            return None
        r = self._canon(registers[:2])
        return (r[0] << 16) | r[1]

    def _parse_int16(self, registers: List[int]) -> Optional[int]:
        """Parse signed 16-bit integer from 1 register."""
        if len(registers) < 1:
            return None
        value = self._canon(registers[:1])[0]
        if value >= 32768:
            value -= 65536
        return value

    def _parse_uint16(self, registers: List[int]) -> Optional[int]:
        """Parse unsigned 16-bit integer from 1 register."""
        if len(registers) < 1:
            return None
        return self._canon(registers[:1])[0]

    def _parse_sm16(self, registers: List[int]) -> Optional[int]:
        """Signed-magnitude 16-bit: bit 15 = sign, bits 0-14 = magnitude."""
        if len(registers) < 1:
            return None
        raw = self._canon(registers[:1])[0]
        mag = raw & 0x7FFF
        return -mag if (raw & 0x8000) else mag

    def _parse_sm32(self, registers: List[int]) -> Optional[int]:
        """Signed-magnitude 32-bit: bit 31 = sign, bits 0-30 = magnitude."""
        if len(registers) < 2:
            return None
        r = self._canon(registers[:2])
        raw = (r[0] << 16) | r[1]
        mag = raw & 0x7FFFFFFF
        return -mag if (raw & 0x80000000) else mag

    def _parse_int64(self, registers: List[int]) -> Optional[int]:
        """Parse signed 64-bit integer from 4 registers."""
        if len(registers) < 4:
            return None
        r = self._canon(registers[:4])
        return struct.unpack('>q', struct.pack('>HHHH', r[0], r[1], r[2], r[3]))[0]

    def _parse_uint64(self, registers: List[int]) -> Optional[int]:
        """Parse unsigned 64-bit integer from 4 registers."""
        if len(registers) < 4:
            return None
        r = self._canon(registers[:4])
        return ((r[0] << 48) | (r[1] << 32) | (r[2] << 16) | r[3])

