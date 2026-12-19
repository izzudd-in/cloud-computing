# D1 screenshots, team cluster (19/12)

Hub = B's laptop (campus Wi-Fi), spoke laptop 2 (hv201, hv202) joined by WireGuard. "Outside
device" = B's phone on the same campus Wi-Fi (stand-in for a lab PC while the campus VPN was down).

**Redacted (rule 6):** the campus address is replaced by `<hub>`, the web console URL by
`<secret>`; terminal shots are cropped to the relevant part. Done by `../../redact.py`
(re-runnable); the unedited originals stay outside the repo in `~/College/cc/fpss/`.

| File | Where | Proves |
|---|---|---|
| 01-provider-dashboard-3-nodes.png | laptop, admin | hub ok, **3/3 nodes ready**, 2 tenants |
| 02-nodes-hub-hv201-hv202.png | laptop, admin | **a second laptop joined**: hv201, hv202 Ready |
| 03-tenants-d1test-paas.png | laptop, admin | tenants `d1test`, `paas` |
| 04-phone-portal-login.jpeg | phone | portal reachable from another device |
| 05-phone-api-docs.jpeg | phone | API `/docs` reachable from another device |
| 06-phone-ssh-keys.jpeg | phone, d1user | tenant key added (before the VM) |
| 07-phone-vm-list.jpeg | phone, d1user | tenant VMs running |
| 07b-provider-vms-by-node.png | laptop, admin | **tenant VMs run on the other laptop** (`d1vm2` hv201, `d1phone` hv202) |
| 08-phone-connect-campus-ports.jpeg | phone, d1user | one campus SSH port per guest |
| 08b-phone-connect-jump-commands.jpeg | phone, d1user | jump-host commands per guest |
| 09-phone-ssh-campus-port-no-password.jpeg | phone, Termux | **key-only SSH by campus port**: no password, `hostname` = d1phone, `10.100.20.12` |
| 10-phone-web-console.jpeg | phone | web console logged in, `hostname` = d1phone (small text) |
| 11-phone-paas-containers.jpeg | phone, paasbot | PaaS containers with campus ports 47000–47002 |
| 12-phone-paas-app-from-outside.jpeg | phone | PaaS app (git deploy) reached from another device |
| 13-phone-jump-host.jpeg | phone, Termux | `ssh -J` lands in the guest on the spoke laptop, `hostname` = d1phone (after the jump-host fix) |
| 14-phone-direct-jump-login-refused.jpeg | phone, Termux | direct login to the jump account refused: "This account is not available" |

## Still to take

- **15**: outside `EDGE_ALLOW` → campus port times out, portal still loads (needs a temporary setting change).
- **16**: tenant isolation on the team cluster (the practice one is `../../practice/screens/16-…`).
