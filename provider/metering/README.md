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
$M                           # every 5 minutes, until stopped
$M --report --tenant paas    # totals
```

- The login is a **provider** account, because only the provider sees every VM. Make one for the
  meter alone, so it can be revoked.
- To show the charges in the portal, start `portal.py` with `--meter-config` and the same file.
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
