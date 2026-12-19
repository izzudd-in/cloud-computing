# Rebuild everything above the provider

One command takes the PaaS tenant from empty to a working SaaS. A second run changes nothing.

```bash
PAAS_ENV_FILE=paas.env paas/iac/run.sh plan      # what would change; changes nothing (exit 2 = something would)
PAAS_ENV_FILE=paas.env paas/iac/run.sh apply
PAAS_ENV_FILE=paas.env paas/iac/run.sh verify    # plan shows nothing left, and a second apply: changed=0
```

| Step | Playbook | Done by |
|---|---|---|
| SSH key, VM `notesdb` | `vm.yml` | the cloud API, as the tenant |
| Docker, PostgreSQL, two databases | `database.yml` | [`saas/database/db.sh`](../../saas/database/README.md), over SSH |
| PaaS: container hosts, routers, the apps of `paas.yaml` | `apps.yml` | [`paas.py apply`](../README.md) |
| SaaS: `saas` and `saas-staging`, with their settings | `apps.yml` | [`saas/deploy.sh`](../../saas/README.md) |

The desired state is in `vars.yml` and `../paas.yaml`.

## What it needs

```bash
python3 -m venv ~/vdc-ci                          # where the kit's setup-runner.sh puts Ansible too
~/vdc-ci/bin/pip install "ansible-core>=2.17" requests PyYAML
~/vdc-ci/bin/ansible-galaxy collection install -r paas/iac/requirements.yml
```

| Variable | |
|---|---|
| `VDC_API`, `VDC_USER`, `VDC_PASS` | the portal `http://<hub>:8080` and a login of the PaaS tenant, or `PAAS_ENV_FILE` with those lines |
| `VDC_SSH_KEY` | a private key that `notesdb` accepts; default `~/.ssh/id_ed25519`. A VM only accepts the keys the tenant had when the VM was made |
| `VDC_SSH_DIRECT=1` | on the hub laptop: the campus ports don't work from there |
| `SAAS_IMAGE` | only when a SaaS app doesn't exist yet: `ghcr.io/izzudd-in/cloud-computing/saas:<commit SHA>`, built by the SaaS pipeline |
| `DB_VM_NODE` | only if no job says where `notesdb` runs: the node from `hubctl vms` |

The provider must have raised the tenant's quota first ([runbook, section 7](../../provider/runbook.md#7-what-must-be-set-up-before-the-demo)).

## What it does with things that exist

- **The VM** is adopted, never replaced. It stops if the VM is in error, has another size or image, or is not on
  the hub's laptop. A tenant can't choose the node; the VM's own create job tells which one it got.
- **The database** is adopted with its data, its container and its passwords. The passwords of a setup made by hand are
  found next to its `db.sh`. They are tried first; if none opens the database, it stops and changes nothing, because
  `db.sh up` would set new ones and lock the SaaS out.
- **A running SaaS app** keeps its version and its number of replicas. Versions belong to the SaaS pipeline,
  replicas to the scaling loop. Only its settings are compared.
- **A database that was lost** is not restored: the new one is empty. Restore a backup with `db.sh restore`.

## Secrets

Every setting is taken from the first place that has it: the environment, the file of the same name in
`.secrets/` (not in git), the running app, the database VM. Only if none has it, a new one is made.

After an `apply` on your own machine, `.secrets/` holds one file per setting, named like the repository's
secret. Store them, so that the pipelines use the same ones:

```bash
for f in paas/iac/.secrets/[A-Z]*; do gh secret set "$(basename "$f")" -R izzudd-in/cloud-computing <"$f"; done
```

On a pipeline runner (`CI=true`) nothing is made or written: a secret made there would be gone with the next
checkout. If one is missing, the run stops and names it. A rebuild asks for the address in
`PRODUCTION_DATABASE_URL`, so that this secret stays valid when the VM is new.

## Why Ansible and not `vdc.py`

The assignment allows either. `vdc.py` replaces a VM that is in error or has another size, and keeps its state in a
local file that a fresh checkout doesn't have. Both are wrong for a VM that holds the only copy of the data.
The playbooks follow the kit's `ex3-db-web/declarative`.

## Tests

```bash
KIT=/path/to/cloud2023 API_PYTHON=<python with the cloud API's packages> paas/iac/tests/run.sh empty    # or adopt, refuse, pipeline
```

| Part | Shows |
|---|---|
| `empty` | from an empty tenant to a customer who writes a note, with one command; a second run and a run as on a fresh runner change nothing |
| `adopt` | a database and a SaaS that were made by hand, as on our cluster: adopted with container, password hashes and data unchanged. With a wrong password it stops |
| `refuse` | the database VM on the wrong laptop: it stops before installing anything |
| `pipeline` | every stage of `ci/pipeline.sh`; drift, and a tenant that still differs after the apply, must fail |

`tests/standin.py` runs the kit's real cloud API, container service and portal on this machine. Only the hub
is the kit's own test double, and every VM is an Alpine container with sshd and its own Docker. Output:
[`evidence/paas/local-iac-*.txt`](../../evidence/paas). Not covered there, so test it first on the cluster: the real
Alpine image, the edge's SSH ports, the real scheduler, and an image pulled from GHCR.
