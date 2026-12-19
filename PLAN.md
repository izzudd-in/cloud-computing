# Final project plan: Build a Cloud Provider on vdc-cluster

**Demo:** 21/12/2026 (batch 1) or 22/12/2026 (batch 2), 08.00–11.00. Register the batch in the
sheet. **Today is 19/12, so there are 2–3 days left.** Everyone uploads the report to myITS
Classroom. Servers must be up *before* the session.

## 0. Team and machines (fill in now)

| Role | Name | Laptop | Host ID | Spokes | Part 2 job |
|---|---|---|---|---|---|
| 1 DC operations | A | | | | PaaS router + scaling |
| **2 Network and access** | **B (Argya)** | **hub host** (Wi-Fi, host 1): edge, API, portal run here | | | PaaS deploy API/CLI + CI/CD |
| 3 Service catalog | C | | | | PaaS deploy API/CLI + CI/CD |
| 4 Metering and billing | D | | | | Metering PaaS/SaaS |
| 5 Capacity and placement | E | | | | SaaS app (notes) |

Names are placeholders (A–E) until the real roster is known. Layout (decided 19/12): **everything over WireGuard**. Hub host = B's laptop (ID 1, campus Wi-Fi); A, C, D, E's laptops = spokes 2–5 joined by WireGuard; NETICS lab PCs = testing only (D1/demo campus PC). The Wi-Fi hub deviates from rule 5: ask the lecturer, document it. Commands: `provider/network-access/team-cluster-sheet.md`.

**SaaS (decided 19/12): a multi-tenant notes app** (sign-up per customer, notes kept apart per customer), deployed through our PaaS.

Part 2 assignment is a suggestion: Role 2 and Role 3 already know the API, the ports and the
portal, which is what the deploy CLI needs. Change freely.

**Hub host:** B's laptop on campus Wi-Fi, all spokes by WireGuard (no wired machine available; lab PCs are for testing only). It
must be reachable from other campus PCs on 36100/8080/45xxx–47xxx. Role 2 tests that first.

## 1. Repo layout (required by the brief)

```
provider/            cluster.conf (our copy), catalog, meter config, scheduler choice,
                     runbook, team-log.md, network-access/ (Role 2)
paas/                PaaS code, IaC (Ansible / vdc.py), pipeline file, README
saas/                the app, deploy script for our PaaS, pipeline file
evidence/            screenshots, command output, load-test data, graphs (per role)
report.pdf
```

The kit (`cloud2023/vdc-cluster`, `vdc-portal`, `vdc-containers`, `iac-lab`) is used **as is**
and is not copied in here.

## 2. Schedule (compressed)

| When | Phase | Lead | Done when |
|---|---|---|---|
| **19/12 evening** | Homework: every laptop passes the checklist (`setup/install-host-packages.sh`), roles fixed, hub chosen, Role 2 reachability test from a campus PC | all | checklist output sent to lecturer |
| **20/12 morning** | P1 data center: `init`, `build`, `up` on hub; laptops join (`host export` / `host init` / `net-up` / `mtu-check` / `spoke add`) | 1 | `hubctl nodes` all Ready, test guest on each laptop |
| **20/12 midday** | P2 access: cloud API, portal, `edge up`, `EDGE_ALLOW` | **2**, 3 | **D1**: from a campus PC: `/docs`, portal, tenant login, VM, SSH via guest port |
| 20/12 afternoon | P3 catalog + vdc-containers + `--addon containers=` | 3 | tenant runs nginx from portal, reaches it on a campus port |
| 20/12 afternoon | P4 prices, `vdc_meter.py --check`/loop, scheduler policy, `--max-hosts`, scale-down procedure, runbook | 4, 5 | meter report, invoice |
| 20/12 evening | P5 acceptance test (one member as customer) | all | **D2** passed with nobody touching the tenant |
| 20–21/12 | P6 PaaS (deploy/scale/logs/env/delete/list, nginx router, spread replicas, Ansible rebuild, runner + infra pipeline) | Part 2 owners | **D3** |
| 21/12 | P7 SaaS on PaaS, app pipeline, scaling loop, PaaS/SaaS metering, load test + graph | Part 2 owners | **D4** |
| before demo | P8 rehearse 30-min demo incl. laptop pull; P9 report (≤15 pages) | all | **D5** |

If we are batch 1 (21/12), Part 2 has to be minimal: get D1+D2 solid (50 % of the grade),
then the smallest PaaS that satisfies D3.

## 3. Role 2 work list (Argya)

Details in [provider/network-access/ROLE2.md](provider/network-access/ROLE2.md).

- [ ] My laptop: free 20 GB disk, USB-Ethernet adapter, run `setup/install-host-packages.sh`
- [ ] Reachability test of the hub host from another campus PC (Wi-Fi isolation, firewall)
- [ ] Pick `EDGE_ALLOW` ranges; set `GUEST_SSH_PASSWORD=no`; `update`; log it
- [ ] With Role 3: `cloud install/start`, portal with `--public-api`
- [ ] `edge up`, `autostart on`; `edge-evidence.sh`
- [ ] `d1-campus-check.sh` passes from a campus PC outside the cluster → **D1**
- [ ] Optional ufw rule for 36100/8080; negative test from outside `EDGE_ALLOW`
- [ ] Laptop-pull checklist for the edge; agree router port strategy with PaaS router owner
- [ ] Part 2: deploy CLI (`deploy/scale/logs/env/delete/list`) using the container service API and `POST /tenant/ports` for the campus URL
- [ ] Report: broad-network-access row, trust model & SPOF input, my individual page

## 4. Team log

Every change to the cluster goes in [provider/team-log.md](provider/team-log.md):
`date | who | command | why`. It is an appendix of the report.
