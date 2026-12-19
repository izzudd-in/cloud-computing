# Notes

A notes app for several customers. Each customer signs up, gets their own workspace, and can
only reach their own notes. Python, FastAPI and PostgreSQL, in one container.

- [Run it on your machine](#run-it-on-your-machine)
- [Test it](#test-it)
- [What it needs from the PaaS](#what-it-needs-from-the-paas)
- [Deploy it for the first time](#deploy-it-for-the-first-time)
- [The pipeline](#the-pipeline)
- [Roll back](#roll-back)
- [Read usage per customer](#read-usage-per-customer)
- [Load test](#load-test)
- [How it behaves when something fails](#how-it-behaves-when-something-fails)
- [Where things are](#where-things-are)

Everything here needs Docker, `curl` and Python 3.

## Run it on your machine

```sh
local/dev.sh up      # then open http://localhost:8000
local/dev.sh down    # removes everything, including the notes
```

To try two customers at once, use two browsers or a private window. Two tabs share one login.

## Test it

```sh
scripts/test.sh                          # lint and all tests, against a real PostgreSQL
scripts/test.sh tests/test_isolation.py  # only the tests that keep customers apart
local/drill.py all                       # failure drills with three replicas, about 7 minutes
```

The drills kill replicas, update and roll back under load, stop the database, and compare usage
with a known number of requests. They write their output to [`evidence/saas/`](../evidence/saas).
They use `local/paas.py`, a stand-in for our PaaS CLI that only exists for this machine.

## What it needs from the PaaS

| | |
| --- | --- |
| Image | `ghcr.io/izzudd-in/cloud-computing/saas:<commit SHA>` |
| Port | 8000, HTTP |
| Alive? | `GET /health` returns 200 and the version. It does not use the database |
| Ready? | `GET /ready` returns 200 if the database answers, otherwise 503 |
| Memory | About 45 MiB per replica, measured. A limit of 192 MiB leaves room for logins |
| Start | About 2.5 seconds |
| Stop | SIGTERM, then at most 8 seconds to finish requests |

Settings are environment variables only:

| Variable | | |
| --- | --- | --- |
| `DATABASE_URL` | required | `postgresql://user:password@host:5432/database` |
| `SECRET_KEY` | required | At least 32 characters, the same for all replicas of one app. Make one with `openssl rand -hex 32` |
| `USAGE_TOKEN` | optional | Turns on `/usage` and protects it |
| `COOKIE_SECURE` | `false` | Set to `true` only if the campus URL is HTTPS. On plain HTTP, `true` breaks login |
| `DB_POOL_MAX` | `5` | Database connections per replica. The server in `database/` allows 200 in total |

What `deploy.sh` expects of the CLI, to agree on with its owners:

1. `env <app> KEY=VALUE` works before the first `deploy`, because the app does not start
   without its settings. Setting the same value again changes nothing.
2. `deploy` on a running app replaces one replica at a time and keeps the number of replicas. It
   waits for `/health` of the new one, and returns a non-zero status if that fails.
3. The router appends the client's address to `X-Forwarded-For` (in nginx:
   `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`). The login limit uses it.
4. The router has a short `proxy_connect_timeout`, such as 1 second. Otherwise requests hang when
   a laptop disappears.
5. Use `/health`, not `/ready`, to decide whether a replica must be replaced. Otherwise a short
   database outage kills every replica.

`local/paas.py` does all of this and shows one way to write the nginx configuration.

## Deploy it for the first time

1. Set up PostgreSQL on the hub's machine: [`database/README.md`](database/README.md).
2. Let the pipeline build an image, or build and push one yourself.
3. Make the GHCR package public, or give the container hosts a login. New packages are private.
4. Run this once for each app, with that app's own values:

```sh
export PAAS_CLI=<name or path of the CLI>
export APP_URL=http://<lab-pc>:<port>
export DATABASE_URL=... SECRET_KEY=... USAGE_TOKEN=...
./deploy.sh setup saas ghcr.io/izzudd-in/cloud-computing/saas:<commit SHA> 2
```

`setup` goes from an empty tenant to a running app. Running it again changes nothing. Use
different databases and keys for `saas` and `saas-staging`.

Every call to the PaaS CLI is in [`deploy.sh`](deploy.sh). If the real CLI differs, that is the
only file to change. After this first time, production changes only through the pipeline.

## The pipeline

[`.github/workflows/saas.yml`](../.github/workflows/saas.yml) runs on every push to `main` that
touches `saas/`: lint and tests, build and push the image, deploy to staging, smoke test, deploy
the same image to production, smoke test, and roll back if that fails. The file has to be at the
root of the repository because GitHub does not look anywhere else.

The runner needs Docker, `curl`, the PaaS CLI and access to the campus URLs. Set these in the
repository settings under *Secrets and variables → Actions*:

| Secret | |
| --- | --- |
| `STAGING_URL`, `PRODUCTION_URL` | Campus URLs without a slash at the end. Secrets, because the logs of a public repository are public and these contain addresses |
| `STAGING_DATABASE_URL`, `PRODUCTION_DATABASE_URL` | From `database/db.sh urls` |
| `STAGING_SECRET_KEY`, `PRODUCTION_SECRET_KEY` | `openssl rand -hex 32`, one each |
| `STAGING_USAGE_TOKEN`, `PRODUCTION_USAGE_TOKEN` | `openssl rand -hex 32`, one each |
| `VDC_API`, `VDC_USER`, `VDC_PASS` | The pipeline's tenant account, passed on to the PaaS CLI |

And one *variable*, `PAAS_CLI`: the name or path of the CLI on the runner.

**Before registering the runner**, go to *Settings → Actions → General* and require approval for
all outside collaborators' pull requests. This workflow never runs on pull requests, but a
stranger's fork can add a workflow that does, and it would run on our machine.

To show a commit that is stopped by a failing test, change `"status": "ok"` in `app/main.py` and
push. Production keeps its version. Then revert the commit.

## Roll back

The pipeline does this by itself when the production smoke test fails. By hand, push a revert:

```sh
git revert <commit> && git push
```

If that is too slow, deploy an earlier image directly, and revert afterwards so that the next
push does not bring the problem back:

```sh
./deploy.sh deploy saas ghcr.io/izzudd-in/cloud-computing/saas:<earlier commit SHA>
APP_URL=http://<lab-pc>:<port> ./deploy.sh smoke <earlier commit SHA>
```

This is safe because migrations only add things: the previous version works on the newer schema.
A test checks this rule for every file in `app/migrations/`.

## Read usage per customer

```sh
export APP_URL=http://<lab-pc>:<port> USAGE_TOKEN=...
scripts/usage.py                                      # everything, as JSON
scripts/usage.py --metric requests                    # one number, all customers
scripts/usage.py --metric notes --customer <id>       # one number, one customer
scripts/usage.py --since 2026-12-21T01:00Z --until 2026-12-21T04:00Z
```

```json
{
  "customers": [
    {"customer_id": "…", "workspace": "Alpha Bakery", "requests": 600, "notes": 12}
  ],
  "total": {"requests": 600, "notes": 12}
}
```

- **requests** counts every request made with a valid login, from all replicas together, in
  whole UTC hours. Login pages, health checks and static files are not counted, so this number is
  lower than the router's.
- **notes** is the number stored right now, whatever period you ask for.

**To connect this to `vdc_meter.py`**, whoever owns metering needs to decide how its command
metrics want their output. The script prints either one number or the JSON above. What probably
needs adapting: the output format, whether the meter expects a running total (this is one,
unless you use `--since`) or the amount since the last reading, and how it names customers.

## Load test

```sh
APP_URL=http://<lab-pc>:<port> EMAIL=... PASSWORD=... \
  STAGES="30s:2:5 60s:20:5 60s:50:5 60s:2:5" scripts/loadtest.sh <output directory>
```

Run it from a campus PC with [`hey`](https://github.com/rakyll/hey) installed, as a customer that
you signed up for this. Each stage is duration, workers, and requests per second per worker.
`timeline.csv` has responses and failures for each second in Unix time, ready to be put next to
the replica counts.

## How it behaves when something fails

- **A replica disappears.** Sessions, notes and usage are in PostgreSQL, so any other replica
  continues. The page repeats a save that got no answer, and repeating a save is harmless.
- **The database disappears.** Pages say so, and the editor keeps the text and keeps trying. The
  app reconnects by itself.
- **The same note is open twice.** The second save is refused with an explanation instead of
  overwriting the first.
- **Someone guesses passwords.** After 10 attempts in 10 minutes from one address, or 50 from
  anywhere, that account refuses logins until the 10 minutes are over. A correct login resets
  the count.

## Where things are

| | |
| --- | --- |
| `app/notes.py` | The only code that reads or writes notes. It cannot be used without a customer ID |
| `app/web.py` | Pages and forms |
| `app/accounts.py`, `app/usage.py` | Customers, sessions and login limit; usage counts |
| `app/db.py`, `app/migrations/` | Connections and schema |
| `database/` | Sets up PostgreSQL on the hub's machine |
| `deploy.sh` | The only file that calls the PaaS CLI |
| `scripts/` | Tests, load test, usage |
| `local/` | Tools for one machine: run the app, the PaaS stand-in, the drills |

To change a dependency, edit `requirements.in` and run
`uv pip compile --universal --python-version 3.12 --generate-hashes --no-header requirements.in -o requirements.txt`
(and the same for `requirements-dev.in`).

The font is Atkinson Hyperlegible Next by the Braille Institute, under the SIL Open Font License
(`app/static/atkinson-next-LICENSE.txt`).
