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
"""InfluxDB Publisher for Janitza UMG 512-PRO with change detection and custom measurements."""

import weakref
import json
import math
import os
import re
import time
import threading
from collections import deque
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from multibus.codec.value_decode import numeric_value
from multibus.core import why
from multibus.core.redact import redact_url
from multibus.core.config import InfluxDBConfig, SelectedRegister
from multibus.outputs import history_archive
from multibus.core.history_windows import HOLD_MIN_S

import logging
logger = logging.getLogger(__name__)

# Retry configuration
RETRY_MAX_ATTEMPTS = 10
RETRY_INITIAL_DELAY = 2
RETRY_MAX_DELAY = 60
RETRY_BACKOFF_FACTOR = 2
RECONNECT_CHECK_INTERVAL = 30
CLOSE_WAIT_S = 12.0                       # one client timeout (10 s) and a little


def track_batches(api: Any) -> Any:
    """Remember every batch the client made and has not finished: it keeps them only inside its
    threads, where a close that runs out of time cannot reach them."""
    api.unfinished = {}
    respond, send = api._to_response, api._http

    def made(data, delay):
        api.unfinished[id(data)] = data
        return respond(data, delay)

    def sent(item):
        try:
            return send(item)
        finally:                          # a failure comes back through the error callback
            api.unfinished.pop(id(item), None)

    api._to_response, api._http = made, sent
    return api


def close_writer(api: Any, rebuffer: Callable[..., int], wait_s: float = CLOSE_WAIT_S) -> None:
    """Close a batching write API in bounded time; what it could not send goes to the replay buffer.

    The client waits up to five minutes for its queue, each batch after its own delay and
    retries: longer than a container's stop, which then lost the queue AND the buffer that is
    written to disk after it."""
    options = getattr(api, "_write_options", None)
    if options is not None:
        options.jitter_interval = 0
        options.max_retries = 0
        options.max_close_wait = int(wait_s * 1000)
    api.close()
    for item in list(getattr(api, "unfinished", {}).values()):    # sent twice is the same point
        rebuffer(item.data, bucket=item.key.bucket, precision=item.key.precision)


_NS_PER = {"ns": 1, "us": 1_000, "ms": 1_000_000, "s": 1_000_000_000}


def _scale_line_time(line: str, factor: int) -> str:
    head, _, last = line.rpartition(' ')
    try:
        return f"{head} {int(last) * factor}" if head else line
    except ValueError:                     # no timestamp: the server stamps it
        return line


MAX_REPLAY_SPLITS = 200         # writes one replay round may spend on isolating bad records


def split_records(text: str) -> List[str]:
    """The records of a line-protocol batch. A text field may hold a line break inside its quotes:
    cut there, both halves were refused as malformed (AUD-INFLUX-1)."""
    if '"' not in text:
        return text.split('\n')
    out, start, i, fields, quoted = [], 0, 0, False, False
    while i < len(text):
        c = text[i]
        if c == '\\':
            i += 2
            continue
        if quoted:
            quoted = c != '"'
        elif c == '\n':
            out.append(text[start:i])
            start, fields = i + 1, False
        elif c == ' ':
            fields = True                       # measurement and tags end at the first plain space
        elif c == '"' and fields:
            quoted = True
        i += 1
    out.append(text[start:])
    return out


def line_in_ns(line: str, precision: Optional[str]) -> str:
    """A line-protocol record with its timestamp in nanoseconds. The line does
    not say its own unit, and the replay sends every buffered line as ns: a
    millisecond PQ event kept as it was landed in 1970 (CX-INFLUX-01)."""
    factor = _NS_PER.get(str(precision or "ns"), 1)
    return line if factor == 1 else _scale_line_time(line, factor)


def _persisted_line_in_ns(line: str) -> str:
    """A line from the on-disk buffer. A version before 3.101.8 kept PQ points
    in milliseconds there; the unit was not stored, but a time of our own points
    in ms (13 digits) is 1970 in ns, so it cannot be anything else."""
    last = line.rpartition(' ')[2]
    return _scale_line_time(line, _NS_PER["ms"]) if len(last) == 13 and last.isdigit() else line


