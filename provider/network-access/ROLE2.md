# Role 2: Network and access

**Owner:** Argya. **What I prove:** *broad network access* (NIST): the cloud can be reached
over the network, from ordinary clients (a browser, `ssh`, `curl`), from any campus PC,
not only from inside the cluster.

**What I own** (from the brief): the edge on the hub host, `EDGE_ALLOW`, campus ports, the
jump host, web consoles, and access from another campus PC.
**Phase I lead:** Phase 2 (with Role 3) → deliverable **D1**.

Everything below runs on the **hub host**, from the kit folder, unless it says *campus PC*.
Never change `cluster.sh`, hubctl or the cloud API: settings go in `cluster.conf`, and a copy
of every change goes in `provider/cluster.conf` in this repo plus a line in the team log.

Team-cluster command sheet (hub host steps, WireGuard join, teardown): [team-cluster-sheet.md](team-cluster-sheet.md).

---

## 1. How traffic gets in (what I have to explain at the demo)

```
 campus PC (browser / ssh / curl)
        │  campus network
        ▼
 hub host campus NIC  <lab-pc>          EDGE_IF (default-route NIC)
   ├─ :36100  cloud API + /docs + /console/<id>/   served by the hub host itself
   ├─ :8080   portal (portal.py)                   served by the hub host itself
   │  ── iptables nat VDC-EDGE (only from EDGE_ALLOW, only to <lab-pc>) ──
   ├─ :45022        → hub:22              staff SSH (lab key only)
   ├─ :45222        → hub:45222           jump host, account t-<tenant>, keys only
   ├─ :45300-45399  → hub, same port      ttyd web consoles (direct_url)
   ├─ :46000-46999  → guest:22            one SSH port per guest
   └─ :47000-47999  → guest:PORT          ports booked by tenants (POST /tenant/ports)
        │  br-under (underlay 10.20.0.0/16), SNAT to LABPC_IP
        ▼
 hub 10.20.0.2  = router of every tenant subnet (.1), nftables keeps tenants apart
        │  Geneve tunnels over the switch
        ▼
 guests on spokes on any laptop
```

Paths into a guest, all of which I should show working:

| Way in | Command / URL | Needs |
|---|---|---|
| Own SSH port | `ssh -p 460xx cirros@<lab-pc>` | tenant key added **before** the VM was made |
| Jump host | `ssh -J t-<tenant>@<lab-pc>:45222 cirros@10.x.20.y` | tenant key |
| Web console | `POST /tenant/vms/{name}/console` → open `url` | nothing (URL = secret, single use, 60 min) |
| Booked port | `POST /tenant/ports {"target":"vm","port":80}` → `http://<lab-pc>:470xx/` | service listening in guest |
| Cloudflare tunnel | `POST /tenant/vms/{name}/tunnels` | hub host reaches Cloudflare (optional extra) |

> Rule 4 says **no floating IPs**, so leave `FLOATING_POOL` empty.

## 2. Decisions to take (and write in `provider/cluster.conf` + team log)

