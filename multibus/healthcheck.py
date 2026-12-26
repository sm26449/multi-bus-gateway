# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The container's health probe: exit 0 when /health answers 200 on this port, over http or, with
``ui.tls.enabled``, over https (the certificate is the gateway's own: not checked on loopback).
Run as a file (``python -I multibus/healthcheck.py``) from the application's folder."""
import os
import ssl
import sys
import urllib.error
import urllib.request


def healthy(port: str, timeout: float = 4.0) -> bool:
    for scheme in ('http', 'https'):
        ctx = ssl._create_unverified_context() if scheme == 'https' else None
        try:
            with urllib.request.urlopen(f'{scheme}://localhost:{port}/health', timeout=timeout, context=ctx) as r:
                return r.status == 200
        except urllib.error.HTTPError:
            return False                 # it answered: 503, a virtual meter is down
        except Exception:  # noqa: BLE001 — no plain http there: a TLS port, or nobody
            continue
    return False


def port(config: str = 'config/config.yaml') -> str:
    """The port the gateway listens on: UI_PORT when it is a number (the loader ignores another),
    else the file's ``ui.port``, else 8080."""
    env = os.environ.get('UI_PORT', '').strip()
    if env.isdigit():
        return env
    try:
        import yaml
        with open(config, encoding='utf-8') as f:
            return str(int(yaml.safe_load(f)['ui']['port']))
    except Exception:  # noqa: BLE001 — no file, no such key, not readable here
        return '8080'


if __name__ == '__main__':
    sys.exit(0 if healthy(port()) else 1)
