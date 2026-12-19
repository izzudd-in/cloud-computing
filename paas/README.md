# PaaS (Part 2): `paas`

`paas.py` turns an image (or a git repository) into replicas behind one campus URL, through the
vdc-cluster container service. Owners: see [PLAN.md](../PLAN.md#1-team-and-roles).
Python 3 standard library only (PyYAML optional, for `paas.yaml`).

```bash
cat > paas.env <<X          # never commit it
VDC_API=http://<hub>:8080   # the portal; VDC_CONTAINERS defaults to VDC_API/addon/containers
VDC_USER=<PaaS tenant user>
VDC_PASS=<password>
X
P="./paas.py --env-file paas.env"
```

## Commands (what `saas/deploy.sh` uses)

| Command | |
|---|---|
| `paas env APP KEY=VALUE ...` | settings. **Works before the first deploy** (kept on this machine in `~/.local/share/paas`, mode 600); on a running app it rolls them out; an unchanged value changes nothing; `KEY=` removes |
| `paas deploy APP IMAGE` | first deploy (1 replica) or a **rolling update**: for each replica, start the new one, wait until it answers its health path (default `/health`) and gets requests, then stop the old one; exit 1 if one doesn't answer. Keeps the replica count and settings. Options: `--port` (default 8000), `--replicas`, `--health`, `--mem` (MB, default 192), `--internal` |
| `paas deploy APP --git URL [--rev REF] [--runtime python\|static] [--dir D] [--cmd CMD]` | run straight from a repository (cloned when the container starts) |
| `paas scale APP N` | N replicas; also replaces replicas that died |
| `paas list`, `paas logs APP`, `paas url APP`, `paas delete APP` | |
| `paas recover [--dry-run]` | after a laptop was lost: restore everything on the others. Safe to repeat; a second run changes nothing |
| `paas hosts [add\|prune\|release]` | the container hosts, their laptops, and whether any laptop can be lost; add one; remove empty ones; `release` the addresses kept for lost hosts |
| `paas autoscale -f paas.yaml --csv FILE` | the loop: scales by request rate, and recovers by itself. `--observe` only measures |
| `paas validate\|plan\|apply\|urls -f paas.yaml` | the whole PaaS from a file (rule 3): rebuild from an empty tenant, a second run changes nothing; `plan --exit-code` = 2 on drift |

App names: lowercase letters, digits, `-` (e.g. `saas-staging`), not ending in `-<number>` or `-router`.

## How an app runs

```
campus ──► <hub>:47xxx ──► APP-router   (laptop 1) ──► APP-1, APP-2, ...   (internal only, spread)
                      └ ─► APP-router-2 (laptop 2, standby) ──► the same replicas
```

- **Replicas** `APP-<number>` have no campus port of their own. Numbers may have gaps after an update.
- **Two routers** (nginx). Every 2 s each asks the container service which replicas run, and checks
  their health path itself. A replica gets requests only after it answered, and none after two
  missed checks. If the API doesn't answer, a router keeps what it has.
- **The campus port belongs to `paas`**, not to a router. If the router in use is lost, the same port
  number moves to the standby, so the URL stays. No room on a second laptop means no standby; `paas recover`
  and the loop add it later.
- `--internal` apps (backing services) get no router and no URL.
- The router reaches the API on the hub's **campus** address (tenants can't reach the cluster's
  underlay). When the hub's address changes, `paas apply` / `paas deploy` re-creates the routers.
- On the router: `/__paas/probe/<replica>/<path>` checks a replica from campus; `/__paas/upstreams` lists
  what gets requests now; `/__paas/requests` is the request counter (2 bytes per request, so `HEAD` is enough).
- **Commands take turns**, from whichever machine they run: `paas-lock` is a container record that never
  runs. A command that died is taken over after 200 s without any job of the tenant (30 s for `recover`).

### Spreading

The container service always fills the fullest host and has no option to choose one. So `paas` picks the
host itself (the laptop, then the host, with the fewest replicas of that app), and fills every host the
service would prefer with a sleeping container (`paas-hold-a`, ...) for the moment of the creation.

