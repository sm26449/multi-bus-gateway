# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""WORDS-1: a database or a bridge that does not answer is said in words with a code for the
page's language; the library's own text is in the log only."""
import errno
import logging
import urllib.error

import pytest
from fastapi import HTTPException

from multibus.core import why
from multibus.core.config import InfluxDBConfig
from multibus.outputs.influxdb_publisher import InfluxDBPublisher
from multibus.routes._shared import influx_failed
from multibus.transports.serial import bridges

RAW = "HTTPConnectionPool(host='db', port=8086): Max retries exceeded"


def _lib(name, module="urllib3.exceptions", text=RAW, **attrs):
    e = type(name, (Exception,), {"__module__": module})(text)
    for k, v in attrs.items():
        setattr(e, k, v)
    return e


@pytest.mark.parametrize("e,code", [
    (_lib("NameResolutionError"), "unknown_name"), (_lib("ReadTimeoutError"), "timed_out"),
    (_lib("MaxRetryError"), "connect_failed"), (ConnectionRefusedError(errno.ECONNREFUSED, "x"), "refused"),
    (_lib("ApiException", "influxdb_client.rest", status=401), "db_login"),
    (_lib("ApiException", "influxdb_client.rest", status=404), "db_missing"),
    (_lib("ApiException", "influxdb_client.rest", status=500), "db_failed"), (ValueError(RAW), "db_failed"),
])
def test_what_the_database_client_raises_is_said_in_words(e, code):
    r = why.said_db(e, "db:8086")
    assert r.code == code and "HTTPConnection" not in r and "db:8086" in r


def test_a_history_read_that_fails_keeps_the_raw_text_for_the_log(caplog):
    p = object.__new__(InfluxDBPublisher)
    p.config = InfluxDBConfig(url="http://db:8086")
    with caplog.at_level(logging.WARNING):
        res = p._not_answered(_lib("MaxRetryError"))
    assert res["why"]["code"] == "connect_failed" and "HTTPConnection" not in res["error"] and RAW in caplog.text
    e = influx_failed(res)
    assert isinstance(e, HTTPException) and e.status_code == 502 and e.detail == res
    assert influx_failed({"error": "InfluxDB disabled"}).status_code == 503
    assert influx_failed({"error": "bad range"}).detail == "bad range"


def test_a_bridge_out_of_reach_is_said_in_words(monkeypatch):
    def gone(*a, **k):
        raise urllib.error.URLError(OSError(errno.ENETUNREACH, "Network is unreachable"))
    monkeypatch.setattr("urllib.request.urlopen", gone)
    with pytest.raises(bridges.BridgeApiError) as x:
        bridges.api_post({"id": "b", "host": "192.0.2.9", "type": "x"}, "k", "serial", {})
    assert why.wire(x.value.text)["code"] and "urlopen" not in str(x.value) and "Errno" not in str(x.value)
