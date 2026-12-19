# Report drafts: Role 2 (network and access) + PaaS deploy

Drafts from the practice run (19/12). Replace "practice" evidence with the campus run's files
before submitting. No real addresses: `<hub>`, `<laptop-N>`, `<lab-pc>` (a test PC), `<campus-net>`.

---

## For §2: the broad-network-access row

| Characteristic | IaaS / CaaS (provider) | PaaS | SaaS |
|---|---|---|---|
| **Broad network access** | Any campus PC reaches the provider with standard clients only: a browser for the portal (`:8080`) and the API docs (`:36100/docs`), `ssh` to each VM on its own campus port (46000–46999) or through the jump host (`:45222`), the VM's console in the browser (web console, 45300–45399), and tenant services on booked campus ports (47000–47999). One edge on the hub host forwards these ports; `EDGE_ALLOW` limits them to the campus range. Evidence: `evidence/role2/<date>-phase2/` (edge status, iptables rules), `<date>-d1-campus/d1-check.txt` (8/8 from a campus PC outside the cluster), screenshots 04–12. | An app is reachable from any campus browser on a campus URL as soon as `paas deploy`/`paas apply` returns (`http://<hub>:47xxx/`); the developer uses only `paas` (HTTP to the portal) or a `git push` (pipeline). Evidence: `evidence/role2/paas-iac/01-rebuild-from-empty.txt`, CI run. | Customers use the SaaS from any campus browser at its PaaS URL; nothing to install. Evidence: E's screenshots / load test from a campus PC. |

---

## For §7: trust model (Role 2's findings)

What a tenant or a campus user can and can't do, and where we had to trust more than we'd like:

1. **Who reaches what.** `EDGE_ALLOW` filters only the *forwarded* ports (hub SSH, jump host,
   consoles, guest SSH, tenant ports): a client outside the range gets a timeout (tested: a
   device outside `EDGE_ALLOW` timed out on 46xxx and 47xxx). The API (36100) and the portal
   (8080) are served by the hub host itself and are **not** covered: anyone who reaches the hub
   host reaches them (tested: both still answered from outside `EDGE_ALLOW`). We
   [did / did not] add a host firewall rule (ufw) for them. A real provider puts a load
   balancer / WAF with TLS in front of the API and the console.
2. **No TLS.** The portal, the API and its tokens travel as plain HTTP over the campus network:
   anyone on the path can read a tenant's password at login. Real providers: HTTPS everywhere.
3. **Keys, not passwords, for guests.** `GUEST_SSH_PASSWORD=no`: guest SSH ports accept only the
   tenant's keys (tested: key login, no password prompt). Caveats: CirrOS images ignore the
   setting, and every guest's *console* password is the same shared default (`GUEST_PASSWORD`).
   A real provider generates a per-VM password or only injects keys.
