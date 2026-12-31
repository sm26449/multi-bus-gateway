# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""How a value is written in a CSV file, for a spreadsheet or for a program."""
from __future__ import annotations

import codecs
import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime, tzinfo
from typing import Any, Iterable, List

FORMULA = ('=', '+', '-', '@', '\t', '\r')
# without this mark a spreadsheet reads the names in the wrong alphabet
MARK = codecs.BOM_UTF8.decode('utf-8')


def text(v: Any) -> str:
    """A text as a cell: one a spreadsheet would run as a formula is quoted."""
    s = str(v)
    return "'" + s if s[:1] in FORMULA else s


def attachment(*parts: Any) -> dict:
    """The headers of a file named after its parts: plain letters, whatever a device is called."""
    name = '_'.join(p for p in (re.sub(r'[^A-Za-z0-9.-]+', '-', str(x or ''))[:60] for x in parts) if p)
    return {'Content-Disposition': f'attachment; filename="{name}.csv"', 'Cache-Control': 'no-store'}


@dataclass(frozen=True)
class Style:
    """``csv`` is for programs (ISO 8601 times with their offset); the other two are what a
    spreadsheet opens with a double click, where a point or a comma is the decimal mark."""
    delimiter: str
    decimal: str
    iso: bool

    def line(self, cells: Iterable[Any]) -> str:
        buf = io.StringIO()
        csv.writer(buf, delimiter=self.delimiter).writerow(cells)
        return buf.getvalue()

    def head(self, cells: Iterable[Any]) -> str:
        return ('' if self.iso else MARK) + self.line(text(c) for c in cells)

    def number(self, v: Any) -> str:
        if v is None:
            return ''
        s = f'{float(v):.6f}'.rstrip('0').rstrip('.')
        return ('0' if s == '-0' else s).replace('.', self.decimal)

    def time_columns(self, *names: str) -> List[str]:
        return list(names) if self.iso else [*names, 'utc_offset']

    def times(self, tz: tzinfo, *at: float) -> List[str]:
        """Local times. A spreadsheet does not read an offset inside a time, so it has a column of its own (two
        in the row the clocks change in): the hour they go back over is there twice."""
        local = [datetime.fromtimestamp(t, tz) for t in at]
        if self.iso:
            return [t.isoformat(timespec='seconds') for t in local]
        return [t.strftime('%Y-%m-%d %H:%M:%S') for t in local] + [
            'UTC' + ' to '.join(dict.fromkeys(t.isoformat(timespec='seconds')[19:] for t in local))]


STYLES = {'csv': Style(',', '.', True), 'excel': Style(',', '.', False), 'excel_comma': Style(';', ',', False)}
