# 7. Trust model

**Whoever joins is fully trusted.** Every laptop in the cluster has the join token and the lab's SSH key. With them it can open a root shell on the hub and on every spoke, so in effect each of us is an administrator of
the whole cloud, and so is anyone who gets hold of the join bundle.

| Who | Can technically | What limits it here | A real provider |
|---|---|---|---|
| Owner of a spoke laptop | read the memory, the disks and the network traffic of every VM on it. Tenant traffic isn't encrypted inside the spoke; the WireGuard tunnel ends on the laptop | only that we know each other | owns the hardware; encrypted disks and memory; staff access is logged and needs a second person |
| Anyone with a join bundle | join as a node and reach the hub as root | the bundle is handed over in person. WireGuard access of one laptop can be withdrawn (`host remote del`), the shared SSH key can't | a separate identity for every machine, which expires |
| Campus user without an account | reach the API and the portal, see passwords pass by | SSH, consoles and app ports only accept the campus ranges. API and portal have **no TLS** | HTTPS everywhere, a load balancer in front |
| Tenant | use its own VMs and network | own network per tenant; tested that another tenant's VM can't be reached ([practice cluster](repo:evidence/role2/practice/screens/16-tenant-isolation-b1-cannot-reach-d1vm.png)) | the same, tested continuously |
| Pipeline | change everything in the tenant `paas` | its own login, which isn't ours and can be withdrawn; no rights in other tenants | short-lived credentials per run |

**The pipeline runs on our own machine, and the repository is public.** Anyone can open a pull request from a fork, and with a `pull_request` trigger their code would run next to our secrets. So there is none: plans run only on
branches that we push ourselves. The logs are public too, so a filter removes addresses and secrets before they are printed ([`ci/README.md`](repo:ci/README.md)).

**Found while testing:** the kit copies its files into the hub with the owner they had on the laptop. System scripts then belonged to an ordinary user, and the jump host refused every key. Two
commands before the build solve it ([team log](repo:provider/team-log.md), 13:27). The jump host also didn't reach VMs on the other laptop, because the hub's firewall judged the outer packet of the tunnel instead of the
inner one. A rule for that outer packet solved it; after the change we tested again that a tenant can't get into another tenant's network.

**What it means for our customers.** The catalog says it plainly: the owner of a laptop can see your traffic and your disk, so don't store secrets here.
