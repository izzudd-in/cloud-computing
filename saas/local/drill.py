#!/usr/bin/env python3
"""Failure drills on this machine: several replicas behind nginx, real load, real failures.

    local/drill.py all            run every drill and write the output to evidence/saas/
    local/drill.py <name> ...     run some: replicas, rolling, pipeline, database, usage
    local/drill.py down           remove everything the drills created

It deploys with deploy.sh and the local stand-in for the PaaS CLI (local/paas.py).
"""

import http.client
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

SAAS = Path(__file__).resolve().parent.parent
EVIDENCE = SAAS.parent / "evidence" / "saas"
PAAS = SAAS / "local" / "paas.py"
DB = "notes-local-db"
NETWORK = "notes-local"
PORT = 8080
APP = "notes-local-saas"
REPLICAS = 3
ENV = {
    "PAAS_CLI": str(PAAS),
    "APP_URL": f"http://localhost:{PORT}",
    "DATABASE_URL": f"postgresql://postgres:drill@{DB}/notes",
    "SECRET_KEY": "local-drill-only-this-is-not-a-secret",
    "USAGE_TOKEN": "local-usage-token",
    "SMOKE_TIMEOUT": "20",
}

_log = None


def say(text=""):
    print(text, flush=True)
    if _log:
        _log.write(text + "\n")
        _log.flush()


def step(text):
    say(f"[{datetime.now():%H:%M:%S}] {text}")


