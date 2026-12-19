## Izzudin: the notes application, recovery and scaling, metering

<div class="open box" markdown="1">
**Outline, not text. Izzudin writes this page and deletes the box.** At most one page.

**Facts from the git history and the team log (19/12)**

- 14:34 to 14:44: your laptop joined as host 2. `spoke add` ran twice and made four spokes; the extra ones were removed again because of the memory.
- 15:31 to 15:57: the notes app with tests against a real PostgreSQL, its deploy script, database script, load test, release pipeline, and failure drills with three replicas.
- 17:15 and 17:26: you merged the network side and the first PaaS into `main`.
- 21:49: second version of the PaaS: standby router, recovery after a lost laptop, spreading over laptops, scaling loop, metering; plus catalog, runbook and six findings about the kit.
- Before that change, a lost laptop left the app unreachable, because the replacement was sent to the host that had gone (`evidence/paas/local-recovery-before.txt`, simulated).

**Questions**

1. Customers must never see each other's notes. Where exactly is that guaranteed, and how would a mistake be noticed?
2. Why does a host count as lost only after 45 seconds? What would go wrong with 5, and what with 300?
3. The recovery was built on a simulation. What was different on the real cluster?
4. Which part can you explain line by line, and how did you check the rest?
5. What went wrong that isn't in this report, and what did you learn from it?
</div>

{{write: Izzudin | your page}}
