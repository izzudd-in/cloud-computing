#!/usr/bin/env bash
# The real SaaS on the simulated cluster: deploy with saas/deploy.sh, loop, load test, graph, meter.
set -euo pipefail
S=/tmp/claude-1000/s/239247506101/scratchpad; R=~/Documents/CC/fp/cloud-computing; OUT=$S/saas-run; rm -rf "$OUT"; mkdir -p "$OUT/log"
cd "$R"; SHA=0632efa; IMG=notes-sim:$SHA; VER=$(git rev-parse 0632efa)
docker tag "$IMG" "notes-sim:$VER" ; IMG=notes-sim:$VER
python3 -B paas/tests/sim.py serve --kit $S/kit/cloud2023 --log "$OUT/log" --host-seconds 30 >"$OUT/log/sim.out" 2>&1 & SIM=$!
LOOP=; trap 'kill $LOOP 2>/dev/null; wait $LOOP 2>/dev/null; kill $SIM; wait $SIM 2>/dev/null' EXIT
until grep -q ready "$OUT/log/sim.out"; do sleep 1; done
docker run -d --name psim-db --label paas-sim=1 --network paas-sim --ip 10.199.20.252 --memory 256m -e POSTGRES_PASSWORD=local -e POSTGRES_DB=notes postgres:17-alpine -c max_connections=200 >/dev/null
until docker exec psim-db pg_isready -q -h 127.0.0.1 -U postgres; do sleep 1; done
export VDC_API=http://10.199.20.1:18080 VDC_USER=paasbot VDC_PASS=sim-password PAAS_STATE=$OUT/settings
export PAAS_CLI="python3 $R/paas/paas.py" DATABASE_URL=postgresql://postgres:local@10.199.20.252/notes SECRET_KEY=$(openssl rand -hex 32) USAGE_TOKEN=$(openssl rand -hex 16)
export APP_URL=http://127.0.0.1:47000
{ echo "# paas at commit $(git rev-parse --short HEAD)"; echo "# saas/deploy.sh against paas.py on the simulated cluster, $(date -Iseconds)"
  echo '$ paas hosts add; paas hosts add'; $PAAS_CLI hosts add >/dev/null; $PAAS_CLI hosts add
  echo "\$ saas/deploy.sh setup saas $IMG 2"; saas/deploy.sh setup saas "$IMG" 2
  echo "\$ saas/deploy.sh setup saas $IMG 2     (again)"; saas/deploy.sh setup saas "$IMG" 2
  echo '$ paas list'; $PAAS_CLI list; } 2>&1 | tee "$OUT/deploy.txt"
for who in "Alpha Bakery:a@example.com" "Beta Cafe:b@example.com"; do
  jar=$(mktemp); csrf=$(curl -sf -c $jar $APP_URL/signup | sed -n 's/.*name="csrf" value="\([^"]*\)".*/\1/p')
  curl -s -o /dev/null -w "signup ${who%%:*}: %{http_code}\n" -b $jar -c $jar $APP_URL/signup --data-urlencode "csrf=$csrf" --data-urlencode "workspace=${who%%:*}" --data-urlencode "email=${who##*:}" --data-urlencode "password=local-Passw0rd-1"; rm $jar
done
printf 'hosts: {min: 2}\nscaling:\n  saas: {min: 2, max: 8, up: 10, down: 6, hold: 30}\napps: {}\n' >"$OUT/paas.yaml"
export KIT=$S/kit/cloud2023 TEAM_REPO=$R VDC_METER_USER=meter VDC_METER_PASSWORD=sim-password PAAS_METER_STATE=$OUT/meter-state.json
sed "s#\"state/meter.db\"#\"$OUT/meter.db\"#" provider/metering/metrics.json >"$OUT/metrics.json"
meter() { env -u APP_URL VDC_CONTAINERS=http://127.0.0.1:18082 python3 $KIT/vdc-portal/vdc_meter.py --config "$OUT/metrics.json" "$@"; }
curl -s -XPOST "http://127.0.0.1:18081/sim/tunnel?vm=d1vm" >/dev/null
meter --once
python3 -u paas/paas.py autoscale -f "$OUT/paas.yaml" --csv "$OUT/loop.csv" >"$OUT/loop.txt" 2>&1 & LOOP=$!
EMAIL=a@example.com PASSWORD=local-Passw0rd-1 HEY=$S/bin/hey PAAS_FILE=$OUT/paas.yaml TITLE="${TITLE:-Local simulation on one machine, not the cluster}" \
  STAGES="${STAGES:-30s:2:5 90s:8:5 120s:16:5 30s:2:5}" bash paas/loadgraph.sh saas "$OUT/load" 2>&1 | tee "$OUT/load.txt"
meter --once; meter --check
meter --report > "$OUT/report.json"
APP_URL=$APP_URL saas/scripts/usage.py > "$OUT/usage.json"
python3 - "$OUT" <<'P'
import json,sys,csv
o=sys.argv[1]; r=json.load(open(o+"/report.json"))
for x in r["lines"]: print(f"{x['metric']:18}{x['tenant']:8}{x['vm']:34}{x['quantity']:12.4f} {x['unit']:13}{x['cost']:.6f}")
print("responses counted by the load generator:", sum(int(x["responses"]) for x in csv.DictReader(open(o+"/load/timeline.csv"))))
print("the SaaS's own count:", {c["workspace"]:c["requests"] for c in json.load(open(o+"/usage.json"))["customers"]})
P
$PAAS_CLI hosts
echo "=== rehearsal: laptop 2 (hv201, hv202) is pulled 60 s into a load test; only the loop works"
nodes=hv201,hv202; $PAAS_CLI hosts
( sleep 60; echo "$(date +%H:%M:%S) pulled: $nodes"; curl -s "http://127.0.0.1:18081/sim/down?node=$nodes" >/dev/null ) &
python3 $S/poll.py $APP_URL/login 240 >"$OUT/pull-poll.txt" &
P=$!
EMAIL=a@example.com PASSWORD=local-Passw0rd-1 HEY=$S/bin/hey PAAS_FILE=$OUT/paas.yaml SETTLE=120 \
  TITLE="Local simulation: a laptop is pulled during the load test" STAGES="30s:2:5 180s:6:5 20s:2:5" bash paas/loadgraph.sh saas "$OUT/pull" 2>&1 | tee "$OUT/pull.txt"
wait $P; echo "GET /login every 0.1 s, from 0 s = the start:"; cat "$OUT/pull-poll.txt"
$PAAS_CLI recover; $PAAS_CLI list; $PAAS_CLI hosts
saas/deploy.sh smoke "$VER"
APP_URL=$APP_URL saas/scripts/usage.py
