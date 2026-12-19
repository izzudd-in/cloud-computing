#!/usr/bin/env python3
"""Usage of the PaaS and the SaaS, as `command` metrics for the kit's vdc_meter.py.

    paas_meter.py app-hours         1 for each app that has a running replica          (gauge)
    paas_meter.py replica-hours     running replicas of each app                       (gauge)
    paas_meter.py requests          requests to each app since the last round          (amount)
    paas_meter.py customer-requests requests of each SaaS customer since the last round (amount)
    paas_meter.py customer-notes    notes each SaaS customer has stored                (gauge)

Prints "TENANT NAME VALUE" lines. vdc_meter.py runs it with VDC_API and VDC_TOKEN (its provider
login); provider/metering/README.md has the other settings.

Nothing is counted twice: every router and every customer has a running total, and only its growth
since the last round is printed. The totals of the last round are in PAAS_METER_STATE.
  * First round: what was counted before metering began is not charged.
  * A router made after metering began starts at 0, so all its requests count.
  * A total that went down started again from 0.
  * A router that can't be read keeps its last total; the difference comes with the next round.
  * Requests between the last round and the removal of a router are lost, never estimated.
  * `vdc_meter.py --check` saves nothing, so then the totals aren't moved either.
"""
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
TENANT = os.environ.get("PAAS_TENANT", "paas")
STATE = os.environ.get("PAAS_METER_STATE") or os.path.expanduser("~/.local/share/paas/meter.json")
SAAS = os.environ.get("SAAS_APP", "saas")
CONTAINERS = (os.environ.get("VDC_CONTAINERS") or "http://127.0.0.1:8091").rstrip("/")
if not CONTAINERS.endswith("/addon/containers"):           # the kit's own example takes it without the path
    CONTAINERS += "/addon/containers"


def get(url):
    r = urllib.request.Request(url, headers={"Authorization": "Bearer " + os.environ["VDC_TOKEN"]})
    with urllib.request.urlopen(r, timeout=60) as f:
        return json.load(f)


def stamp(text):
    d = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def checking():
    """is this a `vdc_meter.py --check` round?"""
    pid = os.getppid()
    for _ in range(4):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                args = f.read().split(b"\0")
            if any(a.endswith(b"vdc_meter.py") for a in args):
                return b"--check" in args
            with open(f"/proc/{pid}/stat") as f:
                pid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return False


