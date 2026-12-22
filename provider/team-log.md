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
| 21/12 08:29 | B | `spoke add 1` on `<hub>` → hv102 | run the whole demo on the hub laptop alone (`<laptop-2>` away); room for a second container host |
| 21/12 08:29 | B | hub: `ethtool -K eth0 gro off`; re-inserted the jump-host rule (UDP 6081 to 10.20.0.0/16 accept, before the skuid rules) | morning routine: both are lost on a hub restart |
| 21/12 08:29 | B | `hubctl vm start` notesdb, ctr-paas-1, d1vm | guests come back shut off after a boot |
| 21/12 08:29 | B | `cluster.conf`: `EDGE_ALLOW=<campus-wifi-range>,<home-wifi-range>`; `edge up` | hub on another Wi-Fi with a new address; campus range kept |
| 21/12 08:29 | B | container service restarted with `--max-hosts 4` (TESTING.md 1.10); portal `--public-api` on the new address; `paas.env` → new address | it ran with the default 2 |
| 21/12 08:29 | B | `paas recover`; `paas apply -f paas/paas.yaml`; `paas scale saas 2` | routers kept the old API address (502); lost ctr-paas-2 (`<laptop-2>`) dropped, new ctr-paas-2 on hv102; all three routers replaced; SaaS /health, /ready, /login ok |
| 21/12 11:20 | B | on the uni Wi-Fi (autostart had booted the cluster): hub `ethtool -K eth0 gro off`; re-inserted the jump-host rule | morning routine after a hub start |
| 21/12 11:20 | B | `cluster.conf`: `EDGE_ALLOW=<uni-wifi-range>,<lab-pc-range>,<campus-wifi-range>`; `edge up`; `hub-address-check.sh --save` | new Wi-Fi range and hub address; the lab PCs must reach the edge for D1 and the demo |
| 21/12 11:20 | B | `hubctl vm start` notesdb, ctr-paas-1, ctr-paas-2, d1vm; container service (`--max-hosts 4`) and portal on the new address; `paas.env` updated | guests come back shut off after a boot |
| 21/12 11:20 | B | `paas apply -f paas/paas.yaml`; `paas scale saas 2` | routers replaced for the new address; hello, site, SaaS /health /ready /login all ok |
| 21/12 12:12 | B | USB-Ethernet on `<hub>` to the team's own router (`<router-lan>`, no internet); `cluster.conf`: `EDGE_IF=<usb-nic>`, `EDGE_ALLOW=<router-lan>,<uni-wifi-range>,<lab-pc-range>,<campus-wifi-range>`; `edge up` | the uni Wi-Fi blocks devices from reaching each other (client isolation): customers now come in by the router; internet stays on the Wi-Fi |
| 21/12 12:12 | B | portal `--public-api` and `paas.env` on the cable address; `paas apply -f paas/paas.yaml`; `paas scale saas 2` | routers replaced for the new address; hello, site, SaaS /health /ready /login ok |
| 21/12 12:12 | B | `hub-address-check.sh` reads `EDGE_IF` from `cluster.conf`; `--save` | it took the default route (the Wi-Fi) |
| 21/12 12:24 | B | NetworkManager "Wired connection 1": fixed address `<hub>`/24, no gateway, never default; `edge up` | the team's device now runs as a switch (no DHCP): the cable got no address. Internet stays on the Wi-Fi |
| 21/12 13:14 | B | `host export vdc-host-pc3.tar --remote 3`, `host export vdc-host-pc4.tar --remote 4` | WireGuard bundles for Valdi (host 3) and Wepe (host 4), joining over the team switch |
| 21/12 13:43 | Valdi (host 3) | `host init 3 --wg <hub>`, `net-up`, `spoke add 2` over the team switch | joined: hv301, hv302 Ready |
| 21/12 13:48 | Wepe (host 4) | `host init 4 --wg <hub>`, `net-up`, `spoke add 2` over the team switch | joined: hv401, hv402 Ready |
| 21/12 14:14 | Argya | `~/.config/vdc/meter.env` (TEAM_REPO = the team repo clone, USAGE_TOKEN of production); `vdc_meter.py --check`, then the loop (setsid nohup) | Role 4: meter with its own provider account `meter` |
| 21/12 14:14 | Argya | `portal.py ... --meter-config provider/metering/metrics.json` | invoices show the meter's charges, not VM hours only |
| 21/12 14:23 | Argya | `sched mode active` (`cluster.conf`: `SCHED_MODE=active`, default `spread`) | TESTING 1.8: new container hosts spread over the laptops (brief 6.3) |
| 21/12 14:23 | Argya | `notesdb`: `doas ./db.sh status`, `doas ./db.sh backup`; dumps copied to the hub laptop (outside the repo) | TESTING 1.12: backup before spreading the PaaS and the laptop pull |
| 21/12 14:26 | Argya | `hubctl vm start` d1vm2, d1phone; `hubctl vm add d1test d1valdi hv301`, `hubctl vm add d1test d1wepe hv401` (cirros, 256 MB); `edge sync` | D1: a guest on each laptop. d1vm on the hub pings all four across the WireGuard tunnels |
| 21/12 14:32 | Argya | `paas hosts add` | brief 6.3: a container host on another laptop. `spread` (active) placed ctr-paas-3 on hv302 (Valdi's laptop) in 70 s |
| 21/12 14:32 | Argya | `paas scale saas 3` | saas-3 on ctr-paas-3, plus the standby router `saas-router` there; both routers list all 3 replicas |
| 21/12 14:32 | Argya | `cloud stop`, `cloud start` | the API had started while the cable had no address: port `connect` lines read `<lab PC>` and `paas scale` crashed on them. Restarted, it reads the cable address |
| 21/12 14:45 | Argya | saved `hubctl nodes`, `host remote list`, `hubctl vms`, `paas hosts` to `evidence/` | D1 evidence while all four laptops are joined |
| 21/12 15:20 | Argya | `saas/deploy.sh configure saas-staging` (STAGING_* settings); `paas deploy saas-staging --git … --rev e0f9855 --replicas 1` | brief app pipeline step 3 needs a staging app: campus port 47004, router on laptop 1, standby on laptop 3; smoke passes on staging and production |
| 21/12 15:31 | Argya | API: user `pipeline` in tenant `paas` (consumer); key `vdc-pipeline` added on `notesdb` | the pipeline's own login and SSH key (brief: a separate tenant account for the pipeline); secret values in a 600 folder on the hub laptop, never in git |
| 21/12 16:25 | Argya, Izzudin, Valdi | laptop-pull rehearsal: Valdi's cable unplugged; `paas recover` by hand (scaling loop not running) | port 47002 moved to saas-router-2 at 16:26:00; replicas back 3/3; recovery complete after 76 s. SaaS away ~58 s by the router log (all of it before recover was typed); Izzudin's watch.txt has the official number |
| 21/12 16:37 | Argya | cable back; runbook §2: `lab-guest del ctr-paas-3` on hv302 (leftover), `paas hosts release`, `paas hosts add` (spread → hv302), `paas recover` | spread again: saas-3, hello-3 and standby routers on laptop 3. Evidence in evidence/paas/cluster-laptop-pull/ |
| 21/12 16:51 | Argya | `host export vdc-host-pc5.tar --remote 5` | bundle for Ipang (host 5, tunnel 10.19.0.5, spokes hv501/hv502): brief rule 5 + D1, every laptop is a spoke. Peer 5 registered, waiting |
| 21/12 17:21 | Argya | Ipang joined as host 5 (WireGuard from the switch): hv501, hv502 Ready. `hubctl vm add d1test d1ipang hv501` (port 46009) | D1: a test guest on each laptop; d1vm (hub) pings d1vm2 (laptop 2), d1valdi (3), d1ipang (5) |
| 21/12 17:27 | Argya | DB backup (production + staging) to the hub laptop; meter, portal, container service stopped; `cluster.sh shutdown` | end of the day; autostart stays on |
| 22/12 08:36 | Argya | morning setup: GRO off, jump rule (handle 31), guests started, container service + portal + meter, `cloud stop/start` (API had started before the cable had its address: URLs read `<lab PC>`) | hub side ready; SaaS /health /ready /login ok on the hub laptop; spokes of laptops 2-5 not yet connected |
| 22/12 10:20 | Argya | DB + meter backups; meter, portal, container service stopped; `cluster.sh shutdown` | after the demo |
