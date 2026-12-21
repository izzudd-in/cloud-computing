# Plan: build a cloud provider on vdc-cluster

**Demo:** 21/12/2026 (batch 1) or 22/12/2026 (batch 2), 08.00-11.00. Register the batch in the sheet. Every member uploads the report to
myITS Classroom. Servers must be up before the session.

## 1. Team and roles

We are five. Only Argya and Izzudin can be on campus together, and the cluster needs its laptops on one network, so the cluster runs on their two laptops and they do the hands-on work and the demo at the keyboard. Every role still has one owner who answers for it at the demo.

| Member | Role in Part 1 | Part 2 | Laptop in the cluster |
|---|---|---|---|
| A, Valdi | 1 Data center operations | PaaS router and scaling | none |
| B, Argya | 2 Network and access | PaaS deploy API/CLI and CI/CD | the hub laptop `<hub>` (host 1): hub VM, cloud API, portal, edge; spokes hv101, planned hv102. Never unplugged |
| C, Izzudin | 3 Service catalog | PaaS deploy API/CLI and CI/CD | `<laptop-2>` (host 2): spokes hv201, hv202. The laptop that is pulled in the demo |
| D, Ryan Wiratara Prasetyo (Wepe), 5025231224 | 4 Metering and billing: prices, meter, usage reports, invoices and the audit log; presents them in the demo | Metering for PaaS and SaaS | none (own laptop) |
| E, Ipang | 5 Capacity and placement | SaaS application (notes) | none |

In git and the team log: Argya is `hennesseezz` and "B"; Izzudin is `halloizzudd` / `izzudd-in` and "teammate (host 2)"; Ryan is `wepeee`.

**Who did the work so far** (git history and team log, 19-21/12), so each owner knows what to read before presenting:

| Part | Built by |
|---|---|
| Hub, WireGuard bundle, edge, jump host, D1 evidence, address masking | Argya |
| Service catalog, runbook, metering configuration | Izzudin |
| First `paas.py` (router, rolling update) and its pipeline | Argya |
| Second PaaS version: standby router, recovery, spreading, scaling loop | Izzudin |
| Notes SaaS, its database script and its pipeline | Izzudin |
| Rebuild (`paas/iac`, `ci/`) | Argya, then Izzudin |
| Meter operation, usage reports, invoices and audit log (`provider/metering/README.md`), the report's role 4 page | Ryan |

Two things need someone other than the author, or they prove nothing: the runbook is followed by someone who didn't write it, and the acceptance test is done by someone who didn't write the catalog's values.

The demo split per role, with likely questions and fallbacks, is in the team's "Demo rehearsal by role" page.

## 2. What differs from the assignment

| Assignment | We | Consequence |
|---|---|---|
| The hub on one fixed, wired machine | a laptop on campus Wi-Fi | its address can change, and it is the largest single point of failure |
| Laptops joined by a switch | WireGuard over the campus Wi-Fi | encrypted, but slower, and it depends on the hub's address |
| At least 8 GB of RAM per laptop | `<laptop-2>` has 6 GB | two spokes take 4 of them: nothing else may run there |
| Five people, five laptops | five people, two laptops on campus | one spoke laptop. When it is pulled, everything has to fit on the hub laptop |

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
