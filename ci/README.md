# CI/CD for the PaaS and the SaaS

`.github/workflows/paas.yml` says *when*, `ci/pipeline.sh` says *what*, so every stage can be run
by hand exactly as the pipeline runs it (`PAAS_ENV_FILE=paas.env ci/pipeline.sh plan`).

| Event | Jobs | Result |
|---|---|---|
| pull request touching `paas/`, `saas/`, `ci/` | check, plan | what the merge would change, in the job summary |
| push/merge to `main` | check, apply + smoke | **the release**: the tenant matches `paas/paas.yaml`; git apps in `PAAS_RELEASE_APPS` run exactly the pushed commit (`--rev saas=$GITHUB_SHA`), rolled out one replica at a time; every app URL must answer 200 |
| every night 01:30 | drift | fails (exit 2) if someone changed the PaaS tenant by hand |
| Actions > paas > Run workflow | apply or drift | by hand |

## The demo step "push a one-line change to the SaaS and show it reach production"

1. Edit one line under `saas/`, commit, push to `main` (or merge a PR: the PR shows the plan
   `replace saas-1; replace saas-2`).
2. Actions shows `check` → `apply`: `saas: replace saas-1; replace saas-2`, then `ok http://<hub>:47xxx/`.
3. Reload the SaaS URL: the change is live. `paas list` shows the new `PAAS_REV`.

The SaaS entry in `paas/paas.yaml` (when E's app exists):
```yaml
  saas:
    git: https://github.com/<org>/<repo>          # private repo: https://x-access-token:${SAAS_TOKEN}@github.com/<org>/<repo>
    dir: saas
    runtime: python                               # or static; cmd: "gunicorn -b 0.0.0.0:8000 app:app"
    replicas: 2
```
and the repository variable `PAAS_RELEASE_APPS=saas`.

## Runner

GitHub's machines can't reach the campus, so the jobs run on a **self-hosted runner** that only
connects out to github.com. It needs to reach `<hub>:8080` and nothing else (rule 2: the pipeline
only talks to the API and the container service). It can be a lab PC (they are our test machines), B's laptop or any Linux PC on campus;
it must be on during the demo. Not the hub host itself (keep the control plane clean).

```bash
# on the runner machine (Ubuntu/Debian), as a normal user
sudo apt-get install -y curl git python3-yaml
# GitHub: Settings > Actions > Runners > New self-hosted runner (Linux x64): follow its download
# commands, then configure with the label vdc:
./config.sh --url https://github.com/<org>/<repo> --token <TOKEN> --labels vdc
sudo ./svc.sh install && sudo ./svc.sh start
```
(The kit's `iac-lab/ex4-cicd/runner/setup-runner.sh` does the same and also installs Ansible.)

Settings > Secrets and variables > Actions:

| Kind | Name | Value |
|---|---|---|
| secret | `VDC_USER`, `VDC_PASS` | the PaaS tenant's login |
| secret | `SAAS_TOKEN` | only for a private repo: a fine-grained token, read-only on contents |
| variable | `VDC_API` | `http://<hub>:8080` |
| variable | `VDC_CONTAINERS` | `http://<hub>:8080/addon/containers` |
| variable | `PAAS_RELEASE_APPS` | `saas` |

Keep the repository private, and Settings > Actions > "Require approval for all outside
collaborators": a pull request's code runs on the runner.

## Tested by hand (practice cluster, 19/12)

check, plan, drift (0 when matching, 2 after a replica was deleted by hand or before a release is
applied), apply with `GITHUB_SHA` = a real commit of a git app (the container ran exactly that
commit), smoke (200 = ok; a 404 fails the job). Not tested: GitHub itself and a runner (no shared
repository yet).
