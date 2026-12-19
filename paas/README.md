# PaaS (Part 2): `paas`

`paas.py` turns an image (or a git repository) into replicas behind one campus URL, through the
vdc-cluster container service. Owners: Role 2 (B) and Role 3 (C); router scaling: Role 1 (A).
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
| `paas deploy APP IMAGE` | first deploy (1 replica) or a **rolling update**: one replica at a time, each must answer its health path (default `/health`) before the next; exit 1 if one doesn't. Keeps the replica count and settings. Options: `--port` (default 8000), `--replicas`, `--health`, `--mem` (MB, default 192), `--internal` |
| `paas deploy APP --git URL [--rev REF] [--runtime python\|static] [--dir D] [--cmd CMD]` | run straight from a repository (cloned when the container starts) |
| `paas scale APP N` | N replicas; also replaces replicas that died |
| `paas list`, `paas logs APP`, `paas url APP`, `paas delete APP` | |
| `paas validate\|plan\|apply\|urls -f paas.yaml` | the whole PaaS from a file (rule 3): rebuild from an empty tenant, a second run changes nothing; `plan --exit-code` = 2 on drift |

App names: lowercase letters, digits, `-` (e.g. `saas-staging`), not ending in `-<number>` or `-router`.

## How an app runs

```
campus  ──►  <hub>:47xxx  ──►  APP-router (nginx, campus port)  ──►  APP-1, APP-2, ...  (internal only)
                                    │ every 3 s: "which replicas of APP run?" → container service
```

- **Replicas** `APP-1..N` have no campus port of their own; only the tenant reaches them.
- **The router** `APP-router` holds the app's one campus URL. It finds the running replicas itself
  (it logs in to the API and reads the container list every 3 s), so its URL stays the same through
  updates and scaling. `proxy_connect_timeout 1s`, retries the next replica on error,
  `X-Forwarded-For` appended (what the SaaS login limit needs).
- `--internal` apps (backing services) get no router and no URL.
- The router reaches the API on the hub's **campus** address (tenants can't reach the cluster's
  underlay). When the hub's address changes, `paas apply` / `paas deploy` re-creates the routers.
- `/__paas/probe/<replica>/<path>` on the router is how `paas` checks a new replica's health from
  campus; it only reaches tenant addresses and container ports.

## Tested on the team cluster (19/12)

- `apply` from an empty tenant (112 s), second run no changes; drift → exit 2 → repaired; routers
  find their replicas; static app from git.
- **The notes SaaS** (`saas/`): settings with its own `deploy.sh configure`, `deploy` from git with
  2 replicas (62 s), its smoke test passes (`/health` version, `/ready` with the PostgreSQL in
  `notesdb`, `/login`); a rolling settings change kept the app up (116/120 health checks during the
  update). Evidence: `evidence/role2/team/paas-saas/`.

## Known limits / to do

- During a replacement the router may send a request to the removed replica for up to 3 s (4 of
  120 checks failed): create the new replica before removing the old one (surge), or let the
  router drop upstreams that fail.
- The container service can't pin a host, so replicas may share one container host or sit on a
  laptop that gets pulled; `paas scale` / `paas apply` recreates what died.
- Scaling by request rate (A): read the router's access log, call `paas scale`.
- Metering hooks (D): app-hours from `paas list`, requests from the router log.