def run(*command, show=True, check=True):
    if show:
        say("$ " + " ".join(str(part).replace(str(SAAS), "saas") for part in command))
    result = subprocess.run(
        [str(part) for part in command],
        env=os.environ | ENV,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    output = result.stdout.strip()
    if show and output:
        say("\n".join("    " + line for line in output.splitlines()))
    if check and result.returncode:
        raise SystemExit(f"Command failed with status {result.returncode}: {output}")
    return result.returncode if not check else output


def docker(*arguments, **options):
    return run("docker", *arguments, show=False, **options)


def deploy(*arguments, **options):
    return run(SAAS / "deploy.sh", *arguments, **options)


# --- Images: the committed version, a newer one, and a broken one ------------------------


def build_images():
    commit = run("git", "-C", SAAS, "rev-parse", "HEAD", show=False)
    versions = {"current": commit, "next": "f" * 40, "broken": "b" * 40}
    changes = {
        "next": "COPY 0002_drill.sql app/migrations/",
        "broken": "USER root\nRUN rm app/templates/login.html\nUSER notes",
    }
    docker("build", "-q", "--build-arg", f"GIT_SHA={commit}", "-t", f"notes:{commit}", SAAS)
    for name, change in changes.items():
        folder = Path(os.environ.get("TMPDIR", "/tmp")) / f"notes-drill-{uuid.uuid4().hex}"  # noqa: S108
        folder.mkdir()
        (folder / "0002_drill.sql").write_text("ALTER TABLE notes ADD COLUMN drill text;\n")
        (folder / "Dockerfile").write_text(
            f"FROM notes:{commit}\n{change}\nENV APP_VERSION={versions[name]}\n"
        )
        docker("build", "-q", "-t", f"notes:{versions[name]}", folder)
        for file in folder.iterdir():
            file.unlink()
        folder.rmdir()
    return versions


def fresh_start(versions):
    """An empty database and REPLICAS replicas of the committed version."""
    run(PAAS, "delete", "saas", show=False)
    docker("rm", "-fv", DB, check=False)
    docker("network", "create", NETWORK, check=False)
    start = ("run", "-d", "--name", DB, "--network", NETWORK, "--memory", "256m")
    docker(*start, "-e", "POSTGRES_PASSWORD=drill", "-e", "POSTGRES_DB=notes", "postgres:17-alpine")
    wait_for_database()
    deploy("setup", "saas", f"notes:{versions['current']}", REPLICAS)
    say()


def wait_for_database():
    while docker("exec", DB, "pg_isready", "-q", "-h", "127.0.0.1", check=False):
        time.sleep(0.2)


# --- A customer, and a steady light load -------------------------------------------------


class Customer:
    """One customer in one browser. It never retries, so every failed request is visible."""

    def __init__(self, workspace):
        self.workspace = workspace
        self.cookies = {}
        self.email = f"{uuid.uuid4().hex[:10]}@example.com"
        self.password = uuid.uuid4().hex
        self.csrf = self.token("/signup")
        fields = {"workspace": workspace, "email": self.email, "password": self.password}
        assert self.request("POST", "/signup", fields)[0] == 303
        self.csrf = self.token("/notes/new")

    def token(self, path):
        return re.search(r'name="csrf" value="(\w+)"', self.request("GET", path)[1])[1]

    def request(self, method, path, fields=None):
        connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=15)
        try:
            headers = {"Cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items())}
            body = None
            if method == "POST":
                body = urllib.parse.urlencode({"csrf": self.csrf} | (fields or {}))
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            text = response.read().decode()
            for header in response.headers.get_all("Set-Cookie") or []:
                name, _, value = header.split(";")[0].partition("=")
                self.cookies[name] = value
            return response.status, text
        finally:
            connection.close()


class Load:
    """Four workers for two customers: mostly reading, sometimes creating a note."""

    def __init__(self, pause=0.15):
        self.customers = [Customer("Alpha Bakery"), Customer("Beta Cycles")]
        self.pause = pause
        self.results = []  # (time, method, outcome, seconds)
        self.saved = []  # (customer, note id, title) the server confirmed
        self.stop = threading.Event()
        self.threads = [threading.Thread(target=self.work, args=(n,)) for n in range(4)]

    def __enter__(self):
        self.began = time.time()
        for thread in self.threads:
            thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        for thread in self.threads:
            thread.join()
        self.ended = time.time()

    def work(self, number):
        customer = self.customers[number % 2]
        while not self.stop.is_set():
            writing = random.random() < 0.25
            note, title = str(uuid.uuid4()), f"Note {uuid.uuid4().hex[:8]}"
            started = time.time()
            try:
                if writing:
                    outcome, _ = customer.request("POST", "/notes", {"id": note, "title": title})
                else:
                    outcome, _ = customer.request("GET", "/notes")
            except OSError as error:
                outcome = type(error).__name__
            method = "POST" if writing else "GET"
            self.results.append((started, method, outcome, time.time() - started))
            if writing and outcome == 303:
                self.saved.append((customer, note, title))
            time.sleep(self.pause)

    def failures(self):
        good = {("GET", 200), ("POST", 303)}
        return [row for row in self.results if (row[1], row[2]) not in good]

    def report(self):
        seconds = self.ended - self.began
        times = sorted(row[3] for row in self.results)
        say(f"Requests sent: {len(self.results)} in {seconds:.0f} s, without any retries")
        say(f"Failed requests: {len(self.failures())}")
        for (method, outcome), count in Counter(row[1:3] for row in self.failures()).items():
            say(f"    {count} x {method} -> {outcome}")
        if self.failures():
            moments = [row[0] for row in self.failures()]
            first, last = (datetime.fromtimestamp(m) for m in (min(moments), max(moments)))
            say(f"    first at {first:%H:%M:%S}, last at {last:%H:%M:%S}")
        middle, high = times[len(times) // 2], times[int(len(times) * 0.99)]
        say(f"Response time: median {middle * 1000:.0f} ms, 99th percentile {high * 1000:.0f} ms,")
        say(f"    slowest {times[-1] * 1000:.0f} ms")

    def check_data(self):
        """Every confirmed note is there, and only for its own customer."""
        lost = leaked = 0
        for customer, note, title in self.saved:
            other = self.customers[1 - self.customers.index(customer)]
            status, page = customer.request("GET", f"/notes/{note}")
            lost += status != 200 or title not in page
            leaked += other.request("GET", f"/notes/{note}")[0] != 404
        say(f"Notes confirmed as saved: {len(self.saved)}. Missing afterwards: {lost}")
        say(f"Notes visible to the other customer: {leaked}")
        say("Both customers are still logged in with the session from before the failure")
        assert not lost and not leaked


def replies_per_replica(since):
    """Replies per replica since a moment, read from nginx's log."""
    addresses = {}
    for number in range(1, REPLICAS + 1):
        form = "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}"
        address = docker("inspect", "-f", form, f"{APP}-{number}")
        addresses[f"{address}:8000"] = f"replica {number}"
    counts = Counter()
    for line in docker("exec", f"{APP}-router", "cat", "/var/log/nginx/replica.log").splitlines():
        moment, _, _, path, *upstream = line.split()
        if float(moment) >= since and path.startswith("/notes"):
            counts[addresses.get(upstream[-1], "other")] += 1
    return dict(sorted(counts.items()))


# --- The drills --------------------------------------------------------------------------


def drill_replicas(versions):
    """Three replicas share sessions and data. One is killed in use."""
    fresh_start(versions)
    with Load() as load:
        time.sleep(8)
        say(f"Replies per replica, same sessions on all: {replies_per_replica(load.began)}")
        step("docker kill (SIGKILL) replica 2")
        docker("kill", f"{APP}-2")
        time.sleep(15)
        step("the PaaS replaces the dead replica")
        deploy("scale", "saas", REPLICAS)
        healed = time.time()
        time.sleep(5)
        say(f"Replies per replica after that: {replies_per_replica(healed)}")
    say()
    load.report()
    load.check_data()


def drill_rolling(versions):
    """A rolling update to a version with a schema change, then a rollback, under load."""
    fresh_start(versions)
    with Load() as load:
        time.sleep(4)
        step("update to a newer version, which adds a column")
        deploy("deploy", "saas", f"notes:{versions['next']}")
        deploy("smoke", versions["next"])
        time.sleep(4)
        step("roll back; the old version now runs on the newer schema")
        deploy("deploy", "saas", f"notes:{versions['current']}")
        deploy("smoke", versions["current"])
        time.sleep(4)
    say()
    load.report()
    load.check_data()


def drill_pipeline(versions):
    """The pipeline's production steps, with a version whose login page is broken."""
    fresh_start(versions)
    say("Running setup a second time must change nothing:")
    deploy("setup", "saas", f"notes:{versions['current']}", REPLICAS)
    previous = deploy("version")
    step("deploy a version that answers /health but has no login page")
    deploy("deploy", "saas", f"notes:{versions['broken']}")
    status = deploy("smoke", versions["broken"], check=False)
    say(f"Smoke test exit status: {status}")
    assert status != 0
    step("the smoke test failed, so redeploy the previous tag")
    deploy("deploy", "saas", f"notes:{previous}")
    deploy("smoke", previous)


def drill_database(versions):
    """PostgreSQL stops for a minute, then becomes unreachable. No replica restarts."""
    fresh_start(versions)

    def started():
        form = "{{.Name}} started {{.State.StartedAt}} restarts {{.RestartCount}}"
        return [docker("inspect", "-f", form, f"{APP}-{n}") for n in range(1, REPLICAS + 1)]

    def status(path):
        command = ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", ENV["APP_URL"] + path]
        return subprocess.run(command, capture_output=True, text=True).stdout

    def recovery(load, since):
        time.sleep(10)
        good = [r for r in load.results if r[2] in (200, 303) and r[0] + r[3] >= since]
        bad = [r for r in load.failures() if r[0] >= since]
        first = min(r[0] + r[3] for r in good) - since
        last = max((r[0] + r[3] for r in bad), default=since) - since
        say(f"    first good reply after {first:.1f} s, last failed reply after {last:.1f} s")

    before = started()
    with Load() as load:
        time.sleep(4)
        step("docker stop PostgreSQL, for 60 seconds")
        docker("stop", DB)
        time.sleep(60)
        step(f"still down: /health {status('/health')}, /ready {status('/ready')}")
        docker("start", DB)
        wait_for_database()
        step("PostgreSQL accepts connections again")
        recovery(load, time.time())
        step(f"/health {status('/health')}, /ready {status('/ready')}")
        step("cut PostgreSQL off the network for 20 seconds, like a pulled cable")
        docker("network", "disconnect", NETWORK, DB)
        time.sleep(20)
        step(f"still cut off: /health {status('/health')}, /ready {status('/ready')}")
        docker("network", "connect", NETWORK, DB)
        step("connected again")
        recovery(load, time.time())
        step(f"/health {status('/health')}, /ready {status('/ready')}")
    say()
    load.report()
    load.check_data()
    say("Replicas before and after, to show that none restarted:")
    for line in before:
        say(f"    {line}")
    assert started() == before
    say("    (identical afterwards)")


def drill_usage(versions):
    """A known number of requests through the router, compared with the reported usage."""
    fresh_start(versions)
    expected = {"Alpha Bakery": 600, "Beta Cycles": 240}
    customers = [Customer(name) for name in expected]
    # Signing up reads one page with the new session; the rest is the known load.
    remaining = {c: expected[c.workspace] - 1 for c in customers}
    lock = threading.Lock()
    began = time.time()
    statuses = Counter()

    def work():
        while True:
            with lock:
                waiting = [c for c, left in remaining.items() if left]
                if not waiting:
                    return
                customer = random.choice(waiting)
                remaining[customer] -= 1
            status = customer.request("GET", "/notes")[0]
            with lock:
                statuses[status] += 1

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    say(f"Statuses: {dict(statuses)}, in {time.time() - began:.1f} s")
    say(f"Replies per replica: {replies_per_replica(began)}")
    say(f"Sent: {expected}, total {sum(expected.values())}")
    report = json.loads(run(SAAS / "scripts/usage.py"))
    counted = {row["workspace"]: row["requests"] for row in report["customers"]}
    say(f"Counted equals sent: {counted == expected}")
    assert counted == expected
    say()
    say("Memory of each container after this load:")
    names = [f"{APP}-{n}" for n in range(1, REPLICAS + 1)] + [DB, f"{APP}-router"]
    say(docker("stats", "--no-stream", "--format", "    {{.Name}}  {{.MemUsage}}", *names))


DRILLS = {
    name.removeprefix("drill_"): function
    for name, function in list(globals().items())
    if name.startswith("drill_")
}


def down():
    run(PAAS, "delete", "saas", show=False)
    run(PAAS, "delete", "saas-staging", show=False)
    docker("rm", "-fv", DB, check=False)
    docker("network", "rm", NETWORK, check=False)


def main():
    global _log
    names = sys.argv[1:]
    if names == ["down"]:
        return down()
    names = list(DRILLS) if names == ["all"] else names
    if not names or not set(names) <= set(DRILLS):
        sys.exit(__doc__)
    if run("git", "-C", SAAS, "status", "--porcelain", "--", SAAS, show=False):
        sys.exit("Commit your changes first: the evidence names the commit it was made with.")
    versions = build_images()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    try:
        for name in names:
            with open(EVIDENCE / f"local-{name}.txt", "w") as _log:
                say(f"Drill: {DRILLS[name].__doc__}")
                say(
                    f"Run by saas/local/drill.py on {datetime.now().astimezone():%d %B %Y %H:%M %Z}"
                )
                say(f"One laptop, local Docker, not the cluster. Commit {versions['current']}")
                say()
                DRILLS[name](versions)
                say()
                say("PASSED")
    finally:
        _log = None
        down()


if __name__ == "__main__":
    main()
