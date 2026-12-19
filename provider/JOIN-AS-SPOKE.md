# Joining our cluster: guide for A, C, D, E

From B (Role 2). Your laptop becomes a **spoke host**: it runs two small VMs (spokes) that host
our tenants' VMs and containers. It joins the hub on B's laptop through an encrypted WireGuard
tunnel over the campus Wi-Fi: no cable, no switch.

```
 lab PC (testing / demo) ──browser──► B's laptop = HUB (host 1): hub VM, API, portal, edge
                                              ▲
 your laptop = SPOKE HOST (host 2..5) ═══ WireGuard, UDP 45820, over campus Wi-Fi
   └─ 2 spoke VMs: hv<ID>01, hv<ID>02 → guests and containers of any tenant run here
```

| Who | Host ID | Spokes |
|---|---|---|
| B | 1 (hub) | – |
| A | 2 | hv201, hv202 |
| C | 3 | hv301, hv302 |
| D | 4 | hv401, hv402 |
| E | 5 | hv501, hv502 |

(IDs are a proposal: say in the chat if you want another.) Wherever this guide says `<ID>`, use
yours; `<hub>` is B's laptop's campus address, which B posts in the team chat.

---

## 1. Before you come to campus (20 min, at home)

Your laptop needs **Linux** (Ubuntu/Debian is easiest). Windows or macOS can't run the kit's
spokes; tell B right away if that's you.

Check, in a terminal:

