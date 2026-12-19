# 9. Individual sections

## Argya: network and access, hub operations, first version of the PaaS

<div class="open box" markdown="1">
**Outline, not text. Argya writes this page and deletes the box.** At most one page. Parts of your draft in `report/drafts/role2-network-access.md` fit here; sections 7 and 8 already use its findings.

**Facts from the team log and the git history (19/12)**

- 13:27 to 14:53: hub installed, first spoke laptop joined over WireGuard, cloud API and portal up, PaaS built from an empty tenant in 112 s, second run without changes.
- 14:40: spokes stayed *NotReady* because an `rsync --exclude state` had also left out a file of the kit with the same name.
- 13:47: Ubuntu's AppArmor profile kept WireGuard from reading the kit's keys.
- 15:24 to 15:36: the jump host didn't reach VMs on the other laptop. Found with a counter in the hub's firewall, solved with one rule.
- 16:50: downloads on spokes stopped after about 8 KB; solved by switching off GRO on the hub.
- Written by you: the access documents and check scripts, the address masking, the first version of `paas.py` and of its pipeline.

**Questions**

1. Which of these problems took the longest, what did you suspect first, and what was the measurement that proved you wrong?
2. Why is the hub on your laptop and on Wi-Fi? What did you consider instead?
3. What did you change in the PaaS after the first version, and what did Izzudin change that you would have done differently?
4. You followed a runbook that you didn't write. Where did it fail?
5. What would you test first next time, and what did you learn that isn't in the documentation of the kit?
</div>

{{write: Argya | your page}}
