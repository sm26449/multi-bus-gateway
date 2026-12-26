# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Paired alerts as Klopot episodes (ADR-0053): the episode key, the durable ledger that is the
outbox of every keyed post, and the one thread that sends it.

* **Key** ``mbg:<scope>:<episode>`` — ``scope`` is the gateway id, else this install's instance
  id (kept in the ledger file); never the hostname (a container id, new at every deploy).
* **Ledger** — per episode: its key, type, ``resolved_type``, the run (``boot``) that last fired
  it, ``state`` (``open`` until a recovery is noted) and an ordered list of ops (``open`` /
  ``resolve``) still to send. Written only when an op is added or removed; attempts and retry
  times live in memory, so after a restart every op is due at once.
* **Sender** — one thread. A key's next op goes only after the previous one succeeded or was
  given up, so a late recovery can never close a newer outage. Every op is retried (a keyed
  opening is safe to retry: Klopot answers ``repeat`` if it already has it). A transport error
  pauses the whole sender with one probe per step; an HTTP error backs off that op alone.
* **Repeat** — Klopot decides again about an episode nobody was told of only when the opening is
  repeated. An opening it answered with ``suppressed`` or ``failed`` marks the episode
  ``muted``; while it is open and muted its opening is sent again every ``REPEAT_S``, one post
  per step, after everything that is due. The first answer that says otherwise (sent, partial,
  or pending: on its way) ends it: an episode somebody was told of is never repeated.
