# The two pipelines

| Pipeline | Runs | Releases |
|---|---|---|
| **Infrastructure**: [`paas.yml`](../.github/workflows/paas.yml), stages in `ci/pipeline.sh` | [`paas/iac`](../paas/iac/README.md) | database VM, PostgreSQL, PaaS, and that the SaaS exists |
| **SaaS**: [`saas.yml`](../.github/workflows/saas.yml), described in [`saas/README.md`](../saas/README.md) | `saas/deploy.sh` | one version of the SaaS: staging, then production |

The infrastructure pipeline:

| Event | Jobs | Result |
|---|---|---|
| push to a branch, touching `paas/`, `ci/` or `saas/database/` | check, plan | what a merge would change, as a comment on the branch's pull request |
| merge to `main` | check, apply, verify | **the release**. Fails if a new plan still finds something to do, or if a second apply changes anything |
| every night, 01:30 | check, drift | fails if someone changed the tenant by hand |
| Actions > paas > Run workflow | `plan`, `drift` or `apply` | by hand; `plan` is the default |

Every stage runs the same way by hand: `PAAS_ENV_FILE=paas.env ci/pipeline.sh check | plan | apply | verify | drift`.

## A public repository with our own runner

- **No `pull_request` trigger.** Anyone can fork this repository and open a pull request. With that trigger, their code
  would run on our machine, next to our secrets. Only we can push a branch here, so the plan runs on the push and
  `ci/comment.py` puts it on that branch's pull request. A pull request from a fork gets no plan; read it, then push
  the branch here yourself.
- **The logs are public.** `VDC_API` is a *secret*, not a variable, because GitHub prints variables in the log.
  `ci/clean.py` also replaces every secret, the hub's address and any other real address in the output.
  The lab's own 10.x addresses stay readable.
- **Least rights.** The default token can only read; only the plan job may write a comment.
- Also set Settings > Actions > General > *Require approval for all external contributors*.

## The runner: `<lab-pc>`

GitHub's machines can't reach the campus, so the jobs run on our own runner. It only connects out, to github.com and
`<hub>`. It must be on during the demo. Don't use the hub laptop (the campus ports don't work from there, and
runner jobs don't belong next to the control plane) or `<laptop-2>` (it gets unplugged).

You need a Linux PC with `sudo`, about 5 GB of free disk, and x86-64. As a normal user:

```bash
# 1. the cloud must answer from here; otherwise stop and fix that first
curl -s -o /dev/null -w '%{http_code}\n' http://<hub>:8080/          # 200
nc -vz <hub> 46000                                                   # the SSH port of a VM: succeeded (or refused, not a timeout)

# 2. tools
sudo apt-get update && sudo apt-get install -y docker.io git curl openssh-client python3-venv
sudo usermod -aG docker "$USER"                                      # then log out and in again
git clone https://github.com/izzudd-in/cloud-computing ~/cloud-computing && cd ~/cloud-computing
python3 -m venv ~/vdc-ci
~/vdc-ci/bin/pip install "ansible-core>=2.17" requests PyYAML
~/vdc-ci/bin/ansible-galaxy collection install -r paas/iac/requirements.yml
VDC_API=http://<hub>:8080 ci/check-setup.sh runner                   # must end with: complete

# 3. only after the old runs are cancelled (next section): the runner, with the kit's script
git clone https://github.com/rm77/cloud2023 ~/cloud2023
~/cloud2023/iac-lab/ex4-cicd/runner/setup-runner.sh https://github.com/izzudd-in/cloud-computing <TOKEN> lab-pc
```

`<TOKEN>`: the repository's owner opens Settings > Actions > Runners > New self-hosted runner, and copies the value after
`--token`. It is valid for one hour. The runner then shows as *Idle* there. The service must start after you joined the
`docker` group: `cd ~/actions-runner && sudo ./svc.sh stop && sudo ./svc.sh start`.

When the project is over: `cd ~/actions-runner && sudo ./svc.sh stop && sudo ./svc.sh uninstall`, then remove the runner
in the same settings page.

## Merge first, then the runner

A run waits up to 24 hours for a runner. A merge made before the runner exists therefore starts an apply the
moment the runner registers, with whatever that commit contained. So:

1. Merge the pull requests while no runner is registered.
2. Cancel everything that waits:
   ```bash
   for s in queued in_progress waiting pending; do gh run list -R izzudd-in/cloud-computing --status $s --json databaseId -q '.[].databaseId'; done |
     sort -u | xargs -r -n 1 gh run cancel -R izzudd-in/cloud-computing
   gh run list -R izzudd-in/cloud-computing --limit 10      # nothing queued
   ```
