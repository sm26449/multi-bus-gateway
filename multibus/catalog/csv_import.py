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
"""CSV register-map importer.

Turns a CSV register list — the format vendors and communities actually publish —
into canonical device-template register rows, so a new device becomes *data, not
code*. Headers are matched loosely (case-insensitive, common aliases), the
delimiter is sniffed (`,` `;` or tab), addresses accept decimal or ``0x`` hex, and
data-type aliases are normalized. Row-level problems are reported with the source
line number so the UI can flag them; unusable rows are skipped, not fatal.
"""

import csv
import io
import re
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Tuple

from multibus.codec.register_parser import DATA_TYPE_ALIASES
from multibus.codec.value_decode import FORMATS, apply_corrections
from multibus.core.protocols import ORDER_LETTERS, table_of_cell, word_order_named

# canonical field -> accepted header aliases (normalized: lowercase, no separators)
_COLUMNS = {
    'address':    ('address', 'addr', 'reg', 'register', 'offset', 'modbusaddress', 'registeraddress'),
    'name':       ('name', 'key', 'tag', 'variable', 'signal', 'point'),
    'label':      ('label', 'description', 'desc', 'parameter', 'measurement', 'title', 'quantity'),
    'unit':       ('unit', 'units', 'uom'),
    'data_type':  ('datatype', 'type', 'format', 'dtype'),
    'category':   ('category', 'group', 'cat'),
    'poll_group': ('pollgroup', 'poll', 'rate'),
    'access':     ('access', 'rw', 'readwrite', 'mode'),
    'json_path':  ('jsonpath', 'path', 'json'),
    'register_type': ('registertype', 'regtype', 'rtype', 'fc', 'functioncode', 'function', 'table', 'block'),
    'word_order': ('wordorder', 'byteorder', 'registerorder', 'endianness', 'endian'),
}

# A template stores one divisor (engineering = raw ÷ scale). A column says by its
# name which way its number goes; one whose name does not say it is refused.
_FACTOR_OPS = {
    **dict.fromkeys(('scale', 'divisor', 'divider', 'divideby'), 'divide'),
    **dict.fromkeys(('multiplier', 'multiplicator', 'multiply', 'multiplyby', 'mult', 'factor', 'gain'), 'multiply'),
    **dict.fromkeys(('scalefactor', 'scalingfactor', 'scaling', 'ratio', 'coefficient', 'coeff'), ''),
}
_NO_FACTOR = {'', '-', '–', '—', 'n/a', 'na', 'none'}
_NUMBER = re.compile(r'[+-]?(\d+([.,]\d*)?|[.,]\d+)([eE][+-]?\d{1,3})?')
_THOUSANDS = re.compile(r'[+-]?[1-9]\d{0,2},\d{3}')      # 1,000: a thousand, or one with three decimals?
EXAMPLE_RAW = 1000


def _norm(h: str) -> str:
    return (h or '').strip().lower().replace(' ', '').replace('_', '').replace('-', '').replace('.', '')


def factor_fields(headers: Iterable[Any]) -> List[Tuple[Any, str]]:
    """The headers that give a factor → [(header, 'divide' | 'multiply' | '')]."""
    return [(h, _FACTOR_OPS[_norm(str(h))]) for h in headers if _norm(str(h)) in _FACTOR_OPS]


def _factor(header: str, op: str, text: str) -> Decimal:
    said = f"{header} {text!r}"
    if not _NUMBER.fullmatch(text):
        raise ValueError(f"{said} is not a number")
    if _THOUSANDS.fullmatch(text):
        raise ValueError(f"{said} can be read as {text.replace(',', '')} or as {text.replace(',', '.')}: "
                         "write it without a comma")
    f = Decimal(text.replace(',', '.'))
    if f == 0:
        raise ValueError(f"{said} is zero")
    if f != 1 and not op:
        raise ValueError(f"the column {header!r} does not say whether to multiply or to divide: rename it to "
                         "'multiplier' (value = raw × multiplier) or 'scale' (value = raw ÷ scale)")
    return f


def read_factor(given: Iterable[Tuple[Any, str, Any]]) -> Tuple[Optional[float], Optional[Dict[str, Any]]]:
    """The divisor a row's factor fields ``(header, op, value)`` ask for, and
    how it was understood: ``{column, op, factor}``. (None, None) without one;
    ValueError names what cannot be taken."""
    found = [(str(h).strip(), op, _factor(str(h).strip(), op, str(v).strip())) for h, op, v in given
             if v is not None and str(v).strip().lower() not in _NO_FACTOR]
    if not found:
        return None, None
    told = [x for x in found if x[2] != 1]              # a 1 beside another factor changes nothing
    if len(told) > 1:
        raise ValueError(' and '.join(f"{h!r} ({f})" for h, _op, f in told) + " both give a factor: keep one")
    header, op, f = (told or [x for x in found if x[1]] or found)[0]
    scale = float(1 / f if op == 'multiply' else f)      # Decimal: 1 / 0.00001 stays 100000
    if not 0 < abs(scale) < float('inf'):
        raise ValueError(f"{header} {str(f)!r} is out of range")
    return scale, {'column': header, 'op': op or 'divide', 'factor': float(f)}


