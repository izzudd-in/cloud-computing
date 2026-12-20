# 1. Architecture

<!-- diagram -->

*Figure 1. What runs on which laptop, and what each layer calls. Colours: blue-grey is the provider, white the tenants' virtual machines, orange the PaaS, green the SaaS.
The containers are drawn where we plan them; where they really were is in {{file: evidence/paas/cluster-hosts.txt | the list of container hosts}}.*

**Provider.** The hub virtual machine keeps the list of nodes, tenants and addresses, and gives every tenant its own network (Geneve, one number per tenant). The cloud API and the portal
run next to it on the hub laptop. The container service is an add-on of the API: a tenant asks for a container, the service creates a VM in that tenant (a *container host*) and runs the container in it.

**PaaS.** `paas.py` logs in as a user of the tenant `paas` and uses only the container service and the tenant part of the cloud API. An app is a number of *replicas* behind two nginx *routers*
on different laptops. Its campus port belongs to the app, not to a router, so the URL stays when a router is lost. State is kept in the container service itself, so the commands work from any machine.

**SaaS.** The notes app is one container image with FastAPI. Sessions, notes and usage counts are in PostgreSQL, so every replica can answer every request. PostgreSQL runs in its own VM, `notesdb`,
on the hub laptop.

**Why the database is not on the PaaS.** A replica may disappear at any time; a database with one copy may not. We put it on the laptop that is never pulled, and accept that it can't move (section 8).

**Building it.** [`paas/iac`](repo:paas/iac/README.md) takes the tenant from empty to the running SaaS with one command: SSH key, database VM, PostgreSQL, PaaS, SaaS. It adopts what exists, stops
when the database VM is on the wrong laptop, and never sets a password that is in use.
