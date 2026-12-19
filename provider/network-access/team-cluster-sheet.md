# Team cluster: command sheet (Role 2)

Rehearsed on a one-laptop practice cluster on 19/12 (stages 1–4 in ROLE2.md).

## Layout (decided 19/12): everything over WireGuard, hub on B's laptop

| Host ID | Machine | Network | Runs |
|---|---|---|---|
| 1 | **B's laptop** (hub host / main PC) | campus Wi-Fi | hub VM, cloud API, portal, edge, container service; at most 1 spoke (12 GB RAM) |
| 2–5 | A, C, D, E's laptops | campus Wi-Fi → **WireGuard** to B, UDP 45820 | spokes hv201…, hv301…, hv401…, hv501… |
| – | NETICS lab PCs | wired campus LAN | **testing only**: the campus PC for D1 and the demo, `reach-test.py` probes, pipeline runner |

```
 lab PC (test/demo) ──browser/ssh──► B's laptop: edge :36100 :8080 :45xxx–47xxx
                                     hub VM, API, portal        ▲
 A, C, D, E laptops (spokes) ════ WireGuard UDP 45820 ══════════╝
```

**Deliberate deviation from rule 5** ("the hub stays on one fixed machine: the lab PC, or one
wired laptop"): no team laptop has a wired port and the lab PCs are for testing only. Ask the
lecturer first (message at the end); write it in the report as a decision with its SPOF analysis.

Placeholders: `<hub>` = B's laptop's campus address, `<laptop-N>`, `<lab-pc>`, `<campus-range>`
= campus subnet(s) of the laptops, the lab PCs and the demo PC (`ip -4 addr` on each), `<ID>` =
host ID. Real addresses and passwords stay in the team chat, never in this repo. Every command that
changes the cluster goes in `provider/team-log.md`.

## Requirements

| What | Who | Status |
|---|---|---|
| Lecturer OK for a Wi-Fi hub (rule 5) | B asks | ⏳ |
| Each laptop: Linux with nested KVM, QEMU, socat, wireguard-tools, ~10 GB free on a non-full partition, ≥ 8 GB RAM for 2 spokes | everyone (`setup/install-host-packages.sh`) | B ✅, others ⏳ |
| Hub laptop: charger, suspend off, lid ignored, stays in the lab while the cluster runs | B | ✅ (suspend masked, lid ignored) |
| Campus Wi-Fi lets laptops reach B on UDP 45820, and lab PCs reach B on TCP | test §0 | ⏳ |
| Host IDs agreed (A=2, C=3, D=4, E=5 proposed) | team | ⏳ |
| A lab PC to test from (browser, `ssh`, `curl`, `python3`) | anyone | ⏳ |
| Passwordless sudo for the new kit path on B's laptop | B (`! sudo` once) | ⏳ |

## 0. Go/no-go on campus Wi-Fi (15 min, before building, no root)

```bash
python3 provider/network-access/scripts/reach-test.py listen          # on B's laptop, on campus Wi-Fi
python3 provider/network-access/scripts/reach-test.py probe <hub>     # from a lab PC, and from another team laptop on Wi-Fi
```

| Test | Must pass | If it fails |
|---|---|---|
| From a lab PC: all TCP | OK | test PCs can't reach the edge → D1 impossible: fallback B or C |
| From a Wi-Fi laptop: UDP 45820 | OK | Wi-Fi isolates clients → spokes can't join: fallback A, B or C |
| After the first join (§3): `mtu-check`, `host remote list` | passes, handshake < 2 min | `UNDERLAY_MTU=1500`, `TENANT_MTU=1450` in `cluster.conf` on every PC, rebuild |

Stop the listener (Ctrl-C) before the kit starts: it holds the same ports.

**Fallbacks**
- **A. Phone hotspot / own router** for all laptops: the cluster works, but lab PCs can't reach
  it, so no D1 from a campus PC. Only for building and Part 2 work.
- **B. Tailscale as the transport** (no kit change): every laptop and the test lab PC join one
  tailnet; spokes run `host init <ID> --wg <hub's tailscale address>`; `EDGE_ALLOW` gets the
  tailnet range (100.64.0.0/10). Gets through Wi-Fi isolation and NAT. Costs: a tunnel in a tunnel
  (slower, smaller MTU: expect the MTU settings above), Tailscale on the test PC, and a further
  stretch of "from campus".
- **C. Wired hub after all** (a lab PC or a laptop with USB-Ethernet) if the lecturer says no or
  the Wi-Fi tests fail: same commands, the hub just moves.

## 1. B's laptop: a fresh kit for the team hub

The practice cluster uses the same `br-under` and 10.20.0.0/16: shut it down and keep it for
reference.

```bash
cd ~/vdc/cloud2023/vdc-cluster && sudo ./cluster.sh shutdown && sudo ./cluster.sh net-down

# fresh copy of the same kit version, without the practice state
mkdir -p ~/vdc/team
# leading "/" = only the top-level folders: a bare "--exclude state" also drops hub/.../cgi-bin/state
rsync -a --exclude /state --exclude /images --exclude /logs --exclude /host.conf \
      ~/vdc/cloud2023/vdc-cluster/ ~/vdc/team/vdc-cluster/
cp ~/vdc/cluster.conf.orig ~/vdc/team/vdc-cluster/cluster.conf      # the kit's own settings
cd ~/vdc/team/vdc-cluster

# kit ownership bug, before build (the copy belongs to your user again)
sudo chown -R root:root common/rootfs hub/rootfs spoke/rootfs
sudo chmod -R go-w     common/rootfs hub/rootfs spoke/rootfs

# Ubuntu's AppArmor profile for wg only allows /etc/wireguard: allow the kit's key files (once per laptop;
# without it host export / net-up fail with "fopen: Permission denied")
printf '  capability dac_read_search,\n  capability dac_override,\n  @{HOME}/**/state/wg/** r,\n' | sudo tee /etc/apparmor.d/local/wg
sudo apparmor_parser -r /etc/apparmor.d/wg

# passwordless sudo for the new path (once)
echo "$USER ALL=(root) NOPASSWD: $HOME/vdc/team/vdc-cluster/cluster.sh" | sudo tee -a /etc/sudoers.d/vdc-cluster
sudo visudo -cf /etc/sudoers.d/vdc-cluster
```

In `cluster.conf`, **before `up`** (it starts the edge):
```
EDGE_ALLOW=<campus-range>[,<campus-range-2>]   # campus Wi-Fi range + lab PC range
GUEST_SSH_PASSWORD=no
FLOATING_POOL=                                 # rule 4
```

```bash
sudo ./cluster.sh init && sudo ./cluster.sh build && sudo ./cluster.sh up   # ~6 min
sudo ./cluster.sh autostart on
bash ~/College/cc/final-project/provider/network-access/scripts/hub-address-check.sh --save
```
`hub-address-check.sh` prints `<hub>`: post it in the team chat. ufw on this laptop is inactive;
if it ever gets enabled: allow 45820/udp, and 8080, 36100, 45022–47999/tcp from `<campus-range>`.

## 2. B's laptop: one bundle per teammate

```bash
for id in 2 3 4 5; do sudo ./cluster.sh host export vdc-host-pc$id.tar --remote $id; done
sudo ./cluster.sh net-up                       # WireGuard listener up with the new peers
sudo ./cluster.sh host remote list             # 4 peers, no handshake yet
```
A bundle holds the join token, the lab SSH key and that PC's WireGuard key: give each one only to
its owner (USB stick or scp), never through the chat or the repo. Lost or leaked:
`host remote del <ID>`, then export again.

## 3. Each teammate's laptop: join (step-by-step guide for them: `provider/JOIN-AS-SPOKE.md`)

```bash
mkdir -p ~/vdc-team && tar xf vdc-host-pc<ID>.tar -C ~/vdc-team && cd ~/vdc-team   # on a partition with ~10 GB free
sudo ./cluster.sh host init <ID> --wg <hub>
sudo ./cluster.sh net-up              # tunnel + br-under
sudo ./cluster.sh mtu-check           # 1600-byte frames through the tunnel?
sudo ./cluster.sh spoke add 2         # hv<ID>01, hv<ID>02 (1 if the laptop has < 8 GB RAM)
sudo ./cluster.sh autostart on        # tunnel + spokes come back after a reboot
sudo ./cluster.sh host show           # handshake a few seconds old
```
On B's laptop: `sudo ./cluster.sh host remote list` (recent handshakes) and
`sudo ./cluster.sh hubctl nodes` (every spoke Ready) → D1's "every laptop joined".
Laptop pull: any spoke laptop can be the one pulled; B's laptop (the hub) never is.

## 4. B's laptop: Phase 2 (B leads, with C)

```bash
sudo ./cluster.sh cloud install && sudo ./cluster.sh cloud start
sudo ./cluster.sh cloud admin                    # provider password → password manager only
cd ~/vdc/cloud2023/vdc-containers && nohup python3 vdc_containers.py --api http://127.0.0.1:36100 \
      --bind 127.0.0.1 --state ~/vdc/team/containers-state > ~/vdc/team/containers.log 2>&1 &
cd ~/vdc/cloud2023/vdc-portal && nohup python3 portal.py --api http://127.0.0.1:36100 \
      --public-api http://<hub>:36100 --port 8080 --addon containers=http://127.0.0.1:8091 > ~/vdc/team/portal.log 2>&1 &
cd ~/vdc/team/vdc-cluster && sudo ./cluster.sh edge status     # allowed from <campus-range>
sudo KIT=$PWD bash ~/College/cc/final-project/provider/network-access/scripts/edge-evidence.sh phase2
```
Test tenant in the portal (provider → Onboard tenant): `d1test` / `d1user`.
Part 2 then only changes two lines in the PaaS env file (`<hub>:8080`).

## 5. D1, from a lab PC (a campus PC outside the cluster)

1. Browser: `http://<hub>:36100/docs` and `http://<hub>:8080`, log in as `d1user`.
2. In one go (bash, curl, ssh, python3):
   ```bash
   LABPC=<hub> VDC_USER=d1user VDC_PASS='...' bash provider/network-access/scripts/d1-campus-check.sh --keep
   ```
   8/8 PASS = D1 access proven; open the printed console URL in the browser and screenshot it
   (crop the address bar). Screenshots: practice shots 01–16.
3. Negative tests: a device outside `EDGE_ALLOW` times out on 46xxx/47xxx; a second tenant's VM
   can't ping `d1test`'s VM.

## 6. Every morning / after any reconnect: the hub's address

The Wi-Fi address can change (DHCP, reconnect, next day). Then every tunnel and saved URL breaks.

```bash
bash ~/College/cc/final-project/provider/network-access/scripts/hub-address-check.sh   # on B's laptop
```
It compares the address with the saved one and shows the tunnel handshakes. If it changed:
1. B: `sudo ./cluster.sh edge up`, restart the portal with the new `--public-api`, post the new
   address in the team chat, then `hub-address-check.sh --save`.
2. Each teammate: `sudo ./cluster.sh host init <ID> --wg <new hub> && sudo ./cluster.sh net-up`.
3. B: `host remote list` (handshakes back), `hubctl nodes` (all Ready).
4. Container ports keep their numbers; `paas list` may still print the old address (stored at
   creation) while the edge already forwards on the new one.

**After every hub (re)start: turn GRO off on the hub's internet interface**, or VMs on spokes
can't download anything bigger than a few KB (see Known kit behaviours):
```bash
sudo ./cluster.sh ssh hub 'ethtool -K eth0 gro off'
```
Also re-check the jump-host rule (`nft list chain inet lab_fw output | grep 'dport 6081'`) and, if
the hub's address changed, run `paas apply -f paas/paas.yaml` (routers get the new address).

Overnight: everyone may `sudo ./cluster.sh shutdown`; with `autostart on` everything comes back at
power on, hub first or last. Then run the check, and start guests that came back shut off
(`hubctl vm start NAME`), the portal and the container service.

## Known kit behaviours (from the rehearsal)

| What | Effect | Do |
|---|---|---|
| `up` brings the edge up | from the `EDGE_ALLOW` set at that moment | set it before `up` |
| `EDGE_ALLOW` covers only forwarded ports | 36100/8080 open to anyone who reaches the hub | ufw rule if needed (report: "a real provider puts a WAF/LB with TLS in front") |
| kit copied as a normal user | jump host refuses every key | chown + chmod go-w before `build` (§1) |
| AppArmor profile `wg` (recent Ubuntu) | `fopen: Permission denied`: `wg` can't read `state/wg/*.key` | `/etc/apparmor.d/local/wg` override (§1), on the hub and every spoke laptop |
| **jump host → guests on other nodes** | `ssh -J t-<tenant>@<hub>:45222` reaches only guests on the hub; guests on spokes time out. The hub's jump firewall (`inet lab_fw output`: `meta skuid <tenant uid> ... reject`) also matches the **outer Geneve packets** (UDP 6081 to the spoke), because the kernel keeps the socket's uid on the encapsulated packet | own campus port (`ssh -p 460xx`) works for every guest. Workaround on the hub (applied 19/12, tested: spoke guests reachable through the jump host, other tenants still refused): `nft insert rule inet lab_fw output position <first skuid rule> ip daddr 10.20.0.0/16 udp dport 6081 accept`. **Lost whenever hubctl rewrites the ruleset** (tenant add/del, hub reboot): check `nft list chain inet lab_fw output | grep 'dport 6081'` and re-apply |
| **GRO on the hub's `eth0`** (QEMU user-mode uplink) | VMs **on spokes** get stuck after the first ~8 KB of any download (Docker pulls: "TLS handshake timeout"); VMs on the hub node are fine. The hub merges incoming packets (GRO) and the big merged packets get lost on the way into the Geneve tunnel to the spoke | `cluster.sh ssh hub 'ethtool -K eth0 gro off'` (runtime; repeat after a hub restart). Proven: 60 MB in 4 s after, stalled at 8640 bytes before |
| tenant VMs → cluster underlay (`10.20.x`) | refused (by design: tenants never reach the cluster's own network) | services inside the tenant (the PaaS routers) reach the API on the hub's **campus** address |
| container service `exec` | only one-word commands work (`vdc-host`'s `need $# 3` check is reversed): `env` ok, `sh -c …` → "vdc-host: 3" | don't build on exec; the PaaS router configures itself instead |
| tenant quota (default 4 vCPU / 2 GB) | 2 container hosts fill it; the next VM is refused | provider: `PUT /provider/tenants/<t>/quota` (paas: 10 vCPU, 5 GB, 10 ports) |
| `update` restarts the cloud API | its Redis can lose its socket | `cloud stop` + `cloud start` |
| reboot / `boot` | guests come back shut off | `hubctl vm start NAME` |
| guests may land on the hub | no spoke named → the hub can take it | `hubctl vm add T NAME hv<ID>01` to pin |
| CirrOS guests | accept the password over SSH whatever `GUEST_SSH_PASSWORD` says | Ubuntu images for real tenants |
| web console | login `cirros`/`vdclab`; the URL is a secret | never log or screenshot the URL |
| edge forwards | don't work from the hub laptop itself | test from another device |

## Message for the lecturer

> None of our team laptops has a wired connection, and the lab PCs are for testing only. May we
> run the hub on one Wi-Fi laptop that stays in the lab, with all spoke laptops joined by the kit's
> WireGuard option? We'll show reachability from a lab PC for D1 and document the Wi-Fi hub as a
> single point of failure in the report.
