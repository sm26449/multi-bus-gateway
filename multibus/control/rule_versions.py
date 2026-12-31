# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What each rule was before (ADR-0088): every definition it had, when, and who
saved it, so a page can say what changed and offer it again. Restore points
keep the whole configuration and are pruned by any change to it; this keeps the
rules alone. Never on the way of a rule: a file that cannot be read or written
is logged, and the rules run."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

KEEP = 30                  # versions of one rule
KEEP_RULES = 300           # rules with a history, the deleted ones included
MAX_BYTES = 4_000_000      # of the file: past it, every rule keeps fewer versions


class RuleVersions:
    """``{rule id: [{ts, by, via, rule}]}``, the newest last.

    What is told here is queued: the callers hold the lock every tick of every
    rule needs, and a slow disk must not hold a rule. One short-lived thread
    does the work, in order, and ends when nothing is left."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()              # of the rows
        self._rows: Optional[Dict[str, List[Dict]]] = None
        self._dirty = False
        self._jobs: deque = deque(maxlen=2000)
        self._idle = threading.Condition()         # of the queue; never held while working
        self._busy = False

    # ── the queue ──
    def _later(self, job: Callable[[], None]) -> None:
        with self._idle:
            if len(self._jobs) == self._jobs.maxlen:
                logger.warning("%s: too much at once — the oldest changes are not kept", self.path.name)
            self._jobs.append(job)
            if self._busy:
                return
            self._busy = True
        try:
            threading.Thread(target=self._work, name='rule-versions', daemon=True).start()
        except RuntimeError as e:                  # no thread to be had: the rules run, this waits for the next change
            logger.warning("%s: %s", self.path.name, e)
            with self._idle:
                self._busy = False

    def _work(self) -> None:
        failed = False
        while True:
            with self._idle:
                job = self._jobs.popleft() if self._jobs else None
            if job is not None:
                try:
                    job()
                except Exception as e:  # noqa: BLE001 — a history is never worth a rule
                    logger.warning("%s: %s — this change is not kept", self.path.name, e)
                continue
            if self._dirty and not failed:
                self._dirty = False
                try:
                    self._save()
                except Exception as e:  # noqa: BLE001 — written with the next change
                    logger.warning("%s not written: %s", self.path.name, e)
                    self._dirty = failed = True
            with self._idle:
                if not self._jobs:
                    self._busy = False
                    self._idle.notify_all()
                    return

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait until what was told is kept; False when it takes longer."""
        with self._idle:
            return self._idle.wait_for(lambda: not self._busy, timeout)

    # ── the file ──
    def _load(self) -> Dict[str, List[Dict]]:
        if self._rows is None:
            rows: Any = {}
            try:
                rows = json.loads(self.path.read_text(encoding='utf-8'))
            except FileNotFoundError:
                pass
            except Exception as e:  # noqa: BLE001
                logger.warning("%s: %s — the rules' versions start again", self.path.name, e)
                try:
                    self.path.replace(self.path.with_name(self.path.name + '.bad'))
                except OSError:
                    pass
            kept = {str(k): [{**x, 'by': str(x.get('by') or ''), 'via': str(x.get('via') or 'file')} for x in v
                             if isinstance(x, dict) and isinstance(x.get('rule'), dict)
                             and isinstance(x.get('ts'), (int, float))][-KEEP:]
                    for k, v in (rows.items() if isinstance(rows, dict) else ()) if isinstance(v, list)}
            newest = sorted((k for k in kept if kept[k]), key=lambda k: kept[k][-1]['ts'], reverse=True)[:KEEP_RULES]
            self._rows = {k: kept[k] for k in newest}
        return self._rows

    def _save(self) -> None:
        keep = KEEP
        with self._lock:
            rows = self._load()
            text = json.dumps(rows, ensure_ascii=False, separators=(',', ':'))
            while len(text.encode('utf-8')) > MAX_BYTES and keep > 1:
                keep //= 2
                for mine in rows.values():
                    del mine[:-keep]
                text = json.dumps(rows, ensure_ascii=False, separators=(',', ':'))
        tmp = self.path.with_name(self.path.name + '.tmp')
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
        tmp.replace(self.path)

    # ── what is told ──
    def seed(self, moments: Iterable[Tuple[float, str, str, str]]) -> None:
        """Once, on a gateway that has no versions yet: what the restore points
        remember. ``(ts, user, trigger, rules.yaml)``, the oldest first; read
        in the background, while the rules already run."""
        self._later(lambda: self._seed(moments))

    def _seed(self, moments) -> None:
        if self.path.exists():
            return
        import yaml
        last = None
        for ts, user, trigger, text in moments:
            if text == last:
                continue
            last = text
            time.sleep(0.02)                       # a long YAML is slow to parse: the rules come first
            try:
                rules = (yaml.safe_load(text) or {}).get('rules') or []
                raws = {str(r['id']): r for r in rules if isinstance(r, dict) and r.get('id')}
            except Exception as e:  # noqa: BLE001 — one point that cannot be read is skipped
                logger.debug("rule versions: a restore point was skipped: %s", e)
                continue
            self._seen(raws, ts)
            for rid in raws:
                if user and re.search(rf"/api/rules/{re.escape(rid)}(/|$)", trigger):
                    self._signed(rid, user, 'api', ts)

    def seen(self, raws: Dict[str, Dict], ts: float) -> None:
        """The rules as they stand now: one that differs from its last version
        is a new one. Whose it is comes after, from ``signed``; without it the
        change came from the file (an import, a restore, a hand edit)."""
        mine = dict(raws)                          # the definitions are replaced, never changed in place
        self._later(lambda: self._seen(mine, ts))

    def _seen(self, raws: Dict[str, Dict], ts: float) -> None:
        with self._lock:
            rows, changed = self._load(), False
            for rid, mine in rows.items():
                if rid not in raws and mine and not mine[-1].get('gone'):
                    mine[-1]['gone'] = round(ts, 3)          # deleted: the same id later is another rule
                    changed = True
            for rid, raw in raws.items():
                try:
                    rule = json.loads(json.dumps(raw, ensure_ascii=False, default=str))
                except (TypeError, ValueError):
                    continue
                mine = rows.get(rid)
                if not mine:
                    if len(rows) >= KEEP_RULES:              # full: a deleted rule's history makes room, a living one's does not
                        gone = [r for r in rows if r not in raws]
                        if not gone:
                            continue
                        del rows[min(gone, key=lambda r: rows[r][-1]['ts'] if rows[r] else 0)]
                    mine = rows[rid] = []
                again = bool(mine) and 'gone' in mine[-1]
                if mine and mine[-1]['rule'] == rule and not again:
                    continue
                mine.append({'ts': round(ts, 3), 'by': '', 'via': 'file' if mine else 'first', 'rule': rule,
                             **({'again': True} if again else {})})
                del mine[:-KEEP]
                changed = True
            self._dirty = self._dirty or changed

    def signed(self, rid: str, by: str, via: str, since: float) -> None:
        """Who made the version recorded since ``since``."""
        self._later(lambda: self._signed(rid, by, via, since))

    def _signed(self, rid: str, by: str, via: str, since: float) -> None:
        with self._lock:
            mine = self._load().get(rid) or []
            if mine and not mine[-1]['by'] and mine[-1]['ts'] >= round(since, 3):
                mine[-1].update(by=str(by or '')[:40], via=str(via or '')[:20])
                self._dirty = True

    def of(self, rid: str) -> List[Dict]:
        """A rule's versions, the newest first."""
        self.flush(3.0)                            # what was just saved is among them
        with self._lock:
            return [dict(x) for x in reversed(self._load().get(rid) or [])]
