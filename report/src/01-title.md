<div class="title" markdown="1">

# A cloud provider on two laptops

<div class="who" markdown="1">
Cloud Computing, final project on vdc-cluster. Argya {{write: Argya | full name and student number}}, Izzudin Ali Akbari {{write: Izzudin | student number}} and Ryan Wiratara Prasetyo (5025231224). December 2026.<br>
Repository: [github.com/izzudd-in/cloud-computing](https://github.com/izzudd-in/cloud-computing)
</div>

</div>

We built a small cloud provider with the vdc-cluster kit and then became its customer. In an ordinary tenant we run a platform (PaaS) that spreads each app over
our laptops, and on that platform a notes application (SaaS) that several customers share.

**Where we differ from the assignment.** Three things, and they explain many of the results below:

1. **The hub is on Wi-Fi.** None of our laptops has a wired port, and the lab PCs are meant for testing. The hub's address can therefore change, and the hub laptop is a larger single point of failure than the assignment intends (section 8).
2. **The laptops are joined by WireGuard, not by a switch.** This is the kit's own option for PCs in another subnet. It adds encryption, and costs speed, because the 1600-byte frames are split on the way.
3. **We are two people, not five.** We have two laptops, so one spoke laptop, and that one has 6 GB of memory instead of the required 8. When it is pulled, everything must fit on the hub laptop.

**How to read the evidence.** Every claim links to a file in the repository. Files named `local-*` come from a simulation on one laptop, with the kit's real
container service and portal and a simulated hub; wherever we use one, the text says *simulated*. Real addresses are replaced by `<hub>`, `<lab-pc>` and `<laptop-2>`.

| | Result on our cluster |
|---|---|
| Both laptops joined, reachable from a campus PC (D1) | {{file: evidence/provider/cluster-nodes.txt | nodes}}; {{result: pass or fail of the check from a lab PC | evidence/role2/<date>-d1-campus/d1-check.txt}} |
| A new customer served without our help (D2) | {{file: evidence/provider/cluster-acceptance.md | acceptance test}} |
| PaaS rebuilt, second run changes nothing (D3) | {{file: evidence/paas/cluster-iac-verify.txt | output of the second run}} |
| Scaling, three levels of metering, pipeline (D4) | {{file: evidence/paas/cluster-loadtest/scaling.svg | graph}}; {{file: evidence/provider/cluster-meter-report.txt | meter report}}; {{file: evidence/saas/cluster-pipeline-runs.txt | pipeline runs}} |
| Time without the SaaS when a laptop is pulled (D5) | {{result: longest time away in seconds | evidence/paas/cluster-laptop-pull/watch.txt}} |
