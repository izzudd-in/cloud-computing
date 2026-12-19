# Findings about the kit, for the lecturer

Kit: `rm77/cloud2023` at `5c4bb73`. We changed nothing in it; the last column says what our code does instead.
Seen with the kit's real container service and portal on a simulated cluster
([`paas/tests/sim.py`](../paas/tests/sim.py)) unless it says otherwise.

| # | What happens | Where | Our workaround |
|---|---|---|---|
| 1 | The container service keeps a container host on a lost node as `ready`, and `pick_host` takes the fullest ready host, so replacements go to the dead host and fail after the SSH timeout. Output: [local-recovery-before.txt](../evidence/paas/local-recovery-before.txt) | `vdc_containers.py`, `pick_host` | `paas recover` removes the host's records and the host first |
| 2 | While a container host is being created (minutes), every other container creation of that tenant waits | `vdc_containers.py`, `create_host` holds the tenant's lock | spare room exists beforehand; new hosts are the last step of a recovery |
| 3 | A container can't be pinned to a host, so replicas can't be spread through the API | `POST /addon/containers` | `paas` fills the hosts it doesn't want with a sleeping container for a moment |
| 4 | `GET /tenant/vms?state=true` gives `unknown` for a VM on a lost node. `hubctl vms` means to print `unreachable`, but the exit status of `ssh` is lost in a pipe to `head`. Found by reading; we ran that expression in dash and busybox | `hubctl`, `run_on ... \| head -n 1 \|\| st=unreachable` | both count as silent |
| 5 | Deleting a VM on a lost node only removes it from the registry. The VM is still on the laptop and returns with it, with an address that may have been given to a new VM. Found by reading | `hubctl vm del` | `paas` reserves the old address; [runbook](runbook.md#2-the-laptop-comes-back) section 2 |
| 6 | A tenant's VM list hides the node, but the result of its own `vm.create` job names it. Checked with the kit's API tests | `GET /tenant/jobs` | we use it to spread over laptops; without it every host counts as its own laptop |

More, seen on the real cluster: [known kit behaviours](network-access/team-cluster-sheet.md#known-kit-behaviours-from-the-rehearsal).
