# Requirements and their state

Checked on 20/12/2026, before the test day, against the assignment PDF. **Update a row when its evidence file exists.**

- **ready**: done, and proven on our cluster or in a file that needs no cluster
- **simulated**: built and tested on one laptop with the kit's real API and container service, never on our cluster
- **cluster**: the guide is ready, the proof comes from the cluster; the number is the part of [TESTING.md](TESTING.md)
- **person**: only one of us can do it
- **differs**: we do it differently from the assignment, and the report says so

## Rules

| Requirement | State | Proof, or what is missing |
|---|---|---|
| Homework checklist (8 GB RAM, Ethernet, no suspend) | differs | `<laptop-2>` has 6 GB, no wired port; [script](setup/install-host-packages.sh). Was the output sent to the lecturer? person |
| 1. The kit stays as it is | ready | [kit-findings.md](provider/kit-findings.md): found, not patched. The jump-host rule and GRO are settings on the running hub, not the kit's files |
| 2. Each layer uses only the API below it | ready | [`paas/paas.py`](paas/paas.py), [`saas/deploy.sh`](saas/deploy.sh); the database is in a VM of the tenant |
| 3. Rebuild from an empty tenant with one command; a second run changes nothing | simulated | [local-empty.txt](evidence/iac/local-empty.txt). First version on the cluster: [paas-iac](evidence/role2/team/paas-iac). Cluster: 3 |
| 4. Single containers and campus ports | ready | no Compose stack and no floating IP in `paas/` |
| 5. The hub on one fixed, wired machine | differs | a laptop on Wi-Fi: [PLAN.md, section 2](PLAN.md#2-what-differs-from-the-assignment) |
| 6. No real IP addresses | ready | text, git history, PDF and all screenshots checked on 20/12. Check new evidence: 8.2 |
| 7. Team log | ready | [team-log.md](provider/team-log.md), continue it |
| Roles, one owner each, list sent to the lecturer | person | five owners in [PLAN.md](PLAN.md#1-team-and-roles); two of them on campus. List still to be sent to the lecturer |

## Phases

| Phase | "Done when" | State | Proof, or what is missing |
|---|---|---|---|
| 1 Data center | every laptop's spokes `Ready`, a guest on each | ready | 19/12: [screenshots](evidence/role2/team/screens/README.md), [address plan](provider/network-access/address-plan.md). Two laptops, not five. Text output: 1 |
| 2 Access | `/docs`, portal, VM and SSH from a campus PC | cluster: 2 | so far only from a phone |
| 3 Catalog, containers | an nginx container from the portal on a campus port | cluster: 6 | [catalog](provider/service-catalog.md), rows with (?) to be confirmed |
| 4 Metering, placement, runbook | prices, meter loop, scheduler, scale-down, runbook | simulated | [metering](provider/metering/README.md), [scheduler](provider/scheduler.md), [runbook](provider/runbook.md). Cluster: 1, 4, 7 |
| 5 Acceptance test | passes without our help | cluster: 6 | `evidence/provider/cluster-acceptance.md` |
| 6 PaaS | someone else deploys a sample app | cluster: 3.11 | CLI, router, spreading: [local-tests.txt](evidence/paas/local-tests.txt) |
| 7 SaaS, elasticity | graph up and down, report at three levels | simulated | [local-saas](evidence/paas/README.md). Cluster: 7 |

## Pipelines

| Requirement | State | Proof, or what is missing |
|---|---|---|
| Runner on a campus PC, with its tools | cluster: 5 | [ci/README.md](ci/README.md). No runner, secret or variable exists yet |
| Own tenant account, SSH key and database passwords as secrets | cluster: 5.1 | the same; `ci/check-setup.sh github` names what is missing |
| SaaS: test, image with the commit's SHA, staging, smoke test, rolling update, rollback | simulated | [saas.yml](.github/workflows/saas.yml), [local-pipeline.txt](evidence/saas/local-pipeline.txt). Cluster: 5.6, 5.7 |
| Infrastructure: plan on the pull request, apply on merge, idempotence check | simulated | [paas.yml](.github/workflows/paas.yml), [local-pipeline.txt](evidence/iac/local-pipeline.txt). Cluster: 5.3 to 5.5 |
| No imperative scripts in a pipeline | ready | Ansible only |

## Deliverables and grading

| | Full marks when | State | Missing |
|---|---|---|---|
| D1, 25% | every laptop joined; reachable from campus | cluster: 1, 2 | the lab PC. "By the end of Phase 2" |
| D2, 25% | acceptance test without help; the runbook works for someone else | cluster: 4.9, 6 | both, and the meter report (7.6) |
| D3, 10% | rebuild from an empty tenant; second run changes nothing | simulated | way A in part 3 |
| D4, 20% | scales both ways; three levels add up; a push reaches production | simulated | 5.6, 5.7, 7 |
| D5, 20% | survives the pull; every characteristic has evidence at every layer | simulated | 4, the demo, the open places in the report |

## Demo and report

| Requirement | State | Proof, or what is missing |
|---|---|---|
| Five demo parts in 30 minutes, with fallbacks | cluster: rehearse | [DEMO.md](DEMO.md). The batch must be registered in the sheet: person |
| Survives the pull, also under load | simulated | [local-capacity.txt](evidence/paas/local-capacity.txt). Only with hv102 does everything fit afterwards |
| At most 15 pages plus appendices | ready | 11 pages and 1 of appendix |
| Sections 1, 3, 7, 8 and the appendix | ready | prices to be confirmed, one sentence in section 8: person |
| Sections 2, 4, 5, 6 | cluster | the text is there; numbers and links wait for evidence |
| Section 9, one page per student | person | only notes and questions so far. Names and student numbers on the title page as well |
