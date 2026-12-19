# Host-ID and address plan (part of D1)

Underlay 10.20.0.0/16 (check `ip route` on campus first; if 10.20.x is used there, change
`UNDERLAY_NET`/`HUB_IP`/`LABPC_IP` on every PC and rebuild). Campus addresses are written as
placeholders only (rule 6).

| Machine | Owner | Campus side | Host ID | Role | br-under | Joins via | Spokes (address) |
|---|---|---|---|---|---|---|---|
| `<hub>` = B's laptop | B (Argya) | Wi-Fi, `EDGE_IF` (default route) | 1 | main (hub 10.20.0.2) | 10.20.1.1 | – (WireGuard listener, UDP 45820) | hv101 10.20.1.101 (at most 1) |
| `<laptop-2>` | A | Wi-Fi | 2 | spoke host | 10.20.2.1 | WireGuard 10.19.0.2 | hv201, hv202 10.20.2.101… |
| `<laptop-3>` | C | Wi-Fi | 3 | spoke host | 10.20.3.1 | WireGuard 10.19.0.3 | hv301, hv302 10.20.3.101… |
| `<laptop-4>` | D | Wi-Fi | 4 | spoke host | 10.20.4.1 | WireGuard 10.19.0.4 | hv401, hv402 10.20.4.101… |
| `<laptop-5>` | E | Wi-Fi | 5 | spoke host | 10.20.5.1 | WireGuard 10.19.0.5 | hv501, hv502 10.20.5.101… |

Host IDs 2–5 are a proposal until the team agrees. NETICS lab PCs: testing only (D1/demo campus
PC, reachability probes, pipeline runner), not in the cluster. Hub on Wi-Fi = a deliberate
deviation from rule 5 (see team-cluster-sheet.md).

Tenant subnets: `10.<vni>.20.0/24`, VNI 100–254 from the cloud API pool; `.1` = hub gateway.
WireGuard (every spoke laptop): `10.19.0.<host ID>`, UDP 45820 on `<hub>`.

## Campus ports on `<hub>`

| Port | Service | Allowed from |
|---|---|---|
| 36100 | cloud API, `/docs`, web consoles via API | anyone who reaches `<lab-pc>` (ufw optional) |
| 8080 | portal | same |
| 45022 | hub SSH (staff, lab key) | `EDGE_ALLOW` |
| 45222 | jump host `t-<tenant>` | `EDGE_ALLOW` |
| 45300–45399 | ttyd web consoles | `EDGE_ALLOW` |
| 45820/udp | WireGuard for the spoke laptops | campus |
| 46000–46999 | guest SSH, one per guest | `EDGE_ALLOW` |
| 47000–47999 | tenant-booked service ports (PaaS app URLs) | `EDGE_ALLOW` |
