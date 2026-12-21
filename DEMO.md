# The demo: 30 minutes

21 or 22 December 2026, between 08:00 and 11:00, from a campus PC outside the cluster. Order and times are the assignment's.
Before you start: [TESTING.md, part 9](TESTING.md#9-the-morning-of-the-demo).

| Minute | Part | Speaks | At the keyboard |
|---|---|---|---|
| 0-10 | 1. Provider | Argya | Izzudin |
| 10-15 | 2. PaaS and the pipeline | Izzudin | Argya |
| 15-20 | 3. SaaS, two customers | Izzudin | Argya |
| 20-25 | 4. Elasticity | Argya | Izzudin |
| 25-30 | 5. Laptop pull (the lecturer does it during 3 or 4) | Argya reads the runbook, Izzudin recovers | both |

Who speaks is a proposal: the assignment wants each role owner to present their own part ([PLAN.md](PLAN.md#1-team-and-roles)).

**The lecturer may pull `<laptop-2>` or ask for the hub laptop.** The hub is never pulled; the assignment says so. `<laptop-2>` is our only spoke laptop: say that openly.
It has no cable: "pulling" is switching off its Wi-Fi. Nothing that we need for the demo may run on it.

## Windows, opened beforehand on the demo PC

| # | Window | Content |
|---|---|---|
| 1 | Browser, profile A | portal as provider: *Nodes*. Second tab: *Tenants* |
| 2 | Browser, profile B (or a private window) | portal, logged out: the new customer |
| 3 | Browser, profile C | the SaaS as customer 1 |
| 4 | Another browser | the SaaS as customer 2. Two tabs of one browser share one login |
| 5 | Browser | GitHub: Actions. Second tab: the edit page of `saas/app/templates/login.html` |
| 6 | Terminal `demo$` | the repository, `export PAAS_ENV_FILE=paas.env; P="python3 paas/paas.py --env-file paas.env"; SAAS=$($P url saas); SAAS=${SAAS%/}` |
| 7 | Terminal `watch$` | `APP_URL=$SAAS evidence/watch.py -o evidence/paas/demo-watch.csv` running from minute 0. It refuses a file that exists: after a rehearsal, delete `demo-watch.*` |
| 8 | Terminal `loop$` | `ssh` to the hub laptop, or the hub laptop's own screen: `journalctl --user -fu paas-autoscale` |
| 9 | The runbook, section 1, on paper | it must be readable when something is broken |

If possible, use the runner's lab PC: it has the tools. Make the text in the terminals large. Hide the bookmarks: real addresses and console URLs are in them.

## 1. Provider (10 min)

| Show | How | Say |
|---|---|---|
| Nodes | window 1, *Nodes* | the hub laptop and `<laptop-2>`; which spoke is on which laptop; joined over WireGuard, hub on Wi-Fi: both our deviations from the assignment |
| Catalog | [`provider/service-catalog.md`](provider/service-catalog.md) | what we sell, and the prices |
| **First**: a new tenant | window 1, *Onboard tenant*: `demo`, user `demo1` | the network, the quota and the login come with it |
| A container | window 2, as `demo1`: *Containers* > `nginx:alpine`, with a campus port | the first one takes minutes, because a container host is created. Start it now, continue with the next rows |
| A VM | window 2: *SSH keys*, then *Create instance*, `tiny`, `cirros`; open its console | a tenant sees only its own network |
| Meter and invoice | window 1: *Billing*, then *Invoices* of tenant `paas` | hours x price, sampled every 5 minutes: VM hours from the cloud, and the meter's container vCPU, app hours and requests on the same invoice. A new tenant has nothing yet |
| Audit log | window 1 as `auditor` (or as `admin`): *Audit log*, filter tenant `demo` | the tenant just created, by whom and when; result `denied` shows refusals such as a wrong password. The auditor reads, and can change nothing |
| The container's page | its campus address, in a new tab | |

**Then remove the container and its host** (window 1 or [runbook, section 6](provider/runbook.md#6-find-and-remove-an-empty-container-host)). It takes 1024 MB on one node; the
recovery in part 5 may need exactly that room.

**Fallback.** The container isn't ready in time: show `acme` from the acceptance test in the screenshots, and come back to it later. A VM doesn't start: `d1vm` of tenant `d1test` is running.
The portal is down: `http://<hub>:36100/docs` does the same.

## 2. PaaS and the pipeline (5 min)

```bash
demo$ $P deploy fresh nginx:alpine --port 80 --health / && $P url fresh        # open it
demo$ $P list
```

Then window 5: change the words after *New here?* in `login.html`, commit to `main`. Show the steps as they run: test, image, staging, production. At the end, reload `/login`: the footer has the
new commit. Let it run while part 3 starts, then delete the app: `$P delete fresh`.

**Never let a deployment run while the laptop is pulled**: the loop only measures during a deployment, so recovery would wait. Tell the lecturer when the pipeline has finished.

**Fallback.** The runner is offline or GitHub is slow: show the two saved runs (one reached production, one stopped by a test: `evidence/saas/screens/`), and deploy the commit's image by hand:
`saas/deploy.sh deploy saas <image>`. `fresh` doesn't start: `hello` runs already.

## 3. SaaS, two customers (5 min)

1. Windows 3 and 4: both write a note at the same time. Neither list shows the other's.
2. Copy the address of customer 1's note into customer 2's browser: *not found*.
3. Say where this is enforced: `saas/app/notes.py` can't be used without a customer ID, and `saas/tests/test_isolation.py` checks it on every commit.

**Fallback.** The SaaS doesn't answer: `$P list`, then `$P recover`; after a database restart it reconnects by itself. Meanwhile show `evidence/saas/`.

## 4. Elasticity (5 min)

```bash
demo$ APP_URL=$SAAS EMAIL=<load customer> PASSWORD=<password> STAGES="20s:2:5 80s:7:5 20s:2:5" \
        saas/scripts/loadtest.sh evidence/paas/demo-loadtest
```

35 requests per second give 4 replicas, on purpose: if the laptop is pulled meanwhile, 4 have room on the hub laptop, and 5 or more don't. The recovery would then stay `NOT complete`.

In window 8: requests per second per replica pass 10, replicas go up at once. After 30 seconds of quiet they go down again. A container host is only added when there is no room,
at about 8 replicas: show that in the graph of the test day. Say what limited us: the RAM of the spokes, so the number of container hosts; and a new host takes minutes.

**Fallback.** The same graph, `evidence/paas/cluster-loadtest/scaling.svg`: open it in a tab beforehand.

## 5. The laptop pull (5 min)

1. Window 7 says `DOWN` or nothing at all. Say which, and the time.
2. Window 1, *Nodes*: hv201 and hv202 become *NotReady*.
3. Window 8: the campus port moves to the standby router (seconds); about 45 seconds in which the loop makes sure that the laptop is really gone; then new replicas on the hub laptop.
4. Argya reads section 1 of the runbook aloud, Izzudin compares it with the screen.
5. Customer 1 opens the note from part 3. Say the longest time away from window 7.

**Fallback.**

| What you see | Do |
|---|---|
| nothing happens for 60 seconds | `demo$ $P recover` |
| `no container host has ... MB free` | The SaaS answers, so there is no hurry. Is the container host of `demo` still there? Remove it, and it completes by itself. Otherwise `$P delete hello`, `$P delete site`, **and** delete the container `paas-journal` in the portal (tenant `paas`): runbook, section 1 |
| `NOT complete: run it again` | read the line above it, then do that |
| the URL answers, but without a database | `hub$ sudo ./cluster.sh hubctl vms`: is `notesdb` running? `hubctl vm start notesdb` |

Say what doesn't recover: VMs of other tenants on `<laptop-2>` stay down until it returns, and if the hub laptop left, everything would stop. The report has both.

## Afterwards

`<laptop-2>` back on the Wi-Fi, [runbook, section 2](provider/runbook.md#2-the-laptop-comes-back). Delete the tenant `demo`. Save `evidence/paas/demo-watch.csv`.
