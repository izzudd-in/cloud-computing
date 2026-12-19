# Team log

One line per change to the cluster. No real IP addresses: write `<lab-pc>`, `<hub>`, `<laptop-3>`.

| Date (time) | Who | Command | Why |
|---|---|---|---|
| 19/12 13:27 | B | fresh kit copy to `~/vdc/team/vdc-cluster`; `cluster.conf`: `EDGE_ALLOW=<campus-wifi-range>`, `GUEST_SSH_PASSWORD=no` | team hub on B's laptop (all-WireGuard plan); `up` starts the edge, so set before `up`; keys only on campus-reachable guest ports |
| 19/12 13:27 | B | `chown -R root:root` + `chmod -R go-w` on `common/ hub/ spoke/rootfs` | kit copies rootfs with `cp -a`: user-owned files break the jump host (StrictModes) |
| 19/12 13:28 | B | `./cluster.sh init`, `build`, `up`, `autostart on` | hub VM up on `<hub>` |
| 19/12 13:47 | B | `/etc/apparmor.d/local/wg` (dac_read_search, dac_override, `@{HOME}/**/state/wg/** r`) + `apparmor_parser -r` | Ubuntu's `wg` AppArmor profile blocked the kit's WireGuard keys (`fopen: Permission denied`); host setting, not the kit |
| 19/12 13:48 | B | `./cluster.sh host export vdc-host-pc2.tar --remote 2` (+ `net-up`) | bundle + WireGuard peer for `<laptop-2>` |
| 19/12 14:34 | teammate (host 2) | `host init 2 --wg <hub>`, `net-up`, `mtu-check`, `spoke add` (×2 runs → hv201–hv204) | first spoke laptop joins over WireGuard (go/no-go: UDP 45820 passes, 1600-byte frames ok) |
| 19/12 14:40 | B | `install -m 755` `hub/rootfs/var/lib/lab/www/cgi-bin/state` from the kit; `./cluster.sh update hub` | file missing from the team copy (rsync `--exclude state` matched it too): spokes stayed NotReady; now Ready |
| 19/12 14:44 | teammate (host 2) | `./cluster.sh rm hv202`, `rm hv203`, `rm hv204` | extra spokes from running `spoke add` twice; frees their RAM (hub log: `node del` ×3) |
| 19/12 14:47 | B | `./cluster.sh cloud install`, `cloud start`, `cloud admin` | Phase 2: cloud API on the hub laptop (provider password in a private file, not in git) |
| 19/12 14:49 | B | `vdc_containers.py --bind 127.0.0.1`; `portal.py --public-api http://<hub>:36100 --addon containers=…` | container service (private) + portal on :8080 |
| 19/12 14:50 | B | `./cluster.sh image add alpine <alpine cloud image URL> --user alpine --mem 512` | image for container hosts |
| 19/12 14:51 | B | API: tenant `d1test` (`d1user`), SSH key, VMs `d1vm` (hub) and `d1vm2` (hv201, laptop 2) | D1 path; guest on a spoke laptop reached over WireGuard (SSH with key, jump host, ping between laptops) |
| 19/12 14:53 | B | API: tenant `paas` (`paasbot`); `paas apply -f paas/paas.yaml` | D3: PaaS from an empty tenant in 112 s, second run no changes |
| 19/12 15:24 | B | hub: `nft insert rule inet lab_fw output … meta skuid 104 ip daddr 10.20.0.0/16 udp dport 6081 counter comment "probe"` (no verdict) | diagnosis: jump host can't reach guests on spokes; counter showed the outer Geneve packets carry the tenant uid and hit the reject rule |
| 19/12 15:31 | B | hub: `nft delete rule inet lab_fw output handle 31` | removed the diagnostic counter rule; firewall back to the kit original, workaround not applied yet |
| 19/12 15:36 | B | hub: `nft insert rule inet lab_fw output position <first skuid rule> ip daddr 10.20.0.0/16 udp dport 6081 accept` | jump host reaches guests on spoke laptops (outer Geneve packets carried the tenant uid); tested: own spoke guests ok, other tenant still refused. Re-apply after hubctl rewrites the firewall |
| 19/12 16:05 | B | `paas apply -f paas/paas.yaml` (paas v3) | routers in front of every app (one campus URL each), replicas internal, health-checked rolling updates |
| 19/12 16:20 | B | `./cluster.sh spoke add 1` (hv101 on the hub laptop) | room for the SaaS database VM on the machine that is never pulled |
| 19/12 16:25 | B (as provider) | `PUT /provider/tenants/paas/quota` → 8 VMs, 10 vCPU, 5120 MB, 80 GB, 10 ports | the PaaS tenant's 2 container hosts had filled the default quota |
| 19/12 16:26 | B | API: VM `notesdb` (medium, alpine) in tenant `paas` → landed on hv101; `apk add docker`; `saas/database/db.sh up` | PostgreSQL for the SaaS (production + staging databases), data on the VM's disk |
| 19/12 16:50 | B | hub: `ethtool -K eth0 gro off` | VMs on spokes stalled after ~8 KB of any download (GRO on the hub's QEMU uplink + Geneve); 60 MB in 4 s after. Repeat after a hub restart |
| 19/12 16:55 | B | `saas/deploy.sh configure saas`; `paas deploy saas --git … --replicas 2` | notes SaaS on our PaaS: smoke test passes (/health, /ready, /login); rolling env change 116/120 health checks ok |
