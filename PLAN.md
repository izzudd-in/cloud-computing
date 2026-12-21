# Plan: build a cloud provider on vdc-cluster

**Demo:** 21/12/2026 (batch 1) or 22/12/2026 (batch 2), 08.00-11.00. Register the batch in the sheet. Both of us upload the report to
myITS Classroom. Servers must be up before the session.

## 1. Team and roles

We are two people; the assignment is written for five. So each of us takes several roles.

| Person | Laptop | Host ID | Spokes | In git as |
|---|---|---|---|---|
| Argya | the hub laptop `<hub>`: hub VM, cloud API, portal, edge. Never unplugged | 1 | hv101, planned hv102 | `hennesseezz`; "B" in the team log |
| Izzudin | `<laptop-2>`: the laptop that is pulled in the demo | 2 | hv201, hv202 | `halloizzudd`, `izzudd-in`; "teammate (host 2)" in the team log |
| Ryan Wiratara Prasetyo (5025231224) | own laptop, not a cluster host | - | - | Role 4: metering and billing |

**Proposal. Change it together, and then delete the word "Proposal".** It follows who did the work so far, according to the git history and the team log.

| Role in the assignment | Proposed owner | Because, so far |
|---|---|---|
| 1 Data center operations | Argya; Izzudin for `<laptop-2>` | installed the hub, made the WireGuard bundle, keeps the cluster running |
| 2 Network and access | Argya | edge, jump host, D1 evidence, address masking |
| 3 Service catalog | Izzudin | wrote the catalog. Argya confirms the values on the running cluster |
| 4 Metering and billing | **Ryan** | prices, meter, usage reports, invoices and the audit log; presents them in the demo. Izzudin wrote the metrics for the PaaS and the SaaS; Argya starts the meter on the hub laptop |
| 5 Capacity and placement | Argya | quotas, scheduler and spokes are provider settings on the hub. The runbook was written by Izzudin |
| PaaS deploy API/CLI | Argya | first version of `paas.py`, with router and rolling update |
| PaaS router and scaling | Izzudin | second version: standby router, recovery, spreading, scaling loop |
| SaaS application | Izzudin | the notes app, its database script and its pipeline |
| Metering for PaaS and SaaS | Izzudin | see role 4 |
| Pipelines and rebuild (`paas/iac`, `ci/`) | Argya, with Izzudin | first version by Argya, the current one from the preparation on 19/12 |

With this split Izzudin has more of Part 2, and Argya more of Part 1. Two things need the *other* person, or they prove nothing:
Argya follows the runbook, and the acceptance test is done by whoever did not write the catalog's values.

## 2. What differs from the assignment

| Assignment | We | Consequence |
|---|---|---|
| The hub on one fixed, wired machine | a laptop on campus Wi-Fi | its address can change, and it is the largest single point of failure |
| Laptops joined by a switch | WireGuard over the campus Wi-Fi | encrypted, but slower, and it depends on the hub's address |
| At least 8 GB of RAM per laptop | `<laptop-2>` has 6 GB | two spokes take 4 of them: nothing else may run there |
| Five people, five laptops | two people, two laptops | one spoke laptop. When it is pulled, everything has to fit on the hub laptop |

The report says this openly. Nobody has approved it, so don't write that.

## 3. Where things are

| Folder | Content |
|---|---|
| `provider/` | `cluster.conf`, [catalog](provider/service-catalog.md), [metering](provider/metering/README.md), [scheduler choice](provider/scheduler.md), [runbook](provider/runbook.md), [team log](provider/team-log.md), [contribution ledger](provider/ledger/ledger.py), [addresses and access](provider/network-access/address-plan.md) |
| `paas/` | [the PaaS](paas/README.md), and in [`paas/iac`](paas/iac/README.md) the rebuild from an empty tenant |
| `saas/` | [the notes app](saas/README.md), its deploy script and database |
| `ci/` | [both pipelines](ci/README.md), the runner, the secrets |
| `evidence/` | output and screenshots. `local-*` and `practice/` did **not** run on the team cluster |
| `report/` | sources of `report.pdf`: `python3 report/build.py` |

The kit (`rm77/cloud2023`) is used as it is and not copied in here.

## 4. Schedule

| When | What | Guide |
|---|---|---|
| 19/12 | D1 on the cluster except for the lab PC; first PaaS and SaaS on the cluster; recovery, scaling, metering and rebuild on simulations | [team log](provider/team-log.md) |
| **20/12** | start the cluster, collect all evidence for D1 to D4, rehearse the laptop pull | [TESTING.md](TESTING.md) |
| 20/12 evening | fill in the report, write the individual pages, one full rehearsal | [DEMO.md](DEMO.md) |
| 21 or 22/12 | demo | [DEMO.md](DEMO.md) |

## 5. State of the deliverables on 19/12

| | Done | Open |
|---|---|---|
| D1 | both laptops joined; docs, portal, VM and SSH from a phone on campus Wi-Fi | the same from a campus PC |
| D2 | catalog, runbook, meter config | acceptance test, meter report, runbook followed by someone else |
| D3 | first version on the cluster, rebuilt from an empty tenant; new version on a simulation | the new version on the cluster |
| D4 | SaaS with its database on the cluster; scaling and metering on a simulation | two customers, load-test graph, three levels, both pipeline runs |
| D5 | recovery on a simulation; report without results | laptop pull on the cluster, results in the report, individual pages |
