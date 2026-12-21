# Test day: D1 to D5

For Sunday 20 December, for two people: **Argya** (hub laptop) and **Izzudin** (`<laptop-2>`). Work from top to
bottom. The order is by dependency, with the risky steps early. Tick a step only when its evidence file exists.

| Prompt | Machine | Folder |
|---|---|---|
| `hub$` | Argya's laptop, the hub | `~/vdc/team/vdc-cluster` |
| `repo$` | Argya's laptop | the clone of this repository (`~/College/cc/cloud-computing`) |
| `l2$` | Izzudin's laptop | `~/vdc-team` |
| `lab$` | a lab PC outside the cluster, also the pipeline runner | `~/cloud-computing` |

**Labels:** 🔴 can cost us the demo: do it early. ⚪ drop it when time runs out; what we lose is written there.
**Stop rule:** if a step is stuck for 20 minutes, write down what you saw, take the "If not" column, and go on.

**Write down as you go**
- Every command that changes the cluster: one line in [`provider/team-log.md`](provider/team-log.md). It is an appendix of the report.
- No real address in a file or screenshot. Crop the address bar. For text, pipe it through our filter, as `save` does here.
  Run this once in every new terminal on `repo$` and `lab$`:

```bash
export VDC_API=http://<hub>:8080            # the real address, only in this terminal
save() { mkdir -p "$(dirname "$1")"; python3 ci/clean.py | tee "$1"; }      # usage: command | save evidence/...
```

