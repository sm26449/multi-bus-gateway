#!/bin/bash
# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
#
# The scripts of run_all.sh, several at a time: E2E_JOBS lanes (4), each with
# its own gateway name, ports and run dir, each taking the next script as it is
# free. A script is run by run_all.sh itself, so its fixture, its caps and its
# verdict are the same. Those that share a name on this host (the demo gateway,
# the broker of new_user, a virtual CAN) or have a harness of their own come
# after, one at a time.
#
#   tools/e2e/run_par.sh
#   RUN_ONLY=rules_e2e,dialogs_e2e E2E_JOBS=2 tools/e2e/run_par.sh
#   ALONE=rules_timers_e2e tools/e2e/run_par.sh      these too, one at a time
#
# Exit code: 0 only when every script asked for passed (or is skipped with why).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
JOBS=${E2E_JOBS:-4}
RUN=${RUN_DIR:-${TMPDIR:-/tmp}/mbg-e2e-par/$(date +%Y%m%d-%H%M%S)}
BASE_NAME=${E2E_NAME:-mbg-e2epar}
BASE_PORT=${E2E_PORT:-18711}
ONLY_THESE=${RUN_ONLY:-}
mkdir -p "$RUN"
RUN_ONLY='' RUN_LIST=1 RUN_DIR="$RUN/list" "$HERE/run_all.sh" > "$RUN/all.tsv" || exit 2
[ -s "$RUN/all.tsv" ] || { echo "no scripts listed" >&2; exit 2; }
if [ -f "$HERE/../preflight.sh" ]; then
  MBG_TREE=$(cd "$HERE/../.." && pwd) MBG_IMAGE=${MBG_IMAGE:-multi-bus-gateway:latest} sh "$HERE/../preflight.sh" >&2 || exit 2
fi
export MBG_PREFLIGHT=0
unset RUN_ONLY ONLY

# A browser that does not see the containers of the other lanes come and go (lib/quiet_chromium.sh)
if [ "${E2E_QUIET:-1}" != 0 ]; then
  export REAL_CHROMIUM=${CHROMIUM_PATH:-$(ls -d "$HOME"/.cache/ms-playwright/chromium-*/chrome-linux*/chrome 2>/dev/null | sort -V | tail -n 1)}
  [ -x "$REAL_CHROMIUM" ] && export CHROMIUM_PATH=$HERE/lib/quiet_chromium.sh CHROME_PATH=$HERE/lib/quiet_chromium.sh
fi

: > "$RUN/queue"; : > "$RUN/alone"; : > "$RUN/results.tsv"
while IFS=$'\t' read -r name setup; do
  [ -z "$ONLY_THESE" ] || [[ ",$ONLY_THESE," == *",$name,"* ]] || continue
  case "$setup" in *demo_up*|*VCAN*|*own_net*|'its own') echo "$name" >> "$RUN/alone"; continue ;; esac
  if [[ ",${ALONE:-}," == *",$name,"* ]]; then echo "$name" >> "$RUN/alone"; else echo "$name" >> "$RUN/queue"; fi
done < "$RUN/all.tsv"
for n in ${ONLY_THESE//,/ }; do      # a typo is not a green run
  cut -f1 "$RUN/all.tsv" | grep -qx "$n" || printf 'FAIL\t%s\t0\tno such script (RUN_ONLY)\n' "$n" | tee -a "$RUN/results.tsv"
done

one() {   # LANE NAME
  local dir=$RUN/$2 line
  RUN_ONLY=$2 RUN_DIR=$dir E2E_NAME=$BASE_NAME-l$1 E2E_PORT=$((BASE_PORT + 10 * $1)) \
    nice -n 10 "$HERE/run_all.sh" >"$RUN/$2.out" 2>&1
  line=$(grep -P "^(PASS|FAIL|SKIP)\t$2\t" "$dir/results.tsv" 2>/dev/null | tail -n 1)
  # Once more, alone: a page is slower beside others. The first run is
  # kept in NAME.beside and the result says it, so a script that needs quiet is seen
  if [ "$1" != 0 ] && [[ "$line" == FAIL* ]]; then
    mv "$dir" "$dir.beside"; mv "$RUN/$2.out" "$RUN/$2.beside.out"; echo "$2" >> "$RUN/alone"
    echo "again alone  $2"; return
  fi
  if [ -d "$dir.beside" ] && [[ "$line" == PASS* ]]; then line="${line}passed alone; beside others it failed ($2.beside)"; fi
  [ -n "$line" ] || line=$(printf 'FAIL\t%s\t0\tno result (see %s.out)' "$2" "$2")
  flock "$RUN/results.lock" sh -c 'printf "%s\n" "$1" >> "$2"; printf "%s\n" "$1"' _ "$line" "$RUN/results.tsv"
}
next() { flock "$RUN/queue.lock" sh -c 'head -n 1 "$1"; sed -i 1d "$1"' _ "$RUN/queue"; }
lane() { local n; while n=$(next); [ -n "$n" ]; do one "$1" "$n"; done; }

PIDS=''
trap 'kill $PIDS 2>/dev/null; wait' EXIT
trap 'exit 130' INT TERM
for i in $(seq 1 "$JOBS"); do lane "$i" & PIDS="$PIDS $!"; done
wait $PIDS
while read -r n; do one 0 "$n" </dev/null; done < "$RUN/alone"
echo "run dir $RUN: $(cut -f1 "$RUN/results.tsv" | sort | uniq -c | tr '\n' ' ')"
grep -q '^PASS' "$RUN/results.tsv" && ! grep -q '^FAIL' "$RUN/results.tsv"