def scaling_examples(rows: Iterable[Tuple[Dict, Optional[Dict[str, Any]]]]) -> List[Dict[str, Any]]:
    """One worked example per factor column, on a row of the map, worked out by
    the decoder that will read it: the first row the factor changes."""
    best: Dict[str, Dict[str, Any]] = {}
    for reg, how in rows:
        if not how or str(reg.get('data_type', '')).startswith('string') or reg.get('enum') or reg.get('bits') \
                or reg.get('format'):
            continue
        seen = best.get(how['column'])
        if seen is None or (seen['factor'] == 1 and how['factor'] != 1):
            best[how['column']] = {**how, 'name': reg['name'], 'unit': reg.get('unit', ''), 'raw': EXAMPLE_RAW,
                                   'value': apply_corrections(EXAMPLE_RAW, {'scale': reg.get('scale', 1.0)})}
    return list(best.values())


def _parse_addr(s: str) -> int:
    s = str(s).strip()
    if not s:
        raise ValueError('empty')
    base = 16 if s.lower().startswith('0x') else 10
    return int(s, base)


def parse_csv(text: str, *, default_data_type: str = 'float',
              default_poll_group: str = '') -> Dict:
    """Parse CSV register-map text.

    Returns ``{registers, errors, warnings, refused, scaling, columns}``. ``errors``
    are fatal (header can't be understood); ``warnings`` are per-row
    skips/coercions, ``refused`` those of them whose factor was not taken;
    ``scaling`` says how each factor column was understood, with an example;
    ``byte_order`` is the one word order its column gives ('' without one).
    """
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n').lstrip('﻿')
    sample = text[:4000]
    delim = ';' if sample.count(';') > sample.count(',') else (
        '\t' if sample.count('\t') > sample.count(',') else ',')
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim)
            if any((c or '').strip() for c in r)]
    if not rows:
        return {'registers': [], 'errors': ['empty CSV'], 'warnings': [], 'columns': []}

    header = rows[0]
    colmap: Dict[str, int] = {}
    for idx, h in enumerate(header):
        nh = _norm(h)
        for canon, aliases in _COLUMNS.items():
            if nh in aliases and canon not in colmap:
                colmap[canon] = idx
                break
    # a "format" column is some tables' word for the type; beside a type column
    # it is the row's display format (hhmm)
    heads = [_norm(h) for h in header]
    fmt_col = heads.index('format') if 'format' in heads else None
    if fmt_col is not None and colmap.get('data_type') == fmt_col:
        colmap['data_type'] = next((i for i, h in enumerate(heads)
                                    if h in _COLUMNS['data_type'] and h != 'format'), fmt_col)

    errors: List[str] = []
    if 'address' not in colmap and 'json_path' not in colmap:
        errors.append("no 'address' (or 'json_path') column — header seen: " + ', '.join(header))
    # a vendor's table often has only a "Parameter" / "Description" column: the
    # names are made from it ("Phase 1 current" → phase_1_current)
    from_label = 'name' not in colmap and 'label' in colmap
    if 'name' not in colmap and not from_label:
        errors.append("no 'name' column — header seen: " + ', '.join(header))
    if errors:
        return {'registers': [], 'errors': errors, 'warnings': [], 'columns': list(colmap)}

    def cell(row: List[str], canon: str) -> str:
        i = colmap.get(canon)
        return (row[i].strip() if i is not None and i < len(row) else '')

    factors = [(i, h, op) for i, h in enumerate(header) for _h, op in factor_fields([h])]
    registers: List[Dict] = []
    understood: List[Tuple[Dict, Optional[Dict[str, Any]]]] = []
    warnings: List[str] = []
    refused: List[str] = []
    seen = set()
    orders: Dict[str, int] = {}                      # word order → the first line that says it
    # "block" is also a word for a chapter of the manual: only when a cell of it names a table is it one
    free_text_table = ('register_type' in colmap and _norm(header[colmap['register_type']]) == 'block'
                       and not any(_names_a_table(cell(r, 'register_type')) for r in rows[1:]))
    if from_label:
        warnings.append(f"no 'name' column — the names are made from '{header[colmap['label']].strip()}'")
    for ln, row in enumerate(rows[1:], start=2):
        name = (re.sub(r'[^a-z0-9]+', '_', cell(row, 'label').lower()).strip('_') if from_label
                else cell(row, 'name'))
        if not name:
            warnings.append(f"line {ln}: no name — skipped")
            continue
        rec: Dict = {'name': name}

        addr_s, jp = cell(row, 'address'), cell(row, 'json_path')
        if addr_s:
            try:
                a = _parse_addr(addr_s)
                if not (0 <= a <= 65535):
                    raise ValueError('out of 0..65535')
                rec['address'] = a
            except ValueError as e:
                warnings.append(f"line {ln} ({name}): bad address {addr_s!r} ({e}) — skipped")
                continue
        elif jp:
            rec['address'] = None            # HTTP-only; synthetic address assigned below
        else:
            warnings.append(f"line {ln} ({name}): no address and no json_path — skipped")
            continue

        key = (rec['address'], name)
        if rec['address'] is not None and key in seen:
            warnings.append(f"line {ln} ({name}): duplicate address+name — skipped")
            continue
        seen.add(key)

        fmt = _norm(row[fmt_col]) if fmt_col is not None and fmt_col < len(row) else ''
        if fmt in FORMATS:
            rec['format'] = fmt
        dts = _norm(cell(row, 'data_type'))
        if dts in FORMATS:                       # the only type column says how it is shown
            dts = 'uint16'
        if not dts:
            rec['data_type'] = default_data_type
        else:
            dt = DATA_TYPE_ALIASES.get(dts)
            if dt is None:
                warnings.append(f"line {ln} ({name}): unknown type {cell(row, 'data_type')!r} → {default_data_type}")
                dt = default_data_type
            rec['data_type'] = dt

        try:
            scale, how = read_factor((h, op, row[i] if i < len(row) else '') for i, h, op in factors)
        except ValueError as e:
            refused.append(f"line {ln} ({name}): {e} — skipped")
            warnings.append(refused[-1])
            continue
        if scale is not None:
            rec['scale'] = scale

        for f in ('label', 'unit', 'category', 'poll_group', 'json_path'):
            v = cell(row, f)
            if v:
                rec[f] = v
        if 'poll_group' not in rec and default_poll_group:
            rec['poll_group'] = default_poll_group
        if _norm(cell(row, 'access')) in ('rw', 'readwrite', 'wr', 'w'):
            rec['access'] = 'RD/WR'
        # FC3 holding (default) / FC4 input / FC1 coil / FC2 discrete — one
        # reading of "fc4", "coil", "DI"… for CSV, YAML and the config alike
        # one that is not understood is not read out of the holding registers instead: the row is left out
        rt = cell(row, 'register_type')
        if rt and not free_text_table:
            try:
                nrt = table_of_cell(rt)
            except ValueError as e:
                refused.append(f"line {ln} ({name}): {e} — skipped")
                warnings.append(refused[-1])
                continue
            if nrt != 'holding':
                rec['register_type'] = nrt
        wo = cell(row, 'word_order')
        if wo and '16' not in rec['data_type'] and not rec['data_type'].startswith(('string', 'bool', 'bit')):
            try:
                orders.setdefault(word_order_named(wo), ln)
            except ValueError as e:
                return {'registers': [], 'errors': [f"line {ln} ({name}): {e}"], 'warnings': [], 'columns': list(colmap)}

        registers.append(rec)
        understood.append((rec, how))

    if len(orders) > 1:
        said = ' and '.join(f"{ORDER_LETTERS[o]} (line {ln})" for o, ln in orders.items())
        return {'registers': [], 'errors': [f"the rows give different word orders, {said}: a template has one, "
                                            "so import them as two templates"], 'warnings': [], 'columns': list(colmap)}

    # HTTP-only rows (json_path, no address) get the next free synthetic address
    used = {r['address'] for r in registers if r.get('address') is not None}
    nxt = 0
    for r in registers:
        if r.get('address') is None:
            while nxt in used:
                nxt += 1
            r['address'] = nxt
            used.add(nxt)

    warnings.extend(one_based_hint([r.get('address') for r in registers if r.get('json_path') is None]))
    columns = list(dict.fromkeys([*colmap, *({'divide': 'scale', 'multiply': 'multiplier'}.get(op, h.strip())
                                      for _i, h, op in factors)]))
    return {'registers': registers, 'errors': [], 'warnings': warnings, 'refused': refused,
            'scaling': scaling_examples(understood), 'columns': columns, 'byte_order': next(iter(orders), '')}


