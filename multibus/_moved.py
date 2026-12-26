# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Old import paths of moved modules → the module that lives there now (ADR-0049).

The phase-0 structure moves (ADR-0034) left one ``sys.modules`` shim FILE per moved
module at its old path. This table replaces those files: :class:`_MovedFinder`
(installed by ``multibus/__init__.py``) answers an import of an old path with the
SAME module object as the new path, so ``mock.patch("multibus.rtu_tap.x")``,
object patches and the conftest resets keep hitting the real module. A sub-path
of a moved package (``multibus.opcua.server``) maps by prefix, so no second copy
is ever loaded. ``python -m <old path>`` runs the new module's code (as
``__main__`` with ``__package__ == "multibus"``: fine for absolute imports, which
the one CLI here — ``vendors/backfill.py`` — uses; prefer ``-m <new path>``).
``-m`` is supported only for the flat old paths of that era: an old path under
``multibus.outputs`` (ADR-0052) is for imports and patches only, and no reload
keeps class identity under either name.

Package code must import the NEW path (tests/refactor/test_moved_aliases.py).
A new move adds one line here. Entries have no removal date: one goes
only when nothing imports the old path any more (scripts, the image's entry point and
the bench included).

Imports nothing heavy: ``import multibus`` must stay light.
"""
from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import importlib.util
import sys

MOVED: dict[str, str] = {
    # P0.4 / S1 — transports/can
    "multibus.can_client": "multibus.transports.can.can_client",
    "multibus.can_interfaces": "multibus.transports.can.can_interfaces",
    "multibus.can_link": "multibus.transports.can.can_link",
    # P0.4 / S2 — transports/http + transports/mqtt
    "multibus.http_client": "multibus.transports.http.http_client",
    "multibus.mqtt_input": "multibus.transports.mqtt.mqtt_input",
    "multibus.mqtt_link": "multibus.transports.mqtt.mqtt_link",
    # P0.4 / S3 — vendors
    "multibus.seplos_v2": "multibus.vendors.seplos_v2",
    "multibus.pq_recorder": "multibus.vendors.pq_recorder",
    "multibus.backfill": "multibus.vendors.backfill",
    # P0.5 / S4 — lifecycle
    "multibus.config_mirror": "multibus.lifecycle.config_mirror",
    "multibus.dependents": "multibus.lifecycle.dependents",
    "multibus.snapshots": "multibus.lifecycle.snapshots",
    "multibus.state_mirror": "multibus.lifecycle.state_mirror",
    # P0.5 / S5 — commissioning
    "multibus.bus_scan": "multibus.commissioning.bus_scan",
    "multibus.component_discover": "multibus.commissioning.component_discover",
    "multibus.discovery": "multibus.commissioning.discovery",
    "multibus.mqtt_discovery": "multibus.commissioning.mqtt_discovery",
    "multibus.preview": "multibus.commissioning.preview",
    # P0.5 / S6 — transports/serial
    "multibus.bridge_diag": "multibus.transports.serial.bridge_diag",
    "multibus.bridge_guard": "multibus.transports.serial.bridge_guard",
    "multibus.bridges": "multibus.transports.serial.bridges",
    "multibus.bus_claims": "multibus.transports.serial.bus_claims",
    "multibus.serial_inventory": "multibus.transports.serial.serial_inventory",
    "multibus.serial_ports": "multibus.transports.serial.serial_ports",
    # P0.5 / S7 — transports/modbus
    "multibus.bus_trace": "multibus.transports.modbus.bus_trace",
    "multibus.device_setup": "multibus.transports.modbus.device_setup",
    "multibus.modbus_client": "multibus.transports.modbus.modbus_client",
    "multibus.rtu_tap": "multibus.transports.modbus.rtu_tap",
    # P0.6 / S8 — control
    "multibus.arbiter": "multibus.control.arbiter",
    "multibus.command_dispatch": "multibus.control.command_dispatch",
    "multibus.commands": "multibus.control.commands",
    "multibus.input_check": "multibus.control.input_check",
    "multibus.rules": "multibus.control.rules",
    "multibus.rules_runtime": "multibus.control.rules_runtime",
    "multibus.sequences": "multibus.control.sequences",
    "multibus.write_lease": "multibus.control.write_lease",
    # P0.6 / S9 — outputs
    "multibus.alarm_alerts": "multibus.outputs.alerting.alarm_alerts",
    "multibus.alerts": "multibus.outputs.alerting.alerts",
    "multibus.influxdb_publisher": "multibus.outputs.influxdb_publisher",
    "multibus.mqtt_publisher": "multibus.outputs.mqtt_publisher",
    "multibus.rest_push": "multibus.outputs.rest_push",
    "multibus.threshold_engine": "multibus.outputs.alerting.threshold_engine",
    "multibus.virtual_meter": "multibus.outputs.virtual_meter",
    "multibus.virtual_meter_manager": "multibus.outputs.virtual_meter_manager",
    "multibus.opcua": "multibus.outputs.opcua",
    "multibus.opcua.server": "multibus.outputs.opcua.server",
    # P0.7 / S10 — codec
    "multibus.register_parser": "multibus.codec.register_parser",
    "multibus.value_decode": "multibus.codec.value_decode",
    "multibus.encoder": "multibus.codec.encoder",
    "multibus.counter_filter": "multibus.codec.counter_filter",
    "multibus.can_signal": "multibus.codec.can_signal",
    # P0.7 / S11 — catalog
    "multibus.attribute_catalog": "multibus.catalog.attribute_catalog",
    "multibus.attributes": "multibus.catalog.attributes",
    "multibus.canonical_fields": "multibus.catalog.canonical_fields",
    "multibus.csv_import": "multibus.catalog.csv_import",
    "multibus.device_kind": "multibus.catalog.device_kind",
    "multibus.device_template": "multibus.catalog.device_template",
    "multibus.device_types": "multibus.catalog.device_types",
    "multibus.display": "multibus.catalog.display",
    "multibus.template_facts": "multibus.catalog.template_facts",
    "multibus.template_refresh": "multibus.catalog.template_refresh",
    "multibus.yaml_import": "multibus.catalog.yaml_import",
    # P0.7 / S12 — devices
    "multibus.bus_line": "multibus.devices.bus_line",
    "multibus.buses": "multibus.devices.buses",
    "multibus.calc_engine": "multibus.devices.calc_engine",
    "multibus.conn_advanced": "multibus.devices.conn_advanced",
    "multibus.connection_matrix": "multibus.devices.connection_matrix",
    "multibus.connection_spec": "multibus.devices.connection_spec",
    "multibus.device_patch": "multibus.devices.device_patch",
    "multibus.device_registry": "multibus.devices.device_registry",
    "multibus.device_runtime": "multibus.devices.device_runtime",
    "multibus.device_seed": "multibus.devices.device_seed",
    "multibus.device_summary": "multibus.devices.device_summary",
    "multibus.endpoint_aggregator": "multibus.devices.endpoint_aggregator",
    "multibus.linked_meter": "multibus.devices.linked_meter",
    "multibus.meter_links": "multibus.devices.meter_links",
    "multibus.meter_only": "multibus.devices.meter_only",
    "multibus.multi_source": "multibus.devices.multi_source",
    "multibus.save_merge": "multibus.devices.save_merge",
    "multibus.source_arbiter": "multibus.devices.source_arbiter",
    "multibus.topic_prefix": "multibus.devices.topic_prefix",
    # P0.7 / S13 — core
    "multibus.audit": "multibus.core.audit",
    "multibus.clock": "multibus.core.clock",
    "multibus.config": "multibus.core.config",
    "multibus.config_store": "multibus.core.config_store",
    "multibus.event_log": "multibus.core.event_log",
    "multibus.expressions": "multibus.core.expressions",
    "multibus.identity": "multibus.core.identity",
    "multibus.redact": "multibus.core.redact",
    "multibus.role": "multibus.core.role",
    "multibus.sun": "multibus.core.sun",
    "multibus.text_check": "multibus.core.text_check",
    "multibus.tombstone_store": "multibus.core.tombstone_store",
    # ADR-0052 — the Virtual BMS package and outputs/alerting
    "multibus.outputs.vbms": "multibus.vbms.vbms",
    "multibus.outputs.vbms_admission": "multibus.vbms.vbms_admission",
    "multibus.outputs.vbms_bank": "multibus.vbms.vbms_bank",
    "multibus.outputs.vbms_control": "multibus.vbms.vbms_control",
    "multibus.outputs.vbms_manager": "multibus.vbms.vbms_manager",
    "multibus.outputs.vbms_registry": "multibus.vbms.vbms_registry",
    "multibus.outputs.vbms_wiring": "multibus.vbms.vbms_wiring",
    "multibus.outputs.alerts": "multibus.outputs.alerting.alerts",
    "multibus.outputs.alertd_client": "multibus.outputs.alerting.alertd_client",
    "multibus.outputs.alertd_catalog": "multibus.outputs.alerting.alertd_catalog",
    "multibus.outputs.alarm_alerts": "multibus.outputs.alerting.alarm_alerts",
    "multibus.outputs.alert_harvest": "multibus.outputs.alerting.alert_harvest",
    "multibus.outputs.vmeter_alerts": "multibus.outputs.alerting.vmeter_alerts",
    "multibus.outputs.threshold_engine": "multibus.outputs.alerting.threshold_engine",
}


def _target(fullname: str) -> str | None:
    """The new dotted path for an old one, or None. Exact match first, then the
    longest moved package that is a prefix (``multibus.opcua.x`` → its new home)."""
    new = MOVED.get(fullname)
    if new is not None:
        return new
    head = fullname.rpartition(".")[0]
    while head:
        if head in MOVED:
            return MOVED[head] + "." + fullname[len(head) + 1:]
        head = head.rpartition(".")[0]
    return None


class _AliasLoader(importlib.abc.Loader):
    def __init__(self, new: str, real_spec):
        self.new = new
        self.real_spec = real_spec

    def create_module(self, spec):
        # the real module, imported (once) under its own name — identity, not a copy
        module = importlib.import_module(self.new)
        self._own_spec = module.__spec__  # importlib overwrites it after this returns
        return module

    def exec_module(self, module):
        # already executed under its real name. importlib stamped the alias spec
        # on it while binding the old name; give the module its own spec back.
        module.__spec__ = self._own_spec

    def get_code(self, fullname):
        # ``python -m <old path>``: runpy asks for code to run as __main__
        return self.real_spec.loader.get_code(self.new)

    def is_package(self, fullname):
        return self.real_spec.submodule_search_locations is not None


class _MovedFinder(importlib.abc.MetaPathFinder):
    """First on ``sys.meta_path`` but answers only the old paths in MOVED, so a
    stale directory left at an old path (e.g. a ``__pycache__``-only
    ``multibus/opcua/``) cannot be picked up as a namespace package instead."""

    def find_spec(self, fullname, path=None, target=None):
        if not fullname.startswith("multibus."):
            return None
        new = _target(fullname)
        if new is None:
            return None
        real = importlib.util.find_spec(new)
        if real is None:
            return None
        loader = _AliasLoader(new, real)
        # origin: runpy sets argv[0] from it under ``python -m``
        return importlib.machinery.ModuleSpec(fullname, loader, origin=real.origin,
                                              is_package=loader.is_package(fullname))


def install() -> None:
    if not any(isinstance(f, _MovedFinder) for f in sys.meta_path):
        sys.meta_path.insert(0, _MovedFinder())
