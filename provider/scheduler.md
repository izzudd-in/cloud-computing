# The scheduler: choice and reason

**Choice:** policy `spread`, mode `active`. Both are the kit's own; we wrote no plug-in.
State on 19/12: the kit's default, mode `shadow`, as far as we know. The change is made on the test day
([TESTING.md](../TESTING.md#1-start-the-cluster-), step 1.8), and the output is kept in `evidence/provider/cluster-scheduler.txt`.

```bash
hub$ sudo ./cluster.sh sched mode active      # also writes SCHED_MODE=active into the kit's cluster.conf
hub$ sudo ./cluster.sh sched list
```

## Why

Our goal is that one spoke laptop can leave and the apps stay up. A tenant can't choose the node of a VM, so the provider's policy decides
whether the PaaS tenant's container hosts end up on different laptops.

| Option | Where a tenant's second container host goes | For us |
|---|---|---|
| built-in rule (`off`, `shadow`) | the node with the most free RAM, also if the tenant's first host is there or on the same laptop | it can put both hosts on one laptop |
| **`spread`** | a node with room, away from the tenant's other VMs | **what we need** |
| `firstfit` | the first node with room, so the same nodes fill up first | a baseline to compare with |
| `binpack` (example in the kit) | the fullest node that still fits | good for switching empty laptops off, bad for losing one |

`shadow` only writes down what the policy would have done, and the built-in rule still places the VM. That is useful for trying a policy out, but it changes nothing.

## What it doesn't solve

- `spread` separates *nodes*. Two spokes of one laptop are two nodes, so two hosts may still share a laptop. `paas hosts` checks that and says so; `paas hosts add` makes another one.
- It weighs only new VMs. Nothing is moved when a laptop joins or returns.
- The database VM must be on the hub laptop, but the policy doesn't know that. [`paas/iac`](../paas/iac/README.md) checks it after the creation, and stops if it is wrong.
- If the policy fails, the hub falls back to the built-in rule. `hubctl sched log` shows it.

Related settings (container hosts per tenant, spokes per laptop): [runbook, section 7](runbook.md#7-what-must-be-set-up-before-the-demo).