"""
from __future__ import annotations

import atexit
import copy
import hashlib
import json
import logging
import os
import re
import secrets
import tempfile
import time
import weakref
from pathlib import Path
# bound at import: tests patch ``threading.Thread`` to run unkeyed posts inline
from threading import Event, Lock, RLock, Thread
from typing import Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

FILE_NAME = "alertd_episodes.json"
MAX_KEY_LEN = 128                 # Klopot: idempotency_key 1–128 of [A-Za-z0-9._:@/-]
MAX_OPEN = 2000
_VALID = re.compile(r"^[A-Za-z0-9._:@/-]+$")
_BAD = re.compile(r"[^A-Za-z0-9._:@/-]")
_FAMILY = {"dev": "device", "sink": "sink", "alarm": "alarm", "bridge": "bridge",
           "vmeter": "vmeter", "rules": "rules"}
PERMANENT = (400, 403, 404, 422)  # retrying cannot help
OP_BACKOFF_S, OP_BACKOFF_MAX_S = 5.0, 600.0
PAUSE_S, PAUSE_MAX_S = 5.0, 300.0
# an episode Klopot holds but has told nobody about (snooze, quiet hours, a throttle, every
# channel failed) is said again this often until it is announced (KLOPOT-EP-9)
REPEAT_S = 900.0
UNANNOUNCED = ("suppressed", "failed")


def episode_key(scope: str, episode: str) -> str:
    """``mbg:<scope>:<episode>``; a key Klopot would refuse (a character outside its set, or
    longer than 128) becomes a cut, sanitised key ending ``-h<sha1 of the whole raw key>``."""
    raw = f"mbg:{scope}:{episode}"
    if _VALID.fullmatch(raw) and len(raw) <= MAX_KEY_LEN:
        return raw
    tail = "-h" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]
    return _BAD.sub("_", raw)[:MAX_KEY_LEN - len(tail)] + tail


def family_of(episode) -> Optional[str]:
    """``device`` / ``sink`` / ``alarm`` / ``bridge`` / ``vmeter`` / ``rules``, or None."""
    return _FAMILY.get(str(episode or "").split(":", 1)[0])


class EpisodeLedger:
    """What MBG has open in Klopot and what it still has to tell it. Thread-safe."""

    def __init__(self, path=None, boot: Optional[str] = None, max_open: int = MAX_OPEN,
                 on_warn: Optional[Callable[[str], None]] = None, clock=time.time):
        self.path = Path(path) if path else None
        self.boot = boot or secrets.token_hex(4)
        self.max_open = max_open
        self._on_warn = on_warn
        self._clock = clock
        self._lock = RLock()
        self._eps: Dict[str, dict] = {}
        self._seq = 0
        self._write_failed = False
        self.instance_id = ""
        self._load()
        if not self.instance_id:
            self.instance_id = "i-" + secrets.token_hex(4)

    # ── persistence ───────────────────────────────────────────────────────
    def _warn(self, msg: str) -> None:
        logger.warning(msg)
        if self._on_warn:
            try:
                self._on_warn(msg)
            except Exception:  # noqa: BLE001 — a warning must not break the ledger
                pass

    def _load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8"))
            eps = doc.get("episodes") or {}
            if not isinstance(eps, dict):
                raise ValueError("episodes is not a mapping")
            self.instance_id = str(doc.get("instance_id") or "")
            for key, e in eps.items():
                e = dict(e)
                e["key"] = key
                ops = []
                for op in e.get("ops") or []:
                    self._seq += 1
                    # an op tried before the restart may have reached Klopot: it counts as sent
                    ops.append({"id": self._seq, "kind": op["kind"], "context": op.get("context") or {},
                                "attempts": 1 if op.get("sent") else 0, "next_try": 0.0})
                e["ops"] = ops
                self._eps[key] = e
        except Exception as ex:  # noqa: BLE001 — a corrupt file must not stop alerting
            self._eps = {}
            self._warn(f"{self.path.name} unreadable ({ex}); Klopot episodes opened before "
                       f"this start are no longer tracked — close them by hand in Klopot")

    def _persist(self) -> None:
        if self.path is None:
            return
        doc = {"version": 1, "instance_id": self.instance_id, "episodes": {
            k: {**{f: v for f, v in e.items() if f not in ("key", "ops")},
                "ops": [{"kind": op["kind"], "context": op["context"],
                         **({"sent": True} if op["attempts"] else {})} for op in e["ops"]]}
            for k, e in self._eps.items()}}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=self.path.name + ".", suffix=".tmp", dir=self.path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(doc, f, ensure_ascii=False, sort_keys=True)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self.path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            self._write_failed = False
        except Exception as ex:  # noqa: BLE001 — degrade to memory, never block a post
            if not self._write_failed:
                self._write_failed = True
                self._warn(f"{self.path} not writable ({ex}): Klopot episodes are kept in memory "
                           f"only and will not survive a restart")

    # ── what the emitters note ────────────────────────────────────────────
    def _new_op(self, kind: str, context: dict) -> dict:
        self._seq += 1
        return {"id": self._seq, "kind": kind, "context": dict(context), "attempts": 0, "next_try": 0.0}

    def key_for(self, episode: str) -> Optional[str]:
        """The stored key of an open (else of a still-pending) episode by name."""
        with self._lock:
            pending = None
            for k, e in self._eps.items():
                if e.get("episode") == episode:
                    if e.get("state") == "open":
                        return k
                    pending = pending or k
            return pending

    def note_open(self, key: str, *, episode: str, type: str, resolved_type: Optional[str],  # noqa: A002
                  context: dict) -> str:
        """``new`` (an ``open`` op queued), ``owned`` (already open: nothing to send; this run
        now owns it) or ``refused`` (the ledger is full)."""
        with self._lock:
            e = self._eps.get(key)
            if e is not None and e.get("state") == "open":
                e["boot"] = self.boot
                return "owned"
            n_open = sum(1 for x in self._eps.values() if x.get("state") == "open")
            if n_open >= self.max_open:
                self._warn(f"episode not opened in Klopot: ledger full ({n_open} open) — {episode}")
                return "refused"
            if e is None:
                e = self._eps[key] = {"key": key, "ops": []}
            e.update({"episode": episode, "family": family_of(episode), "type": type,
                      "resolved_type": resolved_type, "opened_ts": round(self._clock(), 1),
                      "boot": self.boot, "state": "open", "context": dict(context)})
            e["ops"].append(self._new_op("open", context))
            self._persist()
            return "new"

    def note_resolve(self, key: str, context: dict, *, only_if_carried: bool = False) -> bool:
        """Close an open episode. False when it is not open (nothing opened, or already
        closed) or, with ``only_if_carried``, when this run fired it again meanwhile."""
        with self._lock:
            e = self._eps.get(key)
            if e is None or e.get("state") != "open":
                return False
            if only_if_carried and e.get("boot") == self.boot:
                return False
            e["state"] = "closed"
            e.pop("muted", None)
            last = e["ops"][-1] if e["ops"] else None
            if last is not None and last["kind"] == "open" and last["attempts"] == 0:
                e["ops"].pop()                         # never sent: nothing to open or close
            else:
                e["ops"].append(self._new_op("resolve", context))
            if not e["ops"]:
                del self._eps[key]
            self._persist()
            return True

    # ── queries ───────────────────────────────────────────────────────────
    def is_open(self, key: str) -> bool:
        with self._lock:
            e = self._eps.get(key)
            return bool(e and e.get("state") == "open")

    def is_carried(self, key: str) -> bool:
        with self._lock:
            e = self._eps.get(key)
            return bool(e and e.get("boot") != self.boot)

    def entry(self, key: str) -> Optional[dict]:
        with self._lock:
            e = self._eps.get(key)
            return copy.deepcopy(e) if e is not None else None

    def entries(self) -> List[dict]:
        with self._lock:
            return [copy.deepcopy(e) for e in self._eps.values()]

    def counts(self) -> dict:
        with self._lock:
            return {"open": sum(1 for e in self._eps.values() if e.get("state") == "open"),
                    "pending_resolve": sum(1 for e in self._eps.values()
                                           if any(op["kind"] == "resolve" for op in e["ops"]))}

    # ── what the sender uses ──────────────────────────────────────────────
    def heads(self) -> List[tuple]:
        """The first op of every episode that has one: ``(entry copy, op copy)``."""
        with self._lock:
            return [(copy.deepcopy({k: v for k, v in e.items() if k != "ops"}), dict(e["ops"][0]))
                    for e in self._eps.values() if e["ops"]]

    def begin(self, key: str, op_id: int) -> bool:
        """Mark an attempt; False if the op is no longer the episode's head."""
        with self._lock:
            e = self._eps.get(key)
            if not e or not e["ops"] or e["ops"][0]["id"] != op_id:
                return False
            e["ops"][0]["attempts"] += 1
            if e["ops"][0]["attempts"] == 1:
                self._persist()                    # once per op: it may now reach Klopot
            return True

    def op_done(self, key: str, op_id: int, outcome: str = "ok", muted: bool = False) -> None:
        """The op succeeded or was given up: the next one may go. ``muted``: it opened the
        episode in Klopot, but nobody was told."""
        with self._lock:
            e = self._eps.get(key)
            if not e:
                return
            e["ops"] = [op for op in e["ops"] if op["id"] != op_id]
            if muted and not e["ops"] and e.get("state") == "open":
                e["muted"] = True
            if not e["ops"] and e.get("state") != "open":
                del self._eps[key]
            self._persist()

    def op_retry(self, key: str, op_id: int, at: float) -> None:
        with self._lock:
            e = self._eps.get(key)
            for op in (e or {}).get("ops", []):
                if op["id"] == op_id:
                    op["next_try"] = at

    def retry_now(self) -> None:
        with self._lock:
            for e in self._eps.values():
                for op in e["ops"]:
                    op["next_try"] = 0.0

    def muted(self) -> List[dict]:
        """The open episodes nobody was told of, with nothing else to send."""
        with self._lock:
            return [copy.deepcopy(e) for e in self._eps.values()
                    if e.get("muted") and e.get("state") == "open" and not e["ops"]]

    def announced(self, key: str) -> None:
        """Somebody was told (or Klopot refuses it for good): it is not repeated any more."""
        with self._lock:
            e = self._eps.get(key)
            if e is not None and e.pop("muted", None):
                self._persist()


