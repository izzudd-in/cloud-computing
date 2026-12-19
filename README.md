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
