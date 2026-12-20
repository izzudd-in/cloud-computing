# 8. Single points of failure

| What | If it fails | What we did | What is left |
|---|---|---|---|
| **Hub laptop, with its Wi-Fi** | everything: the only way in, the hub, the API, the database and the end of every tunnel | charger, no suspend, everything starts again after a reboot | all of it. The address can change overnight, and then every tunnel, URL and secret must follow |
| **Hub (VM)** | no new VMs, and no network between laptops or to the internet | comes back with `cluster.sh boot` | the kit has one hub |
| **PostgreSQL** | the SaaS shows an error page; nothing is lost as long as the disk survives | on the laptop that is never pulled; backups by hand | one copy. After a disk failure we lose everything since the last backup |
| Switch | we don't have one; the campus Wi-Fi takes its place. If the access point fails, the laptops lose each other | nothing | all of it |
| Cloud API, portal, container service | running apps go on, nothing can be changed or recovered | the routers keep their last list of replicas | they must be started by hand after a reboot |
| Router of an app | the app's URL doesn't answer | a second router on another laptop | only one router, on the hub laptop, while the other laptop is away |
| Scaling loop | no scaling and no automatic recovery | a service that restarts; a second loop does no harm | on the hub laptop |
| Runner | no releases; production goes on | `saas/deploy.sh` works by hand | one machine |

**What we would fix first: the hub laptop's place in the network.** Not a second hub: the kit doesn't have that, and it is a large change. A wired machine with a fixed address removes the most likely failure, a dropped or changed
Wi-Fi connection, for the price of one cable. It is also what the assignment asks for.

**Second: the database.** A copy on the other laptop with PostgreSQL's streaming replication would cost 1024 MB there and turn "everything since the last backup" into a few seconds. We didn't do it, because
{{write: Izzudin | your reason, for example memory, time, or the risk of two primaries after a pull}}.
