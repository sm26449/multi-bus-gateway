# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The Virtual BMS: MBG speaks a battery CAN protocol to an inverter (ADR-0037, ADR-0045).

An independent sibling of ``control``, ``outputs`` and ``devices`` (ADR-0052): it never imports
them and they never import it; what it needs from them is injected by ``create_api``. It reaches
the bus only through ``transports`` and ``codec``.

* ``vbms.py`` — ``VirtualBms`` (frames from canonical values through a CAN profile) and
  ``VbmsRuntime`` (the timed transmit loop behind the arm gate).
* ``vbms_manager.py`` — ``VbmsManager``, the in-process executor: one instance per
  ``config.virtual_bms`` entry, arm/disarm, reconcile, persisted admission state.
* ``vbms_bank.py`` — live bank aggregation over the real packs.
* ``vbms_admission.py`` — which packs a bank may count on, and how fast its limits may rise.
* ``vbms_control.py`` — the EMS/MQTT control plane (a command is a ceiling, never a bypass).
* ``vbms_registry.py`` — the shared port registry, source eligibility, save-time validation.
* ``vbms_wiring.py`` — adapters to the live value store, templates and the MQTT publisher.

HTTP: ``multibus/routes/vbms.py``. Tests: ``tests/vbms/``. Nothing is re-exported here.
"""
