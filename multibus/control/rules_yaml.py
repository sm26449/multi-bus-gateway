# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Rule YAML a person types (the editor's YAML view, Import) — ADR-0051.

One strict loader and one dump, nothing else:

- YAML 1.2 core scalars for what an operator writes: ``22:00`` stays the
  string "22:00" (YAML 1.1 reads it as the sexagesimal int 1320), and only
  ``true``/``false`` are booleans (``on``/``off``/``yes``/``no`` stay words);
- no anchors or aliases (a small document must not expand into a huge one);
- a size cap;
- a syntax error says the line and column.

rules.yaml itself is still read by ``RuleStore`` with ``yaml.safe_load``: it is
written by ``safe_dump``, which quotes every string YAML 1.1 would misread.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

import yaml

MAX_RULE_YAML = 100_000          # one rule in the editor
MAX_IMPORT_YAML = 1_000_000      # a whole file in Import

# the keys an editor never carries (arming is said on the rule's page, ADR-0051)
EDITOR_HIDDEN = ('mode', 'enabled')


class RuleYamlError(ValueError):
    """A refusal a person can act on; ``line``/``column`` are 1-based when known."""

    def __init__(self, message: str, line: Optional[int] = None, column: Optional[int] = None):
        super().__init__(message)
        self.line, self.column = line, column


class _StrictLoader(yaml.SafeLoader):
    """SafeLoader with YAML 1.2 core booleans and ints, and no aliases."""

    def compose_node(self, parent, index):                     # noqa: D401 — PyYAML hook
        if self.check_event(yaml.AliasEvent):
            ev = self.peek_event()
            raise RuleYamlError("anchors and aliases are not supported — write the value out",
                                ev.start_mark.line + 1, ev.start_mark.column + 1)
        ev = self.peek_event()
        if getattr(ev, 'anchor', None):
            raise RuleYamlError("anchors and aliases are not supported — write the value out",
                                ev.start_mark.line + 1, ev.start_mark.column + 1)
        return super().compose_node(parent, index)


# YAML 1.2 core scalars (what an operator means when typing them)
_BOOL_12 = re.compile(r'^(?:true|True|TRUE|false|False|FALSE)$')
_INT_12 = re.compile(r'^[-+]?[0-9]+$')
_FLOAT_12 = re.compile(r'^(?:[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?'
                       r'|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$')
_NUM_FIRST = list('-+.0123456789')

