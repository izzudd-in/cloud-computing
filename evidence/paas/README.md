# PaaS evidence

**Every `local-*` file comes from a simulation on one laptop, not from the team cluster** (19/12). The simulation runs
the kit's real container service, portal and `vdc_meter.py` (kit commit 5c4bb73), but each container host
is a Docker container, creating one takes 5 s (tests) or 30 s (`local-saas`) instead of minutes, and "pulling a laptop"
cuts those containers off the network. Nothing here proves a time on the real cluster.

| File | What | Code |
|---|---|---|
| `local-recovery-before.txt`, `local-rolling-update-before.txt` | how the first version behaved | 0632efa |
| `local-tests.txt` | `paas/tests/run.sh`, all 19 tests, and the 10 of `test_logic.py` | 2ca1868 |
| `local-tests-upgrade.txt` | the `Upgrade` tests again. In `local-tests.txt` the test also counted failures from before the old router was up (66 failed); this measures the replacement alone (23) | 4939d67 |
| `local-pipeline.txt` | `ci/pipeline.sh` check, plan, apply, drift, starting from what the first version left | 2ca1868 |
| `local-capacity.txt` | is there room after the pull? With and without a second spoke on the hub laptop, and under load | 5e548af |
| `local-saas/` | the real SaaS image with `saas/deploy.sh`, the loop, `loadtest.sh`, graph and meter; then a laptop is pulled during a second load test. `output.txt` is the whole run, `script-as-run.sh` what was run | 4939d67 |

Results:

| | |
|---|---|
| Laptop with the router in use lost, `paas recover` | last failed request 14 s after the pull, 94 of 1101 failed; recovery finished after 108 s |
| The same, only the loop running | last failed request 20 s after the pull, 228 of 1713 failed; all replicas back after 110 s |
| The real SaaS, laptop 2 lost during a load test | 0 of 5616 failed, recovery 141 s. **The router in use was on laptop 1**, so this is the easy case |
| Laptop 2 lost, no hv102 | the SaaS answers with 1 of 2 replicas; the recovery can't complete, and nothing can be deployed until `paas-journal` is deleted or the laptop is back |
| Laptop 2 lost at 60 requests/s, with hv102 | 0 of 3292 failed, 5 of 6 replicas back, then no room: not complete either |
| The same at 35 requests/s, the load of the demo | 1 of 1863 failed, 4 of 4 replicas back, recovery complete after 92 s |
| The only container host lost | back after 118 s, of which 5 s for the new host. On the cluster that takes minutes |
| Rolling updates under light load | 0 of 1597 failed |
| Scaling the real SaaS | 2 → 8 → 2 replicas, 2 → 3 → 2 hosts, 0 of 13328 failed |
| Metering that run | 13328 for the customer, the same as the load generator; 13334 at the router (with sign-ups and the meter's own requests) |
| First deploy over a router of the first version | requests fail for about 2 s, once per app |

In `local-saas/pull` the blue line is 10 requests/s above the load generator: a second client asked for `/login` ten times a second.
The short dips in `load` happen while containers start: everything, including the load generator, shared one laptop.
