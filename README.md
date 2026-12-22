# Team repo: cloud provider on vdc-cluster

| Start here | |
|---|---|
| [PLAN.md](PLAN.md) | roles, what differs from the assignment, schedule |
| [TESTING.md](TESTING.md) | the test day, step by step: from a cold start to all evidence for D1 to D5 |
| [REQUIREMENTS.md](REQUIREMENTS.md) | every requirement of the assignment: its state and the file that proves it |
| [DEMO.md](DEMO.md) | the 30 minutes of the demo, with fallbacks |
| [provider/runbook.md](provider/runbook.md) | a laptop was lost, came back, joins or leaves; a new tenant |

- `provider/` cluster.conf (our copy of the kit's; diff it against the kit to see our changes), [service catalog](provider/service-catalog.md), [metering](provider/metering/README.md), [runbook](provider/runbook.md) (with the scheduler choice), [kit findings](provider/kit-findings.md), [team log](provider/team-log.md), [network & access (Role 2)](provider/network-access/ROLE2.md)
- [`paas/`](paas/README.md) the PaaS: CLI, routers, scaling, recovery
- [`paas/iac/`](paas/iac/README.md) the rebuild from an empty tenant with one command
- [`saas/`](saas/README.md) the application, its deploy script and database
- [`ci/`](ci/README.md) both pipelines, the runner, the secrets
- `evidence/` output and screenshots. `local-*` and `practice/` did **not** run on the team cluster
- `report/` sources of `report.pdf`: `python3 report/build.py`
- `setup/install-host-packages.sh` homework checklist for every laptop (`sudo bash setup/install-host-packages.sh`)

## How the system works

Five laptops form one cloud. Each layer is a customer of the layer below and uses only its API, with a tenant login.

```
 ┌──────────────────────────────────────────────────────────────────────┐
 │ SaaS   Notes: customers sign up and write notes       <hub>:47002    │  end users (browser)
 │        staging copy for the pipeline                   <hub>:47004    │
 ├──────────────────────────────────────────────────────────────────────┤
 │ PaaS   paas CLI, nginx routers, replicas, scaling, recovery          │  developers (CLI, pipeline)
 │        tenant `paas`; sample apps hello :47001, site :47000          │
 ├──────────────────────────────────────────────────────────────────────┤
 │ CaaS   container service: a container host is a VM with Docker       │  any tenant (portal, API)
 ├──────────────────────────────────────────────────────────────────────┤
 │ IaaS   cloud API :36100, portal :8080, meter, scheduler, edge        │  any tenant (portal, API)
 │        hub on <laptop-1>, spokes on <laptop-1> … <laptop-5>          │
 └──────────────────────────────────────────────────────────────────────┘
```

### The machines and the network

| Part | Where | Role |
|---|---|---|
| Hub host | `<laptop-1>`, never unplugged | hub VM (control plane, DNS, NAT, tenant firewall, scheduler), cloud API, portal, container service, meter, edge |
| Spokes | two per laptop: `hv1xx` on `<laptop-1>`, `hv2xx` on `<laptop-2>`, … `hv5xx` on `<laptop-5>` | hypervisors: the VMs of every tenant run here |
| Team switch | all laptops by cable, fixed addresses in one `/24` | customers reach the hub's campus address; laptops reach each other |
| Underlay `10.20.0.0/16` | WireGuard from every spoke laptop to the hub, over the switch | the cluster's internal network; tenant networks ride on it as Geneve tunnels |
| Wi-Fi | hub host only | internet for the cluster (images, packages); never for customers |

Why WireGuard and not the cable directly: the kit's underlay NIC may not carry an address, and the hub's only cable
also carries the edge. See [provider/kit-findings.md](provider/kit-findings.md) and the address plan.

### Flow 1: a customer uses the cloud (IaaS, CaaS)

```
customer laptop ──► <hub>:8080 portal / :36100 API ──► log in as tenant ──► create a VM or a container
                                                                        │
                    scheduler (policy spread) picks a spoke on some laptop ◄┘
customer laptop ──► <hub>:460xx ──► edge ──► the VM's SSH        (one campus port per VM)
customer laptop ──► <hub>:45222 jump host ──► any VM of its own tenant network
```

- The edge forwards only from the ranges in `EDGE_ALLOW`. Each tenant has its own subnet and reaches only that.
- A container is created inside a container host: a `medium` VM made by the container service through the same API.

### Flow 2: a developer deploys an app (PaaS)

```
paas deploy web nginx:alpine ──► container service ──► replicas web-1, web-2 on container hosts of different laptops
                               └► two nginx routers (active + standby, on different laptops)
                               └► one campus port <hub>:47xxx ──► active router ──► healthy replicas
```

- Commands: `deploy`, `scale`, `logs`, `env`, `delete`, `list`, plus `plan`/`apply -f paas/paas.yaml` (rebuild from an
  empty tenant; a second run changes nothing), `hosts`, `recover`, `autoscale`. Details: [paas/README.md](paas/README.md).
- Routers check every replica's health path every 2 s and drop one after two misses. Commands take turns through
  `paas-lock`.

### Flow 3: a change reaches production (CI/CD)

```
git push (saas/**) ──► runner on <laptop-2> ──► lint + tests ──✗── stop: nothing deployed
                                                │ ✓
                         image saas:<sha> to GHCR ──► deploy to saas-staging ──► smoke test ──✗── stop: production untouched
                                                                                  │ ✓
                                                deploy to saas (rolling) ──► smoke test ──✗── roll back to the previous tag
```

- The pipeline has its own login (`pipeline`, tenant `paas`) and SSH key; secrets live in the repository's secrets.
- Proven on 21/12: one release reached production, one stopped at the tests, one stopped at staging. See [ci/README.md](ci/README.md).

### Flow 4: a laptop is lost (resilience)

```
cable pulled ──► its spokes NotReady ──► router on that laptop gone ──► campus port moves to the standby router
                                                                       (paas recover, or the autoscale loop by itself)
             ──► ~45 s to confirm it is really gone ──► lost replicas recreated on the laptops that are left
cable back   ──► leftover VM deleted, addresses released, a host on that laptop again (runbook section 2)
```

- The database VM `notesdb` and the control plane stay on the hub host, which is never pulled.
- Rehearsal 21/12: the SaaS was away 58 s, all of it before `recover` was typed; recovery complete after 76 s.
  Evidence: `evidence/paas/cluster-laptop-pull/`. Procedure: [provider/runbook.md](provider/runbook.md).

### Flow 5: everything is measured (metering)

| Level | What is counted | Who pays |
|---|---|---|
| Provider | VM hours × flavor price, container vCPU, tunnels | every tenant, including `paas` |
| PaaS | app hours and requests per app | the app's owner |
| SaaS | requests and notes per customer | (free for the customer; shows the cost per customer) |

The kit's meter and our meter (`vdc_meter.py`, every 5 minutes) read the APIs; the portal shows usage and invoices.
See [provider/metering/README.md](provider/metering/README.md) and the [service catalog](provider/service-catalog.md).
