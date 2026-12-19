#!/usr/bin/env bash
# hub-address-check.sh [--save] - run on the hub laptop (B) every morning and after any Wi-Fi reconnect.
#
# The hub sits on Wi-Fi, so its campus address can change. Every spoke's WireGuard tunnel and every
# saved URL point at that address. This compares the current address with the saved one, checks it
# is still inside EDGE_ALLOW, shows the tunnels' handshakes, and prints what to do if it changed.
#   --save   remember the current address as the good one (after setup, and after fixing a change)
# Env: KIT (default ~/vdc/team/vdc-cluster), SAVED (default ~/vdc/team/hub-address).
# Prints the real address: it is for the team chat, never for the repo or the report.
set -uo pipefail
KIT=${KIT:-$HOME/vdc/team/vdc-cluster}
SAVED=${SAVED:-$HOME/vdc/team/hub-address}
[ -x "$KIT/cluster.sh" ] || { echo "no cluster.sh in $KIT (set KIT=...)"; exit 1; }

nic=$(ip route show default | awk '{print $5; exit}')
[ -n "$nic" ] || { echo "no default route: not connected?"; exit 1; }
cidr=$(ip -4 -o addr show dev "$nic" | awk '{print $4; exit}')
addr=${cidr%/*}
echo "hub address now: $addr ($nic, $cidr)"

allow=$(sed -n 's/^EDGE_ALLOW=\([^ #]*\).*/\1/p' "$KIT/cluster.conf" | tail -1)
python3 - "$addr" "$allow" <<'EOF'
import ipaddress, sys
addr, allow = sys.argv[1], sys.argv[2]
nets = [n for n in allow.split(",") if n]
ok = any(ipaddress.ip_address(addr) in ipaddress.ip_network(n, strict=False) for n in nets)
print(f"EDGE_ALLOW={allow}: " + ("covers this network" if ok else
      "does NOT cover this network: campus clients on it are refused (edit cluster.conf, then edge up)"))
EOF

changed=0
if [ -f "$SAVED" ]; then
  old=$(cat "$SAVED")
  if [ "$old" = "$addr" ]; then echo "saved address: same, nothing to do for the tunnels"
  else echo "saved address: $old  -> CHANGED"; changed=1; fi
else
  echo "saved address: none yet (run with --save once the cluster works)"
fi

if [ "${1:-}" = --save ]; then
  mkdir -p "$(dirname "$SAVED")" && echo "$addr" > "$SAVED" && echo "saved $addr in $SAVED"; changed=0
fi

echo
if sudo -n "$KIT/cluster.sh" host remote list >/dev/null 2>&1; then
  echo "== tunnels (a handshake older than ~2 min = that laptop is off or can't get through)"
  sudo -n "$KIT/cluster.sh" host remote list 2>&1
else
  echo "(no passwordless sudo for $KIT/cluster.sh: run 'sudo $KIT/cluster.sh host remote list' yourself)"
fi

if [ "$changed" = 1 ]; then
  cat <<EOF

== the address changed: do this
1. here:      cd $KIT && sudo ./cluster.sh edge up
              restart portal.py with --public-api http://$addr:36100
              post "hub is now $addr" in the team chat
2. teammates: sudo ./cluster.sh host init <ID> --wg $addr && sudo ./cluster.sh net-up
3. here:      sudo ./cluster.sh host remote list ; sudo ./cluster.sh hubctl nodes
4. here:      bash $0 --save
EOF
  exit 2
fi
