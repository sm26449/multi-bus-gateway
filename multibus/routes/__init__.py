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
"""API route modules — the 273 routes of ``create_api()`` split by domain.

Each module exposes ``build(ctx) -> APIRouter``; ``api.py`` constructs one
``ApiCtx`` with the shared singletons and mounts every router with
``app.include_router``. Paths are IDENTICAL to the old ``@app`` registrations
(the auth/allowlist middleware guards by path, so nothing changes there).

The publishers deserve a note: ``/api/config/apply`` can REPLACE
``mqtt_publisher``/``influxdb_publisher`` (it creates a new one when a sink is
enabled after boot). Inside ``create_api`` the publishers live in a
``PublisherHolder`` (``outputs/holder.py``, ADR-0038); apply MUTATES
``holder.mqtt``/``holder.influx`` in place rather than rebinding a name, so the
closures still inside the god-function read the fresh object at send time.
Route modules can't see the holder, so the same apply handler also mirrors the
new object into ``ctx``. Routers must therefore read publishers from
``ctx.<name>`` AT REQUEST TIME — never grab them once in ``build()``.
"""
from __future__ import annotations


class ApiCtx:
    """Shared state handed to route modules.

    Attributes (stable singletons unless noted):
      app                FastAPI — for app.state lookups (e.g. vmeter_manager)
      config             Config — YAML config manager
      template_registry  TemplateRegistry — device-template library
      current_values     dict — the primary device's live store (legacy alias)
      last_update        dict — {'timestamp': iso} stamped by the poller callback
      modbus_client      ModbusClient|None — the PRIMARY's client (stable ref;
                         mutated in place by config updates, never rebound)
      registry           DeviceRegistry — device pairs + per-device stores
      calc_engine        CalcEngine — calculated registers runtime
      event_log          EventLog — persisted event ring
      alert_mgr          AlertManager — alerting channels/state
      auth_state         auth.AuthState — sessions/lockout
      api_key            str — optional API key ("" when unset)
      service_tokens     service_tokens.ServiceTokens — named tokens for programs
      mqtt_publisher     MQTTPublisher|None — MUTABLE: a mirror of the
                         PublisherHolder, refreshed by /api/config/apply
      influxdb_publisher InfluxDBPublisher|None — MUTABLE: a mirror of the
                         PublisherHolder, refreshed by /api/config/apply
      audit_log          AuditLog — append-only who-changed-what trail
      ip_allowed         callable(str)->bool — the api.py allowlist check;
                         WS routes must call it (HTTP middleware skips WS scopes)
      rule_fields_changed callable() — a device's readable names changed (a
                         register selection saved): rules' `inputs` judged afresh
      dependents_of      callable(kind, id) -> {blocking, follows} — what uses a
                         device, an installation or a template (dependents.py)
      mutation_lock      the device-mutation lock: a delete that must not
                         interleave with a device create or edit takes it
      bundle_guard       callable() -> context manager: held by an import/restore from
                         its pre-op snapshot to the end of its reload (A5-08)
      entry_lock         callable(device id) -> threading.Lock|None — the lock a
                         checked device write holds (ADR-0030); a bus-wide
                         edit tries every one of its devices' without waiting
      device_write       decorator: a /api/devices/{device_id} route that
                         changes the stored entry (If-Match, ETag; ADR-0030)
      device_write_query decorator: the same for a route naming its device by
                         the `device` query parameter (the PQ recorder)
      device_runtime     decorator: one that acts but stores nothing (the
                         ETag said, never 412)
      status_feeds       {name: view} — the Status page's feeds, each named by the
                         route module that serves it (``_shared.feeds_status``);
                         ``/api/attention`` asks them all
      write_primary_modbus callable(conn dict) — Settings → Modbus: the
                         primary's connection judged and written as its
                         PUT / PATCH do (422 HTTPException when refused)
    """

    def __init__(self, **kw):
        self.__dict__.update(kw)
