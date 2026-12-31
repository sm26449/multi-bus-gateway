# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Is there a newer version? Said, never installed (ADR-0081).

Off until somebody switches it on. Then one GET a day for each of our own projects in use, to its
public releases on GitHub. Nothing about this installation goes out: no version, no id, no count.
No internet is not a fault: it is said on the Status page and raises nothing.
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, NamedTuple, Optional, Tuple

from . import why
from .http_safe import NO_REDIRECT_OPENER

logger = logging.getLogger(__name__)

PROJECTS = {'gateway': 'sm26449/multi-bus-gateway', 'nodes': 'sm26449/multi-bus-gateway-esphome'}
HOST = 'api.github.com'
DAY_S, SPREAD_S = 86400.0, 3600.0      # a day, and up to an hour more: not everybody at the same minute
AGAIN_S = 6 * 3600.0                   # after a question nobody answered
TIMEOUT_S = 10.0
_CAP = 4 * 1024 * 1024
_LAST = 30                             # how many releases are looked at
_LOOK_S = 5.0                          # how soon a changed setting is noticed
_STABLE = re.compile(r'v?([0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6})')
_RUNS = re.compile(r'v?([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})(.*)', re.S)
_DATE = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')
_SECURITY = re.compile(r'^[^\w\n]*security[*_]*\s*:', re.I | re.M)      # a line "Security: …" of the notes


class Release(NamedTuple):
    version: str
    date: str
    security_in: str = ''              # the newest release that closes a security problem ('' = none seen)


class BadAnswer(Exception):
    """An answer that is not a list of releases."""


def stable(text: Any) -> str:
    """'v3.106.0' → '3.106.0'; '' for a candidate or anything else."""
    m = _STABLE.fullmatch(text) if isinstance(text, str) else None
    return m.group(1) if m else ''


def newer(latest: str, running: str) -> bool:
    """Whether a stable version comes after the one that runs (3.107.0 after 3.107.0-rc1 too)."""
    a, b = _RUNS.fullmatch(latest), _RUNS.fullmatch(running)
    if not a or not b:
        return False
    return ([int(x) for x in a.groups()[:3]], not a.group(4)) > ([int(x) for x in b.groups()[:3]], not b.group(4))


def page_of(project: str, version: str) -> str:
    return f'https://github.com/{PROJECTS[project]}/releases/tag/v{version}'


def ask(project: str, opener: Any = NO_REDIRECT_OPENER) -> Optional[Release]:
    """The latest stable release; None = the project has none yet. One question for the last releases and
    not for the last one alone: a security release followed by an ordinary one still matters to who has neither."""
    req = urllib.request.Request(f'https://{HOST}/repos/{PROJECTS[project]}/releases?per_page={_LAST}', headers={
        'User-Agent': 'multi-bus-gateway', 'Accept': 'application/vnd.github+json'})
    with opener.open(req, timeout=TIMEOUT_S) as r:
        got = json.loads(r.read(_CAP))
    if not isinstance(got, list) or any(not isinstance(x, dict) or 'tag_name' not in x for x in got):
        raise BadAnswer
    latest, date, security_in = '', '', ''
    for x in got:
        version = stable(x['tag_name'])
        if not version or x.get('prerelease') or x.get('draft'):
            continue
        if not latest or newer(version, latest):
            latest, date = version, str(x.get('published_at') or '')[:10]
        if _SECURITY.search(str(x.get('body') or '')) and (not security_in or newer(version, security_in)):
            security_in = version
    return Release(latest, date if _DATE.fullmatch(date) else '', security_in) if latest else None


def said(e: Exception) -> why.Reason:
    """Why there is no answer, always in words of ours: what came back is nobody's text to show."""
    if isinstance(e, BadAnswer):
        return why.reason('no_values', where=HOST)
    r = why.said(e, HOST)
    return r if r.code else why.reason('not_json' if isinstance(e, ValueError) else 'connect_failed', where=HOST)


