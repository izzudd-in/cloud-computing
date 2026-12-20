# 3. Service catalog and pricing

The full catalog for customers is in [`provider/service-catalog.md`](repo:provider/service-catalog.md). All amounts are in the kit's unit of account, not in a real currency.

| What we sell | Unit | Price | Why this price |
|---|---|---:|---|
| VM `tiny`: 1 vCPU, 256 MB, 2 GB | running hour | 0.005 | the kit's prices: they double with the RAM, and RAM is what we run out of first |
| VM `small`: 1 vCPU, 512 MB, 5 GB | running hour | 0.01 | |
| VM `medium`: 2 vCPU, 1024 MB, 10 GB | running hour | 0.02 | |
| Container | reserved vCPU-hour | 0.01 | comes on top of the container host's VM-hours, for running and watching it |
| Public tunnel | tunnel-hour | 0.01 | the kit's example price; it also discourages tunnels that nobody uses |
| App on the PaaS | app-hour | 0.005 | the price of the smallest VM, for two routers (64 MB each) and the recovery |
| Requests to an app | million | 1.00 | small next to the hours, but it makes a busy app pay more than an idle one |
| Notes | | free | its requests are already charged to the PaaS tenant, so a second price would charge them twice |

{{write: Argya and Izzudin | Are these the prices that the cluster charged? Compare with the portal (Machine types, Pricing) and write down what you changed and why. All prices from "Container" down were proposals on 19/12}}

A new tenant may have 4 VMs, 4 vCPU, 2048 MB, 40 GB and 5 campus ports. The tenant `paas` has 8 VMs, 10 vCPU and 5120 MB: the database VM and four container hosts, no more.

**What a customer pays in practice.** One `nginx` container with the default half vCPU costs 0.005 per hour, plus 0.02 for its container host. The host is most of the bill, and the customer
can't avoid it, because the container service makes one per tenant. A larger provider would share hosts between customers, at the price of weaker separation.

**One real invoice.** {{figure: evidence/provider/screens/d2-invoice.png | The invoice of the customer from the acceptance test.}}
