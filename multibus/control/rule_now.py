# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""A rule's formulas taken apart as they stand this moment (ADR-0088): each
condition with what it compares, whether it holds, and the values it reads.
For a page to show; it decides nothing, and what ema() and hysteresis()
remember for the rule is read from a copy, never moved."""
from __future__ import annotations

import ast
import re
from typing import Any, Callable, Dict, List, Optional

from multibus.core import expressions

_OPS = {ast.Lt: '<', ast.LtE: '<=', ast.Gt: '>', ast.GtE: '>=', ast.Eq: '==', ast.NotEq: '!='}


def _number(v: Any) -> Any:
    """A value a page can print: a yes/no stays one, a float loses its noise."""
    return round(v, 4) if isinstance(v, float) else v


def _refs(node) -> List[str]:
    out: set = set()
    expressions._collect_refs(node, out)
    return sorted(out)


def _as_written(text: str, names: List[str]) -> str:
    for n in sorted(names, key=len, reverse=True):
        text = re.sub(r'(?<![\w.])' + re.escape(n) + r'(?![\w.])', lambda _m, n=n: expressions.unprepare_ref(n), text)
    return ' '.join(text.split())


def formula(key: str, expr: str, resolver: Callable[[], Any], wrap: Callable, memo: Optional[Dict]) -> Optional[Dict]:
    """``{in, text, join, value, parts: [{text, value, op?, left?, right?, limit?, refs, join?, parts?}]}``;
    None when the formula does not parse. ``value`` is None when it cannot be told."""
    source = expressions.prepare_refs(expr).strip()
    try:
        body = ast.parse(source, mode='eval').body
    except (SyntaxError, ValueError):
        return None

    def ask(node):
        resolve = resolver()
        stale = getattr(resolve, 'is_stale', None)
        age = getattr(resolve, 'age_of', None)
        try:
            return _number(expressions.evaluate_tree(
                ast.Expression(body=node), wrap(resolve), memo=dict(memo or {}),
                fresh=(lambda n: stale(expressions.unprepare_ref(n))) if stale else None,
                age=(lambda n: age(expressions.unprepare_ref(n))) if age else None))
        except Exception:  # noqa: BLE001 — a formula that is wrong is what a person opens the page to see
            return None

    def part(node) -> Dict[str, Any]:
        names = _refs(node)
        one: Dict[str, Any] = {'text': _as_written(ast.get_source_segment(source, node) or source, names),
                               'value': ask(node), 'refs': [expressions.unprepare_ref(n) for n in names]}
        if isinstance(node, ast.BoolOp):         # "a and (b or c)": the inner one is a group of its own
            one.update(join='and' if isinstance(node.op, ast.And) else 'or', parts=[part(n) for n in node.values])
        elif isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _OPS:
            left, right = node.left, node.comparators[0]
            one.update(op=_OPS[type(node.ops[0])], left=ask(left), right=ask(right),
                       left_text=_as_written(ast.get_source_segment(source, left) or '', names),
                       right_text=_as_written(ast.get_source_segment(source, right) or '', names),
                       # the side that is a threshold: it reads nothing
                       limit='right' if _refs(left) and not _refs(right) else
                             'left' if _refs(right) and not _refs(left) else None)
        return one

    whole = part(body)
    return {'in': key, 'text': ' '.join(str(expr).split()), 'join': whole.get('join'), 'value': whole['value'],
            'parts': whole['parts'] if 'parts' in whole else [whole]}


def reading(ref: str, resolver: Callable[[], Any], stale_after_s: Optional[float] = None) -> Dict:
    """``{ref, value, age_s, stale}`` of one ``device.field``; old by the rule's own measure when its age is known."""
    resolve = resolver()
    try:
        value = resolve(ref)
        age = resolve.age_of(ref) if hasattr(resolve, 'age_of') else None
        stale = (age > stale_after_s if age is not None and stale_after_s else
                 bool(resolve.is_stale(ref)) if hasattr(resolve, 'is_stale') else False)
    except Exception:  # noqa: BLE001 — a value that cannot be read is one that is not there
        value, age, stale = None, None, True
    return {'ref': ref, 'value': _number(value) if isinstance(value, (int, float, str)) else None,
            'age_s': None if age is None else round(age, 1), 'stale': stale}
