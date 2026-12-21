# Metering

`metrics.json` configures the kit's `vdc_meter.py`. It meters three levels:

| Level | Metric | Unit | Proposed price | Where the number comes from |
|---|---|---|---|---|
| Provider | `vm-hours` | VM-hour | 0 | cloud API. The cloud itself already bills VM hours at the flavor's price, so a price here would charge them twice |
| Provider | `container-vcpu` | vCPU-hour | 0.01 | container service (the kit's `examples/containers.py`) |
| Provider | `tunnel-hours` | tunnel-hour | 0.01 | cloud API |
| PaaS | `app-hours` | app-hour | 0.005 | containers with a running replica |
| PaaS | `app-requests` | request | 0.000001 (1 per million) | the counter of each app's router |
| SaaS | `customer-requests` | request | 0 | the SaaS's own report. Price 0: `app-requests` already charges the same requests |
| SaaS | `customer-notes` | note-month | 0 | the SaaS's own report |

**All prices are proposals.** The owner of metering and billing decides. 0.01 for tunnels and vCPU
is the kit's example price.

`customer-requests` is lower than `app-requests`, and should be: the SaaS counts only requests with
a valid login, the router counts every request (login pages, static files, smoke tests, and the few
requests of the meter itself).

## Run it

On the hub laptop, because it is never unplugged and reaches the tenant's addresses directly.

```bash
install -d -m 700 ~/.config/vdc
cp provider/metering/meter.env.example ~/.config/vdc/meter.env && chmod 600 ~/.config/vdc/meter.env   # fill it in
set -a; . ~/.config/vdc/meter.env; set +a
M="python3 $KIT/vdc-portal/vdc_meter.py --config $TEAM_REPO/provider/metering/metrics.json"
$M --check                   # one round, nothing saved
nohup $M > ~/vdc/team/meter.log 2>&1 &    # every 5 minutes, until stopped; keeps running after the terminal closes
$M --report --tenant paas    # totals
```

- The login is a **provider** account, because only the provider sees every VM. Make one for the
  meter alone, so it can be revoked: portal > *Accounts* > *Create account*, user `meter`, role
  `provider`. Its password goes only into `~/.config/vdc/meter.env`.
- **Start it early.** It counts only while it runs: an hour of the meter is an hour on the invoice.
- To show the charges in the portal, start `portal.py` with `--meter-config` and the same file.
  Without it, the invoice has VM hours only, and none of the metrics above.
- `state/` (the database) is next to `metrics.json` and is not in git. Back it up: it is the invoice.
- The totals of the last round are in `~/.local/share/paas/meter.json`. Don't delete it: the next
  round would count as the first one, and charge nothing for the requests since the last.

## How requests are counted

Every router counts its app's requests (not health checks). `paas_meter.py` remembers each router's
total and reports the growth, so a restart of the meter or a missed round loses nothing and counts
nothing twice.

- The first round charges nothing for requests from before metering began.
- A new router starts at 0, and its requests are added.
- When a router is removed, or lost with its laptop, the requests since the last round (at most
  5 minutes) are not charged. We prefer charging too little to estimating.
- A container on a lost laptop keeps its `running` record in the container service until
  `paas recover` removes it. `container-vcpu` charges it until then; `app-hours` doesn't.

## Usage reports and invoices

Nothing to build: the kit's portal makes them from the cloud's VM hours and, with `--meter-config`,
from the metrics above. Log in as the provider (or the auditor), then:

| Page | What it shows | Evidence |
|---|---|---|
| *Billing > Overview* | cost this month, forecast, cost per day, per tenant and per machine type | `evidence/provider/screens/billing-overview.png` |
| *Billing > Reports* | a period, grouped by VM, machine type or tenant; *Export CSV* | `evidence/provider/cluster-usage-report.csv` |
| *Billing > Invoices*, choose a tenant | one invoice per tenant and calendar month (UTC); the current month is *open*. *Print / PDF* and *CSV* | `evidence/provider/cluster-invoice-paas.pdf`, and the acceptance test's `screens/d2-invoice.png` |
| *Billing > Pricing* | the machine types and the metrics with their prices | compare it with the [catalog](../service-catalog.md) |

A tenant sees the same pages for itself only. The three levels of usage are in one report on the hub
laptop: `$M --report --tenant paas`.

## The audit log

Also part of the kit, in the cloud API (`/audit`, the CCRA *Cloud Auditor*). It has two sources:
`events`, what the API was asked to do, by whom and what it answered (`ok`, `accepted`, `denied`,
`error`), and `journal`, what the cluster really ran on each node.

An auditor reads everything and changes nothing. Make one account for it, separate from the
provider, so that the person who checks is not the one who changes:
portal > *Accounts* > *Create account*, user `auditor`, role `auditor`.

| Page (as `auditor`) | API | What to show |
|---|---|---|
| *Audit log*, filter by tenant or result; *Export CSV* | `GET /audit/events?tenant=paas` | who created which VM and when; the pipeline's own account (`ci/README.md`) next to ours |
| the same, result `denied` | `GET /audit/events?result=denied` | refusals: a wrong password (`auth.login`), a VM over the quota (`vm.create`) |
| *Tenant reports* | `GET /audit/reports/{tenant}` | contract (quota), usage, VMs, activity, refusals and cost of one tenant; *Print* |
| *Command journal* | `GET /audit/journal?node=hv101&tool=virsh` | what the hub really ran for those requests |

To get a `denied` line on purpose: log in once with a wrong password.

Evidence: `evidence/provider/cluster-audit-events.csv`, `evidence/provider/screens/audit-denied.png`,
`evidence/provider/cluster-audit-report-paas.pdf`. The exported CSV goes through our address filter
first, because `detail` can hold addresses:
`python3 ci/clean.py < ~/Downloads/audit-events.csv > evidence/provider/cluster-audit-events.csv`.