class InfluxDBPublisher:
    """
    InfluxDB Publisher for Janitza data.

    Features:
    - Custom measurement name per register
    - Custom tags per register
    - Two-phase cache: check before write, confirm after success
    - NaN/Infinity guard to protect InfluxDB batches
    - Proactive health checks via ping()
    - Batched writes with error/retry callbacks
    - Automatic reconnection (background — never blocks application boot)
    - Points are stamped with the Modbus poll time, not the flush time
    - Store-and-forward: points that cannot be delivered (InfluxDB down, batch
      retries exhausted) go to a bounded RAM buffer and are replayed with their
      original timestamps on reconnect. InfluxDB dedupes on (measurement, tags,
      timestamp), so replay is idempotent — no duplicates by construction.
    """

    # every one made, so a test can stop the threads of the ones it left running
    # (TEST-THREADS-1)
    _instances: "weakref.WeakSet[InfluxDBPublisher]" = weakref.WeakSet()

    def __init__(self, config: InfluxDBConfig, registers: List[SelectedRegister],
                 publish_mode: str = 'changed', buffer_dir=None):
        InfluxDBPublisher._instances.add(self)
        self.config = config
        self.registers = registers
        self.publish_mode = publish_mode
        # Directory for the on-disk replay-buffer snapshot. Callers pass the
        # config.yaml directory so a `-c /elsewhere/config.yaml` run does not
        # spill into ./config; the bare default keeps old CWD behavior.
        self._buffer_dir = buffer_dir

        self.client = None
        self.write_api = None
        self._connected = threading.Event()
        self.last_values: Dict[int, Dict] = {}
        self.last_write_time: Dict[int, float] = {}
        # lock guards the client/write_api REFERENCES only — it must never be
        # held across network I/O, or the Modbus poller threads (which take it
        # per point in the hot path) stall behind a slow reconnect, the live
        # cache goes stale and the virtual meters drop their consumers.
        self.lock = threading.Lock()
        # the change-detection cache gets its own lock so the hot path never
        # contends with client lifecycle at all
        self._cache_lock = threading.Lock()

        # Build register lookup by address
        self._register_map: Dict[int, SelectedRegister] = {
            r.address: r for r in registers if r.influxdb_enabled
        }

        # Stats
        self.writes_total = 0
        self.last_write_ts = None
        self.writes_failed = 0
        self.writes_skipped = 0
        self.disconnection_count = 0
        # DP-3: writes_total/last_write_ts count ENQUEUE into the batching
        # client — they stay green while every batch fails. These two count
        # CONFIRMED deliveries (the write_api success callback), and
        # auth_failed flags 401/403/404 so the alert loop can tell the
        # operator instead of losing data silently.
        self.writes_confirmed = 0
        self.last_confirm_ts = None
        self.auth_failed = False
        # buckets seen to exist (or created) this run: a device's own bucket
        # was made once, when it was added — if InfluxDB was down then, or
        # the bucket was deleted since, its writes 404'd for ever and held
        # every other device's points behind them in the replay
        self._buckets_ok: set = set()

        # Store-and-forward replay buffer: (poll_epoch_s, bucket, line_protocol)
        # tuples, bounded by age (buffer_minutes) and count (buffer_max_points).
        self._buffer: deque = deque()
        self._buf_lock = threading.Lock()
        self.points_buffered = 0
        self.points_replayed = 0
        self.points_dropped = 0
        # drops split by cause (audit A-MED-3): buffer = too old / buffer full
        # (operator should size the buffer), schema = a 400/422 the server refused
        # (operator should fix field types/the template — NOT buffer sizing).
        self.points_dropped_buffer = 0
        self.points_dropped_schema = 0
        self.points_recovered = 0        # loaded from disk at boot

        # Optional on-disk persistence so the buffer survives a restart during
        # an outage. Snapshot file lives next to config.yaml (buffer_dir);
        # INFLUX_BUFFER_PATH overrides everything.
        self._persist_path = None
        self._persist_dirty = False
        if getattr(config, 'buffer_persist', False):
            from pathlib import Path
            default = (Path(self._buffer_dir) / 'influx_buffer.jsonl'
                       if self._buffer_dir else Path('config/influx_buffer.jsonl'))
            self._persist_path = Path(os.environ.get(
                'INFLUX_BUFFER_PATH', str(default)))
            self._load_persisted_buffer()

        # Reconnection thread
        self._stop_reconnect = threading.Event()
        self._reconnect_thread = None

        if config.enabled:
            # Non-blocking startup: the monitor thread performs the first
            # connect (and every reconnect) in the background, so a down
            # InfluxDB can never stall application boot. Points produced
            # before the first connect land in the replay buffer.
            self._start_reconnect_thread()

    last_error: str = ''             # why it is not connected, in words (never a credential)

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    @connected.setter
    def connected(self, value: bool):
        if value:
            self.last_error = ''
            self._connected.set()
        else:
            if self._connected.is_set():
                self.disconnection_count += 1
            self._connected.clear()

    def _on_write_error(self, conf, data, exception):
        """Callback when an InfluxDB batch write fails permanently (all client
        retries exhausted). The batch is NOT lost: its line-protocol payload is
        recovered into the replay buffer (tagged with the batch's own bucket)
        and re-delivered on reconnect."""
        self.writes_failed += 1
        # conf is the client's batch key: (bucket, org, precision)
        bucket = None
        try:
            if isinstance(conf, (list, tuple)) and conf:
                bucket = conf[0]
        except Exception:  # noqa: BLE001
            pass
        precision = conf[2] if isinstance(conf, (list, tuple)) and len(conf) > 2 else None
        recovered = self._rebuffer_batch(data, bucket=bucket, precision=precision)
        logger.error(f"InfluxDB batch failed permanently ({exception}) — "
                     f"recovered {recovered} points into the replay buffer")
        self._handle_write_error(exception)

    def _rebuffer_batch(self, data, bucket: Optional[str] = None,
                        precision: Optional[str] = None) -> int:
        """Recover a failed batch (bytes/str/list of line protocol) into the
        replay buffer, preserving each point's own timestamp. ``precision`` is
        the batch's own; the buffer holds nanoseconds only. Never raises."""
        try:
            if isinstance(data, bytes):
                data = data.decode('utf-8', 'replace')
            if isinstance(data, str):
                lines = split_records(data)
            elif isinstance(data, (list, tuple)):
                lines = [str(l) for l in data]
            else:
                lines = [str(data)]
        except Exception:  # noqa: BLE001
            return 0
        now = time.time()
        recovered = 0
        for line in lines:
            line = line_in_ns(line.strip(), precision)
            if not line:
                continue
            try:
                # trailing token of a line-protocol record is the ns timestamp
                ts = int(line.rsplit(' ', 1)[1]) / 1e9
            except Exception:  # noqa: BLE001
                ts = now
            self._buffer_line(line, ts, bucket=bucket)
            recovered += 1
        return recovered

    def _on_write_retry(self, conf, data, exception):
        """Callback when InfluxDB batch write is being retried."""
        logger.warning(f"InfluxDB write retry: {exception}")

    def _on_write_success(self, conf, data):
        """Batch confirmed by InfluxDB — the only place delivery is REAL
        (audit DP-3). Also clears the auth flag: a rotated-token incident
        ends the moment a write lands again."""
        self.writes_confirmed += 1
        self.last_confirm_ts = time.time()
        if self.auth_failed:
            logger.info("InfluxDB writes confirmed again — auth incident over")
            self.auth_failed = False

    def _said(self, e: Any) -> str:
        return why.said_db(e, redact_url(self.config.url))

    def _ping_said(self, client: Any) -> str:
        """Why a ping failed: the client's own answers False and keeps the reason
        to itself, so it is asked once more, briefly."""
        try:
            from influxdb_client.service.ping_service import PingService
            PingService(client.api_client).get_ping(_request_timeout=2)
        except Exception as e:  # noqa: BLE001 — the reason is what is wanted
            return self._said(e)
        return why.reason('connect_failed', where=redact_url(self.config.url))

    def _setup_client(self):
        """Setup InfluxDB client with proper batching and error callbacks.

        All network I/O (ping, bucket check) happens WITHOUT holding self.lock;
        only the final reference swap is locked. Holding the lock across a slow
        connect (DNS timeouts while the server is down take seconds per try)
        would stall every Modbus poller behind it — observed live as the
        virtual meters dropping their consumers mid-reconnect."""
        try:
            from influxdb_client import InfluxDBClient, WriteOptions

            new_client = InfluxDBClient(
                url=self.config.url,
                token=self.config.token,
                org=self.config.org,
                timeout=10_000,
            )

            # Test connection with ping() (replaces deprecated health())
            if not new_client.ping():
                self.last_error = self._ping_said(new_client)
                logger.warning("InfluxDB ping failed")
                try:
                    new_client.close()
                except Exception:  # noqa: BLE001
                    pass
                return

            new_write_api = new_client.write_api(
                write_options=WriteOptions(
                    batch_size=100,
                    flush_interval=10_000,
                    jitter_interval=2_000,
                    retry_interval=5_000,
                    max_retries=10,
                    max_retry_time=300_000,
                    exponential_base=2,
                ),
                error_callback=self._on_write_error,
                success_callback=self._on_write_success,
                retry_callback=self._on_write_retry,
            )

            track_batches(new_write_api)
            with self.lock:                       # swap references only
                old_write_api, old_client = self.write_api, self.client
                self.client, self.write_api = new_client, new_write_api

            self.connected = True
            logger.info(f"InfluxDB connected to {redact_url(self.config.url)}")
            self._ensure_bucket()                 # auto-create if missing

            # Retire old objects after the swap, outside the lock: closing a
            # batching write_api can block while it flushes/abandons retries
            # (its dead batches come back through _on_write_error → buffer).
            try:
                if old_write_api:
                    close_writer(old_write_api, self._rebuffer_batch)
                if old_client:
                    old_client.close()
            except Exception:  # noqa: BLE001 — retiring what is replaced must not undo the connect
                logger.debug("InfluxDB: closing the replaced client failed", exc_info=True)

        except ImportError:
            logger.warning("influxdb-client not installed. Install with: pip install influxdb-client")
            self.config.enabled = False
        except Exception as e:
            logger.warning(f"InfluxDB connection failed: {e}")
            self.connected = False
            self.last_error = self._said(e)

    def _ensure_bucket(self):
        """Auto-create the default bucket if it doesn't exist."""
        self.ensure_bucket(self.config.bucket)

    def write_check(self) -> Optional[str]:
        """Would a write be taken with this configuration? None, or why not:
        ``token_missing``, ``refused`` (401/403), ``not_found`` (404: bucket or
        organisation), ``unreachable``. /ping asks for no token, so a connect
        says nothing about it. The write sent holds a comment and no point:
        InfluxDB judges the token and the bucket, then stores nothing."""
        cfg, client = self.config, None
        try:
            from influxdb_client import InfluxDBClient, WriteService
            client = InfluxDBClient(url=cfg.url, token=cfg.token or None, org=cfg.org, timeout=10_000)
            try:
                WriteService(client.api_client).post_write(org=cfg.org, bucket=cfg.bucket, body=b"# write check\n")
                why = None
            except Exception as e:  # noqa: BLE001 — each answer is told apart below
                status = getattr(e, "status", None)
                if status in (401, 403):
                    why = "refused" if cfg.token else "token_missing"
                elif status == 404:
                    why = "not_found"
                elif isinstance(status, int) and 400 <= status < 500:
                    why = None                 # "no points in it": past the token and the bucket
                else:
                    why = "unreachable"
                if why in ("refused", "token_missing", "not_found"):
                    self._handle_write_error(e)        # what the first real write would have said
        except Exception as e:  # noqa: BLE001 — a client that cannot be made (a URL that is none)
            logger.warning("InfluxDB write check failed: %s", type(e).__name__)
            why = "unreachable"
        finally:
            if client is not None:
                client.close()
        if why is None:
            self.auth_failed = False
        return why

    def ensure_bucket(self, name: str, keep_days: Optional[int] = None) -> bool:
        """Ensure an InfluxDB bucket exists. One made here keeps its points for ``keep_days``
        (None = ``influxdb.raw_days``, 0 = for ever); one that exists is never altered (ADR-0078).
        Used for per-device buckets (Tier 2) so a new device's history/energy
        works without manual setup. Non-fatal; returns True if present/created."""
        name = str(name or "").strip()
        if not name:
            return False
        if not (self.config.enabled and self.client):
            return False
        try:
            buckets_api = self.client.buckets_api()
            found = buckets_api.find_bucket_by_name(name)
            if found:
                if str(getattr(found, 'description', '') or '').startswith(history_archive.MARK):
                    logger.error(f"InfluxDB bucket '{name}' is the archive of another one: give the device another bucket")
                return True
            from influxdb_client import BucketRetentionRules
            days = getattr(self.config, 'raw_days', 365) if keep_days is None else keep_days
            retention = [BucketRetentionRules(type="expire", every_seconds=days * 86400,
                                              shard_group_duration_seconds=7 * 86400)] if days else []
            org = self.client.organizations_api().find_organizations(org=self.config.org)[0]
            buckets_api.create_bucket(bucket_name=name, retention_rules=retention, org_id=org.id)
            logger.info(f"InfluxDB bucket '{name}' created (points kept {f'{days} days' if days else 'for ever'})")
            return True
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Bucket auto-create failed for '{name}' (non-fatal): {e}")
            return False

    # ── on-disk persistence (survive a restart mid-outage) ─────────────────
    def _load_persisted_buffer(self) -> None:
        """Load a buffer snapshot written by a previous run, honoring age
        bounds. Never raises (persistence must not break boot)."""
        try:
            p = self._persist_path
            if not p or not p.exists():
                return
            rows = []
            with open(p, encoding='utf-8') as f:
                for row in f:
                    row = row.strip()
                    if not row:
                        continue
                    try:
                        ts, bucket, line = json.loads(row)
                        fixed = _persisted_line_in_ns(line)
                        if fixed != line:       # its age was computed from the wrong unit
                            ts = int(fixed.rpartition(' ')[2]) / 1e9
                        rows.append((float(ts), bucket, fixed))
                    except Exception:  # noqa: BLE001
                        continue
            # Load everything; _prune_buffer_locked applies the DATA-relative
            # age window (audit DP-12): the old boot-relative cutoff threw the
            # entire valid snapshot away when the host came back later than
            # buffer_minutes after the crash, although Influx (90-day
            # retention) would happily accept every point.
            loaded = 0
            for ts, bucket, line in rows:
                self._buffer.append((ts, bucket, line))
                loaded += 1
            self._prune_buffer_locked()
            self.points_recovered = len(self._buffer)
            logger.info("InfluxDB replay buffer restored from disk: %d points "
                        "(of %d on file)", len(self._buffer), loaded)
        except Exception as e:  # noqa: BLE001
            logger.warning("InfluxDB buffer restore failed: %s", e)

    def _persist_buffer(self) -> None:
        """Atomically snapshot the buffer to disk (temp file + rename). Removes
        the file when the buffer is empty. Never raises."""
        if not self._persist_path:
            return
        try:
            with self._buf_lock:
                snapshot = list(self._buffer)
            p = self._persist_path
            if not snapshot:
                if p.exists():
                    p.unlink()
                self._persist_dirty = False
                return
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(p.suffix + '.tmp')
            with open(tmp, 'w', encoding='utf-8') as f:
                for ts, bucket, line in snapshot:
                    f.write(json.dumps([ts, bucket, line]) + '\n')
            os.replace(tmp, p)
            self._persist_dirty = False
        except Exception as e:  # noqa: BLE001
            logger.warning("InfluxDB buffer persist failed: %s", e)

    # ── store-and-forward buffer ───────────────────────────────────────────
    def _buffer_line(self, line: str, ts: float, bucket: Optional[str] = None) -> None:
        """Queue one line-protocol record for replay. Bounded: drop-oldest by
        age (buffer_minutes) and count (buffer_max_points). Each entry carries
        its destination bucket (Tier 2 per-device routing); None = default."""
        with self._buf_lock:
            self._buffer.append((ts, bucket or self.config.bucket, line))
            self.points_buffered += 1
            self._persist_dirty = True
            self._prune_buffer_locked()

    def _invalidate_change_cache(self) -> None:
        """Points were DROPPED (prune/poison) — forget 'last written' state
        (audit DP-13): a stable value whose buffered point died would
        otherwise never be written again until it physically changed,
        leaving the series gap open long after Influx recovered."""
        with self._cache_lock:
            self.last_values.clear()
            self.last_write_time.clear()

    def _prune_buffer_locked(self) -> None:
        """Enforce buffer bounds. Caller holds _buf_lock.

        The age window is relative to the NEWEST buffered point, not the wall
        clock (audit DP-12/28): wall-relative pruning silently discarded data
        DURING an ongoing outage (real protection was ~10 min regardless of
        the configured limits) and re-discarded a restored snapshot at boot.
        buffer_max_points remains the hard RAM bound."""
        if not self._buffer:
            return
        dropped = 0
        newest = max(self._buffer[0][0], self._buffer[-1][0])
        cutoff = newest - getattr(self.config, 'buffer_minutes', 120) * 60
        while self._buffer and self._buffer[0][0] < cutoff:
            self._buffer.popleft()
            dropped += 1
        overflow = len(self._buffer) - getattr(self.config, 'buffer_max_points', 200000)
        if overflow > 0:
            for _ in range(overflow):
                self._buffer.popleft()
            dropped += overflow
        if dropped:
            self.points_dropped += dropped
            self.points_dropped_buffer += dropped   # age/capacity, not schema (A-MED-3)
            self._invalidate_change_cache()        # audit DP-13

    def oldest_unsent(self) -> Dict[str, float]:
        """{bucket: the oldest point still in the replay buffer}: the archive does not pass it."""
        out: Dict[str, float] = {}
        with self._buf_lock:
            for ts, bucket, _line in self._buffer:
                name = bucket or self.config.bucket
                out[name] = min(ts, out.get(name, ts))
        return out

    def _tell_archive(self, bucket: str, oldest: float) -> None:
        """Points of an hour the archive may have done went in: it has to go back to them (ADR-0078).
        One that could not be told is told at the next look."""
        owed = self.__dict__.setdefault('_archive_owed', {})
        if oldest < time.time() - history_archive.LAG_S:
            owed[bucket] = min(oldest, owed.get(bucket, oldest))
        for name in list(owed):
            if self._told(name, owed[name]):
                del owed[name]

    def _told(self, bucket: str, oldest: float) -> bool:
        try:
            history_archive.Influx(self.config.url, self.config.token, self.config.org, timeout=10).write(
                bucket + history_archive.SUFFIX, [history_archive.late_line(oldest, time.time())])
        except history_archive.InfluxError as e:
            if e.status != 404:                 # no archive yet: its first pass reads everything
                logger.warning(f"InfluxDB: the archive of '{bucket}' was not told of late points: {e}")
                return False
        except (OSError, ValueError) as e:
            logger.warning(f"InfluxDB: the archive of '{bucket}' was not told of late points: {e}")
            return False
        return True

    def _drain_buffer(self) -> None:
        """Replay buffered points to InfluxDB in original order, in chunks,
        via a synchronous write (so success is known before points are let go
        of). A failed chunk goes back to the FRONT of the buffer and draining
        stops until the next monitor tick. Runs on the monitor thread."""
        with self._buf_lock:
            self._prune_buffer_locked()
            pending = len(self._buffer)
        if not pending:
            return
        with self.lock:
            client = self.client
        if client is None:
            return
        logger.info(f"InfluxDB replaying {pending} buffered points...")
        try:
            from influxdb_client.client.write_api import SYNCHRONOUS
            wapi = client.write_api(write_options=SYNCHRONOUS)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"InfluxDB replay unavailable: {e}")
            return
        try:
            while True:
                # take up to 5000 entries and GROUP them by bucket (audit
                # DP-26: consecutive-run chunking degenerated to a few points
                # per write with interleaved multi-device traffic — hundreds
                # of tiny synchronous writes per drain). Points carry their
                # own timestamps, so per-bucket order inside one write batch
                # is irrelevant to Influx; failures rebuffer per bucket.
                with self._buf_lock:
                    grouped: Dict[Optional[str], list] = {}
                    while self._buffer and sum(len(v) for v in grouped.values()) < 5000:
                        entry = self._buffer.popleft()
                        grouped.setdefault(entry[1], []).append(entry)
                if not grouped:
                    break
                failed_stop = False
                work, splits = deque(grouped.items()), 0
                while work:
                    chunk_bucket, chunk = work.popleft()
                    if failed_stop:
                        # a transient failure already stopped this drain —
                        # return the untried buckets to the buffer untouched
                        with self._buf_lock:
                            self._buffer.extendleft(reversed(chunk))
                        continue
                    target = chunk_bucket or self.config.bucket
                    if target not in self._buckets_ok and self.ensure_bucket(target):
                        self._buckets_ok.add(target)
                    try:
                        wapi.write(bucket=chunk_bucket,
                                   record="\n".join(line for _, _, line in chunk))
                        self.points_replayed += len(chunk)
                        self._tell_archive(target, min(ts for ts, _b, _l in chunk))
                    except Exception as e:  # noqa: BLE001
                        # Only 400/422 are PERMANENT rejections of this data
                        # (malformed line protocol, field-type conflict) —
                        # re-buffering those would block every later point
                        # behind the poison chunk forever. Drop them and keep
                        # draining. 401/403/404 are OPERATOR-fixable (rotated
                        # token, missing bucket — audit DP-3): dropping would
                        # destroy up to 5000 good points per chunk, so they
                        # re-buffer like 429/5xx/connection errors.
                        _status = getattr(e, "status", None)
                        if _status == 404:
                            self._buckets_ok.discard(target)   # deleted meanwhile: made again next drain
                        if isinstance(_status, int) and _status in (400, 422):
                            # A 422 is usually a PARTIAL write: the server accepted
                            # the rest of the chunk and rejected only a few points,
                            # reporting "dropped=N". Count N, not the whole chunk, so
                            # dropped_total is not grossly overstated (A-MED-3). No N
                            # (a 400 that refused the batch) → the whole chunk is lost.
                            _m = re.search(r"dropped=(\d+)", str(e))
                            if _m is None and len(chunk) > 1 and splits < MAX_REPLAY_SPLITS:
                                # refused whole for one bad record: halved until it stands alone,
                                # the good ones are delivered (AUD-INFLUX-1)
                                splits += 1
                                half = len(chunk) // 2
                                work.extendleft([(chunk_bucket, chunk[half:]), (chunk_bucket, chunk[:half])])
                                continue
                            _n = min(int(_m.group(1)), len(chunk)) if _m else len(chunk)
                            with self._buf_lock:
                                self.points_dropped += _n
                                self.points_dropped_schema += _n   # a field-type/schema refusal
                            self._invalidate_change_cache()      # audit DP-13
                            if _n < len(chunk):
                                self._tell_archive(target, min(ts for ts, _b, _l in chunk))
                            logger.error(f"InfluxDB replay: {_n} point(s) rejected by the server "
                                         f"(permanent {_status}, schema/field-type: {e}) — chunk skipped")
                            continue
                        with self._buf_lock:
                            self._buffer.extendleft(reversed(chunk))
                        logger.warning(f"InfluxDB replay failed ({e}) — will retry")
                        self._handle_write_error(e)
                        failed_stop = True
                if failed_stop:
                    return
            logger.info(f"InfluxDB replay complete: {pending} points delivered")
            self._persist_buffer()          # buffer drained → clear the snapshot
        finally:
            try:
                wapi.close()
            except Exception:  # noqa: BLE001
                pass

    def _start_reconnect_thread(self):
        """Start background thread for reconnection and health monitoring."""
        # Clear the stop flag FIRST. If a previous close()/reconnect set it and
        # its thread is still alive (blocked in a slow ping/setup/drain past the
        # 2 s join), clearing before the alive-check makes that thread RESUME
        # duty when it unblocks instead of exiting — otherwise it would see the
        # stale set flag and quit, leaving the monitor permanently dead (no
        # health checks, no reconnection, no buffer drain).
        self._stop_reconnect.clear()
        if self._reconnect_thread is not None and self._reconnect_thread.is_alive():
            return

        self._reconnect_thread = threading.Thread(
            target=self._reconnect_loop,
            name="InfluxDB-Reconnect",
            daemon=True
        )
        self._reconnect_thread.start()
        logger.info("InfluxDB monitor thread started")

    def _reconnect_loop(self):
        """
        Persistent background loop that monitors and reconnects to InfluxDB.

        When connected: performs periodic ping() health checks to detect
        disconnections faster than waiting for batch retry exhaustion (up to 5 min).
        When disconnected: attempts reconnection every RECONNECT_CHECK_INTERVAL.
        """
        while not self._stop_reconnect.is_set():
            if self.connected:
                # Proactive health check
                try:
                    with self.lock:
                        client = self.client
                    if not client or not client.ping():
                        logger.warning("InfluxDB ping failed")
                        self.last_error = self._ping_said(client) if client else ''
                        self.connected = False
                except Exception as e:
                    logger.warning(f"InfluxDB health check failed: {e}")
                    self.last_error = self._said(e)
                    self.connected = False
            else:
                logger.debug("Attempting InfluxDB reconnection...")
                self._setup_client()

                if self.connected:
                    logger.info("InfluxDB reconnected successfully")

            # Deliver anything the outage left behind (no-op when empty).
            if self.connected:
                try:
                    self._drain_buffer()
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"InfluxDB buffer drain error: {e}")

            if self.connected and self.__dict__.get('_archive_owed'):
                self._tell_archive('', math.inf)

            # Snapshot the buffer to disk while it's growing (outage in
            # progress) so a restart mid-outage doesn't lose it.
            if self._persist_path and self._persist_dirty:
                self._persist_buffer()

            self._stop_reconnect.wait(RECONNECT_CHECK_INTERVAL)

    def _handle_write_error(self, error: Exception):
        """Handle write errors and trigger reconnection if needed."""
        # Auth/authorization/bucket failures FIRST (audit DP-3): /ping is
        # unauthenticated in InfluxDB 2.x, so a rotated/revoked token or a
        # deleted bucket sailed straight past the health check — connected
        # stayed True while 100% of writes 401/403/404'd, silently. Flag it
        # loudly (the API alert loop fires on auth_failed) and drop connected
        # so the monitor re-runs setup (which also re-creates a missing
        # bucket via _ensure_bucket).
        _status = getattr(error, "status", None)
        if isinstance(_status, int) and _status in (401, 403, 404):
            if not self.auth_failed:
                logger.error("InfluxDB rejected writes with HTTP %s — token "
                             "revoked/rotated or bucket missing. Points are "
                             "buffered until this is fixed.", _status)
            self.auth_failed = True
            self.last_error = self._said(error)
            self.connected = False
            return

        error_str = str(error).lower()
        connection_errors = [
            'connection refused', 'connection reset', 'connection closed',
            'no route to host', 'network is unreachable', 'timeout',
            'timed out', 'broken pipe', 'connection aborted',
        ]

        is_connection_error = any(err in error_str for err in connection_errors)

        if is_connection_error and self.connected:
            logger.warning("InfluxDB connection lost, monitor thread will reconnect")
            self.last_error = self._said(error)
            self.connected = False

    def is_enabled(self) -> bool:
        """Check if InfluxDB publishing is enabled and connected."""
        return self.config.enabled and self.connected

    def _safe_float(self, value) -> Optional[float]:
        """Convert to float, returning None for NaN/Infinity to protect InfluxDB batches."""
        try:
            val = float(value)
            if math.isfinite(val):
                return val
            logger.warning(f"Skipping non-finite value: {value}")
            return None
        except (ValueError, TypeError):
            return None

    def _should_write(self, address: int, value: Any, device_id: str = "",
                      mode: Optional[str] = None, interval: Optional[float] = None,
                      heartbeat: Optional[int] = None) -> bool:
        """
        Check if value should be written based on mode and interval.
        Does NOT update cache — call _confirm_write() after successful write.
        Cache keys carry the device id (Tier 2) so two devices exposing the
        same register address never suppress each other. ``heartbeat``: the
        device's own (None = Settings → InfluxDB) — in `changed` mode an
        unchanged value is written again once it has been quiet that long
        (ADR-0029); write_interval stays the minimum gap. Measured on the
        monotonic clock, so a wall-clock step neither floods nor silences it.
        """
        now = time.monotonic()
        key = (device_id, address)

        with self._cache_lock:
            last = self.last_write_time.get(key)
            # Rate limiting
            if last is not None:
                if now - last < (self.config.write_interval if interval is None else interval):
                    return False

            # Change detection
            if (mode or self.publish_mode) == 'changed':
                if key in self.last_values and self.last_values[key] == value:
                    hb = self.config.heartbeat_interval if heartbeat is None else heartbeat
                    return bool(hb) and hb > 0 and last is not None and now - last >= hb

            return True

    def _confirm_write(self, address: int, value: Any, device_id: str = ""):
        """Update the change-detection cache once a point is on a guaranteed
        path: either enqueued to the batching client (whose permanent failures
        are recovered into the replay buffer via _on_write_error) or placed in
        the replay buffer directly."""
        key = (device_id, address)
        with self._cache_lock:
            self.last_values[key] = value
            self.last_write_time[key] = time.monotonic()

    def forget_device(self, device_id: str) -> int:
        """Drop a deleted device's change-detection cache entries (DUP-13): both
        caches are keyed ``(device_id, address)``, so a delete that leaves them
        would leak forever. Under the cache lock."""
        if not device_id:
            return 0
        n = 0
        with self._cache_lock:
            for cache in (self.last_values, self.last_write_time):
                for k in [key for key in cache if isinstance(key, tuple) and key[0] == device_id]:
                    cache.pop(k, None)
                    n += 1
        return n

    def _build_point(self, register: SelectedRegister, safe_val: Any, ts: float,
                     poll_group: Optional[str] = None,
                     extra_tags: Dict[str, str] = None,
                     device_tag: Optional[str] = None):
        return build_point(register, safe_val, ts, poll_group=poll_group,
                           extra_tags=extra_tags, device_tag=device_tag)

    def _deliver(self, point, ts: float, bucket: Optional[str] = None) -> None:
        """Route one point: enqueue to the batching client when connected,
        otherwise (or on enqueue failure) into the replay buffer. Either path
        guarantees eventual delivery within the buffer bounds."""
        bucket = bucket or self.config.bucket
        # snapshot the reference under the lock (audit DP-29): the monitor
        # swaps + closes write_api during reconnect; a poller reading the
        # attribute racily could enqueue into a just-closed Rx subject.
        # NON-blocking on purpose — the hot path must never stall behind a
        # slow reconnect (design contract, tested): if the monitor holds the
        # lock mid-swap, the point simply takes the buffer path.
        wapi = None
        if self.lock.acquire(blocking=False):
            try:
                wapi = self.write_api if self.connected else None
            finally:
                self.lock.release()
        if wapi is not None:
            try:
                wapi.write(bucket=bucket, record=point)
                self.writes_total += 1
                self.last_write_ts = time.time()
                return
            except Exception as e:  # noqa: BLE001
                logger.warning(f"InfluxDB enqueue failed, buffering point: {e}")
                self._handle_write_error(e)
        self._buffer_line(line_in_ns(point.to_line_protocol(), getattr(point, 'write_precision', None)),
                          ts, bucket=bucket)

    def write_point(self, point, ts: Optional[float] = None,
                    bucket: Optional[str] = None) -> None:
        """Public single-point write for feature modules (PQ recorder etc.).

        Routes through the same connected-or-buffered delivery as register
        data, so custom points survive an InfluxDB outage in the replay
        buffer like everything else."""
        if not self.config.enabled:
            return
        self._deliver(point, ts if ts is not None else time.time(),
                      bucket=bucket)

    def query_pq_events(self, bucket: Optional[str] = None,
                        device_tag: Optional[str] = None,
                        start: str = "-30d", limit: int = 500) -> Dict:
        """Read back archived PQ events (measurement ``pq_events``) newest
        first. Returns ``{"events": [{t, cause, channel, duration_ms, bound,
        vmax, vmin, vavg}]}`` or ``{"error": ...}``."""
        if not self.config.enabled:
            return {"error": "influxdb disabled"}
        if not self._RANGE_RE.match(str(start)) and not self._RFC3339_RE.match(str(start)):
            return {"error": "bad start (use -30d / RFC3339)"}
        limit = max(1, min(int(limit), 2000))
        q_bucket = re.sub(r'[^A-Za-z0-9_\-. ]', "", str(bucket)) if bucket else self.config.bucket
        dev_filter = ""
        if device_tag:
            sd = str(device_tag).replace("\\", "").replace('"', "")
            if sd:
                dev_filter = f'  |> filter(fn: (r) => r["device"] == "{sd}")\n'
        flux = (f'from(bucket: "{q_bucket}")\n'
                f'  |> range(start: {start})\n'
                f'  |> filter(fn: (r) => r["_measurement"] == "pq_events")\n'
                f'{dev_filter}'
                f'  |> pivot(rowKey: ["_time", "cause", "channel"],'
                f' columnKey: ["_field"], valueColumn: "_value")\n'
                f'  |> group()\n'
                f'  |> sort(columns: ["_time"], desc: true)\n'
                f'  |> limit(n: {limit})')
        return self._run_pq_query(flux, lambda rec: {
            "t": rec.get_time().isoformat().replace("+00:00", "Z"),
            "ts_ms": int(rec.get_time().timestamp() * 1000),
            "cause": rec.values.get("cause"),
            "channel": rec.values.get("channel"),
            "duration_ms": rec.values.get("duration_ms"),
            "bound": rec.values.get("bound"),
            "vmax": rec.values.get("vmax"),
            "vmin": rec.values.get("vmin"),
            "vavg": rec.values.get("vavg"),
        }, key="events")

    def query_pq_waveform(self, event_ms: int, channel: str,
                          bucket: Optional[str] = None,
                          device_tag: Optional[str] = None) -> Dict:
        """Read one archived RMS trace (measurement ``pq_waveforms``) of one
        event (tag ``event`` = event-start ms) for one channel. Returns
        ``{"series": [{t, v}]}`` or ``{"error": ...}``."""
        if not self.config.enabled:
            return {"error": "influxdb disabled"}
        try:
            event_ms = int(event_ms)
        except (TypeError, ValueError):
            return {"error": "bad event timestamp"}
        safe_ch = re.sub(r'[^A-Za-z0-9_\-]', "", str(channel))
        if not safe_ch:
            return {"error": "channel required"}
        q_bucket = re.sub(r'[^A-Za-z0-9_\-. ]', "", str(bucket)) if bucket else self.config.bucket
        dev_filter = ""
        if device_tag:
            sd = str(device_tag).replace("\\", "").replace('"', "")
            if sd:
                dev_filter = f'  |> filter(fn: (r) => r["device"] == "{sd}")\n'
        # Capture windows are ~50 s and may start before the event — a fixed
        # ±120 s range brackets any window that carries this event tag.
        s = (event_ms - 120_000) // 1000
        e = (event_ms + 120_000) // 1000
        flux = (f'from(bucket: "{q_bucket}")\n'
                f'  |> range(start: {s}, stop: {e})\n'
                f'  |> filter(fn: (r) => r["_measurement"] == "pq_waveforms")\n'
                f'  |> filter(fn: (r) => r["event"] == "{event_ms}")\n'
                f'  |> filter(fn: (r) => r["channel"] == "{safe_ch}")\n'
                f'{dev_filter}'
                f'  |> filter(fn: (r) => r["_field"] == "value")\n'
                f'  |> keep(columns: ["_time", "_value"])\n'
                f'  |> sort(columns: ["_time"])')
        return self._run_pq_query(flux, lambda rec: {
            "t": rec.get_time().isoformat().replace("+00:00", "Z"),
            "v": rec.get_value(),
        }, key="series")

    def _not_answered(self, ex: Exception) -> Dict:
        """A read that failed: ``error`` in words and ``why`` for the page's language (core/why.py);
        the library's own text goes to the log only."""
        logger.warning("InfluxDB: a history read failed: %s", str(ex)[:300])
        r = why.said_db(ex, urlsplit(self.config.url or '').netloc or 'InfluxDB')
        return {"error": str(r), "why": why.wire(r)}

    def _run_pq_query(self, flux: str, row_fn, key: str) -> Dict:
        """Execute one read-only Flux query on a short-lived client (same
        isolation rationale as query_history)."""
        try:
            from influxdb_client import InfluxDBClient
            client = InfluxDBClient(url=self.config.url, token=self.config.token,
                                    org=self.config.org, timeout=10_000)
        except Exception as ex:  # noqa: BLE001
            return self._not_answered(ex)
        try:
            out = []
            for table in client.query_api().query(flux, org=self.config.org):
                for rec in table.records:
                    out.append(row_fn(rec))
            return {key: out}
        except Exception as ex:  # noqa: BLE001
            return self._not_answered(ex)
        finally:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass

    def write_register_data(self, poll_group: str, data: Dict[int, Dict],
                            bucket: Optional[str] = None,
                            device_tag: Optional[str] = None,
                            device_id: str = "",
                            extra_tags: Optional[Dict[str, str]] = None,
                            mode: Optional[str] = None, interval: Optional[float] = None,
                            heartbeat: Optional[int] = None):
        """Write register data from a poll group. ``mode``, ``interval`` and
        ``heartbeat``: the device's own publishing (its `influxdb:` block),
        None = the gateway's (Settings → InfluxDB). A heartbeat point is an
        ordinary point of the reading being published: there is no timer, so
        a device that stops reading stops writing. Works whether or not InfluxDB
        is reachable — points produced during an outage go to the replay buffer.
        ``bucket``/``device_tag``/``device_id`` route one device's data
        (Tier 2); omitted = the legacy global routing (device #1)."""
        if not self.config.enabled:
            return

        try:
            for address, item in data.items():
                register = item.get('register')
                value = item.get('value')

                if register is None or not register.influxdb_enabled:
                    continue

                if not self._should_write(address, value, device_id, mode, interval, heartbeat):
                    self.writes_skipped += 1
                    continue

                # Validate value
                if isinstance(value, (int, float)):
                    safe_val = self._safe_float(value)
                    if safe_val is None:
                        continue
                else:
                    safe_val = value

                ts = item.get('ts') or time.time()
                point = self._build_point(register, safe_val, ts,
                                          poll_group=poll_group,
                                          extra_tags=extra_tags,
                                          device_tag=device_tag)
                self._deliver(point, ts, bucket=bucket)
                self._confirm_write(address, value, device_id)

        except Exception as e:
            self.writes_failed += 1
            logger.error(f"InfluxDB write error: {e}")
            self._handle_write_error(e)

    def flush(self):
        """Flush pending writes."""
        if self.write_api:
            try:
                self.write_api.flush()
            except Exception as e:
                logger.error(f"InfluxDB flush error: {e}")

    def close(self):
        """Close InfluxDB connection. Best-effort final drain of the replay
        buffer; whatever cannot be delivered is snapshotted to disk (if
        persistence is on) so the next boot picks it up."""
        self._stop_reconnect.set()
        if self._reconnect_thread and self._reconnect_thread.is_alive():
            # a drain in progress needs room — 2s guaranteed to be exceeded
            # by any real replay, leaving it racing close (audit DP-11)
            self._reconnect_thread.join(timeout=15)

        # Order matters (audit DP-11): close the batching write_api FIRST —
        # its internal queue (up to a batch of points) either reaches Influx
        # or falls into the replay buffer via _on_write_error. Only THEN
        # drain, and only THEN snapshot: the old order persisted before the
        # flush, so flush-failures reappeared in a buffer nobody persisted
        # again (and an empty pre-flush buffer even unlinked the snapshot
        # file right before points landed in it).
        if self.write_api:
            try:
                close_writer(self.write_api, self._rebuffer_batch)
            except Exception:  # noqa: BLE001 — best-effort close on shutdown
                logger.warning("InfluxDB: closing the writer failed", exc_info=True)
            self.write_api = None

        if self.connected:
            try:
                self._drain_buffer()
            except Exception:  # noqa: BLE001
                pass

        # Persist whatever is left (undelivered) so a restart resumes it.
        if self._persist_path:
            self._persist_buffer()

        if self.client:
            try:
                self.client.close()
            except Exception:  # noqa: BLE001 — best-effort close on shutdown
                pass

        self.connected = False
        logger.info("InfluxDB connection closed")

    def update_config(self, new_config: InfluxDBConfig):
        """Update InfluxDB configuration."""
        self.config = new_config
        self.publish_mode = new_config.publish_mode
        logger.info(f"InfluxDB config updated: {redact_url(new_config.url)}")

    def update_registers(self, registers: List[SelectedRegister]):
        """Update register list."""
        self.registers = registers
        self._register_map = {r.address: r for r in registers if r.influxdb_enabled}
        logger.info(f"InfluxDB registers updated: {len(self._register_map)} enabled")

    def reconnect(self) -> bool:
        """Reconnect to InfluxDB with current config (one immediate attempt;
        the monitor thread keeps retrying in the background either way)."""
        logger.info("InfluxDB reconnecting...")
        self.close()

        if not self.config.enabled:
            logger.info("InfluxDB disabled, not reconnecting")
            return False

        self._setup_client()
        self._start_reconnect_thread()

        if self.connected:
            logger.info("InfluxDB reconnected successfully")
            return True
        logger.warning("InfluxDB reconnection failed, monitor thread will keep trying")
        return False

    def get_stats(self) -> Dict:
        """Return publisher statistics."""
        return {
            'enabled': self.config.enabled,
            'connected': self.connected,
            'last_error': '' if self.connected else self.last_error,
            'url': self.config.url,
            'bucket': self.config.bucket,
            'writes_total': self.writes_total,
            'last_write_ts': self.last_write_ts,
            'last_contact_age_s': round(time.time() - self.last_write_ts, 1) if self.last_write_ts else None,
            'writes_failed': self.writes_failed,
            'writes_skipped': self.writes_skipped,
            # confirmed-delivery truth (enqueue counters stay green during an
            # outage; these do not — audit DP-3)
            'writes_confirmed': self.writes_confirmed,
            'last_confirm_age_s': (round(time.time() - self.last_confirm_ts, 1)
                                   if self.last_confirm_ts else None),
            'auth_failed': self.auth_failed,
            'publish_mode': self.publish_mode,
            'heartbeat_interval': self.config.heartbeat_interval,
            'registered_addresses': len(self._register_map),
            'disconnection_count': self.disconnection_count,
            'buffer_points': len(self._buffer),
            'buffered_total': self.points_buffered,
            'replayed_total': self.points_replayed,
            'dropped_total': self.points_dropped,
            'dropped_buffer': self.points_dropped_buffer,   # age/capacity (A-MED-3)
            'dropped_schema': self.points_dropped_schema,   # server refused (field type)
            'recovered_total': self.points_recovered,
            'buffer_minutes': getattr(self.config, 'buffer_minutes', 120),
            'buffer_persist': bool(self._persist_path),
        }

    # ── read-back for the UI history/trend view ───────────────────────────
    _EVERY_RE = re.compile(r"^\d+[smhd]$")
    _RANGE_RE = re.compile(r"^-\d+[smhdw]$")                     # relative: must be negative
    _RFC3339_RE = re.compile(r"^\d{4}-\d\d-\d\dT[0-9:.Z+-]*$")   # anchored, safe chars only
    _VALID_FN = {"mean", "min", "max", "last", "first"}

    def query_history(self, name: str, start: str = "-6h", stop: str = "now()",
                      every: str = "1m", fn: str = "mean",
                      measurement: Optional[str] = None,
                      bucket: Optional[str] = None,
                      device_tag: Optional[str] = None,
                      aggregate: bool = False, group: str = "", hold: float = HOLD_MIN_S) -> Dict:
        """Read aggregated history for a register (matched by its ``name`` tag)
        back from InfluxDB. Returns ``{name, every, fn, series:[{t,v}]}`` (UTC
        ISO timestamps, each the end of its window), or ``{series_mean/min/max}`` when ``fn=='all'`` (for a
        min/max band), or ``{"error": ...}``. Inputs are validated/escaped because
        the register name is a user-supplied tag value flowing into Flux.
        The mean is over time: a value stands until the next one, ``hold`` seconds at most. History older
        than the raw points comes from the 5-minute archive, and ``archived_before`` says until when;
        ``mean: "points"`` = too many points to weigh, the mean of the points (ADR-0078)."""
        if not self.config.enabled:
            return {"error": "influxdb disabled"}
        safe_name = str(name).replace("\\", "").replace('"', "")
        safe_group = str(group or "").replace("\\", "").replace('"', "")
        if not safe_name:
            return {"error": "name required"}
        if not self._EVERY_RE.match(str(every)):
            return {"error": "every must look like 30s / 5m / 1h / 1d"}
        fns = ["mean", "min", "max"] if fn == "all" else [fn]
        for f in fns:
            if f not in self._VALID_FN:
                return {"error": f"fn must be one of {sorted(self._VALID_FN)} or 'all'"}

        def _tok(t, allow_now=True):
            t = str(t)
            if (allow_now and t == "now()") or self._RANGE_RE.match(t) or self._RFC3339_RE.match(t):
                return t
            return None
        s = _tok(start, allow_now=False)
        if s is None:
            return {"error": "bad start (use -6h / -7d / RFC3339)"}
        e = _tok(stop) or "now()"
        meas_filter = ""
        if measurement:
            sm = re.sub(r"[^A-Za-z0-9_]", "", str(measurement))   # whitelist — no Flux injection
            if sm:
                meas_filter = f'  |> filter(fn: (r) => r["_measurement"] == "{sm}")\n'
        # Per-device (Tier 2): read from the device's bucket + filter its tag so a
        # shared bucket never mixes devices. Absent → the primary bucket, no tag
        # filter (byte-identical to the single-device query).
        q_bucket = re.sub(r'[^A-Za-z0-9_\-. ]', "", str(bucket)) if bucket else self.config.bucket
        dev_filter = ""
        if device_tag:
            sd = str(device_tag).replace("\\", "").replace('"', "")
            if sd:
                dev_filter = f'  |> filter(fn: (r) => r["device"] == "{sd}")\n'

        archived: List[tuple] = []
        if fn != "first":
            from multibus.outputs.history_store import TooFine
            try:
                got = self._over_time(q_bucket, safe_name, s, e, every, device_tag, meas_filter, aggregate, safe_group, hold)
            except TooFine as ex:
                return {"error": str(ex)}
            except Exception as ex:  # noqa: BLE001
                return self._not_answered(ex)
            archived = got["rows"]
            if got["rest"] is not None:
                s = history_archive.iso(got["rest"])          # the rest: the mean of the points, by InfluxDB
            else:
                def shown(i):
                    return [{"t": history_archive.iso_ms(r[0]), "v": round(r[i], 4)} for r in got["rows"]]
                more = {"archived_before": history_archive.iso(got["archived_before"])} if got["archived_before"] else {}
                if fn == "all":
                    return {"name": safe_name, "every": every, "fn": "all", "series_mean": shown(1), "series_min": shown(2),
                            "series_max": shown(3), **more}
                return {"name": safe_name, "every": every, "fn": fn,
                        "series": shown({"mean": 1, "min": 2, "max": 3, "last": 4}[fn]), **more}

        # Always use a short-lived client WITH a timeout: avoids racing the write
        # client (closed/replaced under lock by the reconnect thread) and bounds
        # the query so a hung InfluxDB can't stall the API event loop.
        try:
            from influxdb_client import InfluxDBClient
            client = InfluxDBClient(url=self.config.url, token=self.config.token,
                                    org=self.config.org, timeout=10_000)
        except Exception as ex:  # noqa: BLE001
            return self._not_answered(ex)
        more = {"archived_before": s} if archived else {}

        def _run(f):
            # an endpoint's totals are written as FIELDS named after the total
            # (tags device=<endpoint>, aggregate=endpoint), not as a `name`
            # tag over a `value` field — the per-register shape found nothing
            # the first group's totals carry no `group` tag (their series
            # predate groups); a later group's do — never merge the two
            grp = (f' and r["group"] == "{safe_group}"' if safe_group
                   else ' and not exists r["group"]')
            sel = (f'  |> filter(fn: (r) => r["_field"] == "{safe_name}" and r["aggregate"] == "endpoint"{grp})\n'
                   if aggregate else
                   f'  |> filter(fn: (r) => r["name"] == "{safe_name}")\n'
                   f'  |> filter(fn: (r) => r["_field"] == "value")\n')
            flux = (f'from(bucket: "{q_bucket}")\n'
                    f'  |> range(start: {s}, stop: {e})\n'
                    f'{sel}'
                    f'{dev_filter}'
                    f'{meas_filter}'
                    # one series whatever measurement a point was filed under
                    # (a field's measurement can change — a template section,
                    # an upgrade): merged and in time order, not two tables
                    f'  |> group()\n'
                    f'  |> sort(columns: ["_time"])\n'
                    f'  |> aggregateWindow(every: {every}, fn: {f}, createEmpty: false)\n'
                    f'  |> keep(columns: ["_time", "_value"])')
            col = {"mean": 1, "min": 2, "max": 3, "last": 4}.get(f, 1)
            out = [{"t": history_archive.iso_ms(r[0]), "v": round(r[col], 4)} for r in archived]
            for table in client.query_api().query(flux, org=self.config.org):
                for rec in table.records:
                    v = rec.get_value()
                    out.append({"t": rec.get_time().isoformat().replace("+00:00", "Z"),
                                "v": round(v, 4) if isinstance(v, (int, float)) else v})
            return out

        try:
            if fn == "all":
                # run the three aggregate windows concurrently (~1x latency
                # instead of 3x) — they share the read-only client safely.
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=3) as ex:
                    mean_f = ex.submit(_run, "mean")
                    min_f = ex.submit(_run, "min")
                    max_f = ex.submit(_run, "max")
                    return {"name": safe_name, "every": every, "fn": "all", "mean": "points", **more,
                            "series_mean": mean_f.result(), "series_min": min_f.result(),
                            "series_max": max_f.result()}
            return {"name": safe_name, "every": every, "fn": fn, "series": _run(fn), **more, **({"mean": "points"} if fn == "mean" else {})}
        except Exception as ex:  # noqa: BLE001
            return self._not_answered(ex)
        finally:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass

    def history_export(self, bucket: Optional[str], device_tag: Optional[str], aggregate: bool, group: str,
                       every: int, hold: float, stop: threading.Event):
        """What reads this source for a file, until ``stop`` is set (outputs/history_export.py)."""
        from multibus.outputs.history_export import Export, Gentle
        return Export(self._reader(), bucket or self.config.bucket,
                      lambda name: self._where(name, device_tag, aggregate, group), every, hold, Gentle(stop, self._not_answered))

    def names_kept(self, bucket: Optional[str], device_tag: str) -> List[str]:
        """Every measurement name this device has in the database and in its 5-minute archive, whatever
        the gateway measures today (F12). Read from the index, not from the points. Raises when the
        database does not answer."""
        return self._kept(bucket, 'name', f'r["device"] == "{history_archive.flux_text(device_tag)}" and r["_field"] == "value"')

    def totals_kept(self, bucket: Optional[str], endpoint_id: str, group: str = '') -> List[str]:
        """The same for an installation: each of its totals is a field of its own. ``group`` names a
        later group of it, as a question to the history does."""
        where, _field = self._where('', endpoint_id, True, group)
        found = self._kept(bucket, '_field', where[len(' and '):])
        # the archive keeps its parts beside each total (mean, and its lowest, highest, … of five minutes)
        return [n for n in found if n.rpartition('__')[0] not in found]

    def _kept(self, bucket: Optional[str], tag: str, where: str) -> List[str]:
        db, txt, found = self._reader().db, history_archive.flux_text, set()
        b = bucket or self.config.bucket
        for name in (b, b + history_archive.SUFFIX):
            try:
                found.update(r['_value'][1] for r in db.rows(
                    f'import "influxdata/influxdb/schema"\nschema.tagValues(bucket: "{txt(name)}", tag: "{tag}", '
                    f'predicate: (r) => {where}, start: {history_archive.FIRST_YEAR})'))
            except history_archive.InfluxError as e:
                if name == b or e.status not in (404, 401, 403):       # no archive here, or none this token may read
                    raise
        return sorted(found)

    def _reader(self):
        """What History reads with; a new one when the connection changed."""
        from multibus.outputs.history_store import Reader
        key = (self.config.url, self.config.token, self.config.org)
        got = getattr(self, '_history_reader', None)
        if got is None or got[0] != key:
            got = self._history_reader = (key, Reader(self.config))
        return got[1]

    def _over_time(self, bucket, name, start, stop, every, device_tag, meas_filter, aggregate, group, hold):
        from multibus.outputs import history_store
        now = time.time()
        a, b = history_store.moment(start, now), min(now, history_store.moment(stop, now))
        if b <= a:
            return {"rows": [], "archived_before": None, "rest": None}
        m = re.search(r'== "(\w+)"', meas_filter)
        where, field = self._where(name, device_tag, aggregate, group, m.group(1) if m else '')
        return self._reader().series(bucket or self.config.bucket, where, field, a, b, history_store.seconds(every), hold)

    @staticmethod
    def _where(name, device_tag, aggregate, group, measurement='') -> Tuple[str, str]:
        """(the filter of a series after its field, its field)"""
        txt = history_archive.flux_text
        if aggregate:
            where = ' and r["aggregate"] == "endpoint"' + (f' and r["group"] == "{txt(group)}"' if group else ' and not exists r["group"]')
        else:
            where = f' and r["name"] == "{txt(name)}"'
        if device_tag:
            where += f' and r["device"] == "{txt(device_tag)}"'
        if measurement:
            where += f' and r["_measurement"] == "{measurement}"'
        return where, name if aggregate else 'value'

    def counters_around(self, items: List[Dict[str, Any]], midnight: float) -> List[Optional[Dict[str, Any]]]:
        """For each counter ``{bucket, device, name}``: its last value before ``midnight`` (up to 7
        days back), its first and its last since, as ``{before, first, last}`` of (value, epoch).
        None in its place: that one was not answered (a bucket gone, a silent database)."""
        from datetime import datetime, timezone

        def lit(s):
            return str(s or "").replace("\\", "").replace('"', "").replace("$", "")

        def at(t):
            return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            from influxdb_client import InfluxDBClient
            client = InfluxDBClient(url=self.config.url, token=self.config.token,
                                    org=self.config.org, timeout=5_000)
        except Exception as ex:  # noqa: BLE001
            logger.warning(f"InfluxDB: energy today not read: {ex}")
            return [None] * len(items)
        out: List[Optional[Dict[str, Any]]] = []
        until, said = time.monotonic() + 15.0, False

        def ask(flux):
            got: Dict[str, Any] = {}
            for table in client.query_api().query(flux, org=self.config.org):
                for rec in table.records:
                    if rec.get_value() is not None:
                        got[rec.values.get("result")] = (float(rec.get_value()), rec.get_time().timestamp())
            return got
        try:
            for it in items:
                if time.monotonic() > until:
                    out.append(None)
                    continue
                sel = (f'filter(fn: (r) => r["_field"] == "value" and r["name"] == "{lit(it["name"])}"'
                       + (f' and r["device"] == "{lit(it["device"])}"' if it.get("device") else '') + ')')
                src = f'from(bucket: "{lit(it.get("bucket") or self.config.bucket)}") |> range('
                parts = [("before", f'start: {at(midnight - 7 * 86400)}, stop: {at(midnight)}', 'last'),
                         ("first", f'start: {at(midnight)}', 'first'), ("last", f'start: {at(midnight)}', 'last')]
                # one point per series first (cheap: the store answers it), then the one
                # of all series (a point's poll group or address may have changed)
                flux = "\n".join(
                    f'{src}{rng}) |> {sel} |> {fn}() |> toFloat() |> group() |> sort(columns: ["_time"]) '
                    f'|> {fn}() |> keep(columns: ["_time", "_value"]) |> yield(name: "{k}")'
                    for k, rng, fn in parts)
                try:
                    out.append(ask(flux))
                except Exception as ex:  # noqa: BLE001 — the others are still asked
                    out.append(None)
                    if not said:
                        said = True
                        logger.warning(f"InfluxDB: energy today of {it['name']} not read: {str(ex)[:200]}")
            return out
        finally:
            client.close()

    def day_of_counter(self, bucket: str, device: str, name: str, midnight: float) -> Dict[str, Any]:
        """What a day counter recorded: ``before`` its last value before ``midnight`` (up to 2 days
        back, or None) and ``values``, every one since, in order; each (value, epoch). Raises when
        the database does not answer."""
        from datetime import datetime, timezone
        from influxdb_client import InfluxDBClient

        def at(t):
            return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        sel = (f'filter(fn: (r) => r["_field"] == "value" and r["name"] == "{self._flux_text(name)}"'
               + (f' and r["device"] == "{self._flux_text(device)}"' if device else '') + ')')
        src = f'from(bucket: "{self._flux_text(bucket or self.config.bucket)}") |> range('
        end = '|> toFloat() |> group() |> sort(columns: ["_time"])'
        keep = '|> keep(columns: ["_time", "_value"])'
        flux = (f'{src}start: {at(midnight - 2 * 86400)}, stop: {at(midnight)}) |> {sel} |> last() {end} |> last() {keep} '
                f'|> yield(name: "before")\n{src}start: {at(midnight)}) |> {sel} {end} {keep} |> yield(name: "values")')
        out: Dict[str, Any] = {'before': None, 'values': []}
        client = InfluxDBClient(url=self.config.url, token=self.config.token, org=self.config.org, timeout=5_000)
        try:
            for table in client.query_api().query(flux, org=self.config.org):
                for rec in table.records:
                    if rec.get_value() is None:
                        continue
                    one = (float(rec.get_value()), rec.get_time().timestamp())
                    if rec.values.get("result") == 'before':
                        out['before'] = one
                    else:
                        out['values'].append(one)
        finally:
            client.close()
        return out

    def query_rule_events(self, rule: str, device_tag: str, hours: int,
                          bucket: Optional[str] = None, limit: int = 500) -> Dict:
        """A rule's decisions on one unit in the last ``hours``, newest first, and
        ``before``: the last one older than that (up to 90 days), for what stood when the time
        shown begins. ``{"events": [...], "before": {...}|None, "more": bool}`` or ``{"error": ...}``."""
        if not self.config.enabled:
            return {"error": "influxdb disabled"}
        hours, limit = max(1, min(int(hours), 24 * 366)), max(1, min(int(limit), 2000))
        src = (f'from(bucket: "{self._flux_text(bucket or self.config.bucket)}")\n'
               '  |> range({range})\n'
               f'  |> filter(fn: (r) => r["_measurement"] == "rule_event" and r["rule"] == "{self._flux_text(rule)}"'
               f' and r["device"] == "{self._flux_text(device_tag)}")\n'
               # the tags stay as columns by themselves; naming one here fails the whole query as soon as
               # one point lacks it, and a decision that sent nothing has no `result`
               '  |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")\n'
               # "result" is also the name of a column of the answer itself
               '  |> map(fn: (r) => ({r with outcome: if exists r.result then r.result else ""}))\n  |> drop(columns: ["result"])\n'
               '  |> group()\n  |> sort(columns: ["_time"], desc: true)\n  |> limit(n: {n})')

        def row(rec):
            v = rec.values
            return {"ts": round(rec.get_time().timestamp(), 3),
                    **{k: v.get("outcome" if k == "result" else k)
                       for k in ("state", "action", "result", "reason", "result_reason", "signal", "want_value", "actual", "command", "param", "unit", "signal_unit")
                       if v.get("outcome" if k == "result" else k) not in (None, "")}}
        got = self._run_pq_query(src.replace('{range}', f'start: -{hours}h').replace('{n}', str(limit + 1)), row, "events")
        if "error" in got:
            return got
        before = self._run_pq_query(src.replace('{range}', f'start: -{hours + 90 * 24}h, stop: -{hours}h')
                                    .replace('{n}', '1'), row, "events")
        rows = got["events"]
        return {"events": rows[:limit], "more": len(rows) > limit,
                "before": next(iter(before.get("events") or []), None)}

    @staticmethod
    def _flux_text(value: Any) -> str:
        """``value`` inside a Flux string: a name is asked as it was written, only escaped."""
        text = re.sub(r'[\x00-\x1f]', '', str(value))
        return text.replace('\\', '\\\\').replace('"', '\\"').replace('${', '\\${')

    def energy_report(self, year: int, month: int, regs: list,
                      tz: str = "Europe/Bucharest",
                      bucket: Optional[str] = None,
                      device_tag: Optional[str] = None,
                      marks: Any = ()) -> Dict:
        """What each cumulative counter counted in a local calendar month, whole and per day.
        ``regs`` = list of ``{name,label,unit,div}`` (div scales the raw unit, e.g. Wh→kWh with
        div=1000), with ``daily`` when the counter is a day's total; ``marks``: when the hardware was
        replaced (epoch). Returns ``{year,month,totals:[...],daily:[...]}`` or ``{"error": ...}``.
        A figure known only in part carries ``partial`` and why (ADR-0070)."""
        if not self.config.enabled:
            return {"error": "influxdb disabled"}
        from datetime import datetime, timedelta
        from .energy_month import count
        try:
            from zoneinfo import ZoneInfo
            loc, utc = ZoneInfo(tz), ZoneInfo("UTC")
        except Exception as ex:  # noqa: BLE001
            return {"error": f"timezone unavailable: {ex}"}
        try:
            y, m = int(year), int(month)
            if not (1 <= m <= 12):
                return {"error": "month must be 1..12"}
            start_l = datetime(y, m, 1, tzinfo=loc)
            end_l = datetime(y + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1, tzinfo=loc)
            s = start_l.astimezone(utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            e = end_l.astimezone(utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception as ex:  # noqa: BLE001
            return {"error": f"bad month: {ex}"}
        try:
            from influxdb_client import InfluxDBClient
            client = InfluxDBClient(url=self.config.url, token=self.config.token,
                                    org=self.config.org, timeout=15_000)
        except Exception as ex:  # noqa: BLE001
            return self._not_answered(ex)

        def _q(flux):
            return [r for t in client.query_api().query(flux, org=self.config.org) for r in t.records]

        q_bucket = re.sub(r'[^A-Za-z0-9_\-. ]', "", str(bucket)) if bucket else self.config.bucket
        dev_pred = ""
        if device_tag:
            dev_pred = f' and r["device"]=="{self._flux_text(device_tag)}"'
        totals, daily = [], []
        raw_from = ""              # RFC3339, on a quarter: older than this only the archive knows
        try:
            if time.time() - start_l.timestamp() > 20 * 86400:
                try:
                    reach = self._reader().reach(q_bucket)
                except Exception as ex:  # noqa: BLE001 — the month itself says whether the database answers
                    logger.debug("InfluxDB: archive of %s not looked at: %s", q_bucket, ex)
                    reach = {}
                if reach:
                    raw_from = history_archive.iso(-(-reach['first_raw'] // 900) * 900)
            for spec in regs:
                nm = str(spec.get("name") or "")
                if not nm:
                    continue
                div = float(spec.get("div", 1)) or 1.0
                label, unit = spec.get("label", nm), spec.get("unit", "")
                src = f'from(bucket:"{q_bucket}") |> range('
                sel = (f') |> filter(fn:(r)=> r["name"]=="{self._flux_text(nm)}" and r["_field"]=="value"{dev_pred}) ')
                end = '|> toFloat() |> group() |> keep(columns:["_time","_value"]) |> sort(columns:["_time"])'
                earlier = (start_l.astimezone(utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")

                def _both(a, b, then):
                    """The stretch from the raw points, and from the archive what is older than them."""
                    if not raw_from or raw_from <= a:
                        return _q(f'{src}start:{a}, stop:{b}{sel}{then} {end}')
                    cut = min(raw_from, b)
                    old = (f'from(bucket:"{q_bucket}{history_archive.SUFFIX}") |> range(start:{a}, stop:{cut}'
                           + sel.replace('r["_field"]=="value"', 'r["_field"]=="value__last"') + f'{then} {end}')
                    return _q(old) + (_q(f'{src}start:{cut}, stop:{b}{sel}{then} {end}') if cut < b else [])
                was = _both(earlier, s, '|> last()')
                # the last reading of every quarter of an hour, at that quarter's end (the store
                # answers this form from its index: 0.1 s a month, window() |> last() takes 0.8)
                rows = _both(s, e, '|> aggregateWindow(every:15m, fn:last, createEmpty:false)')
                read = [(min(r.get_time().timestamp() - 1, time.time()), float(r.get_value()))
                        for r in rows if r.get_value() is not None]
                opening = [(r.get_time().timestamp(), float(r.get_value())) for r in was if r.get_value() is not None]
                got = count(read, max(opening) if opening else None, start_l.timestamp(), end_l.timestamp(), loc,
                            daily=bool(spec.get("daily")), marks=marks, now=time.time())
                total = {"name": spec.get("name"), "label": label, "unit": unit,
                         "delta": None if got['total'] is None else round(got['total'] / div, 3)}
                if got['resets']:
                    total["resets"] = [datetime.fromtimestamp(t, loc).isoformat(timespec="minutes") for t in got['resets']]
                for k in ('since', 'until'):
                    if got[k] is not None:
                        total[k] = datetime.fromtimestamp(got[k], loc).isoformat(timespec="minutes")
                if got['resets'] or got['since']:
                    total["partial"] = True
                if round(got['unassigned'] / div, 3):
                    total["unassigned"] = round(got['unassigned'] / div, 3)
                totals.append(total)
                daily.append({"name": spec.get("name"), "label": label, "unit": unit, "days": [
                    {"date": d, "delta": None if v is None else round(v / div, 3),
                     **({"partial": True} if d in got['short'] else {})} for d, v in got['days'].items()]})
        except Exception as ex:  # noqa: BLE001
            return self._not_answered(ex)
        finally:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass
        return {"year": y, "month": m, "start": s, "stop": e, "totals": totals, "daily": daily}


# ── the ONE line-protocol schema — module functions so OFFLINE writers (the
# backfill cron) emit byte-identical series to the live publisher (external
# audit B3: backfill used to transcribe this schema by hand and drifted
# into a parallel, invisible series) ────────────────────────────────────────

def get_measurement(register: SelectedRegister) -> str:
    """Get InfluxDB measurement name for a register."""
    if register.influxdb_measurement:
        return register.influxdb_measurement

    # A canonical register name is the authoritative source — consult the
    # dictionary before the unit heuristic, which otherwise misfiles fields
    # the unit can't disambiguate (power_factor/diagnostics → the fallback,
    # apparent energy 'kVAh' → 'power_apparent' via the 'va' substring).
    from multibus.catalog.canonical_fields import measurement_for
    m = measurement_for(getattr(register, 'name', '') or '')
    if m:
        return m

    unit = register.unit.lower() if register.unit else ''
    # MOST-SPECIFIC first: 'v' is a substring of 'va'/'var'/'varh', 'w' of
    # 'wh', 'var' of 'varh' — so energy (…h) and reactive/apparent must be
    # tested before the bare V/A/W, else e.g. 'VA' matches 'v' → voltage.
    if 'varh' in unit:
        return 'energy_reactive'
    elif 'wh' in unit:
        return 'energy_active'
    elif 'var' in unit:
        return 'power_reactive'
    elif 'va' in unit:
        return 'power_apparent'
    elif 'hz' in unit:
        return 'frequency'
    elif 'w' in unit:
        return 'power_active'
    elif 'v' in unit:
        return 'voltage'
    elif 'a' in unit:
        return 'current'
    elif '%' in unit:
        return 'percentage'
    # nothing above knows it (a temperature, a pressure, a state): the row's
    # own section, so one device's fields are never filed under another's name
    return _measurement_slug(getattr(register, 'category', '') or '') or 'other'


def _measurement_slug(text: str) -> str:
    """A template section as a measurement name: accents folded
    (Températures → temperatures), anything else outside a-z 0-9 _ → _."""
    import unicodedata
    folded = unicodedata.normalize('NFKD', str(text)).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9_]+', '_', folded.strip().lower()).strip('_')[:64]

def get_tags(register: SelectedRegister,
         device_tag: Optional[str] = None) -> Dict[str, str]:
    """Get InfluxDB tags for a register. ``device_tag`` is the per-device
    tag value (Tier 2); None = the historical default, which device #1
    also passes explicitly — lines stay byte-identical."""
    tags = {
        'device': device_tag or 'janitza_umg512',
        'address': str(register.address),
        'name': register.name,
    }

    # its own tags never displace what says whose value it is (CX-INFLUX-04)
    for key, value in (register.influxdb_tags or {}).items():
        tags.setdefault(key, value)

    return tags

def _enum_numeric_code(register, label):
    """The raw numeric code behind a decoded enum label. The human text stays in the
    historical (string) field and this code is exposed under a distinct, conflict-free
    ``<field>_code`` numeric companion (INFLUX-ENUM-2). Reverse-maps the register's
    enum first, then falls back to the trailing ``(n)`` the decoder always appends
    (mapped labels and ``unknown (n)`` both carry it). Returns None for a value with
    no recoverable code (e.g. a ``bits`` join) — the caller then writes no code."""
    enum = getattr(register, "enum", None)
    if enum:
        for k, v in enum.items():
            if str(v) == str(label):
                try:
                    return int(k)
                except (TypeError, ValueError):
                    pass
    m = re.search(r"\((\d+)\)\s*$", str(label))
    return int(m.group(1)) if m else None


def build_point(register: SelectedRegister, safe_val: Any, ts: float,
            poll_group: Optional[str] = None,
            extra_tags: Dict[str, str] = None,
            device_tag: Optional[str] = None):
    """Build a Point stamped with the Modbus poll time (not the flush time),
    so batching latency never skews the series and buffered replay lands the
    point exactly where it was measured."""
    from influxdb_client import Point, WritePrecision

    point = Point(get_measurement(register))
    tags = get_tags(register, device_tag)
    for tag_key, tag_value in tags.items():
        point = point.tag(tag_key, tag_value)
    if extra_tags:
        # device-wide tags never displace the identity tags (device/address/
        # name) nor a tag the register itself declares — the specific wins
        for tag_key, tag_value in extra_tags.items():
            if tag_key not in tags and tag_key != 'poll_group':
                point = point.tag(tag_key, tag_value)
    if poll_group:
        point = point.tag('poll_group', poll_group)

    # strip only the Janitza '_G_' PREFIX (audit DP-27: the unanchored
    # replace also collapsed an interior '_g_', letting two different
    # names share one field; verified identical on every live name)
    _name_l = register.name.lower().replace('[', '_').replace(']', '')
    field_name = _name_l[3:] if _name_l.startswith('_g_') else _name_l
    # a number shown as text (format: "05:55") is stored as the number it is: the
    # field was a float before the map had a format, and stays one (DEYE-FMT-1)
    safe_val = numeric_value(safe_val)
    if isinstance(safe_val, (int, float)):
        point = point.field(field_name, float(safe_val))
        point = point.field('value', float(safe_val))
    else:
        # enum/bits decode to text. InfluxDB fixes a field's type on first write,
        # and existing databases hold every enum/bits field as a STRING, so the column is typed `string`. Writing a numeric code there now
        # is a float-vs-string conflict and the point is DROPPED (INFLUX-ENUM-2). So keep the historical field a STRING — existing
        # dashboards and the series stay intact — and expose the numeric value under a
        # distinct, conflict-free <field>_code companion for numeric graphing (recovered
        # from the enum map or the trailing "(n)"; absent for an unrecoverable bits join).
        point = point.field(field_name, str(safe_val))
        code = _enum_numeric_code(register, safe_val)
        if code is not None:
            point = point.field(field_name + "_code", float(code))
    return point.time(int(ts * 1e9), WritePrecision.NS)
