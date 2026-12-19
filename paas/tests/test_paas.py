#!/usr/bin/env python3
"""End-to-end tests of paas.py on the simulated cluster (sim.py). Run them with tests/run.sh.

They use the real container service and portal of the course kit, real nginx routers and real
containers. Lines that start with "measured:" are the numbers for the evidence."""
import collections
import csv
import http.server
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PAAS = os.path.join(os.path.dirname(HERE), "paas.py")
ROOT = os.path.dirname(os.path.dirname(HERE))
KIT = os.environ.get("KIT", "")
OLD = "0632efa"                                  # the last version whose routers own their campus port
IMAGE = "paas-sim-app:1"
sys.path.insert(0, HERE)
import sim  # noqa: E402


class Load(threading.Thread):
    """steady requests to one URL, every one counted"""
    def __init__(self, url, rate=20):
        super().__init__(daemon=True)
        self.url, self.rate, self.results, self.go = url, rate, [], True
        self.start()

    def one(self, t):
        try:
            with urllib.request.urlopen(self.url, timeout=5) as r:
                r.read()
                k = r.status
        except urllib.error.HTTPError as e:
            k = e.code
        except OSError as e:
            k = type(e).__name__
        self.results.append((t, time.time(), k))

    def run(self):
        while self.go:
            threading.Thread(target=self.one, args=(time.time(),), daemon=True).start()
            time.sleep(1 / self.rate)

    def stop(self):
        self.go = False
        time.sleep(5.2)                          # the last ones time out after 5 s
        return self

    @property
    def failed(self):
        return [r for r in self.results if r[2] != 200]

    def __str__(self):
        return f"{len(self.results)} requests, {len(self.failed)} failed {dict(collections.Counter(r[2] for r in self.failed)) or ''}"


def sim_ready(url):
    """wait for the first answer: the first version's deploy returns before its router serves"""
    for _ in range(60):
        try:
            return urllib.request.urlopen(url, timeout=5).status == 200
        except OSError:
            time.sleep(0.5)


