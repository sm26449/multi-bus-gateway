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
"""Bounded, persisted cross-subsystem event log for the Status page.

Notable events (Modbus read failures, MQTT/InfluxDB connect/disconnect
transitions, rules, virtual-meter lifecycle), newest last. It holds a month and
more at a normal rate (a busy site writes some hundreds to a thousand a day),
bounded by a number of entries and by their size, in memory and in the JSONL
file that brings it back after a restart. Thread-safe: a background harvester
appends to it while the API reads it.
"""

import errno
import heapq
import json
import logging
import os
import sys
import threading
import time
from collections import Counter
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)
_NOT_REPLACED = (errno.EBUSY, errno.EACCES, errno.EPERM, errno.EROFS, errno.EXDEV, errno.EISDIR)
# one of these per read that failed, each with its own address: one entry per outage
_ONE_PER_RUN = ('batch_failed',)
_RUN_ENDS = ('transition', 'recovered')
_COMPACT_EVERY = 50          # lines past the kept window before the file is rewritten (at least)
_MAX_ENTRIES = 30_000        # 30 days at 1000 entries a day
_MAX_BYTES = 8_000_000
_MAX_MESSAGE = 2000
_ONE_ENTRY_S = 86400.0       # an event that repeats for longer starts a new entry: each day shows its own


def _size(ev: dict) -> int:
    """About what its line takes in the file."""
    return 110 + sum(len(str(ev.get(k) or "").encode("utf-8")) for k in ("source", "message", "kind"))


def _key(ev: dict) -> tuple:
    kind = ev.get("kind") or ""
    return ev.get("source"), ev.get("level"), kind, "" if kind in _ONE_PER_RUN else ev.get("message")