| Part | Gives | Needs |
|---|---|---|
| [0. Before we meet](#0-before-we-meet) | | |
| [1. Start the cluster](#1-start-the-cluster-) 🔴 | | 0 |
| [2. D1 from a lab PC](#2-d1-from-a-lab-pc-) 🔴 | D1, 25% | 1 |
| [3. The new PaaS and the rebuild](#3-the-new-paas-and-the-rebuild-) 🔴 | D3, 10% | 1, 2 |
| [4. The laptop pull](#4-the-laptop-pull-) 🔴 | D5 | 3 |
| [5. The runner and the pipelines](#5-the-runner-and-the-pipelines-) 🔴 | D3, D4 | 3 |
| [6. A new customer](#6-a-new-customer-d2) | D2, 25% | 1; better after 3 |
| [7. SaaS, load test, metering](#7-two-customers-the-load-test-three-levels-of-metering) | D4, 20% | 3 |
| [8. Collect and stop](#8-collect-the-evidence-and-stop) | D5 | all |
| [9. The morning of the demo](#9-the-morning-of-the-demo) | | |

## 0. Before we meet

| # | Who | Do | Must be true afterwards |
|---|---|---|---|
| 0.1 | Izzudin | On GitHub, **while no runner is registered**: merge the pull request of `cluster-prep` (#4). The PaaS one (#3) is in `main` already | both are in `main` |
| 0.2 | Izzudin | Cancel every waiting run. One of them, from an earlier merge, would change the tenant as soon as a runner exists: [`ci/README.md`, "Merge first, then the runner"](ci/README.md#merge-first-then-the-runner), step 2 | `gh run list -R izzudd-in/cloud-computing --limit 10` shows nothing `queued` or `pending` |
| 0.3 | Izzudin | GitHub > Settings > Actions > General > *Require approval for all external contributors* | saved |
| 0.4 | Argya | `repo$ git switch main && git pull` | `ls TESTING.md paas/iac` works |
| 0.5 | Argya | Find: the provider password (`hub$ sudo ./cluster.sh cloud admin`), the login of tenant `paas`, the login of `d1user`, and the private SSH key that opened `notesdb` on 19/12 | all four are at hand. Give Izzudin the `paas` login in person |
| 0.6 | Argya | Find the folder `saas/database/.secrets` of 19/12, on `notesdb` or wherever `db.sh` ran | you know where it is. **Don't run `db.sh up` in another folder**: that sets new passwords and locks the SaaS out |
| 0.7 | Izzudin | Stop everything else on `<laptop-2>` (Docker containers, browser): it has 6 GB, and two spokes take 4 | `free -m` shows more than 4500 `available` **before** the spokes start. Less: run one spoke only (1.6), and don't use this laptop for part 3 |
| 0.8 | both | Chargers. Suspend stays off. Who has `sudo` on a lab PC? | a lab PC with `sudo` is arranged, see 5.1 if not |

## 1. Start the cluster 🔴

| # | Who | Command | You should see | If not |
|---|---|---|---|---|
| 1.1 | Argya | `hub$ sudo ./cluster.sh boot` then `sudo ./cluster.sh list` | hub and hv101 `running`. `autostart on` may have done it already; repeating is harmless | `sudo ./cluster.sh logs tail hub` |
| 1.2 | Argya | `repo$ bash provider/network-access/scripts/hub-address-check.sh` | `saved address: same` | **The address changed.** `hub$ sudo ./cluster.sh edge up`; tell Izzudin (1.5); check again with `--save`. Every `<hub>` in secrets and env files changes too |
| 1.3 | Argya | `hub$ sudo ./cluster.sh ssh hub 'ethtool -K eth0 gro off'` | no output. **After every start of the hub**, otherwise downloads on spokes hang | |
| 1.4 | Argya | the jump-host rule: [sheet, "Known kit behaviours"](provider/network-access/team-cluster-sheet.md#known-kit-behaviours-from-the-rehearsal). `hub$ sudo ./cluster.sh ssh hub 'nft list chain inet lab_fw output' \| grep 'dport 6081'` | one line with `accept` | insert it: `hub$ sudo ./cluster.sh ssh hub 'nft insert rule inet lab_fw output ip daddr 10.20.0.0/16 udp dport 6081 accept'`. Only the jump host needs it |
| 1.5 | Izzudin | `l2$ sudo ./cluster.sh boot`, and only if the address changed: `sudo ./cluster.sh host init 2 --wg <hub> && sudo ./cluster.sh net-up`. Then `sudo ./cluster.sh host show` and `sudo ./cluster.sh mtu-check` | handshake a few seconds old; mtu-check passes | same Wi-Fi? Argya: `hub$ sudo ./cluster.sh host remote list` |
| 1.6 | Izzudin | `l2$ sudo ./cluster.sh list` | hv201 and hv202 `running` | one is missing: `sudo ./cluster.sh spoke add 1`. Too little memory: go on with one |
| 1.7 | Argya | `hub$ sudo ./cluster.sh spoke add 1` (once; the hub laptop's second spoke) | hv102 becomes `Ready` | not enough RAM on the hub laptop (it needs 2048 MB more): skip it, and read "Without hv102" below |
| 1.8 | Argya | `hub$ sudo ./cluster.sh sched mode active`, then `sudo ./cluster.sh sched list` | mode `active`, default `spread` | needed: otherwise container hosts may end up on one laptop |
| 1.9 | Argya | `hub$ sudo ./cluster.sh cloud status` | redis, api, worker and meter run | `sudo ./cluster.sh cloud stop`, then `cloud start` |
| 1.10 | Argya | start the container service **with `--max-hosts 4`**, and the portal (commands below) | `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/` → 200 | `tail ~/vdc/team/containers.log ~/vdc/team/portal.log`. "Address in use": the old one still runs, `pkill -f vdc_containers.py; pkill -f portal.py` first |
| 1.11 | Argya | `hub$ sudo ./cluster.sh hubctl vms`. For each one that is shut off: `sudo ./cluster.sh hubctl vm start <name>`, **`notesdb` first** | all `running`; `notesdb` on hv101 | |
| 1.12 | Argya | **Backup before anything touches the database**, in the folder of 0.6 on `notesdb`: `doas ./db.sh status`, `doas ./db.sh backup`; copy `backups/` to the hub laptop | two `.dump` files. They hold customer data: never in git | no SSH: `hub$ sudo ./cluster.sh hubctl vm console notesdb`; `hubctl vm info notesdb` prints the login. Leave with Ctrl-] |
| 1.13 | Argya | **The meter, now: it counts only while it runs.** Once: portal > *Accounts* > *Create account*, `meter` (role `provider`) and `auditor` (role `auditor`). Then [`provider/metering`, "Run it"](provider/metering/README.md#run-it): `--check`, then the `nohup` line. `USAGE_TOKEN` as in 7.1 | `--check` prints rows of every metric; `pgrep -af vdc_meter` shows it running | `USAGE_TOKEN` not there yet: start without it, `customer-*` stays empty. Restart the meter after part 3 |

```bash
hub$ cd ~/vdc/cloud2023/vdc-containers && nohup python3 vdc_containers.py --api http://127.0.0.1:36100 \
       --bind 127.0.0.1 --state ~/vdc/team/containers-state --max-hosts 4 > ~/vdc/team/containers.log 2>&1 &
hub$ cd ~/vdc/cloud2023/vdc-portal && nohup python3 portal.py --api http://127.0.0.1:36100 \
       --public-api http://<hub>:36100 --port 8080 --addon containers=http://127.0.0.1:8091 \
       --meter-config ~/College/cc/cloud-computing/provider/metering/metrics.json > ~/vdc/team/portal.log 2>&1 &
```

`--meter-config` puts the meter's charges (containers, tunnels, apps) on the portal's bills and invoices. Without it they show VM hours only.

The same `--state` folder as before is essential: an empty one knows none of the existing containers.

**Without hv102** there is room for one container host (768 MB for containers) on the hub laptop, next to `notesdb` and `d1vm`, and for no second one. Normally our four apps
and their routers take 1280 MB. Calculated with the kit's `spread` policy, and tried with our PaaS on the simulation with the same nodes:

| After `<laptop-2>` is pulled | With hv102 | Without |
|---|---|---|
| Room for containers on the hub laptop | 2 x 768 MB. Without the spare host of 3.9, the second one is only created then, which takes minutes | 768 MB |
| The SaaS | answers, both replicas come back | answers, but with 1 of 2 replicas |
| `hello`, `site`, `saas-staging` | complete | 1 replica each |
| The recovery | `recovery complete` | `NOT complete`, until the laptop is back or `hello` and `site` are given up ([runbook, section 1](provider/runbook.md#1-a-laptop-was-lost-recover)) |
| Until then | everything works | no deploy, no scaling, and the pipeline fails |

Either way no app has a standby router until the laptop is back: it only makes sense on a second laptop. (The SaaS is away for about 20 seconds first if the router in use was on `<laptop-2>`; otherwise no request fails.) So try hard to get hv102: close everything else on the hub laptop first.

**Evidence** (Argya), from `repo$`:

```bash
C="sudo $HOME/vdc/team/vdc-cluster/cluster.sh"
{ date; $C hubctl nodes; $C hubctl vms; $C host remote list; } 2>&1 | save evidence/provider/cluster-nodes.txt
{ $C sched list; $C hubctl sched log -n 20; } 2>&1 | save evidence/provider/cluster-scheduler.txt
```

The assignment wants our changes to `cluster.conf` in the repository; the copy there is still the kit's original:

```bash
repo$ sed -E 's|^EDGE_ALLOW=[^ ]*|EDGE_ALLOW=<campus-ranges>|' ~/vdc/team/vdc-cluster/cluster.conf > provider/cluster.conf && git diff provider/cluster.conf
```

Look at the first file before you commit it: `ENDPOINT` must show `<ip>`, not an address.

## 2. D1 from a lab PC 🔴

Never tested so far: whether a lab PC reaches the hub at all. If it doesn't, we need time to find another way.

| # | Who | Command | You should see | If not |
|---|---|---|---|---|
| 2.1 | Izzudin | `lab$ git clone https://github.com/izzudd-in/cloud-computing ~/cloud-computing && cd ~/cloud-computing`, then `for p in 8080 36100 45222 46000; do nc -zw5 <hub> $p && echo "$p ok"; done` | four times `ok` (46000 only if a VM has that port) | 8080 ok, 46000 not: `EDGE_ALLOW` in the kit's `cluster.conf` lacks the lab PC's range. Add it, then `hub$ sudo ./cluster.sh edge up`. Nothing ok: fallbacks B and C in the [sheet, section 0](provider/network-access/team-cluster-sheet.md#0-gono-go-on-campus-wi-fi-15-min-before-building-no-root) |
| 2.2 | Izzudin | `lab$ LABPC=<hub> VDC_USER=d1user VDC_PASS='...' bash provider/network-access/scripts/d1-campus-check.sh --keep` (without `--keep` it deletes the VM, and 2.3 has nothing to open) | `result: 8 pass, 0 fail` | `jump host` fails: step 1.4. `VM create refused`: quota; delete `d1vm2` in the portal |
| 2.3 | Izzudin | Open the console URL it prints in a browser | the login prompt of `d1check`. The URL works once and is a secret | run 2.2 again: it finds the VM and prints a new URL |
| 2.4 | Izzudin | Browser: `http://<hub>:36100/docs`, and `http://<hub>:8080` logged in as `d1user` | both pages | |
| 2.5 | Argya | Delete `d1check` in the portal (VM instances). **Keep `d1vm2` and `d1phone` until 3.6 is done**: they make the scheduler prefer the hub laptop for the database. Then delete them too; only `d1vm` stays | fewer rows in `hubctl vms` | |

**Evidence:** the script writes `evidence/role2/<date>-d1-campus/` itself. Screenshots, address bar cropped, in `evidence/provider/screens/`:
`d1-docs-lab-pc.png`, `d1-portal-lab-pc.png`, `d1-console-lab-pc.png`. Copy `cluster-nodes.txt` from part 1 if the nodes changed.

## 3. The new PaaS and the rebuild 🔴

The tenant still runs the first version. [`paas/iac`](paas/iac/README.md) ran only on a [simulation](evidence/iac/README.md) so far, so this is its first real test.

**Two ways. Decide before you start:**

- **A, recommended: empty the tenant `paas` and rebuild it with one command.** D3 gives full marks for exactly this. Now is the best moment: GitHub has no secrets
  yet, and the only customers are our own test accounts of 19/12, which are in the backup of 1.12. The SaaS is away until 3.6 is done.
- **B: adopt what runs.** Routers are replaced (about 3 seconds without answer per app), `notesdb` stays, `saas-staging` is added. Choose it if there is no backup, or
  if hv102 is missing and time is short. D3 then has only the simulated rebuild and the one of the first version ([`evidence/role2/team/paas-iac`](evidence/role2/team/paas-iac)).

A second tenant next to this one is no way out: VM names are unique in the whole cluster, so its `notesdb` is refused, and the nodes have room for two more VMs of
1024 MB, not for the three it needs.

**On which machine?** A lab PC, not the hub laptop: campus ports don't answer there. `<laptop-2>` works for part 3 too, but not for 4.3: it is the one that loses its network. Prepare the machine as in
[`ci/README.md`, "The runner"](ci/README.md#the-runner-lab-pc), steps 1 and 2. Then, in the repository:

```bash
lab$ (umask 077; cat > paas.env)          # type the next three lines, then Ctrl-D. Git ignores this file
VDC_API=http://<hub>:8080
VDC_USER=<user of tenant paas>
VDC_PASS=<password>
lab$ ssh-keygen -t ed25519 -N '' -C pipeline -f ~/.ssh/vdc-pipeline
lab$ export PAAS_ENV_FILE=paas.env VDC_SSH_KEY=~/.ssh/vdc-pipeline
lab$ P="python3 paas/paas.py --env-file paas.env"
lab$ SAAS=$($P url saas); SAAS=${SAAS%/}       # way A: after 3.6, in every new terminal. Without the slash at the end: the scripts want it so
```

**Way A only, before 3.3.** Skip 3.1, 3.2 and 3.5.

| # | Who | Do | You should see | If not |
|---|---|---|---|---|
| A1 | Argya | Check: the two `.dump` files of 1.12 are on the hub laptop and not empty; `sched list` says `active`, `spread`; `d1vm`, `d1vm2` and `d1phone` run | all true | no backup: way B |
| A2 | Argya | Portal as a user of `paas`, in this order: *Containers*: delete all. *Container hosts*: delete all. *VM instances*: delete `notesdb` | each list is empty | a host is refused: it still has a container |
| A3 | Argya | the empty tenant as evidence (below) | no row of tenant `paas` | |

```bash
repo$ { date; $C hubctl vms; } 2>&1 | save evidence/paas/cluster-rebuild-empty.txt      # C as in part 1
```

| # | Who | Command | You should see | If not |
|---|---|---|---|---|
| 3.1 | Argya | Let that key into `notesdb`: take `vdc-pipeline.pub` to the hub laptop, then `ssh -i <key of 0.5> alpine@<notesdb's 10.x address> 'cat >> ~/.ssh/authorized_keys' < vdc-pipeline.pub` | `lab$ ssh -i ~/.ssh/vdc-pipeline -p <port> alpine@<hub> hostname` → `notesdb`. Port: portal > Connect, as a user of `paas` | console: `hubctl vm console notesdb` |
| 3.2 | Izzudin | `lab$ $P list; $P hosts` | `saas`, `hello`, `site`; every host with its laptop | `laptop ?`: set `PAAS_LAPTOPS` as [`paas/README.md`](paas/README.md#spreading) says |
| 3.3 | Izzudin | Make the first image (below) | the last `docker manifest inspect` prints JSON | see the note below it |
| 3.4 | Izzudin | `lab$ export SAAS_IMAGE=ghcr.io/izzudd-in/cloud-computing/saas:<SHA>` and `paas/iac/run.sh plan 2>&1 \| save evidence/paas/cluster-iac-plan.txt` | it ends with `plan: N step(s) to change`. Way A: create `notesdb`, PostgreSQL, the apps. Way B: routers to replace and `create saas-staging`, and **not** create `notesdb` or change the database. `add my SSH key to the tenant` is normal | `no password that opens it`: put the two lines of `db.sh urls <notesdb's 10.x address>` in `paas/iac/.secrets/PRODUCTION_DATABASE_URL` and `STAGING_DATABASE_URL` (only what is after the first `=`). `cannot tell on which laptop`: `export DB_VM_NODE=hv101` |
| 3.5 | Izzudin | `lab$ $P url saas`; log in there as a customer and write one note | the note is there | |
| 3.6 | Izzudin | `lab$ paas/iac/run.sh apply 2>&1 \| save evidence/paas/cluster-iac-apply.txt` | `failed=0`, and `apply: N step(s) changed`. Way A takes longest: a VM, PostgreSQL, two container hosts | `It must be on the hub laptop` (way A): see "Wrong laptop" below. Anything else: run it again, it continues. Still broken after 20 minutes: see "Way back" |
| 3.7 | Izzudin | Open the SaaS again | Way A: sign up, write a note, reload: it is there. Way B: the same URL, the customer and the note of 3.5 are still there | way B: **stop**, ask Argya for `db.sh status`, use the backup of 1.12 |
| 3.8 | Izzudin | `lab$ paas/iac/run.sh verify 2>&1 \| save evidence/paas/cluster-iac-verify.txt` | `verify: a plan shows nothing left to do, and a second apply changed=0` | the log names the step that changes every time |
| 3.9 | Izzudin | Argya deletes `d1vm2` and `d1phone` now (2.5). Then `lab$ $P hosts` and, when it is as it should be, `$P hosts \| save evidence/paas/cluster-hosts.txt` | `any one spoke laptop can be lost: the rest has room for everything on it` | see "A spare host" below. Do it **before 3.10**, and always when hv102 exists, whatever this line says |
| 3.10 | Argya | Start the loop on the hub laptop (below) | `journalctl --user -u paas-autoscale -n 5` shows measurements, no errors | run the `ExecStart` line by hand to see the error |
| 3.11 | Izzudin, who didn't write the CLI's first version | Deploy a sample app by only reading [`paas/README.md`](paas/README.md) (below) | the page opens from the lab PC | note what was unclear; that is a result too |

```bash
# 3.3: the first image, as the account izzudd-in. The password is a classic token with write:packages
lab$ SHA=$(git rev-parse HEAD); IMG=ghcr.io/izzudd-in/cloud-computing/saas:$SHA
lab$ docker build --target app --build-arg GIT_SHA=$SHA -t $IMG saas
lab$ docker login ghcr.io -u izzudd-in && docker push $IMG && docker logout ghcr.io
#    github.com/izzudd-in?tab=packages > saas > Package settings:
#      Change visibility > Public                       (otherwise the container hosts can't pull it)
#      Manage Actions access > add cloud-computing, role Write   (otherwise the pipeline can't push)
lab$ docker manifest inspect $IMG | head -3             # works without a login = it is public

# 3.10: on the hub laptop, as a normal user
repo$ install -d -m 700 ~/.config/vdc && (umask 077; cat > ~/.config/vdc/paas.env)      # VDC_API=http://127.0.0.1:8080, VDC_USER, VDC_PASS
repo$ mkdir -p ~/.config/systemd/user ~/.local/share/paas
repo$ sed "s#%h/cloud-computing#$PWD#" paas/paas-autoscale.service > ~/.config/systemd/user/paas-autoscale.service
repo$ loginctl enable-linger "$USER"; systemctl --user daemon-reload && systemctl --user enable --now paas-autoscale

# 3.11: deploy, scale, logs, env, delete: the five commands that D3 asks for
lab$ { set -x; $P deploy sample nginx:alpine --port 80 --health / ; $P scale sample 2; $P env sample COLOR=blue; $P logs sample --tail 5
       $P list; curl -s "$($P url sample)" | head -5; $P delete sample; $P list; } 2>&1 | save evidence/paas/cluster-cli.txt
```

No way to push the image by hand? Skip 3.3. `apply` then stops at `SAAS_IMAGE is not set`, with everything else done. The first run of the SaaS
pipeline (5.6) pushes an image; set it public, then do 3.6 again.

**Way back:** there is no tested way back to the first version. If the new one gets stuck, run `apply` again or `$P recover`: both continue where
they stopped. The customers' data is in PostgreSQL and in the backup of 1.12, whatever happens to the PaaS.

**A spare host (3.9).** We need two container hosts on the hub laptop. The scheduler doesn't know that: by our calculation it puts the third host on `<laptop-2>` again, and only
the fourth on the hub laptop. So add until `$P hosts` shows **two with `laptop 1`**, then remove what is empty and not needed. Four is the limit. Each takes some minutes.

```bash
lab$ $P hosts add; $P hosts                 # again, if only one line says "laptop 1"
lab$ $P hosts prune; $P recover; $P hosts   # prune keeps what a recovery needs; recover spreads the replicas
```

Later, when the loop runs (4.8, 9): stop it first (`systemctl --user stop paas-autoscale` on the hub laptop) and start it afterwards. It removes an empty host after 30 seconds,
so it would take away the third before the fourth exists.

Afterwards there are normally three hosts. If four are left, the customer of part 6 has no room: 6.2 checks that.

**Wrong laptop (way A).** The scheduler chose `<laptop-2>` for `notesdb`. Nothing was installed. Delete `notesdb` in the portal, then make the scheduler take the first
node with room, which is the hub, for this one VM:

```bash
hub$ sudo ./cluster.sh hubctl tenant set paas policy firstfit       # then Izzudin runs 3.6 again
hub$ sudo ./cluster.sh hubctl vms                                   # as soon as notesdb is in the list, on hub or hv101:
hub$ sudo ./cluster.sh hubctl tenant set paas policy default        # back to spread, before the container hosts are created
```

⚪ **The customers of 19/12 back (way A):** copy the dump to `notesdb` (`/opt/notes-db/`), there `doas ./db.sh restore <file> production`, and type `production`.

## 4. The laptop pull 🔴

The part of the demo that goes wrong most easily. Do it now, not in the evening: there is still time to fix it.

| # | Who | Do | You should see | If not |
|---|---|---|---|---|
| 4.1 | Izzudin | `lab$ $P hosts` | `any one spoke laptop can be lost` | 3.9 |
| 4.2 | Argya | `repo$ journalctl --user -fu paas-autoscale \| save evidence/paas/cluster-laptop-pull/loop.txt` | lines every few seconds | |
| 4.3 | Izzudin | `lab$ APP_URL=$SAAS evidence/watch.py -o evidence/paas/cluster-laptop-pull/watch.csv` (no `save`: it writes `watch.txt` itself) | nothing: it only speaks when the app is away | |
| 4.4 | Izzudin | Write down the time, then **pull `<laptop-2>`**: switch its Wi-Fi off (`nmcli radio wifi off`), and unplug its network cable if it has one. Don't shut it down | within seconds `DOWN`, or nothing at all | |
| 4.5 | both | Watch, and say aloud what you see, as in the demo: [runbook, section 1](provider/runbook.md#1-a-laptop-was-lost-recover). **Argya reads it, Izzudin wrote it** | `back after N s`, then replicas restored on the hub laptop, `recovery complete` | after 3 minutes without progress: `lab$ $P recover`. `no container host has ... MB free`: the list in section 1 of the runbook. Deleting an app alone doesn't help |
| 4.6 | Izzudin | Log in to the SaaS and open a note. Then Ctrl-C in the window of 4.3 | `longest time away: N s`, well below 300 | this number goes into the report as it is |
| 4.7 | Argya | `hub$ sudo ./cluster.sh hubctl nodes`: save it with `save evidence/paas/cluster-laptop-pull/nodes-after.txt` | hv201 and hv202 `NotReady` | |
| 4.8 | both | Wi-Fi on again (`nmcli radio wifi on`). [Runbook, section 2](provider/runbook.md#2-the-laptop-comes-back): remove the leftovers, `$P hosts release`. Then a container host on `<laptop-2>` again, so that the demo has something to lose: `$P hosts add`, at once followed by `$P recover` | `$P hosts`: one host with `laptop 2` that isn't empty, and `any one spoke laptop can be lost` | `l2$ sudo ./cluster.sh net-up`. The new host is on laptop 1: see "A spare host" |
| 4.9 | Argya | Write in `evidence/provider/cluster-runbook-test.md`: who followed which section, what was unclear, what you corrected | D2 asks that the runbook works for someone else | |

## 5. The runner and the pipelines 🔴

| # | Who | Do | You should see | If not |
|---|---|---|---|---|
| 5.1 | Izzudin | Check 0.2 once more: no `queued` or `pending` run. Then all of [`ci/README.md`](ci/README.md): the pipeline's own login, the secrets, the runner | on Izzudin's laptop, in the repository: `ci/check-setup.sh github` → `complete` | No `sudo` on a lab PC: borrow any Linux laptop that stays on campus and isn't in the cluster. `<laptop-2>` only as the last resort: it has no memory left next to two spokes, and the runner is gone when the laptop is pulled |
| 5.1b | Izzudin | The secrets are where 3.6 ran. Was that the lab PC? Copy `paas/iac/.secrets/` and `~/.ssh/vdc-pipeline` to your laptop on a USB stick, set them with `gh` as in [`ci/README.md`](ci/README.md#secrets-and-variables), then delete them from the stick. Never by chat or mail | `ci/check-setup.sh github` → `complete` | |
| 5.2 | Izzudin | `lab$ ci/check-setup.sh runner` | `complete` | it names the command that installs each missing tool |
| 5.3 | Izzudin | Actions > paas > Run workflow > `plan` | green; in the summary `nothing to change` | *Queued* for more than a minute: the runner is offline |
| 5.4 | Izzudin | the same with `apply` | the jobs `check` and `apply` green, with the step *Idempotence check* | |
| 5.5 | Izzudin | A pull request that changes `paas/`: in a new branch, change `GREETING: hello` in `paas/paas.yaml` to `GREETING: halo`, push, open the pull request | after the plan job: a comment with the plan on the pull request. Merge it: `apply` changes `hello`, and *Idempotence check* passes | no comment: was the pull request open before the push? Run the plan job again |
| 5.6 | Izzudin | **One commit that reaches production.** On `main`, change the words `New here?` in `saas/app/templates/login.html`, commit, push | all steps green; `/login` of production shows the new words, and the new commit in the footer | *Push the image*: 3.3, Manage Actions access. *Deploy to staging* can't pull: the package is private |
| 5.7 | Izzudin | **One commit that is stopped.** On `main`, change `"status": "ok"` to `"status": "fine"` in `saas/app/main.py`, push. Then `git revert --no-edit HEAD && git push` | red at *Lint and test*; nothing after it ran, and production keeps its version | |

**Evidence:** screenshots of the two runs with their steps open, `evidence/saas/screens/pipeline-production.png` and `pipeline-stopped.png`; of the pull
request's comment, `evidence/paas/screens/plan-on-pull-request.png`; and

```bash
gh run list -R izzudd-in/cloud-computing --limit 15 | save evidence/saas/cluster-pipeline-runs.txt      # on Izzudin's laptop, in the repository
```

## 6. A new customer (D2)

Argya is the provider and creates only the tenant. Izzudin is the customer, on a lab PC, with **only** the portal and the
[catalog](provider/service-catalog.md). Argya doesn't help and doesn't touch the tenant. Every question that Izzudin has to ask is a finding.

| # | Who | Do | You should see | If not |
|---|---|---|---|---|
| 6.1 | Argya | Prices and catalog: compare the rows marked (?) with the portal (Machine types, Images, Tenants) and correct them | no (?) left in the catalog | |
| 6.2 | Argya | Is there room for the customer's container host? `hub$ sudo ./cluster.sh hubctl place --mem 1024 --explain` | `PLACE <node>`, not `none` | `lab$ $P hosts prune`, or delete VMs of `d1test` |
| 6.3 | Argya | [Runbook, section 5](provider/runbook.md#5-onboard-a-tenant): tenant `acme`, user `alice`. Then step 1.4 again: a new tenant resets the jump-host rule | the tenant is in the list | |
| 6.4 | Izzudin | As `alice`: run an `nginx:alpine` container with a campus port | `running`, after some minutes for the first container | read the job's error in the portal, not the server's log |
| 6.5 | Izzudin | Open its campus address; then *Billing > Overview* and *Billing > Invoices* | the nginx page; after at least 5 minutes, VM hours and an amount | metering samples every 5 minutes: wait |
| 6.6 | both | Fill in `evidence/provider/cluster-acceptance.md`: date, customer, each step passed or not, what was unclear, what we fixed | | |
| 6.7 | Argya | Remove the customer's container and then the container host: [runbook, section 6](provider/runbook.md#6-find-and-remove-an-empty-container-host) | one `ctr-acme-1` less in `hubctl vms` | it takes the room that the PaaS needs for 4 and 7 |

**Evidence:** `evidence/provider/screens/d2-container.png`, `d2-campus-page.png`, `d2-usage.png`, `d2-invoice.png`.

## 7. Two customers, the load test, three levels of metering

| # | Who | Do | You should see | If not |
|---|---|---|---|---|
| 7.1 | Argya | Is the meter of 1.13 still running (`pgrep -af vdc_meter`)? Restart it once with `USAGE_TOKEN` set. If it never started: [`provider/metering`, "Run it"](provider/metering/README.md#run-it). First `--check`, then let it run. `USAGE_TOKEN` is in `paas/iac/.secrets/PRODUCTION_USAGE_TOKEN` on the machine of part 3 | `--check` prints rows of `vm-hours`, `container-vcpu`, `app-hours`, `app-requests`, `customer-requests` | a metric with an error doesn't stop the others; fix that one |
| 7.2 | both | Two customers at the same time: each signs up on an own machine at the SaaS and writes a note | neither sees the other's note | |
| 7.3 | Izzudin | Copy the address of one of your notes; the other opens it while logged in as the other customer | "not found", not the note | **stop and fix**: this is the point of D4 |
| 7.4 | Izzudin | Sign up a third customer for the load. Then the command below. Don't deploy anything meanwhile | `before: 2 replicas`, then more; after the load, back to 2 | `hey not found`: `sudo apt-get install hey`. No growth: is the loop running (3.10)? |
| 7.5 | Izzudin | Open `evidence/paas/cluster-loadtest/scaling.svg` in a browser | requests, replicas and container hosts go up **and** down | hosts stay flat: the replicas fitted on the hosts that were there. Run it once more with a third stage of `120s:32:5` **and another folder**, `evidence/paas/cluster-loadtest-2` (it refuses one that has a graph). Still flat: say so in the report |
| 7.5b | Argya | The loop's own log of the test, with the time that a new container host took: `repo$ journalctl --user -u paas-autoscale --since '40 min ago' --no-pager \| save evidence/paas/cluster-loadtest/loop.txt` | lines with `saas:` and requests per second | earlier: a larger `--since` |
| 7.6 | Argya | `M` as in 7.1: `$M --report --tenant paas \| save evidence/provider/cluster-meter-report.txt` | all three levels in one report | |
| 7.7 | both | Invoices: portal as `admin` > *Billing > Invoices*, tenant `paas`, this month > *Print / PDF* to `evidence/provider/cluster-invoice-paas.pdf`; the same for `acme` if it is still there. *Billing > Reports*, by tenant > *Export CSV* | VM hours **and** the meter's lines (container vCPU, app hours, requests) with an amount | only VM hours: the portal was started without `--meter-config` (1.10) |
| 7.8 | both | Audit log: log in once as `auditor` **with a wrong password**, then correctly. *Audit log* > *Export CSV*, then `repo$ python3 ci/clean.py < ~/Downloads/audit-events.csv > evidence/provider/cluster-audit-events.csv`. Filter result `denied`: screenshot `evidence/provider/screens/audit-denied.png`. *Tenant reports* > `paas` > *Print* to `evidence/provider/cluster-audit-report-paas.pdf` | the `auth.login denied` line; the actions of `paasbot` and of the pipeline's account | [`provider/metering`, "The audit log"](provider/metering/README.md#the-audit-log) |

```bash
lab$ APP_URL=$SAAS EMAIL=<load customer> PASSWORD=<password> PAAS_ENV_FILE=paas.env TITLE="Load test on the team cluster" \
       STAGES="30s:2:5 90s:8:5 120s:16:5 30s:2:5" paas/loadgraph.sh saas evidence/paas/cluster-loadtest 2>&1 | save evidence/paas/cluster-loadtest.txt
```

**Evidence:** the folder `evidence/paas/cluster-loadtest/` (the script fills it), `evidence/saas/screens/customer-1.png`, `customer-2.png`, `customer-2-refused.png`. Role 4: `evidence/provider/cluster-meter-report.txt`, `cluster-invoice-paas.pdf`, `cluster-usage-report.csv`, `cluster-audit-events.csv`, `cluster-audit-report-paas.pdf`, `screens/audit-denied.png`.
⚪ If the load test can't run: the [simulated graph](evidence/paas/README.md) exists, but D4 asks for one from our cluster.

## 8. Collect the evidence and stop

| # | Who | Do |
|---|---|---|
| 8.1 | Argya | The contribution ledger: check the shares in `provider/ledger/owners.json` together, then `repo$ VDC_API=http://127.0.0.1:36100 VDC_USER=admin VDC_PASS=... python3 provider/ledger/ledger.py -o evidence/provider/ledger` |
| 8.2 | both | Addresses in what we collected? `git add -A evidence && git diff --cached \| grep -nE '\b([0-9]{1,3}\.){3}[0-9]{1,3}\b' \| grep -vE '10\.(19\|20)\.\|10\.[12][0-9]{2}\.20\.\|127\.0\|0\.0\.0\.0'` must print nothing. Look at every screenshot |
| 8.3 | both | What was made on the lab PC is only there. Bring it to Izzudin's laptop: `lab$ tar czf evidence.tgz evidence`, USB stick, `tar xzf` in the repository. Team log complete? Then commit and push, each from your own machine |
| 8.3b | Izzudin | Other people use the lab PC. If it isn't the runner, delete there: `paas.env`, `paas/iac/.secrets/`, `~/.ssh/vdc-pipeline*`. If it is, they stay until after the demo, readable by this user only | 
| 8.4 | Izzudin | `python3 report/build.py`: it lists the placeholders that are still open. Fill them, build again |
| 8.5 | Argya | Backup of the database once more (1.12), and copy it to a second machine |
| 8.6 | Argya | `systemctl --user stop paas-autoscale` **before** anything goes down. Otherwise the loop sees lost laptops and starts to replace them |
| 8.7 | Izzudin | `l2$ sudo ./cluster.sh shutdown` |
| 8.8 | Argya | `hub$ sudo ./cluster.sh shutdown`. Not `stop all`: after that nothing comes back by itself |

Better: don't stop at all tonight, if the hub laptop can stay on and locked up on campus with its charger.

## 9. The morning of the demo

Be there before 08:00 with time to spare: the servers must be up before the session starts.

1. Part 1, steps 1.1 to 1.11, in this order. If the address changed: new values for the secrets `VDC_API`, `PRODUCTION_URL` and `STAGING_URL`, for `paas.env`
   on every machine, and run Actions > paas > `apply`, so that the routers get it.
2. `systemctl --user start paas-autoscale` on the hub laptop.
3. `lab$ $P hosts`: two hosts with `laptop 1`, one with `laptop 2` that isn't empty, and `any one spoke laptop can be lost`. If not: "A spare host" in part 3.
4. The SaaS opens **from the PC that we use for the demo**, and both customers can log in.
5. The runner is *Idle* (Settings > Actions > Runners), and no run is queued.
6. The meter runs; the tenant `acme` is gone, so that it can be created live.
7. Windows and commands ready as in [`DEMO.md`](DEMO.md).
8. `report.pdf` is uploaded to myITS Classroom by each of us.

## If time runs out

Drop from the top:

1. The customers of 19/12 (3, ⚪).
2. The pull request with a plan (5.5). We lose a detail of the infrastructure pipeline.
3. The scheduled run and the tunnel-hours in the meter.
4. The infrastructure pipeline in Actions (5.3, 5.4): show `paas/iac/run.sh verify` by hand instead.

Never drop: 1, 2, 3.6 to 3.9, the laptop pull (4), the acceptance test (6), 5.6 and 5.7.