| Check | Command | Must show |
|---|---|---|
| Nested KVM | `cat /sys/module/kvm_intel/parameters/nested` (AMD: `kvm_amd`) | `Y` or `1` |
| RAM | `free -g` | total ≥ 8 for 2 spokes (4–7: tell B, you'll run 1) |
| Disk | `df -h ~` | ≥ 10 GB free on the partition you'll use |
| Kernel | `uname -r` | 5.6 or newer (WireGuard built in) |

If nested shows `N`: `echo 'options kvm_intel nested=1' | sudo tee /etc/modprobe.d/kvm-nested.conf`,
then reboot (AMD: `kvm_amd`).

Install the packages:
```bash
sudo apt-get update
sudo apt-get install -y qemu-system-x86 qemu-utils socat iproute2 tcpdump iptables \
     wireguard-tools openssh-client iputils-ping python3 curl
sudo usermod -aG kvm "$USER"          # then log out and in again
```
(If you have the team repo, `sudo bash setup/install-host-packages.sh` does all of this.)

**Recent Ubuntu only:** if `ls /etc/apparmor.d/wg` shows a file, AppArmor stops the `wg` tool
from reading the kit's WireGuard keys (`fopen: Permission denied` at `net-up`). Allow it once:
```bash
printf '  capability dac_read_search,\n  capability dac_override,\n  @{HOME}/**/state/wg/** r,\n' | sudo tee /etc/apparmor.d/local/wg
sudo apparmor_parser -r /etc/apparmor.d/wg
```

Stop the laptop from sleeping while the cluster runs (a sleeping laptop takes its spokes down):
```bash
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
```
Undo after the project: `sudo systemctl unmask sleep.target suspend.target hibernate.target hybrid-sleep.target`.

Bring your **charger** on campus days.

---

## 2. On campus: help with the go/no-go test (5 min)

Before anything is built, B checks that the campus Wi-Fi lets our laptops reach B's laptop. B runs a
listener and sends you `reach-test.py`. Connect to the campus Wi-Fi, then:
```bash
python3 reach-test.py probe <hub>
```
Send B the last lines. **`udp 45820 ... OK`** is the one that matters for you: without it,
WireGuard can't get through and we switch to a fallback.

---

## 3. Join (10 min)

**3.1 Get your bundle from B**: `vdc-host-pc<ID>.tar` (~140 MB), by USB stick or `scp`, **never
through the chat**. It contains the cluster's join token, its SSH key and your own WireGuard key:
whoever has it can get into the cluster. Don't share it, don't put it in git.

If it comes through **Google Drive**, it is shared with your account only: download it, then tell
B, who deletes it from Drive.

**3.2 Unpack it** on a partition with ≥ 10 GB free (not a full root partition):
```bash
mkdir -p ~/vdc-team && tar xf vdc-host-pc<ID>.tar -C ~/vdc-team && cd ~/vdc-team
```

**3.3 Run these, in order, from that folder:**
```bash
sudo ./cluster.sh host init <ID> --wg <hub>   # this laptop is host <ID>, reaches the hub by WireGuard
sudo ./cluster.sh net-up                      # tunnel + the cluster's network bridge
sudo ./cluster.sh mtu-check                   # do big frames make it through? must pass
sudo ./cluster.sh spoke add 2                 # your 2 spoke VMs (spoke add 1 if < 8 GB RAM)
sudo ./cluster.sh autostart on                # tunnel + spokes come back after every reboot
```
`spoke add` follows each spoke to `Ready` (10–20 s each).

**3.4 Check, then tell B "host <ID> joined":**
```bash
sudo ./cluster.sh host show                   # "handshake" a few seconds old
sudo ./cluster.sh list                        # your spokes: running
```
B sees your spokes as `Ready` in `hubctl nodes`. That is part of D1 ("every laptop joined").

---

## 4. Every day after that

- **Morning:** start the laptop on campus Wi-Fi; with `autostart on` the tunnel and spokes come
  back by themselves. Check with `sudo ./cluster.sh host show`.
- **If B posts "hub is now `<new address>`"** (B's Wi-Fi address changed), run:
  ```bash
  cd ~/vdc-team
  sudo ./cluster.sh host init <ID> --wg <new address> && sudo ./cluster.sh net-up
  ```
- **Evening:** you may shut down normally (or `sudo ./cluster.sh shutdown` first, which stops the
  spokes cleanly).
- **Write every cluster command you run** in the team log: `date | who | command | why`.

---

## 5. Rules (please read)

1. **Only run the commands in this guide** on your laptop. Never `init`, `build` or `up`: those
   are for the hub only, and `init` would give your copy a different key so it can't join.
2. **Don't edit `cluster.conf`** unless B asks (the only expected change is the MTU fix below, on
   every laptop at once).
3. **The bundle is a secret** (see 3.1).
4. **The demo's laptop pull**: the lecturer unplugs one spoke laptop, chosen on the spot. It can
   be yours: close nothing and don't panic; the team recovers the app elsewhere. Afterwards,
   plug back in and run `sudo ./cluster.sh host show`.
5. Keep the laptop **plugged in and awake** during sessions.

---

## 6. If something goes wrong

| You see | Likely cause | Do |
|---|---|---|
| `cannot reach the hub (10.20.0.2) from host <ID> through WireGuard` | wrong or old hub address, or B's laptop/hub is down | check the latest address in the chat, redo the `host init ... --wg` + `net-up` lines; ask B to run `host remote list` |
| `host show`: no handshake, or older than ~2 min | UDP 45820 blocked on this Wi-Fi, or B's laptop offline | tell B; test again with `reach-test.py probe <hub>` |
| `fopen: Permission denied` at `host init` / `net-up` | Ubuntu's AppArmor profile for `wg` blocks the kit's key files | the AppArmor lines in section 1, then `net-up` again |
| `mtu-check` fails | the tunnel can't carry 1600-byte frames | tell B: everyone sets `UNDERLAY_MTU=1500`, `TENANT_MTU=1450` in `cluster.conf`, B rebuilds and re-sends bundles |
| `spoke add`: `Could not access KVM kernel module` / permission denied on `/dev/kvm` | nested KVM off, or you didn't log out after `usermod` | section 1 checks again |
| `No space left on device` | unpacked on a full partition | move `~/vdc-team` to a partition with ≥ 10 GB free (`df -h`) |
| A spoke is `NotReady` at B | your laptop slept, lost Wi-Fi or rebooted | `sudo ./cluster.sh list`; `sudo ./cluster.sh start all` if spokes are stopped |

Stuck? Send B the output of `sudo ./cluster.sh host show` and `sudo ./cluster.sh list`.

---

## 7. After the project

```bash
cd ~/vdc-team
sudo ./cluster.sh shutdown
sudo ./cluster.sh autostart off
sudo ./cluster.sh net-down
cd ~ && rm -rf ~/vdc-team                     # removes the bundle's key and token too
sudo systemctl unmask sleep.target suspend.target hibernate.target hybrid-sleep.target
```
