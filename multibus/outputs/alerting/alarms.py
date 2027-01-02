# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The alarm list: what is wrong now, what was, and who has seen it (ADR-0073).

Fed by every ``AlertManager.fire``, whether or not a channel sends it. One entry per alert key:

* it is raised, and later clears; seeing it (acknowledge) is a second fact. It leaves the list for
  the history when it is over AND acknowledged;
* the same key again on an entry that was over raises it again, unacknowledged; so does a worse one.

When it is over:

* a paired alert (an episode, a threshold, a lease): at its recovery, or when ``sweep`` finds that
  its object, signal or tracker is gone;
* one that is repeated while it lasts (latency, buffer): after QUIET_S without a repeat;
* a one-time event (a role change): at once. It only waits to be seen;
* a statement nobody will take back (a rule that cannot act, a lease that was dropped): it stays
  active until it is acknowledged, unless whoever said it says it is ``over``. Not known is never "over";
* a stop of the plant (``drm:stop``): only when whoever said it says so. Seen is not ended; asked for by somebody
  else too, it has to be seen again.

Changes are only marked here, under the lock; ``flush`` writes them, from the harvester and after an
acknowledge, so no request and no rule ever waits for the disk.
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

FILE_NAME = 'alarms.json'
MAX_ACTIVE, MAX_HISTORY = 500, 500
QUIET_S = 60.0
_RANK = {'warn': 1, 'error': 2}
_STANDS = 'drm:stop'
_EDGE = ('thr:', 'lease:')                       # cleared by an 'info' of the same key
# over by the time it is said: a measured disturbance, a run a restart cut short (AUD-PQ-1)
_ONCE = ('pq_', 'sequence:')
# said again at every look while it is true (alert_harvest)
_REPEATED = ('lat:', 'config', 'config-downgrade', 'config-storage', 'influx-auth', 'buffer', 'dropped-schema', 'dropped-buffer')
UNWATCHED_S = 600.0                              # a threshold carried over a restart and not judged since


def _severity(s: Any) -> Optional[str]:
    s = str(s or '').lower()
    if s in ('error', 'danger', 'critical', 'alarm'):
        return 'error'
    return 'warn' if s in ('warn', 'warning') else None


def _kind(key: str, severity: str, transition: bool, episode: Optional[str]) -> str:
    if key == _STANDS:
        return 'standing'
    if episode:
        return 'episode'
    if key.startswith(_EDGE):
        # a lease that was given up is said once, as an error: no recovery can follow
        return 'latched' if key.startswith('lease:') and severity == 'error' else 'edge'
    if transition or key.startswith(_ONCE):
        return 'event'
    return 'repeat' if key in _REPEATED or key.startswith(('lat:', 'archive:')) else 'latched'


def about(key: str, device: Optional[str] = None) -> Optional[Dict[str, str]]:
    """What an alarm is about, for the page that shows it: ``{type, id}``, None when it names nothing.
    Ids hold no ':' (the validators of devices, rules, virtual meters), so the key can be cut there."""
    head, _, rest = key.partition(':')
    first = rest.split(':', 1)[0]
    if head == 'bridge' and rest.count(':') >= 2:
        return {'type': 'bridge', 'id': rest.rsplit(':', 2)[0]}
    if key.startswith('role:sequence:'):
        return {'type': 'sequence', 'id': rest.partition(':')[2]}
    kind = {'rule': 'rule', 'rule-fail': 'rule', 'sequence': 'sequence', 'vmeter': 'virtual_meter'}.get(head)
    if kind and first:
        return {'type': kind, 'id': first}
    if head in ('rules', 'drm'):
        return {'type': head, 'id': ''}
    if not device and head in ('dev', 'lat', 'thr', 'lease', 'alarm'):
        device = first
    if not device and key.startswith('pq_'):
        device = key[3:]
    if device:
        return {'type': 'device', 'id': device}
    if head == 'mqtt':
        return {'type': 'settings', 'id': 'mqtt'}
    if head in ('influx', 'influx-auth', 'buffer', 'dropped-schema', 'dropped-buffer', 'archive'):
        return {'type': 'settings', 'id': 'influxdb'}
    if head in ('config', 'config-downgrade', 'config-storage'):
        return {'type': 'status', 'id': 'gateway'}
    return None