def _names_a_table(text: str) -> bool:
    try:
        return bool(table_of_cell(text))
    except ValueError:
        return False


def how_read(registers: Iterable[Dict], byte_order: str) -> Dict[str, Any]:
    """What a preview says of the map as it will be read: rows per table, and the word order."""
    tables: Dict[str, int] = {}
    for r in registers:
        if r.get('address') is not None and not r.get('json_path'):
            t = r.get('register_type') or 'holding'
            tables[t] = tables.get(t, 0) + 1
    return {'tables': tables, 'word_order': ORDER_LETTERS.get(byte_order or 'big', '')}


def one_based_hint(addresses) -> List[str]:
    """Manuals often print Modbus addresses in the 1-based "register number"
    notation — 40001 is holding register 0, 30001 is input register 0. Taken
    as they are, every value comes from the wrong place. Say so when EVERY
    address sits in one of those ranges."""
    a = [x for x in addresses if isinstance(x, int)]
    if not a:
        return []
    for base, fc in ((40001, 'holding (FC3)'), (30001, 'input (FC4)')):
        if all(base <= x < base + 10000 for x in a):
            return [f"every address is in {base}…{base + 9998}: that looks like the 1-based "
                    f"register-number notation, where {base} means {fc} address 0. If the "
                    f"manual means that, subtract {base} from each address (and pick {fc})."]
    return []
