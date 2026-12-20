# 5. The laptop pull

**What breaks.** Our only spoke laptop leaves, and with it every VM on hv201 and hv202: one or two container hosts with replicas and routers. The hub, the database and the campus ports stay.
The hub marks the nodes *NotReady* after about 30 seconds. The container service notices nothing: it keeps the lost hosts as `ready`, and would even put replacements there
([what happened before we handled this](repo:evidence/paas/local-recovery-before.txt), simulated). So the PaaS has to find out by itself.

| Step | What our recovery does | Why |
|---|---|---|
| 1 | The router on the lost laptop misses two checks: its campus port goes to the standby router | takes seconds and does no harm if it was a false alarm |
| 2 | Replicas that don't answer get no requests | the routers check them every 2 seconds themselves |
| 3 | A container host counts as lost after 45 seconds in which neither its containers nor its VM answered | a short drop of the Wi-Fi must not replace anything |
| 4 | It writes down what must come back, then removes the records of the lost hosts | if the recovery itself is interrupted, the next one continues from there |
| 5 | Replicas and routers start on the hosts that are left, the SaaS first. Only then new container hosts | new hosts take minutes and block every other creation in the tenant |

**How it went on the cluster.**

| | |
|---|---|
| Pulled at, and what was running there | {{result: time and containers | evidence/paas/cluster-laptop-pull/loop.txt}} |
| How we noticed | {{result: which line or window showed it first | evidence/paas/cluster-laptop-pull/loop.txt}} |
| Longest time without an answer | {{result: seconds | evidence/paas/cluster-laptop-pull/watch.txt}} |
| Everything restored after | {{result: until "recovery complete" | evidence/paas/cluster-laptop-pull/loop.txt}} |
| In the demo | {{result: the same numbers from the demo, if the report is handed in after it | evidence/paas/demo-watch.csv}} |

**What we expected from the simulation** ([results](repo:evidence/paas/README.md)): with the router in use on the lost laptop, the last failed request came 14 to 20 seconds after the pull, and all replicas were
back after about 110 seconds. With the router in use on the other laptop, no request failed at all. So the result depends on where the router happens to be, and one good run proves little.

**What doesn't come back.** VMs of other tenants on that laptop are down until it returns; there is no live migration and no shared disk. When the laptop returns, its old container hosts start again although
they have been replaced. They must be removed by hand ([runbook, section 2](repo:provider/runbook.md#2-the-laptop-comes-back)).

**What we would change.** {{write: both | One thing that surprised you during the pull and what you would build differently. Not a list}}