class State:
    """the totals of the last round, for one round at a time"""
    def __enter__(self):
        os.makedirs(os.path.dirname(os.path.abspath(STATE)), exist_ok=True)
        self.lock = open(STATE + ".lock", "w")
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        try:
            with open(STATE) as f:
                self.data = json.load(f)                   # a damaged file is an error, not a new start
        except FileNotFoundError:
            self.data = {}
        return self

    def grown(self, kind, totals, born=None):
        """{key: growth since the last round}; totals: {key: total}; born: {key: when it began at 0}"""
        now, first = time.time(), kind not in self.data
        d = self.data.setdefault(kind, {"since": now, "last": {}})
        out = {}
        for key, total in totals.items():
            last = d["last"].get(key)
            if last is None:
                new = not first and (born is None or born.get(key, 0) >= d["since"])
                out[key] = total if new else 0
            else:
                out[key] = total - last if total >= last else total
            d["last"][key] = total
        return out

    def forget(self, kind, keep):
        d = self.data[kind]["last"]
        for k in [k for k in d if k not in keep]:
            del d[k]

    def __exit__(self, failed, *_):
        if not failed and not checking():
            with open(STATE + ".tmp", "w") as f:
                json.dump(self.data, f, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(STATE + ".tmp", STATE)
        self.lock.close()


# ---------------------------------------------------------------- the PaaS
def apps():
    """{app: {"replicas": [...], "routers": [...]}} of the PaaS tenant"""
    out = {}
    for c in get(f"{CONTAINERS}?tenant={TENANT}&state=true"):
        is_router = (c.get("env") or {}).get("PAAS_ROUTER")
        m = re.match(r"^(.+)-router(-2)?$" if is_router else r"^(.+)-(\d+)$", c["name"])
        if m and c["tenant"] == TENANT:
            out.setdefault(m.group(1), {"replicas": [], "routers": []})["routers" if is_router else "replicas"].append(c)
    return out


def campus(app, ports):
    """the app's campus URL"""
    for c in app["routers"] + app["replicas"]:
        for p in ports:
            if p["target"] == c["host"] and any(q.get("host_port") == p["port"] for q in c["ports"] or []):
                return f"http://{p['connect']}"
    return None


def reach(c, url, ports):
    """base URLs of a container's port: directly (from the hub laptop), else through the campus URL:
    that is the container itself, or a router that passes it on"""
    at = f"{c['address']}:{c['ports'][0]['host_port']}"
    front = campus({"routers": [c], "replicas": []}, ports)
    return [f"http://{at}"] + ([front or f"{url}/__paas/probe/{at}"] if url else [])


def requests_by_app():
    ports = get(os.environ["VDC_API"].rstrip("/") + "/provider/ports")
    totals, born, owner, known = {}, {}, {}, set()
    for name, a in apps().items():
        for r in a["routers"]:
            if r["status"] != "running":
                continue
            for base in reach(r, campus(a, ports), ports):
                try:
                    q = urllib.request.Request(base + "/__paas/requests", method="HEAD")
                    with urllib.request.urlopen(q, timeout=5) as f:
                        who, size = f.headers.get("X-Paas-Router"), int(f.headers["Content-Length"])
                except (OSError, TypeError, ValueError):
                    continue
                if who:
                    key = f"{name}/{who}"
                    totals[key], born[key], owner[key] = size // 2, stamp(r["created"]), name     # 2 bytes per request
                    break
            else:
                known.add(name)
                print(f"paas_meter: {r['name']} can't be read now", file=sys.stderr)
    with State() as st:
        grown = st.grown("requests", totals, born)
        # routers that are gone never come back; those of an app with an unreadable router may
        st.forget("requests", {k for k in st.data["requests"]["last"] if k in totals or k.split("/")[0] in known})
    out = dict.fromkeys(owner.values(), 0)
    for key, n in grown.items():
        out[owner[key]] += n
    return out


# ---------------------------------------------------------------- the SaaS
def customers():
    """the report of saas/scripts/usage.py: running totals per customer"""
    env = dict(os.environ)
    if not env.get("APP_URL"):
        a = apps().get(SAAS) or sys.exit(f"paas_meter: no app {SAAS}")
        ports = get(os.environ["VDC_API"].rstrip("/") + "/provider/ports")
        url = campus(a, ports)
        for c in a["routers"] + a["replicas"]:
            for base in reach(c, url, ports):
                try:
                    with urllib.request.urlopen(base + "/health", timeout=5):
                        env["APP_URL"] = base
                        break
                except (OSError, ValueError):
                    continue
            if env.get("APP_URL"):
                break
        else:
            sys.exit(f"paas_meter: {SAAS} doesn't answer")
    script = os.path.join(HERE, "../../saas/scripts/usage.py")
    r = subprocess.run([sys.executable, script], env=env, capture_output=True, text=True, timeout=60)
    if r.returncode:
        sys.exit(r.stderr.strip())
    return {c["customer_id"]: c for c in json.loads(r.stdout)["customers"]}


def label(c):
    """customers choose their workspace name: make it one word, and unique with a part of the ID"""
    word = re.sub(r"[^a-z0-9]+", "-", c["workspace"].lower()).strip("-")[:24] or "customer"
    return f"{word}-{c['customer_id'][:8]}"


def main():
    what = sys.argv[1] if len(sys.argv) == 2 else sys.exit(__doc__)
    if what in ("app-hours", "replica-hours"):
        n = {name: sum(c.get("state") == "running" for c in a["replicas"]) for name, a in apps().items()}
        out = {f"app:{k}": min(v, 1) if what == "app-hours" else v for k, v in n.items()}
    elif what == "requests":
        out = {f"app:{k}": v for k, v in requests_by_app().items()}
    elif what == "customer-requests":
        cs = customers()
        with State() as st:
            grown = st.grown("customers", {k: c["requests"] for k, c in cs.items()})
        out = {f"customer:{label(cs[k])}": v for k, v in grown.items()}
    elif what == "customer-notes":
        out = {f"customer:{label(c)}": c["notes"] for c in customers().values()}
    else:
        sys.exit(__doc__)
    for name, v in sorted(out.items()):
        if v:
            print(TENANT, name, v)


if __name__ == "__main__":
    try:
        main()
    except (urllib.error.URLError, OSError, KeyError) as e:
        sys.exit(f"paas_meter: {type(e).__name__}: {e}")
