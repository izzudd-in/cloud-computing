"""The scaling loop: `paas autoscale -f paas.yaml --csv FILE`. Started by paas.py, not by itself.

    paas.yaml:   scaling:
                   saas: {min: 2, max: 8, up: 10, down: 6, hold: 30}
                 hosts: {min: 2}

Requests per second are measured at the app's router. `up` and `down` are per replica:
  * more than `up` per replica over the last 10 s: at once as many replicas as the rate needs;
  * down to as many as the busiest moment of the last `hold` seconds needs at `down` per replica.
    `down` is lower than `up`, so a change never causes its own reversal;
  * any change of the number, also by hand, starts a new `hold`.
Container hosts follow: a new one when a replica has no room, an empty one is removed after `hold`
seconds unless a recovery would need it, and never fewer than `hosts: min`.
The loop also does what `paas recover` does as soon as a container host is lost.

Three threads, so that a slow step (a new container host takes minutes) doesn't stop the others:
  sample  every 2 s: request counters, replicas, hosts -> CSV
  watch   every 10 s, or at once when a router stops answering: moves the campus ports of a silent
          host to the standby routers
  work    recovery, scaling and hosts, one at a time, under the same lock as every other command.
          While a deployment or an apply holds the lock, the loop only measures.
Two loops at the same time do no harm: every decision is made again under the lock.
"""
import collections
import csv
import math
import os
import signal
import sys
import threading
import time

import paas as p

TICK, WATCH, WINDOW = 2.0, 10.0, 10.0
BACKOFF = 120            # s before something that failed is tried again
COLUMNS = ["time", "app", "requests_per_second", "replicas", "hosts", "event"]


def log(text):
    print(f"{time.strftime('%H:%M:%S')} {text}", flush=True)


class Meter:
    """requests per second of one app, from its router's counter. A replaced router starts a new
    count, so only differences within one router are used."""
    def __init__(self):
        self.last, self.rates = None, collections.deque()      # (id, count, time); (time, rate)

    def feed(self, router, count, t):
        rate = None
        if self.last and self.last[0] == router and count >= self.last[1] and t > self.last[2]:
            rate = (count - self.last[1]) / (t - self.last[2])
            self.rates.append((t, rate))
        self.last = (router, count, t)
        while self.rates and self.rates[0][0] < t - 900:
            self.rates.popleft()
        return rate

    def mean(self, seconds, now):
        got = [r for t, r in self.rates if t > now - seconds]
        return sum(got) / len(got) if got else None

    def peak(self, seconds, now):
        """the highest 10 s mean within the last `seconds`; None while there isn't that much history"""
        if not self.rates or self.rates[0][0] > now - seconds:
            return None
        return max((self.mean(WINDOW, t) for t, _ in self.rates if t > now - seconds), default=None)


def decide(n, rule, mean, peak, steady):
    """How many replicas there should be. n: now; mean: requests/s over the last 10 s; peak: the
    busiest 10 s of the last `hold` seconds; steady: no change of n for `hold` seconds."""
    if n < rule["min"]:
        return rule["min"]
    if n > rule["max"]:
        return rule["max"]
    if mean is not None and mean > rule["up"] * n:
        return min(rule["max"], math.ceil(mean / rule["up"]))
    if steady and peak is not None:
        return min(n, max(rule["min"], math.ceil(peak / rule["down"])))
    return n