class EventLog:
    def __init__(self, path: str = "config/events.jsonl", maxlen: int = _MAX_ENTRIES, max_bytes: int = _MAX_BYTES):
        self.path = path
        self.maxlen = maxlen
        self.max_bytes = max_bytes
        self._by_seq: Dict[int, dict] = {}       # in the order they were said
        self._seq = 0
        self._bytes = 0
        self._latest: Dict[tuple, int] = {}      # what was said (_key) -> its newest entry
        self._run_end: Dict[str, int] = {}       # source -> the last time it went away or came back
        self._lock = threading.Lock()
        self._adds = 0
        self._added_bytes = 0
        self._error = ""             # why the last write failed ('' = the file holds what is shown)
        self._not_stored = 0         # events since then that are only in memory
        self._load()

    @property
    def _events(self) -> List[dict]:
        return list(self._by_seq.values())

    def _load(self) -> None:
        try:
            if os.path.exists(self.path):
                lines = 0
                with open(self.path, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        lines += 1
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            self._put({sys.intern(k): v for k, v in json.loads(line).items()}, stored=True)
                        except (ValueError, AttributeError, TypeError):
                            continue
                    size = f.tell()
                self._trim(exact=True)
                logger.info("event log: loaded %d events from %s", len(self._by_seq), self.path)
                # what earlier runs appended counts too: a process that never lives to its
                # own rewrite would otherwise grow the file for ever (CX-CFG-07)
                self._adds = max(0, lines - len(self._by_seq))
                self._added_bytes = max(0, size - self._bytes)
                if self._too_long():
                    self._compact_locked()
        except OSError as e:
            logger.warning("event log: could not load %s (%s)", self.path, e)

    def _too_long(self) -> bool:
        return self._adds >= max(_COMPACT_EVERY, self.maxlen // 10) or self._added_bytes >= self.max_bytes // 4

    def _drop(self, seq: int) -> dict:
        ev = self._by_seq.pop(seq)
        self._bytes -= _size(ev)
        key = _key(ev)
        if self._latest.get(key) == seq:
            del self._latest[key]
        return ev

    def _put(self, ev: dict, stored: bool = False) -> dict:
        """Keep ``ev``. The same event of the same source again, within a day, is one
        entry: ``count``, ``first_ts`` and, as ``ts``, the last time. A source that went
        away or came back in between starts a new one. ``stored``: a line of the
        file, where that was decided when it was written."""
        for k in ("source", "level", "kind"):
            if type(ev.get(k)) is str:
                ev[k] = sys.intern(ev[k])
        key, kind, source = _key(ev), ev.get("kind") or "", ev.get("source")
        was = self._latest.get(key)
        if was is not None:
            old = self._by_seq[was]
            first = old.get("first_ts", old.get("ts")) or 0
            if stored:
                if ev.get("first_ts") is not None and ev["first_ts"] == first:
                    self._drop(was)                  # the same entry, later
            elif was >= self._run_end.get(source, 0) and (
                    kind in _ONE_PER_RUN or (ev.get("ts") or 0) - first < _ONE_ENTRY_S):
                ev = {**ev, "ts": max(ev.get("ts") or 0, old.get("ts") or 0),
                      "first_ts": first, "count": int(old.get("count") or 1) + 1}
                self._drop(was)
        self._seq += 1
        self._by_seq[self._seq] = ev
        self._bytes += _size(ev)
        self._latest[key] = self._seq
        if kind in _RUN_ENDS:
            self._run_end[source] = self._seq
        self._trim()
        return ev

    def _trim(self, exact: bool = False) -> None:
        """Over a limit the source that holds more than its share gives up its oldest: one
        dead device never flushes what the others said. A large log is cut a little at a
        time (1 %), not one entry at every event."""
        slack = 0 if exact else 1
        if (len(self._by_seq) <= self.maxlen + slack * (self.maxlen // 100)
                and self._bytes <= self.max_bytes + slack * (self.max_bytes // 100)):
            return
        held = Counter(e.get("source") for e in self._by_seq.values())
        order = list(self._by_seq.items())
        of_source: Dict[str, object] = {}
        oldest = iter(order)
        while len(self._by_seq) > max(1, self.maxlen) or (self._bytes > self.max_bytes and len(self._by_seq) > 1):
            top, n = held.most_common(1)[0]
            if n > max(1, self.maxlen // len(held)) or (self._bytes > self.max_bytes and n > len(self._by_seq) // len(held)):
                if top not in of_source:
                    of_source[top] = iter([seq for seq, e in order if e.get("source") == top])
                seq = next(s for s in of_source[top] if s in self._by_seq)
            else:
                seq = next(s for s, _e in oldest if s in self._by_seq)
            source = self._drop(seq).get("source")
            held[source] -= 1
            if not held[source]:
                del held[source]

    def add(self, level: str, source: str, message: str,
            kind: str = "", ts: Optional[float] = None) -> dict:
        if isinstance(message, str) and len(message) > _MAX_MESSAGE:
            message = message[:_MAX_MESSAGE] + "…"
        ev = {"ts": round(ts or time.time(), 1), "level": level,
              "source": source, "message": message, "kind": kind}
        with self._lock:
            ev = self._put(ev)
            self._adds += 1
            line = json.dumps(ev, ensure_ascii=False) + "\n"
            self._added_bytes += len(line.encode("utf-8", "replace"))
            try:
                # 0600: the event log can carry operational detail (and, from a
                # careless caller, a secret) — it must not sit world-readable.
                fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                with os.fdopen(fd, "a", encoding="utf-8") as f:
                    f.write(line)
            except OSError as e:
                self._note_failure(e)
            else:
                if self._error:                 # it can be written again: all that is shown, at once
                    self._compact_locked()
            # Rewrite the file to the bounded window periodically so it can't grow
            # unbounded (append-only would keep every event ever logged on disk).
            if self._too_long() and not self._error:
                self._compact_locked()
        return ev

    def _compact_locked(self) -> None:
        try:
            try:
                self._write_all(self.path + ".tmp")
                os.replace(self.path + ".tmp", self.path)
            except OSError as e:
                # one file mounted by itself can be written but not replaced; a full disk is not
                # that: what the file holds stays
                if e.errno not in _NOT_REPLACED:
                    raise
                self._write_all(self.path, in_place=True)
        except OSError as e:
            if self._error:
                self._note_failure(e, lost=0)
            else:                               # every event is in the file: it is only longer
                self._adds = self._added_bytes = 0
                logger.warning("event log: %s could not be shortened (%s)", self.path, e)
            return
        self._adds = self._added_bytes = 0
        if self._error:
            logger.warning("event log: %s is written again; the %d events kept in memory are stored",
                           self.path, self._not_stored)
            self._error, self._not_stored = "", 0

    def _write_all(self, path: str, in_place: bool = False) -> None:
        """``in_place``: over what the live file holds, cut to length only when all of it is
        written: a write that fails or a crash never leaves it empty."""
        data = "".join(json.dumps(ev, ensure_ascii=False) + "\n" for ev in self._by_seq.values()).encode("utf-8")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | (0 if in_place else os.O_TRUNC), 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            if in_place:
                f.truncate(len(data))
            os.fsync(f.fileno())

    def _note_failure(self, e: OSError, lost: int = 1) -> None:
        """Acquisition goes on; what is only in memory is counted and said once (CX-RES-02)."""
        if not self._error:
            logger.error("event log: %s cannot be written (%s): new events are only in memory until it can",
                         self.path, e)
        self._error = e.strerror or str(e)
        self._not_stored += lost

    def storage(self) -> dict:
        """Whether the file holds what ``recent()`` shows."""
        with self._lock:
            return {"ok": not self._error, "error": self._error or None, "not_stored": self._not_stored}

    def recent(self, n: int = 100, before: Optional[float] = None) -> List[dict]:
        """The newest ``n``, newest first; ``before``: of those said at that time or earlier."""
        with self._lock:
            items = list(self._by_seq.values())
        items.reverse()                              # equal times keep the later one first
        if before is not None:
            items = [e for e in items if (e.get("ts") or 0) <= before]
        return heapq.nlargest(n, items, key=lambda e: e.get("ts") or 0)