| Setting | Kit value now | Proposal | Why |
|---|---|---|---|
| `EDGE` | yes | yes | the edge is the whole point of D1 |
| `EDGE_IF` | empty (default-route NIC) | empty, **unless** the hub host has two campus-side NICs | the underlay NIC has no IP, so it never has the default route |
| `EDGE_ALLOW` | `0.0.0.0/0` | the campus range(s) the demo PC and our laptops come from, e.g. `<campus-lab-subnet>,<campus-wifi-subnet>` | least exposure; still covers "any campus PC". Find the ranges with `ip -4 addr` on the demo PC and on campus Wi-Fi |
| `GUEST_SSH_PASSWORD` | **yes** in this copy of `cluster.conf` | **no** (the README's own default) | guest ports are open on campus; with `yes`, anyone can try `vdclab` on 46000-46999. Needs `update` and only affects new guests |
| `CLOUD_BIND` | 0.0.0.0 | 0.0.0.0 | the API must be reachable from campus |
| `JUMP_PORT`, `WEBCONSOLE_PORTS`, `VM_SSH_PORTS`, `TENANT_PORTS` | defaults | keep, unless the campus firewall blocks them (test in step 4.2) | |
| `EDGE_HUB_SSH` | 45022 | keep for staff, or empty to switch off | lab key only, so low risk |
| `CLOUD_TUNNELS` | yes | yes (extra "internet" access), but no secrets behind it | |

**Important gap to know about:** `EDGE_ALLOW` only filters the *forwarded* ports (45022,
45222, 45300+, 46000+, 47000+). The cloud API (36100) and the portal (8080) are served by the
hub host itself, so they are open to **anyone who can reach the hub host**. If we want those
limited to campus as well, use the hub host's own firewall (not the kit), e.g.
`ufw allow from <campus-range> to any port 36100,8080 proto tcp`. Write it in the team log and
re-test `/docs` afterwards. Mention this in the report as "what a real provider would do: a WAF
/ load balancer in front of the API with TLS".

## 3. Phase 2 runbook (after Role 1 has the hub and spokes Ready)

```bash
cd ~/vdc-cluster                                   # the kit on the hub host
sudo ./cluster.sh hubctl nodes                     # every laptop's spokes Ready (Role 1)

# 3.1 settings
$EDITOR cluster.conf                               # EDGE_ALLOW=..., GUEST_SSH_PASSWORD=no
sudo ./cluster.sh update                           # push settings into hub + spokes

# 3.2 cloud API (with Role 3)
sudo ./cluster.sh cloud install                    # once
sudo ./cluster.sh cloud start
sudo ./cluster.sh cloud admin                      # provider password -> password manager, NOT git

# 3.3 portal (Role 3 owns it; I make sure it is reachable)
cd ~/vdc-portal
nohup python3 portal.py --api http://127.0.0.1:36100 \
      --public-api http://<lab-pc>:36100 --port 8080 > portal.log 2>&1 &

# 3.4 edge
cd ~/vdc-cluster
sudo ./cluster.sh edge up                          # prints which ports, from which EDGE_ALLOW
sudo ./cluster.sh edge status
sudo ./cluster.sh autostart on                     # edge + API come back after a reboot
```

Test tenant for D1 (provider, in `/docs` → `POST /provider/tenants`):

```json
{"name": "d1test", "admin_username": "d1user", "admin_password": "<choose>"}
```

## 4. Proving it (D1 evidence)

1. **Inside check (hub host):** `sudo KIT=~/vdc-cluster bash scripts/edge-evidence.sh phase2`
   → `evidence/role2/<date>-phase2/` (edge status, iptables chains, ports, consoles, routes;
   campus address masked as `<lab-pc>`).
2. **Campus check, from a campus PC that is NOT in the cluster** (the demo PC if possible):
   ```bash
   LABPC=<campus addr> VDC_USER=d1user VDC_PASS=... bash scripts/d1-campus-check.sh
   ```
   It checks `/docs`, the portal, the tenant login, adds an SSH key, creates a VM, SSHs to it on
   its own port and through the jump host, opens a web console (open the printed URL in a
   browser and screenshot it), and deletes the VM. Exit code 0 = D1 access part passes.
3. **Screenshots** (`evidence/role2/screens/`): `/docs` and the portal login in a browser on the
   campus PC, the VM in the portal, a terminal with the SSH session, the web console.
   Blur/replace the address bar IP or crop it (rule 6).
4. **Negative test** for `EDGE_ALLOW`: from an address outside the allowed range (phone hotspot),
   `ssh -p <guest port>` must time out while `/docs` still answers (or not, if ufw is set).
   This shows the access control works.

## 5. Risks I have to check early (do these first, they decide the design)

| Risk | Check | Fallback |
|---|---|---|
| Campus Wi-Fi isolates clients: lab PCs can't reach the Wi-Fi hub, or laptops can't reach it on UDP 45820 | `scripts/reach-test.py listen` on the hub laptop, `probe <hub>` from a lab PC and from another Wi-Fi laptop (team-cluster-sheet §0) | fallbacks in team-cluster-sheet §0: hotspot (build only), Tailscale as the transport, or a wired hub |
| Campus firewall blocks high ports (36100, 45xxx-47xxx) between campus subnets | same test on 36100, 45222, 46000, 47000 | test from the same subnet; ask the lecturer; move ports in `cluster.conf` |
| Hub laptop's Wi-Fi address changes (DHCP, reconnect, next day) | `scripts/hub-address-check.sh` every morning | it prints the steps: `edge up`, portal `--public-api`, every spoke `host init <ID> --wg <new>` + `net-up` (team-cluster-sheet §6) |
| `ssh -p 460xx` asks for a password | the key was added after the VM | add key first, recreate the VM |
| Old host key warning after a port is reused | | `ssh-keygen -R "[<lab-pc>]:460xx"` |
| **Jump host refuses every tenant key** ("bad ownership or modes for directory /var/lib/lab" in the hub's `/var/log/messages`). Cause: kit folder owned by a normal user with umask 002, copied into the VMs by `cp -a` | `ls -ld common/rootfs hub/rootfs spoke/rootfs` on the hub host: must be `root root` and not group-writable | **before `build`**: `sudo chown -R root:root common/rootfs hub/rootfs spoke/rootfs && sudo chmod -R go-w common/rootfs hub/rootfs spoke/rootfs`; if already built, the same then `sudo ./cluster.sh update`. Contents unchanged; log it in the team log |
| `update` leaves the cloud API down ("the private Redis did not start") | `cloud status` | `cloud stop`, then `cloud start` |
| ufw/Docker on the hub host drops forwards | `sudo iptables -S FORWARD` | `cluster.sh net-up` adds the accept; allow 36100/8080 in ufw |

## 6. Laptop pull (demo step 5) – my part

The edge lives on the hub host, which is never pulled, so campus ports keep working; what
breaks is the **guests behind them** on the pulled laptop. My checks during recovery:

```bash
sudo ./cluster.sh hubctl nodes          # which spokes went NotReady (~30 s, 3 missed polls)
sudo ./cluster.sh edge status           # ports of guests that were recreated elsewhere appear
sudo ./cluster.sh edge sync             # if a guest was recreated on the hub directly
```

Campus ports booked by the PaaS router (`POST /tenant/ports`) point at a guest address, so the
PaaS (Part 2) should keep its router on a container host that is **not** on a pullable laptop,
or re-book the port after moving the router. Agree this with the PaaS router owner.

## 7. Report sections I write

- Characteristic table, row *broad network access*, all three layers:
  IaaS/CaaS = campus ports, jump host, consoles, API from any browser;
  PaaS = one campus URL per app (tenant port on the router);
  SaaS = customers use it from any campus browser. Each cell points to an evidence file.
- Individual page: what I set up, what broke, what I learned.
- Input to *Trust model* (anyone with the bundle has the join token and lab key; underlay is
  unencrypted; web console URL = bearer secret; Cloudflare tunnels are public) and *Single points
  of failure* (the hub host's campus NIC/address is the only way in; the switch).
