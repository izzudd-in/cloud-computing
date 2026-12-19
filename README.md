# Team repo: cloud provider on vdc-cluster

See [PLAN.md](PLAN.md) for roles, schedule and deliverables.

- `provider/` cluster.conf (our copy of the kit's; diff it against the kit to see our changes), [service catalog](provider/service-catalog.md), [metering](provider/metering/README.md), [runbook](provider/runbook.md) (with the scheduler choice), [kit findings](provider/kit-findings.md), [team log](provider/team-log.md), [network & access (Role 2)](provider/network-access/ROLE2.md)
- [`paas/`](paas/README.md) PaaS code, IaC, pipeline, scaling and recovery
- `saas/` the application, deploy script, pipeline
- `evidence/` per role
- `setup/install-host-packages.sh` homework checklist for every laptop (`sudo bash setup/install-host-packages.sh`)
