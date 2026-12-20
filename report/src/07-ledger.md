# 6. Contribution ledger

How many VM-hours did each laptop host, and how many did its owner's work use?

{{include: evidence/provider/ledger/ledger.md | Table with the VM-hours hosted and used per laptop}}

**How it is counted.** The cloud's own usage report has no node in it. But every VM is made by a job, and the job's result names the node. [`ledger.py`](repo:provider/ledger/ledger.py) adds up the time from
each VM's creation to its deletion, for the laptop of that node. Whose *work* a VM was is our own decision, written in [`owners.json`](repo:provider/ledger/owners.json): the database VM belongs to the SaaS, the
container hosts to both of us, the test tenant to the tests of the network.

**What the table leaves out.** The hub laptop also runs the hub, the API, the portal, the meter and the edge, for everybody and around the clock. None of that is a tenant's VM, so it counts as zero.

**Is the sharing fair?** {{write: both | Two or three sentences after you have seen the numbers. Who hosted more than they used? Does it matter that the hub laptop can never leave, and that the other one has only 6 GB?}}