class EpisodeSender:
    """Sends the ledger's ops to Klopot, one thread, per-episode order (module docstring).
    The thread starts with the first op (``wake``), so an AlertManager that never opens an
    episode costs no thread; ``stop`` is final."""

    _instances: "weakref.WeakSet[EpisodeSender]" = weakref.WeakSet()   # tests stop them all

    def __init__(self, ledger: EpisodeLedger, post: Callable[[dict, dict], dict], clock=time.monotonic,
                 active: Callable[[], bool] = lambda: True,
                 on_result: Optional[Callable[[dict, dict, dict], None]] = None,
                 interval: float = 1.0, may_open: Callable[[], bool] = lambda: True):
        self.ledger = ledger
        self.post = post
        self.clock = clock
        self.active = active
        self.on_result = on_result
        self.interval = interval
        self.may_open = may_open               # alerts are on: a muted opening may be repeated
        self._repeat_at: Dict[str, float] = {}    # muted episode -> when it is said again
        self._step_lock = Lock()
        self._start_lock = Lock()
        self._wake = Event()
        self._stop = Event()
        self._thread: Optional[Thread] = None
        self._pause_until = 0.0
        self._pause_level = 0
        self._stopped = False
        EpisodeSender._instances.add(self)

    # ── one pass ──────────────────────────────────────────────────────────
    def _due(self, now: float) -> List[tuple]:
        due = [(e, op) for e, op in self.ledger.heads() if op["next_try"] <= now]
        # a new outage's first attempt goes before retries; otherwise oldest first
        due.sort(key=lambda eo: (not (eo[1]["kind"] == "open" and eo[1]["attempts"] == 0), eo[1]["id"]))
        return due

    def step(self) -> int:
        """Send what is due now; returns how many posts were made."""
        with self._step_lock:
            try:
                if not self.active():
                    return 0
            except Exception:  # noqa: BLE001
                return 0
            now = self.clock()
            if now < self._pause_until:
                return 0
            probing = self._pause_level > 0
            posted = 0
            for e, op in self._due(now):
                if self._stop.is_set():
                    break                          # stopping: nothing more goes out (or logs)
                if not self.ledger.begin(e["key"], op["id"]):
                    continue
                attempts = op["attempts"] + 1
                try:
                    r = self.post(e, op)
                except Exception as ex:  # noqa: BLE001 — a post never raises upward
                    r = {"ok": False, "status_code": None, "transport": True, "error": str(ex)}
                posted += 1
                if self.on_result:
                    try:
                        self.on_result(e, op, r)
                    except Exception:  # noqa: BLE001
                        pass
                if r.get("ok"):
                    self.ledger.op_done(e["key"], op["id"], "ok",
                                        muted=op["kind"] == "open" and r.get("status") in UNANNOUNCED)
                    self._pause_level, self._pause_until = 0, 0.0
                elif r.get("transport") or r.get("status_code") is None:
                    self._pause(now)
                    break
                elif r.get("status_code") in PERMANENT:
                    logger.warning("Klopot refused %s of %s for good (%s): given up",
                                   op["kind"], e["key"], r.get("error"))
                    self.ledger.op_done(e["key"], op["id"], "gave_up")
                else:
                    self.ledger.op_retry(e["key"], op["id"],
                                         now + min(OP_BACKOFF_S * 2 ** min(attempts - 1, 20), OP_BACKOFF_MAX_S))
                if probing:
                    break
            if not posted:
                posted = self._repeat_one(now)
            return posted

    def _pause(self, now: float) -> None:
        self._pause_level += 1
        self._pause_until = now + min(PAUSE_S * 2 ** min(self._pause_level - 1, 20), PAUSE_MAX_S)

    def _repeat_one(self, now: float) -> int:
        """Say one muted episode again, if one is due (module docstring). The same body as its
        opening: Klopot answers ``repeat`` and lets its gates decide again."""
        muted = {e["key"]: e for e in self.ledger.muted()}
        self._repeat_at = {k: self._repeat_at.get(k, now + REPEAT_S) for k in muted}
        due = [k for k, at in self._repeat_at.items() if at <= now]
        if not due or self._stop.is_set() or not self.may_open():
            return 0
        key = min(due, key=self._repeat_at.__getitem__)
        self._repeat_at[key] = now + REPEAT_S
        entry = muted[key]
        try:
            r = self.post(entry, {"kind": "repeat", "context": entry.get("context") or {}})
        except Exception as ex:  # noqa: BLE001 — a post never raises upward
            r = {"ok": False, "status_code": None, "transport": True, "error": str(ex)}
        if r.get("ok"):
            self._pause_level, self._pause_until = 0, 0.0
            if r.get("status") not in UNANNOUNCED:
                self.ledger.announced(key)
        elif r.get("transport") or r.get("status_code") is None:
            self._pause(now)
        elif r.get("status_code") in PERMANENT:
            logger.warning("Klopot refused the repeat of %s for good (%s): given up", key, r.get("error"))
            self.ledger.announced(key)
        return 1

    def retry_now(self) -> None:
        """Forget every backoff (a new Klopot URL, a test)."""
        with self._step_lock:
            self._pause_until, self._pause_level = 0.0, 0
            self.ledger.retry_now()
        self.wake()

    # ── the thread ────────────────────────────────────────────────────────
    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.step()
            except Exception:  # noqa: BLE001 — the sender must outlive any one failure
                logger.exception("Klopot episode sender step failed")
            self._wake.wait(self.interval)
            self._wake.clear()

    def start(self) -> None:
        with self._start_lock:                 # the first wake may come from several threads
            if self._thread is None and not self._stopped:
                self._stop.clear()
                self._thread = Thread(target=self._run, name="klopot-episodes", daemon=True)
                self._thread.start()

    def wake(self) -> None:
        if self._thread is None:
            self.start()
        self._wake.set()

    def stop(self, timeout: float = 5.0) -> None:
        with self._start_lock:
            self._stopped = True
            self._stop.set()
            self._wake.set()
            t, self._thread = self._thread, None
        if t is not None:
            t.join(timeout)

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @classmethod
    def stop_all(cls, timeout: float = 2.0) -> None:
        """Stop and join every sender (interpreter exit, test teardown): a daemon thread still
        posting — and logging a failed post to stderr — while CPython finalizes can kill the
        process (GATE-FLAKE-1)."""
        for s in list(cls._instances):
            try:
                s.stop(timeout)
            except Exception:  # noqa: BLE001
                pass

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait until nothing is due now (ops waiting for a later retry do not count). True
        when Klopot is not configured: nothing can be sent."""
        deadline = time.monotonic() + timeout
        while True:
            try:
                active = self.active()
            except Exception:  # noqa: BLE001
                active = False
            if not active:
                return True
            if self._thread is None:
                self.step()
            with self._step_lock:
                now = self.clock()
                idle = now < self._pause_until or not self._due(now)
            if idle:
                return True
            if time.monotonic() >= deadline:
                return False
            self.wake()
            time.sleep(0.01)


atexit.register(EpisodeSender.stop_all)