class SimCase(unittest.TestCase):
    args, env = [], {}

    def setUp(self):
        print(f"\n===== {self.id().split('.', 1)[1]}: {(self.shortDescription() or '')}", flush=True)
        self.tmp = tempfile.TemporaryDirectory()
        self.sim = subprocess.Popen([sys.executable, os.path.join(HERE, "sim.py"), "serve", "--kit", KIT, "--log", self.tmp.name,
                                     *self.args], stdout=subprocess.PIPE, text=True)
        line = self.sim.stdout.readline()
        self.assertTrue(line.startswith("ready:"), line)
        self.vars = dict(os.environ, PAAS_STATE=self.tmp.name + "/settings", PAAS_LOST_AFTER="20", **self.env)
        self.vars.update(x.split("=", 1) for x in line.split()[1:])

    def tearDown(self):
        self.sim.send_signal(signal.SIGTERM)
        self.sim.wait(90)
        self.sim.stdout.close()
        self.tmp.cleanup()

    def paas(self, *a, ok=0, cli=PAAS, **env):
        r = subprocess.run([sys.executable, cli, *a], env=dict(self.vars, **env), capture_output=True, text=True, timeout=600)
        print(f"$ paas {' '.join(a)}\n{(r.stdout + r.stderr).rstrip()}", flush=True)
        if ok is not None:
            self.assertEqual(r.returncode, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def control(self, what, **q):
        q = "&".join(f"{k}={v}" for k, v in q.items())
        return json.load(urllib.request.urlopen(f"http://127.0.0.1:18081/sim/{what}?{q}", timeout=120))

    def state(self):
        return self.control("state")

    def where(self, kind=r"(?<!-router)-\d+$"):
        """container -> (host, laptop) of those on nodes that are not cut off: the replicas, or another `kind`"""
        s = self.state()
        return {c: (v["name"], s["nodes"][v["node"]]["laptop"]) for v in s["vms"].values() for c in v["containers"]
                if re.search(kind, c) and s["nodes"][v["node"]]["down"] is None}

    def service_jobs(self):
        """how often the container service was asked to change something (the lock itself aside)"""
        login = urllib.request.Request(self.vars["VDC_API"] + "/auth/token", b"username=paasbot&password=sim-password")
        tok = json.load(urllib.request.urlopen(login))["access_token"]
        r = urllib.request.Request(self.vars["VDC_API"] + "/addon/containers/jobs", headers={"Authorization": "Bearer " + tok})
        return [j["id"] for j in json.load(urllib.request.urlopen(r)) if j["target"] != "paas-lock"]

    def url(self, app="web"):
        return self.paas("url", app).strip()


class Cli(SimCase):
    def test_commands(self):
        """every command as saas/deploy.sh and ci/pipeline.sh use it"""
        self.assertIn("kept for the first deploy", self.paas("env", "web", "VERSION=one"))
        out = self.paas("deploy", "web", IMAGE, "--replicas", "2")
        self.assertIn("web-1 healthy", out)
        self.assertIn("one", urllib.request.urlopen(self.url(), timeout=5).read().decode())
        self.assertIn("web: unchanged", self.paas("deploy", "web", IMAGE))
        self.assertIn("web: unchanged", self.paas("env", "web", "VERSION=one"))
        self.assertIn("replicas 2/2 running", self.paas("list"))
        self.assertIn("==> web-1 <==", self.paas("logs", "web"))
        self.assertIn("create web-3", self.paas("scale", "web", "3"))
        self.assertIn("unchanged", self.paas("scale", "web", "3"))
        self.assertIn("remove web-", self.paas("scale", "web", "1"))
        self.assertEqual(len(self.where()), 1)
        self.paas("deploy", "nosuch", "registry.invalid/nothing:1", ok=1)
        self.assertIn("removed 1 replica", self.paas("delete", "web"))
        self.paas("url", "web", ok=1)
        self.paas("delete", "nosuch")
        self.assertEqual(self.state()["ports"], {})

    def test_declarative(self):
        """plan, apply, drift; a second run changes nothing; the loop's replica count is left alone"""
        f = os.path.join(self.tmp.name, "paas.yaml")
        with open(f, "w") as h:
            h.write(f"hosts: {{min: 2}}\napps:\n  web: {{image: {IMAGE}, replicas: 2, env: {{VERSION: a}}}}\n"
                    "  back: {image: nginx:alpine, port: 80, health: /, mem: 64, internal: true}\n"
                    "scaling:\n  web: {min: 2, max: 4, up: 20}\n")
        self.assertIn("ok, 2 app(s)", self.paas("validate", "-f", f))
        self.paas("plan", "-f", f, "--exit-code", ok=2)
        self.paas("apply", "-f", f)
        jobs = self.service_jobs()
        self.assertIn("no changes", self.paas("apply", "-f", f))
        self.paas("plan", "-f", f, "--exit-code", ok=0)
        self.assertEqual(jobs, self.service_jobs(), "the second apply asked for nothing")
        self.assertEqual(len({lap for _, lap in self.where("^web-[0-9]+$").values()}), 2, "replicas on two laptops")
        self.assertEqual(len({lap for _, lap in self.where("router").values()}), 2, "routers on two laptops")
        self.paas("scale", "web", "3")
        self.paas("plan", "-f", f, "--exit-code", ok=0)
        self.paas("scale", "back", "0")
        self.assertIn("back: create back-1", self.paas("plan", "-f", f, "--exit-code", ok=2))

    def test_taking_turns(self):
        """two commands at the same time, and a command that was killed"""
        self.paas("deploy", "web", IMAGE)
        results = []
        ts = [threading.Thread(target=lambda n=n: results.append(self.paas("scale", "web", n, ok=None))) for n in ("3", "2")]
        for t in ts:
            t.start()
            time.sleep(0.5)
        for t in ts:
            t.join()
        self.assertTrue(any("waiting for 'scale web'" in r for r in results))
        self.assertEqual(len(self.where()), 2)


class FromCampus(SimCase):
    """a machine on campus: it reaches campus ports only, not the tenant's own addresses"""
    env = {"PAAS_DIRECT": "0"}

    def test_deploy_measure_and_recover(self):
        """deployment, request counter and recovery through the campus URL alone"""
        self.paas("hosts", "add")
        self.paas("hosts", "add")
        self.paas("deploy", "web", IMAGE, "--replicas", "2")
        url = self.url()
        load = Load(url)
        self.paas("env", "web", "VERSION=two", "START_DELAY=3")
        f = os.path.join(self.tmp.name, "paas.yaml")
        with open(f, "w") as h:
            h.write("scaling:\n  web: {min: 2}\napps: {}\n")
        self.paas("autoscale", "-f", f, "--csv", f + ".csv", "--observe", "--seconds", "12")
        load.stop()
        print(f"measured: update, from campus: {load}")
        self.assertEqual(len(load.failed), 0)
        with open(f + ".csv", newline="") as h:
            rates = [float(r["requests_per_second"]) for r in csv.DictReader(h) if r["requests_per_second"]]
        self.assertTrue(rates and 15 < max(rates) < 25, rates)
        active = next(v["target"] for v in self.state()["ports"].values())
        lap = next(lap for h, lap in self.where("router").values() if h == active)
        self.control("down", node="hv201,hv202" if lap == 2 else "hub,hv101,hv102")
        self.assertIn("doesn't answer: campus port", self.paas("recover"))
        self.assertEqual(self.url(), url)
        self.assertEqual(len(self.where()), 2)
        self.assertEqual(urllib.request.urlopen(url, timeout=5).status, 200)


class Rolling(SimCase):
    def test_no_failed_requests(self):
        """rolling updates under light load, with apps that need different times to start"""
        self.paas("hosts", "add")
        self.paas("hosts", "add")
        self.paas("deploy", "web", IMAGE, "--replicas", "2")
        self.assertEqual(len({h for h, _ in self.where().values()}), 2, "two container hosts")
        url, total, failed = self.url(), 0, 0
        for delay in ("2", "6.5", "0", "5"):
            load = Load(url)
            time.sleep(1)
            self.paas("env", "web", f"START_DELAY={delay}", f"VERSION=v{delay}")
            load.stop()
            print(f"measured: update of an app that needs {delay} s to start: {load}")
            self.assertEqual(len({h for h, _ in self.where().values()}), 2, "still two container hosts")
            total, failed = total + len(load.results), failed + len(load.failed)
        print(f"measured: all rolling updates: {failed} of {total} requests failed")
        self.assertEqual(failed, 0)

    def test_a_bad_version_is_stopped(self):
        """a version that never gets healthy: exit 1, and the old one keeps serving"""
        self.paas("deploy", "web", IMAGE, "--replicas", "2")
        load = Load(self.url(), 10)
        out = self.paas("env", "web", "BROKEN=1", ok=1)
        self.assertIn("did not answer /health within 3 min: update stopped", out)
        load.stop()
        print(f"measured: during the bad update: {load}")
        self.assertEqual(len(load.failed), 0)
        self.paas("env", "web", "BROKEN=")
        self.assertEqual(len(self.where()), 2)


class Recovery(SimCase):
    def ready(self):
        self.paas("hosts", "add")
        self.paas("hosts", "add")
        self.paas("deploy", "web", IMAGE, "--replicas", "2")
        self.paas("recover")
        return self.url()

    def put_router_on(self, laptop):
        """make the router on that laptop the one in use"""
        s = self.state()
        for c, (host, lap) in self.where("router").items():
            if lap == laptop:
                return c, host, s
        self.fail("no router there")

    def test_lost_laptop_with_replicas_and_router(self):
        """the laptop with the active router and a replica goes; a second run changes nothing"""
        url = self.ready()
        # the router prefers the hub's laptop: lose that side's network here, so the active router goes too
        lost = ["hub", "hv101", "hv102"]
        before = self.where("web")
        on = {c for c, (_, lap) in before.items() if lap == 1}
        self.assertTrue(any("router" in c for c in on) and any(re.search(r"\d$", c) for c in on), before)
        load = Load(url, 10)
        time.sleep(2)
        t0 = time.time()
        self.control("down", node=",".join(lost))
        out = self.paas("recover", PAAS_LOST_AFTER="45")
        self.assertIn("recovery complete", out)
        done = time.time() - t0
        jobs = self.service_jobs()
        self.assertIn("nothing to recover", self.paas("recover"))
        self.assertEqual(jobs, self.service_jobs(), "the second recovery asked for nothing")
        load.stop()
        back = max((r[1] for r in load.failed), default=t0) - t0
        print(f"measured: lost laptop: the last failed request ended {back:.0f} s after the pull; recovery finished after {done:.0f} s; {load}")
        after = self.where()
        self.assertEqual(len(after), 2)
        self.assertEqual({lap for _, lap in after.values()}, {2})
        self.assertEqual(self.url(), url, "the campus URL stays the same")
        self.assertLess(back, 60)

    def test_short_wifi_drop(self):
        """30 s without network is not a lost laptop: nothing is removed"""
        url = self.ready()
        before = sim.docker("ps", "-q", "--no-trunc", "--filter", "label=paas-sim=1").split()
        load = Load(url, 10)
        self.control("down", node="hv201,hv202")
        threading.Timer(30, lambda: self.control("up", node="hv201,hv202")).start()
        out = self.paas("recover", PAAS_LOST_AFTER="45")
        self.assertIn("answers again", out)
        load.stop()
        print(f"measured: 30 s Wi-Fi drop: {load}")
        self.assertEqual(sorted(before), sorted(sim.docker("ps", "-q", "--no-trunc", "--filter", "label=paas-sim=1").split()))

    def test_interrupted(self):
        """the recovery itself is killed half-way; the next one finishes it"""
        url = self.ready()
        self.control("down", node="hv201,hv202")
        p = subprocess.Popen([sys.executable, "-u", PAAS, "recover"], env=self.vars, stdout=subprocess.PIPE, text=True)
        for line in p.stdout:
            print("  |", line.rstrip())
            if "out of use" in line:
                p.kill()
                break
        p.wait()
        p.stdout.close()
        self.assertEqual(len(self.where()), 1, "killed before the replica was restored")
        out = self.paas("recover")
        self.assertIn("stopped half-way: taking over", out)
        self.assertIn("recovery complete", out)
        self.assertEqual(len(self.where()), 2)
        self.assertEqual(urllib.request.urlopen(url, timeout=5).status, 200)

    def test_apply_recovers_too(self):
        """`paas apply` after a lost laptop: the rerun of the IaC is also a recovery"""
        f = os.path.join(self.tmp.name, "paas.yaml")
        with open(f, "w") as h:
            h.write(f"hosts: {{min: 2}}\napps:\n  web: {{image: {IMAGE}, replicas: 2}}\n")
        self.paas("apply", "-f", f)
        url = self.url()
        self.control("down", node="hv201,hv202")
        self.paas("apply", "-f", f)
        self.assertEqual(len(self.where()), 2)
        self.assertEqual(self.url(), url)


class OneHostLeft(SimCase):
    args = ["--nodes", "hub,hv101,hv102,hv201"]

    def test_nothing_survives(self):
        """the only container host goes: a new one is created, the URL and the replica count stay"""
        self.paas("deploy", "web", IMAGE, "--replicas", "2")
        url, (lap,) = self.url(), {lap for _, lap in self.where().values()}
        t0 = time.time()
        self.control("down", node="hv201" if lap == 2 else "hub,hv101,hv102")
        self.assertIn("recovery complete", self.paas("recover", PAAS_LOST_AFTER="45"))
        print(f"measured: no host left: back after {time.time() - t0:.0f} s, of which a new (simulated, 5 s) host")
        self.assertEqual(self.url(), url)
        self.assertEqual(len(self.where()), 2)
        self.assertEqual(urllib.request.urlopen(url, timeout=5).status, 200)

    def test_returning_laptop(self):
        """the lost laptop comes back with its old VM: the old address was not given to a new host"""
        self.paas("deploy", "web", IMAGE, "--replicas", "2")
        old = next(v["ip"] for v in self.state()["vms"].values() if v["name"] == "ctr-paas-1")
        self.control("down", node="hv201")
        self.paas("recover")
        self.assertIn(old, self.state()["ips"])
        self.assertNotIn(old, [v["ip"] for v in self.state()["vms"].values()])
        self.control("up", node="hv201")
        self.paas("hosts", "release")
        self.assertEqual(self.state()["ips"], {})

    def test_vm_shut_off(self):
        """the laptop was restarted and the host's VM is shut off: it is started, nothing is replaced"""
        self.paas("deploy", "web", IMAGE, "--replicas", "2")
        self.control("poweroff", vm="ctr-paas-1")
        self.assertIn("starting it", self.paas("recover"))
        self.assertEqual(set(self.where()), {"web-1", "web-2"})
        self.assertEqual(urllib.request.urlopen(self.url(), timeout=5).status, 200)


class Autoscale(SimCase):
    RULES = "scaling:\n  web: {min: 2, max: 5, up: 10, down: 6, hold: 15}\nhosts: {min: 2}\n"

    def loop(self, *more):
        self.file, self.csv = os.path.join(self.tmp.name, "paas.yaml"), os.path.join(self.tmp.name, "scaling.csv")
        with open(self.file, "w") as h:
            h.write(f"apps:\n  web: {{image: {IMAGE}, replicas: 2, mem: 320}}\n{self.RULES}")
        self.paas("apply", "-f", self.file)
        p = subprocess.Popen([sys.executable, "-u", PAAS, "autoscale", "-f", self.file, "--csv", self.csv, *more], env=self.vars)

        self.process = p

    def tearDown(self):
        if getattr(self, "process", None):
            self.process.send_signal(signal.SIGTERM)
            self.process.wait(300)
        super().tearDown()

    def rows(self):
        with open(self.csv, newline="") as f:
            return list(csv.DictReader(f))

    def until(self, check, seconds, what):
        end = time.time() + seconds
        while time.time() < end:
            if os.path.exists(self.csv) and (r := self.rows()) and check(r[-1]):
                return r
            time.sleep(1)
        self.fail(f"not within {seconds} s: {what}")

    def test_up_and_down(self):
        """load: replicas and container hosts go up; no load: down again, empty hosts are removed"""
        self.loop()
        url = self.url()
        self.until(lambda r: r["replicas"] == "2" and r["hosts"] == "2", 60, "start")
        load = Load(url, 45)
        self.until(lambda r: r["replicas"] == "5" and r["hosts"] == "3", 150, "5 replicas on 3 hosts")
        time.sleep(10)
        load.stop()
        rows = self.until(lambda r: r["replicas"] == "2" and r["hosts"] == "2", 240, "back to 2 and 2")
        rates = [float(r["requests_per_second"]) for r in rows if r["requests_per_second"]]
        print(f"measured: load of about 45/s: {load}; highest rate at the router {max(rates):.0f}/s; "
              f"replicas {min(int(r['replicas']) for r in rows)}-{max(int(r['replicas']) for r in rows)}, "
              f"hosts {min(int(r['hosts']) for r in rows)}-{max(int(r['hosts']) for r in rows)}")
        ns = [int(r["replicas"]) for r in rows]
        top = ns.index(5)
        self.assertEqual(ns[:top], sorted(ns[:top]), "only up")
        self.assertEqual(ns[top:], sorted(ns[top:], reverse=True), "then only down")
        self.assertEqual(len(load.failed), 0)
        self.assertEqual(len({lap for _, lap in self.where().values()}), 2, "still on two laptops")
        self.assertIn("no changes", self.paas("plan", "-f", self.file), "apply and the loop agree")

    def test_laptop_lost_under_load(self):
        """the loop recovers by itself, while requests keep coming"""
        self.loop()
        url = self.url()
        self.until(lambda r: r["replicas"] == "2", 60, "start")
        active = next(v["target"] for v in self.state()["ports"].values())
        lap = next(lap for h, lap in self.where("router").values() if h == active)
        load = Load(url, 15)
        time.sleep(5)
        t0 = time.time()
        self.control("down", node="hv201,hv202" if lap == 2 else "hub,hv101,hv102")
        end = time.time() + 240
        while not (any("complete after" in r["event"] for r in self.rows()) and len(self.where()) >= 2):
            self.assertLess(time.time(), end, "no recovery")
            time.sleep(1)
        done = time.time() - t0
        load.stop()
        back = max((r[1] for r in load.failed), default=t0) - t0
        print(f"measured: lost laptop, only the loop running: last failed request {back:.0f} s after the pull; "
              f"all replicas back after {done:.0f} s; {load}")
        self.assertLess(back, 60)
        self.assertEqual(self.url(), url)

    def test_gives_way_to_a_deployment(self):
        """an update during load: the loop waits for it, nothing fails"""
        self.loop()
        url = self.url()
        load = Load(url, 15)
        self.paas("env", "web", "VERSION=two", "START_DELAY=3")
        self.until(lambda r: int(r["replicas"]) >= 2, 60, "replicas")
        time.sleep(20)
        load.stop()
        print(f"measured: deployment while the loop runs: {load}")
        self.assertEqual(len(load.failed), 0)
        self.assertIn("two", urllib.request.urlopen(url, timeout=5).read().decode())


class Metering(SimCase):
    def setUp(self):
        super().setUp()
        with open(os.path.join(ROOT, "provider/metering/metrics.json")) as f:
            cfg = dict(json.load(f), db=self.tmp.name + "/meter.db")
        self.config = self.tmp.name + "/metrics.json"
        with open(self.config, "w") as f:
            json.dump(cfg, f)
        self.customers = [["c1", "Alpha Bakery", 50], ["c2", "Beta", 7]]
        case = self

        class Usage(http.server.BaseHTTPRequestHandler):        # what the SaaS answers on /usage
            def log_message(self, *a):
                pass

            def do_GET(self):
                b = json.dumps({"customers": [dict(customer_id=i, workspace=w, requests=n, notes=3) for i, w, n in case.customers],
                                "total": {}}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b)
        web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Usage)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.addCleanup(web.shutdown)
        self.usage = f"http://127.0.0.1:{web.server_port}"

    def meter(self, *a):
        env = dict(self.vars, KIT=KIT, TEAM_REPO=ROOT, VDC_CONTAINERS="http://127.0.0.1:18082", VDC_METER_USER="meter",
                   VDC_METER_PASSWORD="sim-password", PAAS_METER_STATE=self.tmp.name + "/totals.json", USAGE_TOKEN="x",
                   APP_URL=self.usage)
        r = subprocess.run([sys.executable, os.path.join(KIT, "vdc-portal/vdc_meter.py"), "--config", self.config, *a],
                           env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        if a != ("--report",):
            print(f"$ vdc_meter.py {' '.join(a)}\n{r.stdout.rstrip()}", flush=True)
        self.assertNotIn("command exited", r.stdout)
        return r.stdout

    def send(self, url, n):
        for _ in range(n):
            urllib.request.urlopen(url, timeout=5).read()

    def test_totals_match_requests_sent(self):
        """the kit's own vdc_meter.py with our configuration, and a known number of requests"""
        self.paas("hosts", "add")
        self.paas("hosts", "add")
        self.paas("deploy", "web", IMAGE, "--replicas", "2")
        self.control("tunnel", vm="d1vm")
        url = self.url()
        self.send(url, 11)
        self.meter("--once")                                        # from here on
        self.send(url, 100)
        self.customers[0][2] += 5
        self.customers.append(["c3", "New", 4])
        self.meter("--check")
        check = self.meter("--check")                               # a look doesn't use anything up
        for name in ("vm-hours", "container-vcpu", "tunnel-hours", "app-hours", "app-requests", "customer-requests", "customer-notes"):
            self.assertIn(name, check)
        self.meter("--once")
        self.meter("--once")
        self.send(url, 40)
        self.meter("--once")
        self.paas("deploy", "web", IMAGE, "--health", "/health?2")  # other settings: both routers are replaced
        self.send(url, 60)
        self.meter("--once")
        lines = {(x["metric"], x["vm"]): x["quantity"] for x in json.loads(self.meter("--report"))["lines"]}
        print(f"measured: 100 + 40 + 60 requests sent through two generations of routers; metered: {lines['app-requests', 'app:web']:.0f}")
        self.assertEqual(lines["app-requests", "app:web"], 200)
        self.assertEqual(lines["customer-requests", "customer:alpha-bakery-c1"], 5)
        self.assertEqual(lines["customer-requests", "customer:new-c3"], 4)
        self.assertNotIn(("customer-requests", "customer:beta-c2"), lines)
        self.assertAlmostEqual(lines["app-hours", "app:web"], 5 * 5 / 60, 3)


class Upgrade(SimCase):
    def setUp(self):
        super().setUp()
        self.old = os.path.join(self.tmp.name, "old.py")
        r = subprocess.run(["git", "-C", ROOT, "show", f"{OLD}:paas/paas.py"], capture_output=True)
        if r.returncode:
            self.skipTest(f"commit {OLD} is not in this clone")
        with open(self.old, "wb") as f:
            f.write(r.stdout)

    def test_from_the_first_version(self):
        """apps deployed by the first version: the URL stays, the routers are replaced once"""
        self.paas("deploy", "other", IMAGE, cli=self.old)
        self.paas("deploy", "web", IMAGE, "--replicas", "2", cli=self.old)
        url = self.url()
        self.assertTrue(sim_ready(url), "the old router serves")
        load = Load(url, 10)
        time.sleep(2)
        t0 = time.time()
        self.paas("deploy", "web", IMAGE)
        time.sleep(3)
        load.stop()
        at = [r[0] - t0 for r in load.failed]
        print(f"measured: replacing a router of the first version: {load}; they were sent {min(at):.1f} to {max(at):.1f} s "
              "after the start of the deployment")
        self.assertEqual(self.url(), url)
        self.assertEqual(set(self.where(r"web-\d+$")), {"web-1", "web-2"}, "the replicas were not touched")
        self.assertIn("web: unchanged", self.paas("deploy", "web", IMAGE))

    def test_recover_the_first_version(self):
        """a laptop is lost before anything was upgraded"""
        self.paas("deploy", "web", IMAGE, "--replicas", "2", cli=self.old)
        url, lap = self.url(), next(iter(self.where().values()))[1]
        self.control("down", node="hv201,hv202" if lap == 2 else "hub,hv101,hv102")
        self.paas("recover")
        self.assertEqual(self.url(), url)
        self.assertEqual(urllib.request.urlopen(url, timeout=5).status, 200)


if __name__ == "__main__":
    unittest.main(verbosity=0)
