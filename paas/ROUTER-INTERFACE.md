# Proposal for A: how `paas` and the router fit together

Draft by B (Role 2). Today each replica gets its own campus port, so an app with 2 replicas has
2 URLs. The brief wants one URL per app with an nginx router in front of the replicas (A's part).
This page proposes the interface so we can build both sides at the same time. Change anything.

## What `paas` gives the router

For every app, the replicas' addresses inside the PaaS tenant. The container service already has
them: each replica is published on its container host (`address`, `host_port`), reachable from
anything in the same tenant subnet.

```
paas routes -f paas.yaml          # proposed new command, JSON on stdout:
{"hello": ["10.102.20.10:20000", "10.102.20.10:20001"],
 "site":  ["10.102.20.10:20002"]}
```

With a router, replicas switch from `expose: ports` (campus port each) to `expose: internal`
(no campus port). Only the router has campus ports: one per app, or one in total with
`server_name`/path routing.

## Router as a container of the same tenant (proposal)

- Image `nginx:alpine`, deployed by `paas` itself (it is just another app: `router-1`), with a
  campus port per app.
- Its config comes from an env var, so a new replica list = a new spec = `paas` replaces it:
  ```
  ROUTES="hello=10.102.20.10:20000,10.102.20.10:20001;site=10.102.20.10:20002"
  ```
  and a start command that writes one `upstream` + `server` block per app, then runs nginx.
  (Replacing the router drops connections for ~2 s. Better, A's choice: keep the router running
  and push a new config with `POST /addon/containers/router-1/exec` + `nginx -s reload`.)
- Scaling (A): request rate from the router's access log (`GET /addon/containers/router-1/logs`)
  or nginx `stub_status`; the scaler calls `paas scale APP N` (or edits `replicas:` and runs
  `paas apply`), then updates the router.

## Open questions for A

1. One campus port per app (simple, `http://<hub>:47xxx/`) or one port with paths/hostnames?
2. Reload by exec, or replace the router on change?
3. Laptop pull: a container host is a VM on some spoke. If its laptop is pulled, every replica on
   it is gone. Does the container service notice (state `error`/`unknown`)? Then `paas apply`
   recreates the missing replicas on another host (needs `--max-hosts` ≥ 2 and room), and the
   router must drop the dead upstreams. Who runs that: the scaler loop, or a runbook step?
4. Spread replicas over hosts (brief: "spread replicas"): the container service fills the fullest
   host first. With 2 hosts, do we force spread (e.g. one host per replica index) or accept it?

Campus ports for the router come from the same pool as everything else (47000–47999, the tenant's
`max_ports` quota, default 5): ask C (quotas) to raise it for the PaaS tenant if needed.
