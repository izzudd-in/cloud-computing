# Host-ID and address plan (part of D1)

Underlay 10.20.0.0/16. Campus addresses are written as placeholders only.

| Machine | Owner | Campus side | Host ID | Role | Address on `br-under` | Joins via | Spokes |
|---|---|---|---|---|---|---|---|
| `<hub>`, the hub laptop | Argya | Wi-Fi, `EDGE_IF` (default route) | 1 | main: hub VM 10.20.0.2, cloud API, portal, edge. Never unplugged | 10.20.1.1 | WireGuard listener, UDP 45820 | hv101 10.20.1.101; hv102 10.20.1.102 is planned for 20/12 |
| `<laptop-2>` | Izzudin | Wi-Fi | 2 | spoke host | 10.20.2.1 | WireGuard 10.19.0.2 | hv201 10.20.2.101, hv202 10.20.2.102 |

`<lab-pc>`: a NETICS lab PC, for D1, the demo and the pipeline runner. It is not part of the cluster and has no host ID.

**Different from the assignment**, and said openly in the report:

- The hub is on Wi-Fi, not on a wired machine: no laptop of ours has a wired port, and the lab PCs are for testing.
- The laptops are joined by the kit's WireGuard option instead of a switch.
- We are two people with two laptops instead of five.

Rules for a third laptop: the next free host ID (2-254), address 10.20.ID.1, tunnel 10.19.0.ID, spokes `hv<ID>01` and up. Add the line here before
`host export` ([runbook, section 3](../runbook.md#3-add-a-laptop)).

Tenant networks: `10.<vni>.20.0/24`, VNI 100-254 from the cloud API's pool; `.1` is the gateway on the hub. So far: `d1test` 100, `paas` 101.

## Campus ports on `<hub>`

| Port | Service | Allowed from |
|---|---|---|
| 36100 | cloud API, `/docs`, web consoles | anyone who reaches `<hub>` |
| 8080 | portal, and the container service behind it | anyone who reaches `<hub>` |
| 45022 | SSH to the hub VM (staff, lab key) | `EDGE_ALLOW` |
| 45222 | jump host `t-<tenant>` | `EDGE_ALLOW` |
| 45300-45399 | web consoles (ttyd) | `EDGE_ALLOW` |
| 45820/udp | WireGuard for the spoke laptops | campus |
| 46000-46999 | SSH of the VMs, one port each | `EDGE_ALLOW` |
| 47000-47999 | ports that tenants booked: the URLs of PaaS apps | `EDGE_ALLOW` |
