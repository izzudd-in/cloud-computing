#!/usr/bin/env bash
# Homework checklist ("Before Phase 1") for one laptop, Ubuntu/Debian.
# Run once, as root:   sudo bash setup/install-host-packages.sh [--no-suspend-fix]
# Installs the host packages the vdc-cluster kit needs, Packer, and turns off suspend.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }

echo "== apt packages (QEMU/KVM, networking tools, WireGuard, compiler for the API's Redis)"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  qemu-system-x86 qemu-utils socat iproute2 tcpdump iptables bridge-utils \
  wireguard-tools python3 python3-venv python3-pip curl unzip openssl \
  make gcc redis-server ethtool arping

echo "== Packer (HashiCorp release binary -> /usr/local/bin)"
if ! command -v packer >/dev/null; then
  ver=$(curl -fsSL https://checkpoint-api.hashicorp.com/v1/check/packer |
        python3 -c 'import sys,json; print(json.load(sys.stdin)["current_version"])')
  tmp=$(mktemp -d)
  curl -fsSL -o "$tmp/packer.zip" "https://releases.hashicorp.com/packer/${ver}/packer_${ver}_linux_amd64.zip"
  unzip -o -q "$tmp/packer.zip" -d /usr/local/bin
  rm -rf "$tmp"
fi
packer version

echo "== KVM access for the desktop user"
u=${SUDO_USER:-}
[ -n "$u" ] && usermod -aG kvm "$u" && echo "added $u to group kvm (log out/in to take effect)"

# redis-server from apt starts a system service; the kit runs its own private one, so stop it.
systemctl disable --now redis-server >/dev/null 2>&1 || true

if [ "${1:-}" != --no-suspend-fix ]; then
  echo "== no suspend on lid close or idle (a sleeping laptop takes its spokes down)"
  mkdir -p /etc/systemd/logind.conf.d
  cat >/etc/systemd/logind.conf.d/90-vdc-no-suspend.conf <<'EOF'
[Login]
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
IdleAction=ignore
EOF
  systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target >/dev/null
  echo "suspend masked; undo later with: systemctl unmask sleep.target suspend.target hibernate.target hybrid-sleep.target"
  echo "(logind picks up the lid setting at next reboot, or: systemctl restart systemd-logind - this logs you out)"
fi

echo
echo "== checklist"
printf 'nested KVM      %s\n' "$(cat /sys/module/kvm_intel/parameters/nested 2>/dev/null || cat /sys/module/kvm_amd/parameters/nested 2>/dev/null || echo 'kvm not loaded')"
printf 'RAM             %s\n' "$(free -h | awk '/Mem:/{print $2}')"
printf 'free disk (~)   %s   (need >= 20G)\n' "$(df -h --output=avail "/home/${u:-root}" | tail -1 | tr -d ' ')"
printf 'ethernet NICs   %s\n' "$(ls /sys/class/net | while read n; do [ -e /sys/class/net/$n/device ] && [ ! -d /sys/class/net/$n/wireless ] && printf '%s ' "$n"; done; echo)"
for t in qemu-system-x86_64 qemu-img packer socat ip tcpdump wg python3 make gcc; do
  printf '%-15s %s\n' "$t" "$(command -v $t || echo MISSING)"
done
