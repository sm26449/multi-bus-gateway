#!/bin/bash
# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
#
# Chromium in a network of its own, so that it does not see the host's. Chromium drops
# every open request ("net::ERR_NETWORK_CHANGED", "Failed to fetch") when an address of
# the host comes or goes, and each container that starts or stops beside a script is one.
# In here nothing changes: a loopback, one still address so the page is "online", and the
# gateway's two ports carried over a unix socket. Playwright speaks to it over pipes.
#
#   REAL_CHROMIUM=<chrome> E2E_PORT=18711 CHROMIUM_PATH=tools/e2e/lib/quiet_chromium.sh node x_e2e.mjs
#
# Where that is not allowed (no root, no unshare) it is the plain Chromium.
HERE=$(cd "$(dirname "$0")" && pwd)
PORTS="${E2E_PORT:?} $((E2E_PORT + 1))"
quiet() { ip link set lo up && ip link add still0 type dummy && ip addr add 192.0.2.2/24 dev still0 && ip link set still0 up; }
if [ "${1:-}" = --inside ]; then
  shift
  quiet || exit 1
  node "$HERE/quiet_ports.mjs" in "$QUIET_DIR" $PORTS 3<&- 4>&- &
  P=$!
  for _ in $(seq 1 100); do [ -e "$QUIET_DIR/ready" ] && break; sleep 0.05; done
  "$REAL_CHROMIUM" "$@"; rc=$?
  kill $P 2>/dev/null
  exit $rc
fi
unshare -n bash -c "$(declare -f quiet); quiet" 2>/dev/null || exec "$REAL_CHROMIUM" "$@"
export QUIET_DIR=$(mktemp -d)
node "$HERE/quiet_ports.mjs" out "$QUIET_DIR" $PORTS 3<&- 4>&- &
P=$!
trap 'kill $P 2>/dev/null; rm -rf "$QUIET_DIR"' EXIT
unshare -n "$0" --inside "$@"