A tenant doesn't see which laptop a host is on, except in the result of its own `vm.create` job
(`hv201` = laptop 2). `paas` reads it there. If that ever fails, set it by hand:
`PAAS_LAPTOPS=ctr-paas-1=1,ctr-paas-2=2`. Which laptop a *new* host gets is the provider's decision:
[what the provider must set up](../provider/runbook.md#7-what-must-be-set-up-before-the-demo).

## When a laptop is lost

`paas recover`, or nothing at all if the loop runs. What it does:

1. A router that misses two checks: its campus port moves to the standby. This takes seconds and harms nothing.
2. A host counts as lost only if neither its containers nor its VM answered for 45 s (`PAAS_LOST_AFTER`).
   A short Wi-Fi drop replaces nothing. A VM that is only shut off is started.
3. Writes down what has to come back (`paas-journal`, in the container service), then removes the lost hosts.
4. Restores routers and replicas on the hosts that are left, `PAAS_PRIORITY` apps first (default `saas`).
5. What doesn't fit gets a new container host. Last, because that takes minutes and blocks every other creation.

A step that fails doesn't stop the others. Exit 1 means something is missing: run it again, it continues from the journal.
When the laptop returns: [runbook, section 2](../provider/runbook.md#2-the-laptop-comes-back).

`paas hosts` tells you beforehand: `any one spoke laptop can be lost: the rest has room for everything on it`.

## Scaling by request rate

In `paas.yaml` (also for apps that are deployed without the file, such as the SaaS):

```yaml
scaling:
  saas: {min: 2, max: 8, up: 10, down: 6, hold: 30}   # up, down: requests/s per replica; hold: s
hosts: {min: 2}
```

More than `up` per replica over 10 s: at once as many replicas as needed. Down when the busiest moment of the
last `hold` seconds needs fewer at `down` per replica. Container hosts are added when a replica has no room, and
removed when empty, unless a recovery would need the space. `paas apply` keeps the loop's replica count.

**Run it on the hub laptop**, as a service: see [`paas-autoscale.service`](paas-autoscale.service). Never only on a laptop
that can be unplugged. While a deployment or an apply runs, the loop only measures. Two loops do no harm.

The CSV has one line per app every 2 s: `time, app, requests_per_second, replicas, hosts, event`.

**The load-test graph** in one command (the loop must be running; from any campus PC):

```bash
APP_URL=http://<hub>:47xxx EMAIL=... PASSWORD=... PAAS_ENV_FILE=paas.env \
  STAGES="30s:2:5 90s:8:5 120s:16:5 30s:2:5" paas/loadgraph.sh saas evidence/paas/cluster-loadtest
```

**Metering:** [`provider/metering`](../provider/metering/README.md).

## Tests

```bash
python3 paas/tests/test_logic.py          # the rules and counters, a second
paas/tests/run.sh [Class[.test]]          # everything on a simulated cluster, about 40 minutes
```

The simulation runs the kit's real container service and portal; each container host is a small Docker
container that can be cut off like a pulled laptop. It never touches the cluster. Output: `evidence/paas/local-*`.

## Tested on the team cluster (19/12)

The first version, before the parts above:

- `apply` from an empty tenant (112 s), second run no changes; drift → exit 2 → repaired; routers
  find their replicas; static app from git.
- **The notes SaaS** (`saas/`): settings with its own `deploy.sh configure`, `deploy` from git with
  2 replicas (62 s), its smoke test passes (`/health` version, `/ready` with the PostgreSQL in
  `notesdb`, `/login`); a rolling settings change kept the app up (116/120 health checks during the
  update). Evidence: `evidence/role2/team/paas-saas/`.

## Known limits

- Recovery, scaling and metering were tested on the simulation, not on the real cluster yet:
  [results](../evidence/paas/README.md).
- A lost laptop is not free of failed requests if it had the router in use: up to 20 s in the simulation.
- The first `apply` or `deploy` with this version replaces the routers of the first version. The URL stays;
  about 3 s of requests fail, once per app.
- If both routers of an app are lost, its URL is down until a new one runs.
- While a new container host is created, the container service creates nothing else for the tenant.
- A recovery without enough room stays incomplete, and until it is complete nothing can be deployed or scaled. It wants back every replica
  that ran at the moment of the loss, so a loss under high load needs the most room. An app that is deleted meanwhile comes back, unless
  `paas-journal` is deleted too: [runbook, section 1](../provider/runbook.md#1-a-laptop-was-lost-recover).
- After a loss, `paas hosts` says `any one spoke laptop can be lost` although replicas are still missing: it only looks at what runs now.
- Requests between the last metering round and the loss of a router are not metered.