class Loop:
    def __init__(self, a):
        self.a = a
        self.rules, self.min_hosts = p.load_scaling(a.file), p.min_hosts(a.file)
        if not self.rules:
            sys.exit(f"paas: {a.file} has no `scaling:` section")
        self.meters = {app: Meter() for app in self.rules}
        self.counts = {}                   # app -> (replicas, since when)
        self.empty_since = {}              # host -> since when it has been empty
        self.silent, self.trouble = set(), None
        self.events = collections.deque()
        self.retry = collections.defaultdict(float)       # what failed -> when to try again
        self.busy_since = None
        self.stop, self.look = threading.Event(), threading.Event()
        self.apis = {}

    def api(self):
        """each thread has its own: the lock belongs to the one that works"""
        name = threading.current_thread().name
        if name not in self.apis:
            self.apis[name] = p.Api()
        return self.apis[name]

    def event(self, text):
        log(text)
        self.events.append(text)

    # ---- sample
    def sample(self, out):
        api = self.api()
        view = p.View(api, live=False)
        view.silent = set(self.silent)
        for c in view.containers:
            view.mark(c)
        view.build()
        now = time.time()
        hosts = len(view.usable())
        for h in view.usable():
            if h["containers"] or h["stacks"]:
                self.empty_since.pop(h["name"], None)
            else:
                self.empty_since.setdefault(h["name"], now)
        first = True
        for app in self.rules:
            a = view.app(app)
            n = sum(p.up(c) and c["status"] == "running" for c in a["replicas"].values())
            if self.counts.get(app, (None,))[0] != n:
                self.counts[app] = (n, now)
            rate = None
            if a["router"]:
                got = p.fetch(api, a["router"], "/__paas/requests", view.url(app), method="HEAD", front=True)
                who = got and got[1].get("X-Paas-Router")
                if who:
                    rate = self.meters[app].feed(who, int(got[1]["Content-Length"]) // 2, time.time())
                elif got is None:
                    self.look.set()
            events = "; ".join(self.events.popleft() for _ in range(len(self.events))) if first else ""
            first = False
            out.writerow([f"{now:.1f}", app, "" if rate is None else f"{rate:.1f}", n, hosts, events])

    def sampling(self):
        path = self.a.csv
        new = not os.path.exists(path) or not os.path.getsize(path)
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "a", newline="", buffering=1) as f:
            out = csv.writer(f)
            if new:
                out.writerow(COLUMNS)
            while not self.stop.is_set():
                t0 = time.time()
                self.safely("sample", lambda: self.sample(out))
                self.stop.wait(max(0.1, TICK - (time.time() - t0)))

    # ---- watch
    def watch(self):
        api = self.api()
        if not self.a.observe and not self.a.no_recover:
            p.quick_failover(api, p.View(api, live=False), self.event)
        view = p.View(api)
        if view.silent - self.silent:
            self.event(f"not answering: {', '.join(sorted(view.silent))}")
        self.silent = set(view.silent)
        if view.silent and not self.a.observe and not self.a.no_recover:
            p.failover(api, view, self.event)
        # urgent: something is lost; tidy: a standby router or a better spread is possible
        self.trouble = "urgent" if p.incomplete(api, view) else "tidy" if p.untidy(view) else None

    def watching(self):
        while not self.stop.is_set():
            self.safely("watch", self.watch)
            self.look.wait(WATCH)
            self.look.clear()
            self.stop.wait(1)

    # ---- work
    def working(self):
        while not self.stop.is_set():
            self.safely("work", self.work)
            self.stop.wait(TICK)

    def locked(self, what, fn):
        """fn(view) under the lock; None if another command has it. One that died with its laptop is
        taken over after a minute of waiting plus the lock's own patience."""
        api = self.api()
        patient = self.busy_since and time.time() - self.busy_since > 60
        try:
            with p.Lock(api, f"autoscale: {what}", wait=300 if patient else 0):
                self.busy_since = None
                view = p.View(api)
                if view.silent or p.damaged(view) or p.load_journal(api):
                    return None                                    # first the recovery
                return fn(api, view)
        except p.Fail as e:
            if e.http != 423:
                raise
            if not self.busy_since:
                log(f"{what}: waiting: {e}")
            self.busy_since = self.busy_since or time.time()

    def work(self):
        api, now = self.api(), time.time()
        trouble, self.trouble = self.trouble, None
        if trouble and not self.a.no_recover and now > self.retry[trouble]:
            t0 = time.time()
            if trouble == "urgent":
                self.event("recovery started")
            ok = p.recover(api)
            self.trouble = None                                    # what `watch` saw meanwhile is out of date
            if trouble == "urgent":
                self.event(f"recovery {'complete' if ok else 'not complete'} after {time.time() - t0:.0f} s")
            self.retry["urgent"] = 0 if ok else time.time() + 20
            self.retry["tidy"] = time.time() + BACKOFF
            return
        for app, rule in self.rules.items():
            if now > self.retry[app] and self.wanted(app, rule) not in (None, self.counts.get(app, (0,))[0]):
                return self.locked(f"scale {app}", lambda api, view: self.scale(api, view, app, rule))
        if now > self.retry["hosts"]:
            view = p.View(api, live=False)
            idle = [h for h, t in self.empty_since.items() if now - t > self.hold()]
            if len(view.usable()) < self.min_hosts or any(h in idle for h in p.empty_hosts(view, self.min_hosts)):
                return self.locked("hosts", self.hosts)

    def hold(self):
        return max(r["hold"] for r in self.rules.values())

    def wanted(self, app, rule):
        n, since = self.counts.get(app, (0, 0))
        if not n:
            return None                                            # not deployed, or scaled to 0 by hand
        now, m = time.time(), self.meters[app]
        return decide(n, rule, m.mean(WINDOW, now), m.peak(rule["hold"], now), now - since > rule["hold"])

    def scale(self, api, view, app, rule):
        cs = [c for c in view.app(app)["replicas"].values() if p.up(c)]
        n, want = len(cs), self.wanted(app, rule)
        if n != self.counts[app][0] or want in (None, n):
            return                                                 # it changed meanwhile: measure again
        rate = self.meters[app].mean(WINDOW, time.time())
        self.event(f"{app}: {n} -> {want} replicas at {'?' if rate is None else round(rate)} requests/s")
        if want < n:
            for c in p.to_drop(view, cs, n - want):
                p.retire(api, c)
                view.remove(c["name"])
            return
        spec = p.running_spec(view.app(app))
        failed = p.create_replicas(api, view, [(app, spec)] * (want - n), new_host=False)
        if any(isinstance(e, p.NoRoom) for _, _, e in failed):
            before = set(view.hosts)
            self.event(f"{app}: no room for {len(failed)} more: adding a container host")
            try:
                p.add_host(api, view, f"{app} needs room")
            except p.NoRoom as e:
                self.retry[app] = time.time() + BACKOFF
                return self.event(f"{app}: stays at {want - len(failed)} replicas: {e}")
            self.event(f"new container host {', '.join(sorted(set(view.hosts) - before))}")
            return                                                 # the next round decides with the rate of then
        for _, _, e in failed:
            self.retry[app] = time.time() + BACKOFF
            self.event(f"{app}: {e}")
        for c in list(view.app(app)["replicas"].values()):
            if failed and not p.up(c) or c["status"] in ("error", "stopped"):
                p.drop(api, c["name"])

    def hosts(self, api, view):
        now = time.time()
        if len(view.usable()) < self.min_hosts:
            self.event(f"{len(view.usable())} of at least {self.min_hosts} container hosts: adding one")
            try:
                p.add_host(api, view, "hosts: min")
            except p.NoRoom as e:
                self.retry["hosts"] = time.time() + 5 * BACKOFF
                self.event(str(e))
            return
        for h in p.empty_hosts(view, self.min_hosts):
            if now - self.empty_since.get(h, now) > self.hold():
                self.event(f"{h} is empty: removing it")
                api.wait(api.call("DELETE", f"/hosts/{h}"), limit=900)
                self.empty_since.pop(h, None)

    # ----
    def safely(self, what, fn):
        """an error of one round is written down; the loop goes on"""
        try:
            fn()
        except (p.Fail, OSError, KeyError, ValueError, StopIteration) as e:
            log(f"{what}: {type(e).__name__}: {e}")
            self.stop.wait(3)

    def run(self):
        for s in (signal.SIGINT, signal.SIGTERM):
            signal.signal(s, lambda *_: self.stop.set())
        log(("observing only: " if self.a.observe else "scaling ") + ", ".join(
            f"{app} {r['min']}-{r['max']} (up {r['up']}/s, down {r['down']:g}/s per replica, hold {r['hold']} s)"
            for app, r in self.rules.items()) + f"; at least {self.min_hosts} host(s); {self.a.csv}")
        jobs = [("watch", self.watching)] + ([] if self.a.observe else [("work", self.working)])
        threads = [threading.Thread(target=fn, name=name) for name, fn in jobs]
        for t in threads:
            t.start()
        end = threading.Timer(self.a.seconds, self.stop.set) if self.a.seconds else None
        if end:
            end.daemon = True
            end.start()
        try:
            self.sampling()
        finally:
            self.stop.set()
            self.look.set()
            for t in threads:
                t.join()                                           # a step in progress is finished, the lock given back
            log("stopped")
