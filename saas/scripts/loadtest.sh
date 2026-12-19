#!/usr/bin/env bash
# Load test with `hey` (https://github.com/rakyll/hey, or `apt install hey`).
#
#   APP_URL=... EMAIL=... PASSWORD=... scripts/loadtest.sh [output directory]
#
# Logs in as an existing customer and requests their notes page, so the load passes through
# the router, the app and the database, and shows up in that customer's usage.
#
# Environment:
#   STAGES   duration:workers:requests per second per worker, separated by spaces
#            (default: a quiet start, two steps up, and quiet again)
#   HEY      path of hey (default: hey)
#
# Output, with the address left out:
#   stage-N.csv   hey's raw result, one line per response
#   stages.csv    start and end of every stage as Unix time
#   timeline.csv  Unix second, responses, failures: to line up with replica counts
# hey's CSV leaves out requests that got no response at all. The router answers 502 when a
# replica is gone, so those do appear.
set -euo pipefail

: "${APP_URL:?Set APP_URL}" "${EMAIL:?Set EMAIL}" "${PASSWORD:?Set PASSWORD}"
hey="${HEY:-hey}"
command -v "$hey" >/dev/null || { echo "hey not found: install it or set HEY" >&2; exit 1; }
out="${1:-loadtest-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$out"

jar="$(mktemp)"
seconds="$(mktemp)"
trap 'rm -f "$jar" "$seconds"' EXIT
csrf="$(curl -sf -c "$jar" "$APP_URL/login" | sed -n 's/.*name="csrf" value="\([^"]*\)".*/\1/p')"
curl -sf -o /dev/null -b "$jar" -c "$jar" "$APP_URL/login" --data-urlencode "csrf=$csrf" \
  --data-urlencode "email=$EMAIL" --data-urlencode "password=$PASSWORD" \
  || { echo "Could not log in as $EMAIL" >&2; exit 1; }
cookie="$(awk '$6 ~ /^notes_/ && $6 !~ /_form$/ {print $6 "=" $7}' "$jar")"

echo "stage,workers,rate_per_worker,start,end" >"$out/stages.csv"
echo "second,responses,failures" >"$out/timeline.csv"
number=0
for stage in ${STAGES:-30s:2:5 60s:20:5 60s:50:5 60s:2:5}; do
  IFS=: read -r duration workers rate <<<"$stage"
  number=$((number + 1))
  start="$(date +%s.%N)"
  echo "$(date +%H:%M:%S) stage $number: $workers workers, up to $((workers * rate)) requests/s, $duration"
  "$hey" -z "$duration" -c "$workers" -q "$rate" -t 10 -o csv -H "Cookie: $cookie" \
    "$APP_URL/notes" >"$out/stage-$number.csv"
  echo "$number,$workers,$rate,$start,$(date +%s.%N)" >>"$out/stages.csv"
  # Columns 7 and 8 are the status and the seconds since the start.
  awk -F, -v start="$start" 'NR > 1 { print int(start + $8) "," ($7 != 200) }' \
    "$out/stage-$number.csv" >>"$seconds"
done

# Stages can meet within one second, so the totals are made over all of them.
awk -F, '{ total[$1]++; failed[$1] += $2 } END { for (s in total) print s "," total[s] "," failed[s] }' \
  "$seconds" | sort -n >>"$out/timeline.csv"
awk -F, 'NR > 1 { total += $2; failed += $3 }
  END { print total + 0 " responses, " failed + 0 " of them not 200" }' "$out/timeline.csv"
echo "Results are in $out"
