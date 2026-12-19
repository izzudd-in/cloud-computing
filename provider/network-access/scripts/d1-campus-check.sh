#!/usr/bin/env bash
# D1 acceptance check, run FROM A CAMPUS PC OUTSIDE THE CLUSTER (not the hub host: the
# edge forwards don't work from the main PC itself).
#
#   LABPC=<campus address of the hub host> VDC_USER=<tenant user> VDC_PASS=<password> \
#     bash d1-campus-check.sh [--keep]
#
# Optional: PORTAL_PORT (8080), API_PORT (36100), SSH_KEY (~/.ssh/id_ed25519), VM (d1check).
# Proves "broad network access": /docs, the portal, a tenant login, a VM created through the
# API, SSH to it on its own campus port and through the jump host, a web console URL.
# Output is masked (<lab-pc>) and saved to evidence/role2/.
set -uo pipefail
: "${LABPC:?set LABPC}" "${VDC_USER:?set VDC_USER}" "${VDC_PASS:?set VDC_PASS}"
API="http://$LABPC:${API_PORT:-36100}"
PORTAL="http://$LABPC:${PORTAL_PORT:-8080}"
KEY=${SSH_KEY:-$HOME/.ssh/id_ed25519}
VM=${VM:-d1check}
HERE=$(cd "$(dirname "$0")" && pwd)
OUT="$(cd "$HERE/../../.." && pwd)/evidence/role2/$(date +%Y%m%d-%H%M)-d1-campus"
mkdir -p "$OUT"
LOG="$OUT/d1-check.txt"
KH=$(mktemp)   # known_hosts holds the real address: keep it out of the evidence folder
trap 'rm -f "$KH"' EXIT
SSHO=(-o StrictHostKeyChecking=accept-new -o UserKnownHostsFile="$KH" -o ConnectTimeout=10 -i "$KEY")
pass=0; fail=0
say()  { echo "$*" | perl "$HERE/mask-ips.pl" "$LABPC=lab-pc" | tee -a "$LOG"; }
ok()   { pass=$((pass+1)); say "PASS  $*"; }
bad()  { fail=$((fail+1)); say "FAIL  $*"; }
json() { python3 -c "import sys,json; d=json.load(sys.stdin); print($1)"; }

say "D1 campus check  $(date -Is)  from a campus PC outside the cluster  -> <lab-pc>"
[ -f "$KEY.pub" ] || ssh-keygen -t ed25519 -N '' -f "$KEY" -q

# 1. API docs and portal, from campus
c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$API/docs");    [ "$c" = 200 ] && ok "cloud API /docs ($c)" || bad "cloud API /docs ($c)  - CLOUD_BIND, campus firewall, ufw on the hub host"
c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$PORTAL/");     [ "$c" = 200 ] && ok "portal / ($c)"         || bad "portal / ($c)  - is portal.py running with --public-api?"

# 2. tenant login
TOKEN=$(curl -s --max-time 10 --data-urlencode "username=$VDC_USER" --data-urlencode "password=$VDC_PASS" "$API/auth/token" | json 'd["access_token"]' 2>/dev/null)
[ -n "$TOKEN" ] && ok "tenant login as $VDC_USER" || { bad "tenant login"; say "result: $pass pass, $fail fail"; exit 1; }
H=(-H "Authorization: Bearer $TOKEN")
api() { curl -s --max-time 30 "${H[@]}" -H 'Content-Type: application/json' "$@"; }
tenant=$(api "$API/tenant/me" | json 'd.get("name")' 2>/dev/null); say "      tenant: $tenant"

# 3. SSH key (409/400 if already there is fine)
api -X POST "$API/tenant/keys" -d "{\"key\": \"$(cat "$KEY.pub")\"}" >/dev/null
nk=$(api "$API/tenant/keys" | json 'len(d)'); [ "${nk:-0}" -ge 1 ] && ok "tenant has $nk SSH key(s)" || bad "no SSH key on the tenant"

# 4. create a VM through the API and wait for its job
if ! api "$API/tenant/vms/$VM" | grep -q '"name"'; then
  resp=$(api -X POST "$API/tenant/vms" -d "{\"name\": \"$VM\", \"flavor\": \"tiny\"}")
  job=$(echo "$resp" | json 'd["job"]' 2>/dev/null)
  [ -n "$job" ] || { bad "VM create refused: $resp"; say "result: $pass pass, $fail fail"; exit 1; }
  st=
  for _ in $(seq 60); do
    st=$(api "$API/tenant/jobs/$job" | json 'd["state"]' 2>/dev/null); [ "$st" = finished ] || [ "$st" = failed ] && break; sleep 5
  done
  [ "$st" = finished ] && ok "VM $VM created (job $job)" || bad "VM create job $job: ${st:-?}"
else
  ok "VM $VM already exists"
fi
sleep 20   # let cirros boot and take its key

# 5. access info, then SSH by campus port and by jump host
acc=$(api "$API/tenant/access"); echo "$acc" | python3 -m json.tool | perl "$HERE/mask-ips.pl" "$LABPC=lab-pc" >"$OUT/tenant-access.json"
port=$(echo "$acc" | json "[g['ssh_port'] for g in d['guests'] if g['name']=='$VM'][0]")
user=$(echo "$acc" | json "[g['user'] for g in d['guests'] if g['name']=='$VM'][0]")
gip=$(echo "$acc"  | json "[g['ip'] for g in d['guests'] if g['name']=='$VM'][0]")
jport=$(echo "$acc" | json 'd["jump_port"]'); juser=$(echo "$acc" | json 'd["jump_user"]')
say "      guest $VM: $user@$gip, campus SSH port $port, jump $juser@<lab-pc>:$jport"
r=$(ssh "${SSHO[@]}" -p "$port" "$user@$LABPC" 'hostname; ip -4 -o addr show eth0' 2>&1)
[ $? = 0 ] && { ok "ssh -p $port $user@<lab-pc>"; say "$r"; } || { bad "ssh -p $port (guest port)"; say "$r"; }
r=$(ssh "${SSHO[@]}" -J "$juser@$LABPC:$jport" "$user@$gip" 'hostname' 2>&1)
[ $? = 0 ] && ok "ssh -J $juser@<lab-pc>:$jport $user@$gip" || { bad "jump host"; say "$r"; }

# 6. web console: the URL works once, so it is printed for a browser screenshot, not fetched
con=$(api -X POST "$API/tenant/vms/$VM/console" -d '{}')
url=$(echo "$con" | json 'd["url"]' 2>/dev/null)
case $url in /*) url="$API$url" ;; esac
# the URL is a secret (anyone with it gets the console): show it on screen only, never in the log
[ -n "$url" ] && { ok "web console opened (URL shown on screen only, not saved)"; echo "      open in a browser now and screenshot (crop the address bar): $url"; } || bad "web console: $con"

# 7. cleanup
if [ "${1:-}" != --keep ]; then api -X DELETE "$API/tenant/vms/$VM" >/dev/null && say "      $VM deleted"; fi
say "result: $pass pass, $fail fail   (evidence in evidence/role2/$(basename "$OUT"))"
[ "$fail" = 0 ]
