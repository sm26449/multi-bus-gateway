# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Alerting: from a detected condition to a delivered alert (ADR-0043, ADR-0052).

Detection
* ``threshold_engine.py`` — a register's visual thresholds as alert events, with hysteresis.
* ``alarm_alerts.py`` — what a device's template alarm fields say is wrong.
* ``vmeter_alerts.py`` — virtual meters that stop answering or go stale (VM-ALERT-1).
* ``alert_harvest.py`` — the event harvester: folds subsystem events into the event log and
  fires alerts off them (logs as ``multibus.api``).

Delivery
* ``alerts.py`` — ``AlertManager``: MQTT, webhook and alertd channels, rate limits.
* ``alertd_client.py`` — ``POST /v1/fire`` to alertd (Klopot).
* ``alertd_catalog.py`` — MBG's alertd notification types and the importable YAML pack.

Nothing is re-exported here.
"""