3. Set the secrets (below). `ci/check-setup.sh github` must end with `complete`.
4. Register the runner.
5. Actions > paas > Run workflow > `plan`. Read it. Then run `apply` the same way.

## Secrets and variables

Settings > Secrets and variables > Actions. All are repository *secrets* except the last two.

| Name | paas | saas | Where the value comes from | Who has it |
|---|:-:|:-:|---|---|
| `VDC_API` | x | x | `http://<hub>:8080`: the portal, no slash at the end. It changes when the hub gets another address | Argya |
| `VDC_USER`, `VDC_PASS` | x | x | the pipeline's own login in the PaaS tenant, see below | Argya makes it |
| `TENANT_SSH_KEY` | x | | a private key without passphrase that `notesdb` accepts, see below | Argya |
| `PRODUCTION_DATABASE_URL`, `STAGING_DATABASE_URL` | x | x | `paas/iac/.secrets/`, after the first `paas/iac/run.sh apply` by hand | whoever ran it |
| `PRODUCTION_SECRET_KEY`, `STAGING_SECRET_KEY` | x | x | the same folder | the same |
| `PRODUCTION_USAGE_TOKEN`, `STAGING_USAGE_TOKEN` | x | x | the same folder; also needed to read the usage report | the same |
| `PRODUCTION_URL`, `STAGING_URL` | | x | the same folder. The address has the hub in it, so it changes with `VDC_API` | the same |
| variable `PAAS_CLI` | | x | `python3 ../paas/paas.py` (the jobs run in `saas/`) | fixed |
| variable `SAAS_IMAGE` | x | | optional: `ghcr.io/izzudd-in/cloud-computing/saas:<commit SHA>`, only used when a SaaS app doesn't exist | a green SaaS run |

`GITHUB_TOKEN` is made by GitHub for every run; don't set it.

```bash
gh secret set VDC_API -R izzudd-in/cloud-computing          # asks for the value, so it stays out of the shell's history
for f in paas/iac/.secrets/[A-Z]*; do gh secret set "$(basename "$f")" -R izzudd-in/cloud-computing <"$f"; done
gh secret set TENANT_SSH_KEY -R izzudd-in/cloud-computing <~/.ssh/<that key>
gh variable set PAAS_CLI -R izzudd-in/cloud-computing --body 'python3 ../paas/paas.py'
```

**A login for the pipeline.** Not a person's: then the tenant's audit log shows who did what, and it can be withdrawn
without locking anyone out. The tenant's admin makes it in the portal, *IAM & admin > Members*, with the name `pipeline`. It
becomes an ordinary user, not an admin. The same with the API:

```bash
T=$(curl -s http://<hub>:8080/auth/token -d username=<tenant admin> --data-urlencode password=<password> | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
curl -s http://<hub>:8080/tenant/users -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -d '{"username": "pipeline", "password": "<a new one, 8 characters or more>"}'
```

**The SSH key.** A VM only accepts the keys its tenant had when it was created. `notesdb` exists already, so either use a
key of that time, or (better) make one for the pipeline and add it on the VM from a machine that can already log in:

```bash
ssh-keygen -t ed25519 -N '' -C pipeline -f ~/.ssh/vdc-pipeline
ssh -p <port of notesdb> alpine@<hub> 'cat >> ~/.ssh/authorized_keys' <~/.ssh/vdc-pipeline.pub
```

Also add its public half to the tenant, for a rebuild: `apply` does that by itself.

## What is missing?

```bash
ci/check-setup.sh github        # on a laptop with gh: which secrets and variables the repository lacks
ci/check-setup.sh runner        # on the runner: tools, and whether it reaches the cloud
ci/check-setup.sh infra saas    # the settings in this shell; paas.yml runs it first in every run
```

It prints names, never values, and ends with `complete` or the number of missing items.

## The first run of the SaaS pipeline

It builds and pushes `ghcr.io/izzudd-in/cloud-computing/saas:<commit SHA>`. GitHub makes that package private, and then the
container hosts can't pull it: the step *Deploy to staging* fails. Open the package's page > Package settings > Change
visibility > Public, then re-run the job. This is needed once.

## Tested

Every stage by hand against a stand-in of the cloud (`paas/iac/tests/run.sh pipeline`), with one run that fails because the tenant still differs after the
apply: [`evidence/paas/local-iac-pipeline.txt`](../evidence/paas/local-iac-pipeline.txt). Not tested yet: GitHub itself, a
real runner, and the comment on a real pull request.
