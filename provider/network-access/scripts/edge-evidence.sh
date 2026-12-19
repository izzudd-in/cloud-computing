#!/usr/bin/env bash
# Role 2 evidence, run ON THE HUB HOST (main PC):
#   sudo KIT=/path/to/vdc-cluster bash edge-evidence.sh [label]
# Writes evidence/role2/<date>-<label>/ with the edge, ports, jump host, consoles and
# routes. Masked (rule 6): the campus address -> <lab-pc>, EDGE_ALLOW networks -> <campus-net-N>,
# other real addresses -> <ip>; console session ids (the secret in a console URL) -> <sid>.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
owner=${SUDO_USER:-root}
KIT=${KIT:-$(getent passwd "$owner" | cut -d: -f6)/vdc-cluster}
[ -x "$KIT/cluster.sh" ] || { echo "no cluster.sh in $KIT: set KIT=/path/to/vdc-cluster"; exit 1; }
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../../.." && pwd)
label=${1:-edge}
out="$REPO/evidence/role2/$(date +%Y%m%d-%H%M)-$label"
mkdir -p "$out"
cd "$KIT"
. ./cluster.conf
nic=${EDGE_IF:-$(ip route show default | awk '{print $5; exit}')}
campus=$(ip -4 -o addr show dev "$nic" | awk '{sub(/\/.*/, "", $4); print $4; exit}')
names=("$campus=lab-pc"); n=0
for net in ${EDGE_ALLOW//,/ }; do [ "${net%/*}" = 0.0.0.0 ] && continue; n=$((n+1)); names+=("${net%/*}=campus-net-$n"); done
mask() { perl "$HERE/mask-ips.pl" "${names[@]}" | sed -E -e 's/\b[0-9a-f]{32}\b/<sid>/g' -e 's#/home/[^/ ]+#~#g'; }

run() {   # FILE CMD...
  local f=$1; shift
  { echo "\$ $*"; "$@" 2>&1 || echo "(exit $?)"; } | mask >"$out/$f"
  echo "  $f"
}
echo "evidence -> $out"
run 01-edge-status.txt        ./cluster.sh edge status
run 02-settings.txt           grep -E '^(EDGE|EDGE_IF|EDGE_ALLOW|EDGE_HUB_SSH|JUMP_PORT|WEBCONSOLE_|VM_SSH_PORTS|TENANT_PORTS|FLOATING_POOL|GUEST_SSH_PASSWORD|CLOUD_PORT|CLOUD_BIND|CLOUD_TUNNEL)' cluster.conf
run 03-iptables-nat.txt       iptables -t nat -S
run 04-iptables-filter.txt    iptables -S VDC-EDGE-FWD
run 05-tenant-routes.txt      ip route show proto 222
run 06-guest-ssh-ports.txt    ./cluster.sh hubctl ports
run 07-tenant-ports.txt       ./cluster.sh hubctl port list
run 08-consoles.txt           ./cluster.sh hubctl consoles
run 09-tenants.txt            ./cluster.sh hubctl tenants
run 10-nodes.txt              ./cluster.sh hubctl nodes
run 11-listening.txt          ss -ltnp '( sport = :${CLOUD_PORT:-36100} or sport = :8080 )'
run 12-cloud-status.txt       ./cluster.sh cloud status
chown -R "$owner:$(id -gn "$owner")" "$REPO/evidence/role2"
echo "done. Check the files for anything unmasked before committing."