class UpdateWatch:
    """Asks once a day and remembers, on disk too: a restart asks nothing again.

    ``on`` and ``projects`` are read before every step, so a setting changed in the
    interface, or by an import, needs no restart."""

    def __init__(self, on: Callable[[], bool], projects: Callable[[], Iterable[str]], running: str, path: Path, *,
                 ask: Callable[[str], Optional[Release]] = ask, now: Callable[[], float] = time.time,
                 spread: Callable[[], float] = lambda: random.uniform(0, SPREAD_S)):
        self._on, self._projects, self.running, self._path = on, projects, running, Path(path)
        self._ask, self._now, self._spread = ask, now, spread
        self._lock, self._disk = threading.Lock(), threading.Lock()
        self._stop, self._wake = threading.Event(), threading.Event()
        self._thread: Optional[threading.Thread] = None
        # {project: {asked, next, version, date, security_in, hidden, failed}}
        self._known: Dict[str, Dict[str, Any]] = self._load()

    # ── the file ──────────────────────────────────────────────────────────
    def _load(self) -> Dict[str, Dict[str, Any]]:
        try:
            got = json.loads(self._path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}
        out: Dict[str, Dict[str, Any]] = {}
        for project in PROJECTS:
            row = got.get(project) if isinstance(got, dict) else None
            if not isinstance(row, dict):
                continue
            times = {k: float(row[k]) for k in ('asked', 'next')
                     if isinstance(row.get(k), (int, float)) and not isinstance(row[k], bool) and 0 <= row[k] < 1e11}
            date = row.get('date')
            out[project] = {**times, 'version': stable(row.get('version')), 'security_in': stable(row.get('security_in')),
                            'date': date if isinstance(date, str) and _DATE.fullmatch(date) else '',
                            'hidden': stable(row.get('hidden')), 'failed': self._reason(row.get('failed'))}
        return out

    @staticmethod
    def _reason(wire: Any) -> Optional[why.Reason]:
        """A kept reason, as it was said; anything else is none."""
        try:
            status = int(wire.get('status') or 0)
            return why.reason(wire['code'], where=HOST, **({'status': status} if status else {}))
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            return None

    def _save(self) -> None:
        """Written outside the lock that ``status`` takes: a slow disk holds up nobody's page."""
        tmp = self._path.with_name(self._path.name + '.tmp')
        with self._disk:
            with self._lock:
                text = json.dumps({p: {**row, 'failed': why.wire(row.get('failed'))} for p, row in self._known.items()}, indent=1)
            try:
                tmp.write_text(text, encoding='utf-8')
                os.replace(tmp, self._path)
            except OSError as e:                  # it is asked again after a restart, nothing worse
                logger.warning("new versions: %s cannot be written: %s", self._path.name, e)

    # ── the thread ────────────────────────────────────────────────────────
    def start(self) -> None:
        if self._thread is None:
            self._stop = threading.Event()        # one each: a thread still waiting for an answer ends with its own
            self._thread = threading.Thread(target=self._run, args=(self._stop,), name='update-watch', daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        t, self._thread = self._thread, None
        if t is not None:
            t.join(timeout=1.0)

    def wake(self) -> None:
        """The setting changed: look now."""
        self._wake.set()

    def _run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            self.step(stop)
            self._wake.wait(_LOOK_S)
            self._wake.clear()

    def _wanted(self) -> Tuple[bool, List[str]]:
        try:
            return bool(self._on()), [p for p in self._projects() if p in PROJECTS]
        except Exception:  # noqa: BLE001 — a config being replaced: looked at again at the next step
            return False, []

    def step(self, stop: Optional[threading.Event] = None) -> None:
        """Ask for each project whose day has passed."""
        on, projects = self._wanted()
        for project in projects if on else []:
            if stop is not None and stop.is_set():
                return
            with self._lock:
                row, now = self._known.setdefault(project, {}), self._now()
                # a clock that was wrong and was set back must not silence it for years
                if row.get('asked', 0.0) <= now < min(row.get('next', 0.0), row.get('asked', 0.0) + DAY_S + SPREAD_S):
                    continue
            found, bad = None, None
            try:
                found = self._ask(project)
            except Exception as e:  # noqa: BLE001 — no internet, a proxy's page, a refusal: said, not raised
                bad = said(e)
            with self._lock:
                if stop is not None and stop.is_set():
                    return
                now = self._now()
                row.update(asked=now, next=now + (AGAIN_S if bad else DAY_S + self._spread()))
                if bad is None:
                    row.update((found or Release('', ''))._asdict())
                elif not row.get('failed'):
                    logger.info("new versions: %s", bad)
                row['failed'] = bad
            self._save()

    # ── what is said ──────────────────────────────────────────────────────
    def hide(self, project: str, version: str) -> bool:
        """"Not now": this version is not said again, the next one is. False = it is not the one known."""
        with self._lock:
            row = self._known.get(project)
            if not row or not version or row.get('version') != version:
                return False
            row['hidden'] = version
        self._save()
        return True

    def status(self) -> Dict[str, Any]:
        """``{on, projects: {gateway: {running, latest, date, url, security_in, security, new, hidden, asked_at, error, why}}}``.
        ``new`` and ``security`` are absent for a project whose running version the gateway does not know (the ESP nodes service)."""
        on, projects = self._wanted()
        out: Dict[str, Any] = {'on': on, 'projects': {}}
        if not on:
            return out
        with self._lock:
            for project in projects:
                row = self._known.get(project, {})
                view: Dict[str, Any] = {'running': self.running} if project == 'gateway' else {}
                if row.get('asked') is not None:
                    view['asked_at'] = round(row['asked'])
                version = row.get('version')
                if version:
                    security_in = row.get('security_in') or ''
                    view.update(latest=version, date=row.get('date') or '', url=page_of(project, version),
                                security_in=security_in, hidden=row.get('hidden') == version)
                    if project == 'gateway':
                        view.update(new=newer(version, self.running), security=newer(security_in, self.running))
                bad = row.get('failed')
                if bad is not None:
                    view['error'], view['why'] = str(bad), why.wire(bad)
                out['projects'][project] = view
        return out
