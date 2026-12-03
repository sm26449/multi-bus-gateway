# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""Outputs: the northbound publishers and sinks — MQTT, InfluxDB, REST push,
the OPC UA server (``opcua/``), the alert pipeline (``alerting/``) and the virtual
meters. The Virtual BMS is its own package, ``multibus/vbms/`` (ADR-0052)."""
