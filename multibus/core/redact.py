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
"""Redact secrets from URLs before they reach the logs.

A webhook / REST-push / device URL can carry credentials in two places:
  * userinfo  — ``https://user:token@host/path``
  * query     — ``https://host/ingest?api_key=SECRET&token=…``
Logging the raw URL (on a failed POST, say) leaks those into the log file. This
turns such a URL into a safe-to-log form: userinfo dropped, sensitive query
values replaced with ``***``. Everything else (host, port, path, benign params)
is kept so the log stays useful for debugging.
"""
from __future__ import annotations

from urllib.parse import unquote_plus, urlsplit, urlunsplit

# what a read shows in place of a header value (a device's or an installation's REST push)
HEADER_MASK = "••••••"

# what redact_url leaves in a URL (``***``, URL-encoded in a query): a save that
# still carries one must not store it (ADR-0056)
MASKED_URL_MARKS = ("***", "%2A%2A%2A", "%2a%2a%2a")


def holds_mask(url) -> bool:
    return isinstance(url, str) and any(m.lower() in url.lower() for m in MASKED_URL_MARKS)


def drops_userinfo(new, stored) -> bool:
    """Whether ``new`` is on the host of ``stored`` but without its user:password."""
    try:
        a, b = urlsplit(str(new or '')), urlsplit(str(stored or ''))
        return bool('@' in b.netloc and '@' not in a.netloc and a.hostname == b.hostname)
    except ValueError:
        return False


# Query keys whose *value* is a secret (matched case-insensitively, substring).
_SECRET_KEYS = ("token", "key", "secret", "password", "passwd", "pwd", "sig",
                "signature", "auth", "access", "credential", "sas",
                "cookie", "session")


def _is_secret_key(k: str) -> bool:
    kl = k.lower()
    return any(s in kl for s in _SECRET_KEYS)


def redact_url(url: str) -> str:
    """Return ``url`` with userinfo dropped and secret query values masked.

    Never raises — an unparseable input yields a coarse ``<scheme>://<host>``
    (or ``<redacted-url>`` if even that is unavailable), never the raw string.
    """
    if not url:
        return url
    try:
        parts = urlsplit(url)
        # netloc without userinfo: keep host[:port] only
        host = parts.hostname or ""
        if parts.port:
            host = f"{host}:{parts.port}"
        # only a secret's value is replaced: the rest stays as written (a ``${unit_id}`` that came
        # back encoded was saved encoded, and no unit was ever filled in)
        query = "&".join(f"{p.split('=', 1)[0]}=***" if '=' in p and _is_secret_key(unquote_plus(p.split('=', 1)[0])) else p
                         for p in parts.query.split("&"))
        return urlunsplit((parts.scheme, host, parts.path, query, parts.fragment))
    except Exception:  # noqa: BLE001
        try:
            p = urlsplit(url)
            return f"{p.scheme}://{p.hostname or ''}" if p.scheme else "<redacted-url>"
        except Exception:  # noqa: BLE001
            return "<redacted-url>"


# ── secrets inside a configuration document (ADR-0056) ───────────────────────

# the field names a sanitized export drops wherever they sit, a read of an
# installation hides, and a merge-import / a save refills from the stored value
SECRET_FIELDS = ("password", "passwd", "token", "secret", "api_key", "apikey",
                 "client_secret", "headers")

# what says where a node connects; a stored secret follows only the same place.
# The port is not one of them: 1883 → 8883 on the same broker is the same peer.
ADDRESS_KEYS = ("url", "host", "broker", "serial_port", "bridge")


def is_redaction_of(live_url, incoming_url) -> bool:
    """True when the incoming URL is exactly the live URL's redacted form
    (userinfo dropped / secret query values → ``***``) — a sanitized export or a
    redacted read masked a credential that the way back must not clobber.

    Deliberately an EXACT match: if the live credential was rotated after the
    redacted copy was taken, it no longer matches and the masked URL is what
    came back (a save refuses it; an import installs it as a changed URL)."""
    if not live_url or not incoming_url or live_url == incoming_url:
        return False
    try:
        # (a copy taken before 3.103 has the rest of its query percent-encoded)
        got = str(incoming_url)
        return redact_url(str(live_url)) in (got, unquote_plus(got)) or redact_url(unquote_plus(str(live_url))) == unquote_plus(got)
    except Exception:  # noqa: BLE001
        return False


def _url_target(url):
    """Scheme and host of a URL — the port is left out on purpose (``${port}``
    templates and default ports must not decide), and an unparseable URL is
    its own raw text, never "unknown = equal"."""
    try:
        u = urlsplit(str(url))
        return (u.scheme.lower(), (u.hostname or "").lower()) if u.hostname else ("raw", str(url))
    except Exception:  # noqa: BLE001
        return ("raw", str(url))


def _said(d: dict, k: str) -> bool:
    return d.get(k) not in (None, "")


def same_address(incoming: dict, live: dict) -> bool:
    """Whether two versions of one node point at the same peer (ADR-0056 R3):
    the same protocol when both say one; every kind of address the incoming side
    names was there before and is equal (a URL: the live one, its exact
    redaction, or the same scheme + host). A kind of address that was not there
    before (an HTTP source turned into an MQTT broker) is another peer. A stored
    secret is refilled or kept only for the same peer — never carried away."""
    ip, lp = incoming.get("protocol"), live.get("protocol")
    if ip and lp and str(ip).lower() != str(lp).lower():
        return False
    for k in ADDRESS_KEYS:
        if not _said(incoming, k):
            continue                                  # not said: the stored one stays
        if not _said(live, k):
            return False                              # a new kind of address
        iv, lv = incoming[k], live[k]
        if k == "url":
            if iv != lv and not is_redaction_of(lv, iv) and _url_target(iv) != _url_target(lv):
                return False
        elif str(iv).strip().lower() != str(lv).strip().lower():
            return False
    return True
