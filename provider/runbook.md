# Provider runbook

For someone who did not build the cluster. `hub$` = on the hub laptop in the kit folder
(`~/vdc/team/vdc-cluster`), `laptop$` = on the spoke laptop in its kit folder (`~/vdc-team`),
`paas$` = anywhere on campus in this repo, with `P="python3 paas/paas.py --env-file paas.env"`.
Write every change in [team-log.md](team-log.md). Addresses: `<hub>`, never the real one.

1. [A laptop was lost: recover](#1-a-laptop-was-lost-recover)
2. [The laptop comes back](#2-the-laptop-comes-back)
3. [Add a laptop](#3-add-a-laptop)
4. [Remove a laptop on purpose](#4-remove-a-laptop-on-purpose)
5. [Onboard a tenant](#5-onboard-a-tenant)
6. [Find and remove an empty container host](#6-find-and-remove-an-empty-container-host)
7. [What must be set up before the demo](#7-what-must-be-set-up-before-the-demo)

## 1. A laptop was lost: recover

Goal: the SaaS answers again within 5 minutes. The hub laptop and the database on it are still there.

If the scaling loop runs (`systemctl --user status paas-autoscale` on the hub laptop), it does all of this
by itself. Watch it with `journalctl --user -fu paas-autoscale`. Otherwise:

```bash
paas$ $P recover
```

| You see | Meaning |
|---|---|
| `campus port 47xxx now goes to saas-router-2` | the URL works again, on the replicas that are left |
| then about 45 s of silence | it makes sure that the laptop is gone and not just slow. `ctr-... answers again`: it was slow, nothing is replaced |
| `the lost hosts are out of use`, `restoring ...` | new replicas on the laptops that are left |
| `recovery complete` | done |
| `NOT complete: run it again` | the lines above it say what failed. Fix that or wait, then run the same command: it goes on where it stopped |

Check: open the SaaS, log in, open a note. `$P hosts` shows what runs where.

- `no container host has ... MB free` / `could not create a container host`, and it stays `NOT complete`: there is no room.
  The SaaS answers meanwhile, with fewer replicas. But until the recovery is complete, `deploy`, `scale` and both pipelines stop with
  `the recovery is not complete`. Best: get room. Delete the container host of another tenant (section 6), bring the laptop back, or
  add a spoke on the hub laptop (section 3); it then completes by itself. Otherwise give up the sample apps, in this order:

  1. `$P delete hello`, then `$P delete site`. `another command took over`: run that one again.
  2. Portal, as a user of `paas`, *Containers*: delete `paas-journal`. It is the list of what has to come back. **Without this step the
     recovery creates the deleted app again** and stays incomplete.
  3. After 30 seconds `$P recover` says `nothing to recover`. The loop brings the SaaS back to two replicas.

  Don't run the infrastructure pipeline before the laptop is back: it would create `hello` and `site` again. (Tested on the simulation only.)
- The database: `notesdb` must be on the hub laptop (`hub$ sudo ./cluster.sh hubctl vms`, node `hub` or
  `hv1xx`). Nothing can recover it from a laptop that left.
- VMs of other tenants on that laptop stay down until it returns. Tell their owners.

## 2. The laptop comes back

The container hosts that were lost have been replaced, but their old VMs are still on the laptop and may start again.

```bash
hub$ sudo ./cluster.sh hubctl nodes                        # its spokes are Ready again
hub$ sudo ./cluster.sh hubctl vms                          # what the hub knows, with the node
hub$ sudo ./cluster.sh hubctl exec hv201 virsh list --all  # what is really on the spoke; each spoke of the laptop
```

A `ctr-...` VM on the spoke that `hubctl vms` does not list **on that node** is a leftover. Look at the node,
not only at the name: a new host can have the same name on another node. Remove the leftover on that spoke:

```bash
hub$ sudo ./cluster.sh hubctl exec hv201 lab-guest del ctr-paas-1
paas$ $P hosts release        # only now: gives back the old addresses, which were reserved until here
paas$ $P recover              # spreads the replicas over the laptops again
```

(`lab-guest del` is what the hub itself runs when it deletes a VM. Not tried on the real cluster yet.)

## 3. Add a laptop

1. Choose a free host ID (2-254) in the [address plan](network-access/address-plan.md).
2. `hub$ sudo ./cluster.sh host export vdc-host-pc<ID>.tar --remote <ID>`, then `sudo ./cluster.sh net-up`.
3. Give the file to the owner in person (USB stick). It holds the keys of the cluster.
4. The owner follows [JOIN-AS-SPOKE.md](JOIN-AS-SPOKE.md).
5. Check: `hub$ sudo ./cluster.sh hubctl nodes`: every new spoke is `Ready`. Create a test VM; delete it.
6. `paas$ $P hosts add` puts a container host on it, if the tenant has not reached its limit. `$P recover` spreads the replicas.

More room on a laptop that has joined: `sudo ./cluster.sh spoke add 1` there. Each spoke takes 2048 MB of the laptop's RAM.

## 4. Remove a laptop on purpose

1. `hub$ sudo ./cluster.sh hubctl vms`: which VMs are on its spokes (`hv<ID>..`)?
2. Container hosts of the PaaS: make sure the rest has room (`paas$ $P hosts` must not warn about that
   laptop), then treat it as a lost laptop: the owner runs `laptop$ sudo ./cluster.sh shutdown`, and you do section 1.
3. Other VMs: their owners delete them and create them again elsewhere. There is no live migration.
4. When no VM is left: `laptop$ sudo ./cluster.sh rm hv<ID>01`, and the same for its other spokes. A spoke that still has VMs is refused.
5. `laptop$ sudo ./cluster.sh autostart off && sudo ./cluster.sh net-down`, and delete the kit folder there (it has the cluster's keys).
6. `hub$ sudo ./cluster.sh host remote del <ID>`.

## 5. Onboard a tenant

Portal > log in as provider > **Onboard tenant**: name, first user, password (at least 8 characters).
The defaults in the [catalog](service-catalog.md) apply; the network is chosen automatically. The same with the API:

```bash
API=http://<hub>:36100
T=$(curl -s $API/auth/token -d username=admin --data-urlencode "password=$ADMIN_PASSWORD" | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
curl -s $API/provider/tenants -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -d '{"name": "acme", "admin_username": "alice", "admin_password": "<at least 8>"}'
```

1. Give the customer the portal address, the login and the catalog. Nothing else.
2. Change a quota: portal > Tenants, or `PUT /provider/tenants/acme/quota`.
3. After a tenant is added the hub rewrites its firewall: re-apply the jump-host rule
   ([known kit behaviours](network-access/team-cluster-sheet.md#known-kit-behaviours-from-the-rehearsal)).
4. Check as the customer, from a campus PC: log in, run an `nginx:alpine` container, open its campus URL, look at Usage.

## 6. Find and remove an empty container host

A container host is a VM that costs 1024 MB whether it is used or not.

**The PaaS tenant:** the scaling loop does it. By hand:

```bash
paas$ $P hosts               # "(empty)" = nothing on it
paas$ $P hosts prune         # removes empty hosts, but keeps what a recovery would need
```

**Any other tenant, or without our CLI:** the rule is: status `ready`, no containers, no stacks, for more than a minute.

```bash
A=http://<hub>:8080/addon/containers          # T = token of the tenant, or of the provider
curl -s $A/hosts -H "Authorization: Bearer $T" | python3 -c '
import json, sys
for h in json.load(sys.stdin):
    if h["status"] == "ready" and not h["containers"] and not h["stacks"]: print(h["tenant"], h["name"])'
curl -s -X DELETE $A/hosts/<name> -H "Authorization: Bearer $T"
```

- Always through the container service. Deleting the VM itself leaves a host in its list that does not exist.
- The service refuses a host that still has containers. Don't remove those to get it empty.
- Keep at least one host per tenant that is in use: the next container would wait minutes for a new one.

## 7. What must be set up before the demo

The PaaS can only move an app to a laptop that has room for it, and it can't choose the laptop of a container
host: the provider's scheduler does. So the provider sets this, once:

| What | Why | Command |
|---|---|---|
| Scheduler `spread`, mode `active` | puts the hosts of one tenant on different laptops. In `shadow` mode it only writes down what it would do | `hub$ sudo ./cluster.sh sched mode active`, check with `sched list` |
| `--max-hosts 4` (at least 3) for the container service | 2 is the default: no third host under load, and no new one while a lost one is being removed | restart `vdc_containers.py` with that option and the same `--state` |
| A second spoke on the hub laptop | it is the only laptop that is never pulled. Per node 1465 MB can be booked; next to `notesdb` (1024) and `d1vm` (256) a container host (1024) only fits where nothing else is | `hub$ sudo ./cluster.sh spoke add 1` (takes 2048 MB RAM) |
| Quota of tenant `paas`: 8 VMs, 10 vCPU, 5120 MB, 10 ports | exactly `notesdb` + 4 container hosts | done on 19/12 |
| GRO off on the hub, after every hub start | otherwise image pulls on spokes hang, so nothing can be restored there | `hub$ sudo ./cluster.sh ssh hub 'ethtool -K eth0 gro off'` |

How to check: `paas$ $P hosts` ends with `any one spoke laptop can be lost: the rest has room for everything on it`.

**To confirm by the hub owner:** the current values of the first three rows, and on which node each `ctr-paas-N` runs now.
