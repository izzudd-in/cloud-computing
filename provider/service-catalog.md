# Service catalog

What our cloud sells. Order it yourself at `http://<hub>:8080` (portal) or with the API at
`http://<hub>:36100/docs`. To become a customer, ask us for a tenant; you get a login the same day.

> **To confirm by the hub owner before the acceptance test.** Rows marked (?) are the kit's defaults
> read from its code, not read from our running cluster. Check: portal > Flavors, Images, Tenants.

## Virtual machines

| Machine type (?) | vCPU | RAM | Disk | Price per running hour (?) |
|---|---|---|---|---|
| tiny | 1 | 256 MB | 2 GB | 0.005 |
| small | 1 | 512 MB | 5 GB | 0.01 |
| medium | 2 | 1024 MB | 10 GB | 0.02 |

Images (?): `cirros` (a test system), `alpine` (login `alpine`, root through `doas`; needs at least 512 MB).
Every VM has its own SSH port on `<hub>` (46000-46999). Log in with your SSH key; add the key *before* you
create the VM. Passwords over SSH are off.

## Containers

Run an image without managing a VM: portal > Containers. 0.1-8 vCPU and from 32 MB per container, and a
campus port (47000-47999) if you want one. The first container of a tenant takes a few minutes, because a
container host is created for you. It is a `medium` VM in your tenant: 768 MB of it is for your containers,
and it counts towards your quota and your VM hours.

| | Price (proposal) |
|---|---|
| Container, per reserved vCPU-hour | 0.01 |
| Public tunnel (https address on the internet), per hour | 0.01 |

## Apps (PaaS) and Notes (SaaS)

| | Price (proposal) |
|---|---|
| App on our PaaS: one campus URL, replicas on several laptops, updates without downtime; per app-hour | 0.005 |
| Requests to an app, per million | 1.00 |
| Notes, the multi-customer notes app: sign up on its page | free during the course |

## Limits of a new tenant

| VMs | vCPU | RAM | Disk | Campus ports | Extra addresses | Tunnels | Container hosts (?) |
|---|---|---|---|---|---|---|---|
| 4 | 4 | 2048 MB | 40 GB | 5 | 2 | 2 | 2 |

Need more? Ask; we change it while your machines run.

## What to expect

- **Where it works:** from the campus network. Laptops can leave our cluster at any time.
- **A VM on a laptop that leaves is down** until that laptop returns, and we make no backups of VMs. Keep what matters
  in two places. An app on the PaaS is moved to other laptops within 5 minutes.
- **Isolation:** tenants can't reach each other's networks. Our administrators, and whoever owns a laptop that runs
  your VM, technically can see its traffic and disk. Don't store secrets here.
- **Billing:** usage is sampled every 5 minutes. See Usage and Billing in the portal.
