# Evidence of the rebuild and the infrastructure pipeline

**`local-*` is a simulation on one laptop (19/12), not our cluster.** The cloud API, the container service and the portal are the kit's own (commit 5c4bb73); the hub is
the kit's test double, and every VM is a container with its own sshd and Docker. The times say nothing about the real cluster.

| File | Shows |
|---|---|
| `local-empty.txt` | an empty tenant to a customer who writes a note, with one command; a second run changes nothing; the same as a fresh checkout on a runner |
| `local-adopt.txt` | a database and a SaaS made by hand are adopted: same container, volume, password hashes and data before and after |
| `local-refuse.txt` | it stops, without changing anything, when the database VM is on the wrong laptop or no password fits |
| `local-pipeline.txt` | every stage of `ci/pipeline.sh`. Two must fail, and do: drift, and a tenant that still differs after an apply |

Made with `paas/iac/tests/run.sh`. From the cluster, on the test day: `evidence/paas/cluster-iac-*.txt`.