class AlarmList:
    def __init__(self, path=None, clock: Callable[[], float] = time.time,
                 mono: Callable[[], float] = time.monotonic):
        self.path = Path(path) if path else None
        self._clock, self._mono = clock, mono
        self._lock, self._io = threading.RLock(), threading.Lock()
        self._dirty, self._rev = False, 0              # rev: grows when something new has to be seen
        self._open: Dict[str, Dict[str, Any]] = {}     # key -> entry
        self._history: List[Dict[str, Any]] = []       # newest last
        self._beat: Dict[str, float] = {}              # key -> monotonic of the last repeat
        self._failed = False
        self._load()

    # ── storage ───────────────────────────────────────────────────────────
    def _load(self) -> None:
        if self.path is None:
            return
        try:
            doc = json.loads(self.path.read_text(encoding='utf-8'))
            entries = [e for e in doc.get('open') or [] if isinstance(e, dict) and e.get('key') and e.get('id')]
            self._history = [e for e in doc.get('history') or [] if isinstance(e, dict)][-MAX_HISTORY:]
        except FileNotFoundError:
            return
        except (OSError, ValueError, AttributeError) as e:
            logger.warning('alarm list: %s could not be read (%s); starting empty', self.path, e)
            return
        now = self._mono()
        for e in entries[-MAX_ACTIVE:]:
            self._open[e['key']] = e
            self._beat[e['key']] = now
            self._rev = max(self._rev, int(e.get('rev') or 0))
            if not e.get('cleared'):
                e['carried'] = True                    # who watched it is gone: see sweep
                if e['key'].startswith('lease:') and e.get('kind') == 'edge':
                    # leases do not outlive the process; one still failing is raised again
                    e['cleared'], e['cleared_by'] = round(self._clock(), 1), 'the gateway restarted'

    def flush(self) -> None:
        """Write what changed. Never under the list's lock."""
        if self.path is None:
            return
        with self._io:
            with self._lock:
                if not self._dirty:
                    return
                self._dirty = False
                text = json.dumps({'open': list(self._open.values()), 'history': self._history}, ensure_ascii=False)
            self._write(text)

    def _write(self, text: str) -> None:
        tmp = self.path.with_name(self.path.name + '.tmp')
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            self._failed = False
        except OSError as e:
            if not self._failed:
                logger.error('alarm list: %s cannot be written (%s); it is only in memory', self.path, e)
            self._failed = self._dirty = True          # tried again at the next flush

    # ── what happens ──────────────────────────────────────────────────────
    def note(self, severity: str, key: str, source: str, message: str, *, transition: bool = False,
             context: Optional[dict] = None, episode: Optional[str] = None, resolves: bool = False) -> None:
        sev, now = _severity(severity), round(self._clock(), 1)
        with self._lock:
            cur = self._open.get(key)
            if sev is None or resolves:
                if cur is not None and not cur.get('cleared'):
                    self._clear(cur, message, now)
                return
            self._beat[key] = self._mono()
            kind = _kind(key, sev, transition, episode)
            ctx = {k: v for k, v in (context or {}).items() if v is not None}
            if cur is not None and not cur.get('cleared') and kind != 'event':
                worse = _RANK[sev] > _RANK.get(cur['severity'], 0) or kind == 'standing' and message != cur['message']
                cur.update(last=now, message=message, severity=sev, episode=episode, context=ctx, kind=kind,
                           carried=False)
                if worse:
                    cur.update(ack=None, rev=self._next())
                self._dirty = True
                return
            if cur is None:
                while len(self._open) >= MAX_ACTIVE:
                    self._retire(min(self._open.values(),
                                     key=lambda e: (not e.get('cleared'), e.get('last') or 0)), now)
                cur = self._open[key] = {'id': secrets.token_hex(5), 'key': key, 'first': now, 'count': 0}
            cur.update(rev=self._next(), carried=False, kind=kind, severity=sev, source=source, message=message, episode=episode, context=ctx,
                       raised=now, last=now, count=cur['count'] + 1, cleared=now if kind == 'event' else None,
                       cleared_by='', ack=None)
            self._dirty = True

    def over(self, key: str, why: str) -> None:
        """Whoever raised it says that it is over (no alert goes out for it)."""
        with self._lock:
            cur = self._open.get(key)
            if cur is not None and not cur.get('cleared'):
                self._clear(cur, why, round(self._clock(), 1))

    def _next(self) -> int:
        self._rev += 1
        return self._rev

    def _clear(self, e: Dict[str, Any], why: str, now: float) -> None:
        e['cleared'], e['cleared_by'], self._dirty = now, why, True
        if e.get('ack'):
            self._retire(e, now)

    def _retire(self, e: Dict[str, Any], now: float) -> None:
        self._dirty = True
        self._open.pop(e['key'], None)
        self._beat.pop(e['key'], None)
        self._history.append({**e, 'closed': now})
        del self._history[:-MAX_HISTORY]

    def acknowledge(self, ids: Iterable[str], by: str, note: str = '', rev: Optional[int] = None) -> List[str]:
        """The ids that were waiting and are now seen; one already seen stays with who saw it first.
        ``rev`` is that of the view it was seen in: what was raised again or got worse since is
        not acknowledged by it."""
        want, now, done = set(ids), round(self._clock(), 1), []
        with self._lock:
            for e in list(self._open.values()):
                if e['id'] in want and not e.get('ack') and (rev is None or (e.get('rev') or 0) <= rev):
                    e['ack'], self._dirty = {'ts': now, 'by': by, 'note': note}, True
                    done.append(e['id'])
                    if e.get('kind') == 'latched' and not e.get('cleared'):
                        e['cleared'], e['cleared_by'] = now, 'acknowledged'
                    if e.get('cleared'):
                        self._retire(e, now)
        return done

    def sweep(self, probe: Optional[Callable[[dict], tuple]] = None,
              held: Optional[Callable[[dict], Optional[bool]]] = None,
              edges: Optional[Dict[str, str]] = None,
              forget: Optional[Callable[[dict], None]] = None) -> None:
        """Clear what nobody will clear: ``probe`` / ``held`` are those of the Klopot episodes
        (episode_probes), ``edges`` the band of every threshold that is watched ({}: none is).
        ``forget`` tells the tracker of an episode that ended because nobody looks any more (switched
        off, removed), so that it is raised again if somebody looks again."""
        with self._lock:
            todo = [dict(e) for e in self._open.values() if not e.get('cleared')]
        over: List[tuple] = []
        for e in todo:
            if e['kind'] == 'repeat':
                if self._mono() - self._beat.get(e['key'], 0.0) >= QUIET_S:
                    over.append((e, 'not repeated since', False))
            elif e['kind'] == 'edge':
                if edges is None or not e['key'].startswith('thr:'):
                    continue
                if e['key'] not in edges:
                    # after a restart its device may not have been read yet
                    if not e.get('carried') or not edges or \
                            self._mono() - self._beat.get(e['key'], 0.0) >= UNWATCHED_S:
                        over.append((e, 'no longer watched', False))
                elif e.get('carried') and edges[e['key']] == 'normal':
                    over.append((e, 'back to normal', False))
            elif e['kind'] == 'episode' and probe is not None:
                try:
                    verdict, why = probe(e)
                    if verdict == 'good' and held is not None:
                        h = held(e)                        # None: it cannot say; one of an earlier run is not its own
                        if h or (h is None and not e.get('carried')):
                            verdict = 'keep'               # its tracker will say when it is over
                except Exception:  # noqa: BLE001 — unreadable is unknown, not over
                    continue
                if verdict != 'keep':
                    over.append((e, why, verdict != 'good'))
        if not over:
            return
        dropped = []
        with self._lock:
            now = round(self._clock(), 1)
            for e, why, unwatched in over:
                cur = self._open.get(e['key'])
                # raised again, or repeated, while it was looked at: that wins
                if cur is None or cur['id'] != e['id'] or cur.get('cleared') or cur['last'] != e['last']:
                    continue
                self._clear(cur, why, now)
                if unwatched:
                    dropped.append(e)
        for e in dropped if forget is not None else ():
            forget(e)

    # ── reading ───────────────────────────────────────────────────────────
    def counts(self) -> Dict[str, Any]:
        with self._lock:
            es = list(self._open.values())
        active, unseen = [e for e in es if not e.get('cleared')], [e for e in es if not e.get('ack')]
        worst = max((_RANK[e['severity']] for e in {**{e['id']: e for e in active},
                                                    **{e['id']: e for e in unseen}}.values()), default=0)
        return {'active': len(active), 'unacknowledged': len(unseen),
                'worst': {0: None, 1: 'warn', 2: 'error'}[worst]}

    def view(self, history: int = 100) -> Dict[str, Any]:
        """Unseen first, then what is still true, the worst and the newest on top."""
        def out(e):
            return {k: e.get(k) for k in ('id', 'key', 'severity', 'source', 'message', 'first', 'raised', 'last',
                                          'count', 'cleared', 'cleared_by', 'ack', 'closed')
                    } | {'device': (e.get('context') or {}).get('device_id'), 'event': e.get('kind') == 'event',
                         'about': about(str(e.get('key') or ''), (e.get('context') or {}).get('device_id'))}
        with self._lock:
            es, past = [out(e) for e in self._open.values()], [out(e) for e in self._history[-history:]] if history else []
            rev = self._rev
        es.sort(key=lambda e: (bool(e['ack']), bool(e['cleared']), -_RANK[e['severity']], -(e['raised'] or 0)))
        return {'alarms': es, 'history': past[::-1], 'counts': self.counts(), 'rev': rev}
