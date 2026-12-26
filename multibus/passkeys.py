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
"""Passkeys (WebAuthn) — password-less login for the UI.

A passkey is registered by a logged-in user (or by the implicit admin while
auth is still off — enroll first, enable login after) and is bound to the
RP ID it was created under. Browsers only run WebAuthn in a SECURE CONTEXT
and refuse raw-IP RP IDs, so on the LAN this means ``localhost`` on the box
itself, or a real hostname (e.g. ``gateway.lan``) served over HTTPS.

Credentials live in ``config/passkeys.json``; challenges are one-shot,
server-side and short-lived. Verification (signature, origin, RP ID hash,
sign count) is py_webauthn's.
"""
from __future__ import annotations

import base64
import ipaddress
import json
import logging
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

from multibus.core import write_gate

logger = logging.getLogger(__name__)

_CHALLENGE_TTL_S = 120


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _from_b64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def rp_id_for_host(host: str) -> Optional[str]:
    """The WebAuthn RP ID for a request host — or None when passkeys cannot
    work there (raw IPs are rejected by browsers; only hostnames qualify)."""
    host = (host or "").strip().lower()
    if not host:
        return None
    if host == "localhost":
        return "localhost"
    try:
        ipaddress.ip_address(host)
        return None                      # an IP address is not a valid RP ID
    except ValueError:
        return host


class ChallengeCache:
    """One-shot, expiring challenges keyed by an opaque state token."""

    def __init__(self, ttl_s: int = _CHALLENGE_TTL_S):
        self.ttl = ttl_s
        self._lock = threading.Lock()
        self._pending: Dict[str, Dict] = {}

    def put(self, **meta) -> str:
        state = secrets.token_urlsafe(24)
        with self._lock:
            now = time.time()
            self._pending = {k: v for k, v in self._pending.items()
                             if v["ts"] + self.ttl > now}       # prune expired
            # flood guard: evict the OLDEST entries, not all — a burst must not
            # invalidate a legitimate ceremony that is mid-flight
            while len(self._pending) >= 64:
                oldest = min(self._pending, key=lambda k: self._pending[k]["ts"])
                self._pending.pop(oldest, None)
            self._pending[state] = {**meta, "ts": now}
        return state

    def take(self, state: str) -> Optional[Dict]:
        """Consume a pending challenge (single use)."""
        with self._lock:
            meta = self._pending.pop(state or "", None)
        if meta and meta["ts"] + self.ttl > time.time():
            return meta
        return None


MAX_REVOKED = 1000


def restored_registry(live_raw: Optional[bytes], bundle_raw: bytes) -> bytes:
    """``passkeys.json`` of a snapshot, without the credentials revoked since it was taken
    (SNAP-PASSKEY-1): a restore brings settings back, not a key someone threw away."""
    def read(raw):
        try:
            doc = json.loads(raw or b"{}")
        except ValueError:
            return {}
        return doc if isinstance(doc, dict) else {}
    old, new = read(live_raw), read(bundle_raw)
    revoked = list(dict.fromkeys([str(x) for d in (new, old) for x in d.get("revoked") or []]))
    # what is enrolled now was enrolled again after any older revocation
    held = {c.get("id") for c in old.get("credentials") or [] if isinstance(c, dict)}
    revoked = [x for x in revoked if x not in held][-MAX_REVOKED:]
    creds = [c for c in new.get("credentials") or [] if isinstance(c, dict) and c.get("id") not in revoked]
    new.pop("revoked", None)
    return json.dumps({**new, "credentials": creds, **({"revoked": revoked} if revoked else {})}, indent=1).encode()


