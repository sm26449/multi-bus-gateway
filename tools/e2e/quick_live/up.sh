#!/bin/sh
# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
#
# The quick actions on equipment that answers: a broker, a GX over MQTT, two SunSpec inverters and a pump
# drive over Modbus, and the gateway of this checkout, on an internal docker network (no route out, no
# published port; the host reaches the gateway by its address in it).
#
#   tools/e2e/quick_live/up.sh WORKDIR PASSWORD     # prints the gateway's URL
#   MBG_TREE=<checkout> …                           # another tree's multibus/ and ui/ (an upgrade)
#   KEEP_CONFIG=1 …                                 # the configuration directory that is there goes on
#   tools/e2e/quick_live/up.sh --gw WORKDIR         # only the gateway again, same configuration
#   tools/e2e/quick_live/up.sh --down
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
TREE=${MBG_TREE:-$(cd "$HERE/../../.." && pwd)}
IMAGE=${MBG_IMAGE:-multi-bus-gateway:latest}
NET=mbg-next-net P=mbg-next NETWORK=10.231.77
CAP="--cpus=1"
down() { for n in gw gxsim sim broker; do docker rm -f "$P-$n" >/dev/null 2>&1 || true; done; docker network rm $NET >/dev/null 2>&1 || true; }
[ "$1" = --down ] && { down; exit 0; }
gw_up() {   # WORK
  docker rm -f $P-gw >/dev/null 2>&1 || true
  docker run -d --name $P-gw --network $NET --ip $NETWORK.10 --cpus=2 -e UI_HOST=0.0.0.0 -e PYTHONPATH=/clock \
    -v "$1/config":/app/config -v "$1/clock":/clock:ro -v "$TREE/multibus":/app/multibus:ro -v "$TREE/ui":/app/ui:ro \
    "$IMAGE" python main.py -c config/config.yaml >/dev/null
  for _ in $(seq 1 90); do
    [ "$(curl -s -m 2 -o /dev/null -w '%{http_code}' http://$NETWORK.10:8080/api/auth/status)" = 200 ] && { echo "http://$NETWORK.10:8080"; return 0; }
    sleep 1
  done
  docker logs $P-gw 2>&1 | tail -30 >&2; return 1
}
[ "$1" = --gw ] && { gw_up "$2"; exit $?; }
WORK=$1 PASS=$2
down
docker network create --internal --subnet $NETWORK.0/24 $NET >/dev/null
mkdir -p "$WORK/clock" "$WORK/out"
cp "$HERE/clock/sitecustomize.py" "$WORK/clock/"; echo 0 > "$WORK/clock/offset"
if [ -z "${KEEP_CONFIG:-}" ]; then
  rm -rf "$WORK/config"; : > "$WORK/out/gx_writes.jsonl"
  docker run --rm --name $P-gen --network none --entrypoint python -v "$HERE":/h:ro -v "$TREE/multibus":/app/multibus:ro -v "$WORK":/work \
    "$IMAGE" /h/gen_config.py /work/config "$PASS"
fi
docker run -d --name $P-broker --network $NET --ip $NETWORK.30 $CAP -v "$HERE/mosquitto.conf":/mosquitto/config/mosquitto.conf:ro eclipse-mosquitto:2 >/dev/null
docker run -d --name $P-sim --network $NET --ip $NETWORK.20 $CAP --no-healthcheck --entrypoint python -v "$HERE":/h:ro "$IMAGE" /h/plant_sim.py >/dev/null
docker run -d --name $P-gxsim --network $NET --ip $NETWORK.40 $CAP --no-healthcheck --entrypoint python -v "$HERE":/h:ro \
  -v "$WORK/out":/out -v "$TREE/multibus":/app/multibus:ro "$IMAGE" /h/gx_sim.py --broker $P-broker --portals c0ffee000001 --delay 0.3 >/dev/null
gw_up "$WORK"