4. **The jump host** gives each tenant an account that can only forward into its own subnet: no
   shell on the hub (tested: `ssh -J` works, a direct login is refused). **Kit bug found on the
   multi-laptop cluster:** the hub enforces this with a per-uid firewall rule (`meta skuid <uid> …
   reject` for anything outside the tenant subnet). The kernel keeps the socket's uid on the
   *encapsulated* Geneve packet that carries the connection to a guest on another node (outer
   UDP 6081 to the spoke's underlay address), so that packet is rejected: the jump host only
   reaches guests on the hub itself. Found by packet capture (the SYN never reached the spoke) and
   a counter rule (3 outer packets with the tenant's uid). The guests' own campus ports are not
   affected. Our workaround: accept outer Geneve packets (UDP 6081 to the underlay) before the
   per-tenant rules; re-tested: the jump host reaches guests on another laptop, and a tenant's
   jump account is still refused by another tenant's subnet (the inner packet is still checked). A real provider: filter tenant traffic on the inner packet only (e.g. mark by uid and
   match the mark on the tenant bridge), and test every access path on more than one node.
5. **Web console URLs are bearer secrets**: whoever has the URL gets the console until it
   expires (60 min). We never log or screenshot them; our evidence scripts mask the session IDs.
6. **Tenant isolation** holds at the network level: a VM of tenant B can't reach tenant A's VM,
   while reaching its own gateway (tested).
7. **A kit bug we found and fixed (file ownership).** The kit copies its files into the hub and
   spoke images with `cp -a`, keeping the owner and modes of the copy on the main PC. Cloned as a
   normal user, the hub's `/`, `/etc`, `/var/lib/lab`, `hubctl` and init scripts belonged to that
   user (uid 1000) and were group-writable. Effects: sshd's `StrictModes` refused every tenant key
   on the jump host; and, worse in principle, scripts that run as root were owned by a non-root
   uid. Fix without changing the kit's content: `chown -R root:root` + `chmod -R go-w` on the
   `rootfs` folders before `build` (or then `update`). Logged in the team log.
7b. **Tenants can't reach the cluster's underlay** (tested: a tenant VM times out on the hub
   laptop's 10.20.x address, while the hub reaches it). Good isolation; it means tenant-side
   services (our PaaS routers) reach the cloud API on the public (campus) address like any client.
8. **Everything rides on WireGuard to one Wi-Fi laptop.** The tunnels are encrypted (better than
   the unencrypted switch underlay the kit expects), but each spoke's bundle holds a WireGuard key
   that lets that laptop into the underlay; a leaked bundle is revoked with `host remote del <ID>`.
9. **Shared secrets in the team.** The join token and lab SSH key are in every host bundle; the
   lab PCs' password (test machines) was shared in the team chat. Anyone with either is root on the cluster. A
   real provider: per-host credentials, short-lived, from a secrets store; SSH keys, not passwords.
10. **PaaS.** The pipeline holds the PaaS tenant's password (GitHub secret) and runs on a
   self-hosted runner that executes repository code: private repo, approval for outside
   contributors. A token for a private git repository ends up in the app container's environment,
   visible to the PaaS tenant (not to other tenants); `paas list` masks it.

---

## For §8: single points of failure (Role 2's part)

| SPOF | Effect | Fix first? |
|---|---|---|
| **The hub laptop on Wi-Fi** (our deviation from rule 5: no wired machine was available, the lab PCs are for testing only) | Everything: the only way in (edge, API, portal) *and* the end of every spoke's WireGuard tunnel. Wi-Fi drops, a changed DHCP address, a flat battery or someone closing it takes the whole cloud down. | This one first: a wired, fixed machine with a reserved address (what rule 5 asks for); until then our morning address check + `autostart on` everywhere (team-cluster-sheet §6). |
| The hub host's campus address | A DHCP change breaks every saved URL and every WireGuard join (`host init --wg <new>` on every spoke). | A reserved address; a DNS name instead of an address; a second edge host with a floating address (VRRP) or a load balancer in front. |
| The cloud API + portal processes on the hub host | No new VMs/containers, no portal; running guests keep running and keep their ports. | Run them as services (`cloud enable`, `autostart on`), monitor them. |
| The PaaS router (one container) | All apps unreachable while it's down. | Two routers on different hosts behind the edge. |
| The pipeline runner (one machine) | No releases; production keeps running. | A second runner. |

## For §5: the laptop pull, from the edge's side

The hub host is never pulled, so every campus port keeps forwarding. What breaks is the guests
and containers behind ports that pointed at the pulled machine: those connections time out.
Recovery check: `hubctl nodes` (pulled spokes NotReady after ~30 s), `edge status` (ports of
guests recreated elsewhere appear), `edge sync` if a guest was recreated on the hub directly;
`paas plan` shows missing replicas, `paas apply` recreates them on a live host.

---

## For §9: individual page (B), draft

**Role:** network and access (Part 1), PaaS deploy CLI and pipelines with C (Part 2).

**What I built.** Before the team cluster existed I rehearsed the whole access layer on a
one-laptop cluster: the edge and `EDGE_ALLOW`, the cloud API and portal, a test tenant and VM
reached from another device by guest port, jump host, web console and a tenant port, plus the
negative tests. I wrote the Phase 2 runbook and a command sheet for the team, a campus
reachability test (`reach-test.py`), evidence scripts with address masking (`edge-evidence.sh`,
`mask-ips.pl`) and the D1 check run from a campus PC (`d1-campus-check.sh`). In Part 2 I wrote
`paas`: deploy from an image or a git repository, scale, env, logs, delete, and a declarative
`plan/apply` from `paas.yaml` that rebuilds the PaaS from an empty tenant in about 70 s and
changes nothing on a second run; and the pipeline (`ci/pipeline.sh` + GitHub Actions) with plan on
pull requests, apply + smoke test on merge, and a nightly drift check.

**What went wrong.**
- The jump host refused every key. The hub's log said "bad ownership or modes for directory
  /var/lib/lab"; the cause was the kit copying its files with the owner of my user (trust model
  item 7). Fix: two commands before `build`.
- After `update`, the cloud API stayed down: its Redis lost its socket in a restart race. Fix:
  `cloud stop` + `cloud start`.
- My first evidence scripts would have leaked a home address, campus ranges, live console URLs
  and an SSH `known_hosts` with the real address into the repository; testing them against a live
  cluster found all of it.
- [campus: what broke on the real network]

**What I learned.** [to write after the demo: e.g. that "reachable" has layers (campus routing,
host firewall, the kit's `EDGE_ALLOW`, the guest's own SSH settings) and each needs its own test,
including tests that must fail; that a declarative tool needs a way to say what it does *not*
own; ...]