class PasskeyStore:
    """Registered credentials, persisted as JSON next to config.yaml."""

    def __init__(self, path: str = "config/passkeys.json"):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._creds: List[Dict] = []
        self._revoked: List[str] = []      # ids removed on purpose: no restore brings one back
        self._load()

    def _load(self) -> None:
        try:
            if self.path.exists():
                try:
                    os.chmod(self.path, 0o600)   # tighten a pre-0600 file
                except OSError:
                    pass
                doc = json.loads(self.path.read_text())
                self._creds = doc.get("credentials", [])
                self._revoked = [str(x) for x in doc.get("revoked") or []]
        except Exception:  # noqa: BLE001 — a corrupt store must not block boot
            logger.exception("passkey store unreadable — starting empty")
            self._creds, self._revoked = [], []

    def reload(self) -> None:
        """Re-read the registry from disk. A snapshot restore rewrites
        passkeys.json behind the live process; without a reload the store
        keeps serving the pre-restore credentials AND the next ``_save()``
        (any login's sign-count update) would overwrite the restored file
        with the stale list."""
        with self._lock:
            self._creds, self._revoked = [], []
            self._load()

    def _save(self, creds: Optional[List[Dict]] = None, revoked: Optional[List[str]] = None) -> None:
        """Write ``creds`` (default: the ones in memory). Callers changing the list write
        the new one first and keep it only when written: a restore running refuses the
        write (ConfigSaveBlocked, 409 — A5-08b) and memory stays as the file is."""
        creds = self._creds if creds is None else creds
        revoked = self._revoked if revoked is None else revoked
        doc = {"credentials": creds, **({"revoked": revoked} if revoked else {})}
        tmp = self.path.with_suffix(".json.tmp")
        with write_gate.writing(self.path):
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # WebAuthn credential metadata is identity material — 0600 from the
            # start (os.open with the mode avoids the open→chmod race).
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(doc, f, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)

    # ── CRUD ─────────────────────────────────────────────────────────────────

    def add(self, *, cred_id: bytes, public_key: bytes, sign_count: int,
            user: str, role: str, rp_id: str, label: str = "") -> Dict:
        entry = {"id": _b64u(cred_id), "public_key": _b64u(public_key),
                 "sign_count": int(sign_count), "user": user, "role": role,
                 "rp_id": rp_id, "label": label[:60] or "passkey",
                 "created": round(time.time(), 3)}
        with self._lock:
            owner = next((c for c in self._creds if c["id"] == entry["id"]), None)
            if owner is not None and owner.get("user") != user:
                # an authenticator re-registering its credential id under
                # another account would replace (destroy) the owner's passkey
                # (F-17, 3.83.0)
                raise ValueError("this passkey is already registered to another account")
            new = [c for c in self._creds if c["id"] != entry["id"]] + [entry]
            revoked = [x for x in self._revoked if x != entry["id"]]     # enrolled again, on purpose
            self._save(new, revoked)
            self._creds, self._revoked = new, revoked
        return entry

    def list(self, *, user: Optional[str] = None) -> List[Dict]:
        with self._lock:
            out = [dict(c) for c in self._creds
                   if user is None or c["user"] == user]
        for c in out:
            c.pop("public_key", None)    # UI never needs the key material
        return out

    def find(self, cred_id_b64u: str) -> Optional[Dict]:
        with self._lock:
            return next((dict(c) for c in self._creds
                         if c["id"] == cred_id_b64u), None)

    def for_rp(self, rp_id: str) -> List[Dict]:
        with self._lock:
            return [dict(c) for c in self._creds if c["rp_id"] == rp_id]

    def update_sign_count(self, cred_id_b64u: str, new_count: int) -> None:
        with self._lock:
            if not any(c["id"] == cred_id_b64u for c in self._creds):
                return
            new = [{**c, "sign_count": int(new_count)} if c["id"] == cred_id_b64u else c
                   for c in self._creds]
            self._save(new)
            self._creds = new

    def delete(self, cred_id_b64u: str, *, user: Optional[str] = None, revoke: bool = True) -> bool:
        """Remove a credential; when ``user`` is given, only that user's own. ``revoke``: a
        snapshot taken before does not bring it back."""
        with self._lock:
            keep = [c for c in self._creds
                    if not (c["id"] == cred_id_b64u
                            and (user is None or c["user"] == user))]
            if len(keep) == len(self._creds):
                return False
            revoked = self._revoked if not revoke else (
                [*(x for x in self._revoked if x != cred_id_b64u), cred_id_b64u][-MAX_REVOKED:])
            self._save(keep, revoked)
            self._creds, self._revoked = keep, revoked
            return True

    @property
    def count(self) -> int:
        with self._lock:
            return len(self._creds)
