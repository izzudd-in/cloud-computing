# 4. Elasticity

**Rule.** Every router counts the requests of its app. Every 2 seconds the scaling loop reads the counters of all routers and calculates requests per second per replica.

- **Up:** more than 10 per replica over 10 seconds: at once as many replicas as needed, at most 8.
- **Down:** when the busiest moment of the last 30 seconds needs fewer replicas at 6 requests per second each. This is slow on purpose: a short pause must not remove replicas that are needed a moment later.
- **Container hosts follow the replicas.** If a new replica has no room, the loop asks the container service for another host. An empty host is removed, unless a recovery would need the space.

The thresholds are low on purpose: they make scaling visible with a load that our laptops can produce. They don't say what one replica can handle.

{{figure: evidence/paas/cluster-loadtest/scaling.svg | Load test on our cluster: requests per second, replicas and container hosts over the same time. | evidence/paas/local-saas/load/scaling.svg | The same test on one laptop with a simulated cluster: 13,328 answers, none with an error, 2 to 8 replicas, 2 to 3 container hosts. A new host took 30 seconds there; on our cluster it takes minutes.}}

**What we saw.** {{write: Izzudin | Three or four sentences from the graph and loop.txt: at which rate it scaled, how long a new replica and a new container host took, whether a request failed, and how long it took to go down again}}

**What limited us.**

| Limit | Value | Effect |
|---|---|---|
| RAM for guests per spoke | 1465 MB | one container host (1024 MB) per spoke, and nothing else next to it |
| Spokes | two on each laptop | four or five nodes for all tenants; the database VM takes one |
| Room per container host | 768 MB | four replicas of 192 MB, less the routers |
| Creating a container host | {{result: minutes | evidence/paas/cluster-loadtest/loop.txt}} | a short peak is over before the host is ready. Replicas take seconds, hosts take minutes |
| The hub | every request and every image download passes it | {{result: did its CPU or the Wi-Fi become the limit? | evidence/paas/cluster-loadtest.txt}} |

The first real limit is the memory of the spokes, not the processor. A host in reserve would hide the long wait, but it would take one of our few nodes.