# drop YAML 1.1's implicit bool, int and float resolvers (sexagesimal `22:00`,
# `on`/`yes`, `1_000`, octal `010`) and put the 1.2 core ones in their place
_REPLACED = ('tag:yaml.org,2002:bool', 'tag:yaml.org,2002:int', 'tag:yaml.org,2002:float')
_StrictLoader.yaml_implicit_resolvers = {
    k: [(tag, rx) for tag, rx in v if tag not in _REPLACED]
    for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_StrictLoader.add_implicit_resolver('tag:yaml.org,2002:bool', _BOOL_12, list('tTfF'))
_StrictLoader.add_implicit_resolver('tag:yaml.org,2002:int', _INT_12, _NUM_FIRST)
_StrictLoader.add_implicit_resolver('tag:yaml.org,2002:float', _FLOAT_12, _NUM_FIRST)


def _construct_int(loader, node):
    # decimal only: `010` is ten (YAML 1.1 read it as octal eight)
    return int(loader.construct_scalar(node), 10)


_StrictLoader.add_constructor('tag:yaml.org,2002:int', _construct_int)


class _QuotingDumper(yaml.SafeDumper):
    """SafeDumper that also quotes every string the strict loader would read
    as a number (``1e3`` is a float in YAML 1.2, a word in 1.1): a dump loads
    back as it was, by either loader."""


_QuotingDumper.add_implicit_resolver('tag:yaml.org,2002:float', _FLOAT_12, _NUM_FIRST)


def _parse(text: str, cap: int) -> Any:
    if not isinstance(text, str) or not text.strip():
        raise RuleYamlError("the YAML is empty")
    if len(text) > cap:
        raise RuleYamlError(f"the YAML is too large (at most {cap // 1000} kB)")
    try:
        doc = yaml.load(text, Loader=_StrictLoader)            # noqa: S506 — a SafeLoader subclass
        _plain(doc)
        return doc
    except RuleYamlError:
        raise
    except yaml.MarkedYAMLError as e:
        m = e.problem_mark or e.context_mark
        where = f" (line {m.line + 1}, column {m.column + 1})" if m else ""
        raise RuleYamlError(f"invalid YAML{where}: {e.problem or e.context}",
                            m.line + 1 if m else None, m.column + 1 if m else None) from None
    except yaml.YAMLError as e:
        raise RuleYamlError(f"invalid YAML: {e}") from None


_PLAIN = (str, int, float, bool, type(None))


def _plain(v: Any, path: str = '') -> None:
    """Only what JSON holds may reach a rule: a date (`2026-11-16` unquoted),
    a set (`!!set`) or bytes (`!!binary`) is refused — write it in quotes."""
    if isinstance(v, dict):
        for k, x in v.items():
            if not isinstance(k, str):
                raise RuleYamlError(f"{path or 'the rule'}: key {k!r} is not text — write it in quotes")
            _plain(x, f"{path}.{k}" if path else k)
    elif isinstance(v, list):
        for i, x in enumerate(v):
            _plain(x, f"{path}[{i}]")
    elif not isinstance(v, _PLAIN):
        raise RuleYamlError(f"{path or 'the value'}: {type(v).__name__} values are not supported — write it in quotes")


def _numbers(rule: Dict) -> Dict:
    """What the form reads as a number is a number: a fail-closed `on_stale`
    written in quotes ("80") is the value 80, never the word."""
    v = rule.get('on_stale')
    if isinstance(v, str) and re.fullmatch(r'\s*[-+]?(\d+(\.\d*)?|\.\d+)\s*', v):
        f = float(v)
        rule['on_stale'] = int(f) if f.is_integer() else f
    return rule


def load_text(text: str) -> Dict:
    """One rule from YAML: a mapping, ``[rule]`` or ``{rules: [rule]}``."""
    doc = _parse(text, MAX_RULE_YAML)
    items = doc.get('rules') if isinstance(doc, dict) and 'rules' in doc and 'id' not in doc else doc
    if isinstance(items, list):
        if len(items) != 1:
            raise RuleYamlError(f"the YAML holds {len(items)} rules — edit one rule here (Import takes several)")
        items = items[0]
    if not isinstance(items, dict):
        raise RuleYamlError("expected a rule (a mapping of keys such as id, kind, target)")
    return _numbers(dict(items))


def load_many(text: str) -> List[Any]:
    """Import: a list under ``rules:``, a list, or one rule — as given (the
    caller says which items are not rules)."""
    doc = _parse(text, MAX_IMPORT_YAML)
    items = doc.get('rules') if isinstance(doc, dict) and 'rules' in doc else doc
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list) or not items:
        raise RuleYamlError("expected a list of rules (a `rules:` list, or one rule)")
    return [_numbers(dict(x)) if isinstance(x, dict) else x for x in items]


def dump_rules(rules: List[Dict]) -> str:
    """Export: ``{rules: [...]}`` written so the strict loader reads every
    value back as it was (``1e-05`` as text stays text)."""
    return yaml.dump({'rules': rules}, Dumper=_QuotingDumper, sort_keys=False, allow_unicode=True,
                     default_flow_style=False, width=4096)


def dump_rule(rule: Dict, hide: Iterable[str] = EDITOR_HIDDEN) -> str:
    """The rule as YAML for a person to edit: its own key order, unicode as
    written, without what an editor never carries."""
    body = {k: v for k, v in rule.items() if k not in set(hide)}
    return yaml.dump(body, Dumper=_QuotingDumper, sort_keys=False, allow_unicode=True, default_flow_style=False, width=4096)
