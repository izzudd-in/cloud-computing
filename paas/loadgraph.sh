#!/usr/bin/env bash
# The load-test graph in one command: records, runs the load test, waits for the scale-down, draws.
#
#   APP_URL=... EMAIL=... PASSWORD=... paas/loadgraph.sh APP [output directory]
#
# EMAIL and PASSWORD are a SaaS customer signed up for this. The scaling loop must be running already
# (`paas autoscale`, normally on the hub laptop); this only watches it, so it can run anywhere on campus.
#
#   PAAS_ENV_FILE  the PaaS tenant's login (VDC_API, VDC_USER, VDC_PASS), if not in the environment
#   PAAS_FILE      default paas/paas.yaml
#   STAGES, HEY    as for saas/scripts/loadtest.sh
#   TITLE          title of the graph; say where it ran, e.g. "Local simulation, not the cluster"
#   SETTLE         longest wait for the scale-down, default 600 s
set -euo pipefail
cd "$(dirname "$0")/.."
app=${1:?app}
out=${2:-loadgraph-$(date +%Y%m%d-%H%M%S)}
mkdir -p "$out"
paas=(python3 paas/paas.py)
[ -n "${PAAS_ENV_FILE:-}" ] && paas+=(--env-file "$PAAS_ENV_FILE")
csv="$out/scaling.csv"
[ ! -e "$csv" ] || { echo "$csv exists: give a new directory" >&2; exit 1; }

"${paas[@]}" autoscale -f "${PAAS_FILE:-paas/paas.yaml}" --csv "$csv" --observe >"$out/observer.log" 2>&1 &
observer=$!
trap 'kill "$observer" 2>/dev/null || true; wait "$observer" 2>/dev/null || true' EXIT
now() { awk -F, -v app="$app" '$2 == app { r = $4; h = $5 } END { print r + 0, h + 0 }' "$csv" 2>/dev/null || echo "0 0"; }
for _ in $(seq 60); do read -r r h < <(now); [ "$r" -gt 0 ] && break; sleep 1; done
[ "$r" -gt 0 ] || { echo "no measurements of $app: see $out/observer.log" >&2; exit 1; }
before="$r $h"
echo "before: $r replicas, $h container hosts"

bash saas/scripts/loadtest.sh "$out"

echo "waiting for the scale-down, up to ${SETTLE:-600} s"
end=$((SECONDS + ${SETTLE:-600}))
while [ "$SECONDS" -lt "$end" ]; do
  read -r r h < <(now)
  [ "$r" -le "${before% *}" ] && [ "$h" -le "${before#* }" ] && break
  sleep 2
done
sleep 10
echo "after: $r replicas, $h container hosts"
python3 paas/graph.py --scaling "$csv" --load "$out/timeline.csv" --app "$app" \
  --title "${TITLE:-Load test of $app}" -o "$out/scaling.svg"
