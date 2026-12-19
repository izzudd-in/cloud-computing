#!/usr/bin/env python3
"""paas: a small PaaS on top of the vdc-cluster container service.

Rule 2: it talks only to the cloud API and the container service, with the PaaS tenant's login.
It never touches a machine. Same code on any cluster: only the environment changes.

    VDC_API=http://<hub>:8080                       # portal: passes /auth and /addon on
    VDC_CONTAINERS=http://<hub>:8080/addon/containers   # optional: default VDC_API + /addon/containers
    VDC_USER=...  VDC_PASS=...                      # the PaaS tenant's login
    (or a file with those lines: --env-file FILE; never commit it)

Apps (the interface saas/deploy.sh uses):
    paas env APP KEY=VALUE ...         settings; works before the first deploy; KEY= removes;
                                       an unchanged value changes nothing
    paas deploy APP IMAGE              first deploy, or a rolling update to IMAGE
         [--port 8000] [--replicas N] [--health /health] [--mem 192] [--internal]
         [--git URL [--rev REF] [--runtime static|python] [--dir D] [--cmd CMD]]
    paas scale APP N                   N replicas; also replaces replicas that died
    paas list | logs APP [--tail 50] | url APP | delete APP

When a laptop is lost, and by request rate:
    paas recover [--dry-run]           find lost container hosts, restore everything on live ones;
                                       safe to repeat, a second run changes nothing
    paas hosts [add|prune|release]     the container hosts: list, add one, remove empty ones
    paas autoscale -f paas.yaml --csv FILE    the loop: scales by requests/s and recovers by itself

Declarative, the whole PaaS from a file (rule 3: rebuild from an empty tenant, rerun = no change):
    paas validate|plan|apply|urls -f paas.yaml [--rev APP=REF]   plan --exit-code: 2 if drift

How an app runs:
  * replicas APP-<number>, one spec (image, command, env, port), spread over container hosts and
    laptops; only reachable inside the tenant;
  * a router APP-router (nginx) behind the app's one campus URL, and a standby APP-router-2 on
    another laptop. They find the healthy replicas themselves (every 2 s, from the container service).
    The campus port belongs to `paas`, not to a router, so it moves to the standby with its number;
  * updates start the new replica, wait until it is healthy and the router uses it, and only then
    stop an old one; a replica that doesn't get healthy stops the update with exit status 1;
  * --internal: no router and no campus URL (e.g. a backing service).
Commands that change something take turns, from whichever machine they run (the container service
keeps the lock: a record named paas-lock). More in README.md.
Settings given with `env` are kept on this machine (PAAS_STATE, default ~/.local/share/paas),
so `env` works before `deploy`; the running replicas carry them too.
"""
import argparse
import hashlib
import json
import os
import re
import signal
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

NAME = re.compile(r"^[a-z](?:[a-z0-9-]{0,18}[a-z0-9])?$")
MAX_REPLICAS = 8
DEFAULTS = {"port": 8000, "health": "/health", "mem": 192}
ROUTER_IMAGE = "nginx:alpine"
ROUTER_MEM = 64
LOST_AFTER = int(os.environ.get("PAAS_LOST_AFTER", "45"))     # s a host must stay silent before it counts as lost
ROUTERS = int(os.environ.get("PAAS_ROUTERS", "2"))            # 2 = a standby on another laptop, when there is room
PRIORITY = os.environ.get("PAAS_PRIORITY", "saas").split(",")   # apps to restore first when room is short
HUB_LAPTOP = "1"                                              # host ID 1: the hub's laptop, which is never pulled
LOCK, JOURNAL, HOLD = "paas-lock", "paas-journal", "paas-hold-"

# --git runtimes: the container clones the repository when it starts.
CLONE = ('apk add --no-cache git >/dev/null && rm -rf /src && git clone -q "$PAAS_GIT" /src && cd /src'
         ' && { [ -z "$PAAS_REV" ] || git checkout -q "$PAAS_REV"; } && cd "./${PAAS_DIR:-.}"')
RUNTIMES = {
    "static": {"image": "nginx:alpine", "port": 80, "health": "/",
               "command": ["sh", "-c", CLONE + ' && rm -rf /usr/share/nginx/html/* && cp -r . /usr/share/nginx/html/'
                           ' && rm -rf /usr/share/nginx/html/.git && exec nginx -g "daemon off;"']},
    "python": {"image": "python:3.12-alpine", "port": 8000, "health": "/health",
               "command": ["sh", "-c", CLONE + ' && { [ ! -f requirements.txt ] || pip install -q --root-user-action ignore'
                           ' -r requirements.txt; } && exec sh -c "${PAAS_CMD:-python app.py}"']},
}

# The router: nginx plus a loop that asks the container service for the app's running replicas.
#   * a replica gets requests only after it answered its health path, and none after it missed two
#     checks; "running" says too little: the app may not listen yet, or its host may be gone;
#   * max_fails=0: those checks decide, not nginx. With nginx's own rule a replica that refused one
#     request while it started was skipped for 5 s, which left no upstream when the old one went;
#   * if the API doesn't answer, the router keeps what it has.
# /__paas/upstreams: what nginx uses now. /__paas/requests: its length is 2 bytes per app request,
# so HEAD gives an exact counter; X-Paas-Router says whose (a new router starts at 0).
ROUTER_SCRIPT = r'''
command -v njs >/dev/null || apk add --no-cache njs >/dev/null 2>&1 || { echo "router: no njs to read JSON with"; exit 1; }
mkdir -p /paas; touch /paas/count; chmod 755 /paas
conf=/etc/nginx/conf.d/default.conf
cat >/paas/pick.js <<'EOF'
const app = process.env.PAAS_APP, port = Number(process.env.PAAS_PORT), out = [];
JSON.parse(require('fs').readFileSync('/paas/list.json', 'utf8')).forEach(c => {
  if (c.status != 'running' || !c.name.startsWith(app + '-') || !/^[0-9]+$/.test(c.name.slice(app.length + 1))) return;
  c.ports.forEach(p => { if (p.port == port) out.push(c.address + ':' + p.host_port); });
});
console.log(out.sort().join(' '));
EOF
render() {
  { echo "log_format paas_count '.';"
    echo "upstream app {"
    if [ -n "$1" ]; then for s in $1; do echo "  server $s max_fails=0;"; done
    else echo "  server 127.0.0.1:9 down;"; fi
    echo "}"
    echo "server {"
    echo "  location = /__paas/upstreams { access_log off; default_type text/plain; return 200 '$1 '; }"
    cat <<'EOF'
  listen 80;
  location = /__paas/requests { access_log off; alias /paas/count; default_type text/plain; add_header X-Paas-Router $hostname; }
  location ~ ^/__paas/probe/(10\.[0-9]+\.20\.[0-9]+):(2[0-9][0-9][0-9][0-9])(/.*)$ {
    access_log off;
    proxy_pass http://$1:$2$3;
    proxy_connect_timeout 1s;
    proxy_read_timeout 5s;
  }
  location / {
    access_log /var/log/nginx/access.log;
    access_log /paas/count paas_count;
    proxy_pass http://app;
    proxy_connect_timeout 1s;
    proxy_read_timeout 20s;
    proxy_next_upstream error timeout http_502 http_503;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
  }
}
EOF
  } > "$conf.new" && mv "$conf.new" "$conf"
}
render ""
(
  cur= tok=
  while true; do
    [ -n "$tok" ] || tok=$(wget -qO- -T 5 --post-data "$PAAS_LOGIN" "$PAAS_API/auth/token" 2>/dev/null | sed -n 's/.*"access_token": *"\([^"]*\)".*/\1/p')
    if [ -n "$tok" ] && wget -qO /paas/list.json -T 5 --header "Authorization: Bearer $tok" "$PAAS_API/addon/containers" 2>/dev/null &&
       list=$(njs /paas/pick.js 2>/dev/null); then
      rm -f /paas/ok.*
      for s in $list; do (wget -q -T 2 -O /dev/null "http://$s$PAAS_HEALTH" 2>/dev/null && : >"/paas/ok.$s") & done
      wait
      next=
      for s in $list; do
        if [ -e "/paas/ok.$s" ]; then rm -f "/paas/miss.$s"; next="$next $s"; continue; fi
        case " $cur " in *" $s "*)
          if [ -e "/paas/miss.$s" ]; then echo "router: $s missed two health checks"; else : >"/paas/miss.$s"; next="$next $s"; fi ;;
        esac
      done
      next=$(echo ${next:-$list})                       # none answers: try them all rather than none
      if [ "$next" != "$cur" ]; then render "$next"; nginx -s reload 2>/dev/null; echo "router: upstreams: ${next:-none}"; cur=$next; fi
    else tok=; echo "router: no answer from $PAAS_API, keeping upstreams: ${cur:-none}"; fi
    sleep 2
  done
) &
exec nginx -g "daemon off;"
'''
ROUTER_VERSION = hashlib.sha1(ROUTER_SCRIPT.encode()).hexdigest()[:8]


class Fail(SystemExit):
    "a message for the user and exit status 1; `code` is the HTTP status, if there was one"
    def __init__(self, text, http=None):
        super().__init__(text)
        self.http = http


class Api:
    def __init__(self):
        if os.environ.get("VDC_API") and not os.environ.get("VDC_CONTAINERS"):     # the portal passes /addon on
            os.environ["VDC_CONTAINERS"] = os.environ["VDC_API"].rstrip("/") + "/addon/containers"
        for k in ("VDC_API", "VDC_CONTAINERS", "VDC_USER", "VDC_PASS"):
            if not os.environ.get(k):
                sys.exit(f"paas: set {k} (or use --env-file)")
        self.api = os.environ["VDC_API"].rstrip("/")
        self.ctr = os.environ["VDC_CONTAINERS"].rstrip("/")
        self.user, self.password = os.environ["VDC_USER"], os.environ["VDC_PASS"]
        self.form = urllib.parse.urlencode({"username": self.user, "password": self.password})
        self.login()
        self.lock = None                # the Lock this process holds
        # can this machine reach tenant addresses itself? Found out on first use; PAAS_DIRECT=0: don't try
        self.direct = False if os.environ.get("PAAS_DIRECT") == "0" else None
        self.laptops = None
        # what the routers (inside the tenant) use to reach the API: the campus URL. Tenants can't
        # reach the cluster's underlay, so on the hub laptop itself (VDC_API=127.0.0.1) we use
        # this machine's campus address instead.
        u = urllib.parse.urlparse(self.api)
        self.router_api = os.environ.get("PAAS_ROUTER_API") or (
            f"http://{campus_address()}:{u.port or 80}" if u.hostname in ("127.0.0.1", "localhost") else self.api)

    def login(self):
        tok = self._req("POST", self.api + "/auth/token", self.form.encode(), {"Content-Type": "application/x-www-form-urlencoded"})
        self.auth = {"Authorization": "Bearer " + tok["access_token"]}

    @staticmethod
    def _req(method, url, data=None, headers=None):
        for attempt in (1, 2, 3):
            req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
            try:
                with urllib.request.urlopen(req, timeout=90) as r:
                    body = r.read()
                    return json.loads(body) if body else {}
            except urllib.error.HTTPError as e:
                detail = e.read().decode(errors="replace")
                try:
                    detail = json.loads(detail).get("detail", detail)
                except ValueError:
                    pass
                if method == "GET" and e.code in (502, 503, 504) and attempt < 3:
                    time.sleep(2)
                    continue
                raise Fail(f"paas: {method} {urllib.parse.urlparse(url).path.split('/addon')[-1]}: {e.code} {detail}", e.code)
            except (urllib.error.URLError, OSError) as e:
                if method == "GET" and attempt < 3:              # reading again is harmless
                    time.sleep(2)
                    continue
                raise Fail(f"paas: can't reach {url}: {getattr(e, 'reason', e)}")

    def _auth(self, method, url, body):
        data = json.dumps(body).encode() if body is not None else None
        extra = {"Content-Type": "application/json"} if data else {}
        try:
            return self._req(method, url, data, dict(self.auth, **extra))
        except Fail as e:
            if e.http != 401:
                raise
            self.login()                                         # a token lasts 8 hours
            return self._req(method, url, data, dict(self.auth, **extra))

    def call(self, method, path="", body=None):
        """the container service"""
        return self._auth(method, self.ctr + path, body)

    def cloud(self, method, path, body=None):
        """the cloud API, as the tenant"""
        return self._auth(method, self.api + path, body)

    def wait(self, job, limit=450):
        jid = job["job"].split("/")[-1]
        end = time.time() + limit
        while time.time() < end:
            j = self.call("GET", "/jobs/" + jid)
            if j.get("state") in ("finished", "failed"):
                if j["state"] == "failed":
                    raise Fail(f"paas: job {jid} failed: {j.get('error')}")
                return j
            time.sleep(1)
        raise Fail(f"paas: job {jid} still running after {limit // 60} min")


def campus_address():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))          # no packet is sent: this only picks the outgoing address
        return s.getsockname()[0]
    finally:
        s.close()


# ---------------------------------------------------------------- local settings (env before deploy)
def state_dir():
    base = os.environ.get("PAAS_STATE") or os.path.expanduser("~/.local/share/paas")
    key = hashlib.sha1((os.environ.get("VDC_API", "") + "|" + os.environ.get("VDC_USER", "")).encode()).hexdigest()[:12]
    return os.path.join(base, key)


def load_state(app):
    try:
        with open(os.path.join(state_dir(), app + ".json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(app, st):
    d = state_dir()
    os.makedirs(d, mode=0o700, exist_ok=True)
    p = os.path.join(d, app + ".json")
    with open(p + ".tmp", "w") as f:
        os.fchmod(f.fileno(), 0o600)
        json.dump(st, f, indent=1, sort_keys=True)
    os.replace(p + ".tmp", p)


def drop_state(app):
    try:
        os.remove(os.path.join(state_dir(), app + ".json"))
    except OSError:
        pass


# ---------------------------------------------------------------- specs, replicas, routers
def make_spec(image=None, port=None, env=None, git=None, rev="", runtime="static", cmd=None, subdir="",
              health=None, mem=None, internal=False, iac=False):
    env = dict(env or {})
    command = []
    if git:
        rt = RUNTIMES.get(runtime) or sys.exit(f"paas: runtime must be one of {', '.join(RUNTIMES)}")
        image = image or rt["image"]
        port = port or rt["port"]
        health = health or rt["health"]
        command = rt["command"]
        env.update(PAAS_GIT=git, PAAS_REV=rev or "")
        if subdir:
            env["PAAS_DIR"] = subdir.strip("/")
        if cmd:
            env["PAAS_CMD"] = cmd
    if not image:
        sys.exit("paas: give an image (or --git URL)")
    if iac:
        env["PAAS_IAC"] = "1"
    return {"image": image, "command": command, "env": env, "port": int(port or DEFAULTS["port"]),
            "health": health or DEFAULTS["health"], "mem": int(mem or DEFAULTS["mem"]), "internal": bool(internal)}


def spec_of(c):
    """The comparable part of a running replica (health and internal aren't stored in it)."""
    return {"image": c["image"], "command": c.get("command") or [], "env": c.get("env") or {},
            "port": c["ports"][0]["port"] if c.get("ports") else None, "mem": c.get("mem_mb")}


def same(c, want):
    return spec_of(c) == {k: want[k] for k in ("image", "command", "env", "port", "mem")}


# ---------------------------------------------------------------- one command at a time
class Lock:
    """Keeps two `paas` commands from changing the tenant at once, from whichever machines they run.
    The lock is a container record: creating a name that exists is refused, so the container service
    decides who gets it. It asks for more memory than any host has, so it never runs and costs nothing.
    A holder that died (with its laptop, say) is recognised because no job of the tenant moves."""
    def __init__(self, api, what, wait=900, stale=200):
        self.api, self.what, self.max_wait, self.stale, self.token = api, what, wait, stale, uuid.uuid4().hex

    def __enter__(self):
        env = {"TOKEN": self.token, "WHAT": self.what, "WHO": f"{socket.gethostname()}:{os.getpid()}"}
        end, last, since, told = time.time() + self.max_wait, None, time.time(), False
        while True:
            try:
                record(self.api, LOCK, env)
                self.api.lock = self
                return self
            except Fail as e:
                if e.http != 409:
                    raise
            holder = self.holder()
            if not holder:
                continue
            jobs = [(j["id"], j["state"]) for j in self.api.call("GET", "/jobs")]
            now_ = (holder.get("TOKEN"), jobs)
            if now_ != last:
                last, since = now_, time.time()
            quiet = time.time() - since
            if quiet > self.stale and not any(s in ("queued", "started") for _, s in jobs):
                print(f"paas: '{holder.get('WHAT')}' ({holder.get('WHO')}) stopped half-way: taking over", flush=True)
                if self.holder().get("TOKEN") == holder.get("TOKEN"):
                    forget(self.api, LOCK)
                continue
            if time.time() > end:
                raise Fail(f"paas: busy: '{holder.get('WHAT')}' is running ({holder.get('WHO')})", 423)
            if not told:
                print(f"paas: waiting for '{holder.get('WHAT')}' ({holder.get('WHO')})", flush=True)
                told = True
            time.sleep(2)

    def holder(self):
        try:
            return self.api.call("GET", "/" + LOCK).get("env") or {}
        except Fail as e:
            if e.http == 404:
                return {}
            raise

    def check(self):
        if self.holder().get("TOKEN") != self.token:
            raise Fail(f"paas: {self.what}: another command took over (a recovery?): stopped, run it again")

    def __exit__(self, *exc):
        self.api.lock = None
        if self.holder().get("TOKEN") == self.token:
            forget(self.api, LOCK)


def record(api, name, env):
    """a container that is never started: only a name and some text, kept by the container service"""
    api.call("POST", "", {"name": name, "image": name, "mem_mb": 16384, "cpus": 0.1, "env": env})


def forget(api, name, tries=40):
    for _ in range(tries):
        try:
            api.call("DELETE", "/" + name)
        except Fail as e:
            if e.http == 404:
                return
            if e.http != 409:
                raise
        time.sleep(0.25)


def load_journal(api):
    """what an unfinished recovery still has to restore: {app: {"n", "want", "port"}}"""
    try:
        env = api.call("GET", "/" + JOURNAL).get("env") or {}
    except Fail as e:
        if e.http == 404:
            return {}
        raise
    return json.loads("".join(env[k] for k in sorted(env)) or "{}")


def save_journal(api, journal):
    if load_journal(api) != journal:
        text = json.dumps(journal)
        forget(api, JOURNAL)
        record(api, JOURNAL, {f"J{i:04d}": text[k:k + 4000] for i, k in enumerate(range(0, len(text), 4000))})


# ---------------------------------------------------------------- one look at the tenant
class View:
    """The tenant's containers, container hosts and campus ports. With live=True the hosts are asked
    too. `silent` = hosts that don't answer: no container on them reports a state, and the hub can't
    reach their VM either (the kit prints "unknown" then, or "shut off" for a stopped VM). One look
    doesn't tell a lost laptop from a slow one: see wait_for_silent()."""
    def __init__(self, api, live=True):
        self.api, self.silent, self.vm_state = api, set(), {}
        self.states = {}
        self.refresh(live)

    def refresh(self, live=False, again=True):
        api = self.api
        self.containers = api.call("GET", "?state=true" if live else "")
        self.load_hosts()
        self.ports = api.cloud("GET", "/tenant/ports")
        if live:
            self.states = {c["name"]: c.get("state") for c in self.containers}
            answering = {c["host"] for c in self.containers if c.get("state") not in (None, "unknown")}
            quiet = [h for h, x in self.hosts.items() if x["status"] == "ready" and h not in answering]
            self.vm_state = {v["name"]: v.get("state") for v in api.cloud("GET", "/tenant/vms?state=true")} if quiet else {}
            self.silent = {h for h in quiet if self.vm_state.get(h) != "running"}
            # no container answered but the VM runs: the host may have come back between the two questions
            if again and any(c["host"] in quiet and c["host"] not in self.silent for c in self.containers):
                time.sleep(3)
                return self.refresh(live, again=False)
        for c in self.containers:
            self.mark(c)
        self.build()
        return self

    def mark(self, c):
        c["silent"] = c["host"] in self.silent
        c.setdefault("state", self.states.get(c["name"]))

    def load_hosts(self):
        self.hosts = {h["name"]: h for h in self.api.call("GET", "/hosts")}
        self.silent &= set(self.hosts)               # once removed, the name can come back as a new host

    def add(self, c):
        self.states.pop(c["name"], None)             # an earlier container of this name is not this one
        self.mark(c)
        self.containers = [x for x in self.containers if x["name"] != c["name"]] + [c]
        self.build()

    def remove(self, name):
        self.containers = [x for x in self.containers if x["name"] != name]
        self.build()

    def build(self):
        self.apps = {}
        for c in self.containers:
            is_router = (c.get("env") or {}).get("PAAS_ROUTER")
            m = re.match(r"^(.+)-router(-2)?$" if is_router else r"^(.+)-(\d+)$", c["name"])
            if m and NAME.match(m.group(1)):
                a = self.apps.setdefault(m.group(1), {"replicas": {}, "routers": [], "router": None})
                if is_router:
                    a["routers"].append(c)
                else:
                    a["replicas"][int(m.group(2))] = c
        for app, a in self.apps.items():
            p = self.port(app)
            a["router"] = next((r for r in a["routers"] if p and serves(p, r)), None) or \
                next((r for r in a["routers"] if up(r)), None) or (a["routers"] or [None])[0]

    def app(self, app):
        return self.apps.get(app) or {"replicas": {}, "routers": [], "router": None}

    # ---- the app's campus port
    def port(self, app):
        a = self.app(app)
        return next((p for c in a["routers"] + list(a["replicas"].values()) for p in self.ports if serves(p, c)), None)

    def number(self, app):
        """the campus port to keep, also when its router is gone"""
        p = self.port(app)
        if p:
            return p["campus_port"]
        for r in self.app(app)["routers"]:
            n = r["ports"][0].get("campus_port") or r["env"].get("PAAS_CAMPUS_PORT")
            if n:
                return int(n)
        return None

    def url(self, app):
        p = self.port(app)
        if p:
            return f"http://{p['connect']}"
        return next((f"http://{q['connect']}" for r in self.app(app)["routers"] for q in r["ports"] if q.get("connect")), None)

    # ---- hosts
    def laptop(self, host):
        """The laptop a host runs on: its host ID, or the host's own name when unknown. A tenant's VM
        list hides the node, but the result of the tenant's own vm.create job names it."""
        if self.api.laptops is None or host not in self.api.laptops:
            found = dict(z.split("=", 1) for z in os.environ.get("PAAS_LAPTOPS", "").split(",") if "=" in z)
            try:
                for j in reversed(self.api.cloud("GET", "/tenant/jobs?limit=500")):       # oldest first: the newest wins
                    m = re.match(r"^(?:(hub)|hv(\d+)\d\d)$", str((j.get("result") or {}).get("node"))) \
                        if j.get("kind") == "vm.create" and isinstance(j.get("result"), dict) else None
                    if m:
                        found[j["target"]] = HUB_LAPTOP if m.group(1) else m.group(2)
            except Fail:
                pass
            self.api.laptops = dict({h: h for h in self.hosts}, **found)
        return self.api.laptops.get(host, host)

    def usable(self):
        return [h for n, h in sorted(self.hosts.items()) if h["status"] == "ready" and n not in self.silent]

    def choose(self, mem, peers, router=False):
        """the best host for one more container: a laptop, then a host, with the fewest of its peers"""
        on = [c["host"] for c in peers]
        fits = [h for h in self.usable() if h["free_mb"] >= mem]
        return min(fits, default=None, key=lambda h: (
            sum(self.laptop(x) == self.laptop(h["name"]) for x in on), on.count(h["name"]),
            router and self.laptop(h["name"]) != HUB_LAPTOP,              # a router is safest on the hub's laptop
            h["free_mb"], h["name"]))

    def service_pick(self, mem):
        """the host the container service would take: the fullest one it calls ready, dead or not"""
        return min((h for _, h in sorted(self.hosts.items()) if h["status"] == "ready" and h["free_mb"] >= mem),
                   key=lambda h: h["free_mb"])

    def weak_spots(self, without=None):
        """{laptop: MB} that could not be restored if that laptop were lost. The hub's laptop never is."""
        hosts = [h for h in self.usable() if h["name"] != without]
        out = {}
        for lap in {self.laptop(h["name"]) for h in hosts} - {HUB_LAPTOP}:
            free = sorted(h["free_mb"] for h in hosts if self.laptop(h["name"]) != lap)
            need = []
            for a in self.apps.values():
                gone = [c for c in list(a["replicas"].values()) if up(c) and self.laptop(c["host"]) == lap]
                routers = [r for r in a["routers"] if up(r)]
                if routers and all(self.laptop(r["host"]) == lap for r in routers):
                    gone.append(routers[0])
                need += [c["mem_mb"] for c in gone]
            short = 0
            for m in sorted(need, reverse=True):
                i = next((i for i, f in enumerate(free) if f >= m), None)
                if i is None:
                    short += m
                else:
                    free[i] -= m
                    free.sort()
            if short:
                out[lap] = short
        return out


def serves(port, c):
    return port["target"] == c["host"] and any(q.get("host_port") == port["port"] for q in c.get("ports") or [])


def dead(c):
    """stopped, failed or vanished. Not: on a host that doesn't answer right now"""
    if c.get("status") in ("error", "deleting"):
        return True
    return not c.get("silent") and c.get("state") not in (None, "running", "restarting")


def up(c):
    return not dead(c) and not c.get("silent")


def wait_for_silent(api, view, wait=None, since=None):
    """(lost, view): the silent hosts that stay silent for `wait` seconds. A host that answers even
    once in that time is not lost, so a short Wi-Fi drop costs nothing. A VM that is only shut off
    (its laptop was restarted) is started again and gets a little longer."""
    wait, since = LOST_AFTER if wait is None else wait, since or time.time()
    lost = set(view.silent)
    for h in [h for h in lost if view.vm_state.get(h) == "shut off"]:
        print(f"{h}: its VM is shut off: starting it", flush=True)
        try:
            api.cloud("POST", f"/tenant/vms/{h}/start")
            wait = max(wait, 120)
        except Fail as e:
            print(f"  {e}", flush=True)
    while lost and time.time() - since < wait:
        time.sleep(min(5, max(0.5, wait - (time.time() - since))))
        view.refresh(live=True)
        for h in lost - view.silent:
            print(f"{h} answers again", flush=True)
        lost &= view.silent
    return lost, view


# ---------------------------------------------------------------- talking to the app's containers
def fetch(api, c, path, url=None, method="GET", timeout=3, front=False):
    """(status, headers, text) from a container's port: directly (works from the hub laptop, which
    routes to tenant subnets) or through the app's campus URL: front=True if that is this container,
    else by the router's probe path. None = no answer"""
    at = f"{c['address']}:{c['ports'][0]['host_port']}"
    ways = [f"http://{at}{path}"] if api.direct is not False else []
    if url:
        ways.append(f"{url}{path}" if front else f"{url}/__paas/probe/{at}{path}")
    unreachable = False
    for u in ways:
        here = not u.startswith(url or "-")
        try:
            with urllib.request.urlopen(urllib.request.Request(u, method=method), timeout=timeout) as r:
                body = r.read().decode(errors="replace")
                if here:
                    api.direct = True
                elif unreachable and api.direct is None:
                    api.direct = False
                return r.status, r.headers, body
        except urllib.error.HTTPError as e:
            if here:
                return e.code, e.headers, ""
        except (urllib.error.URLError, OSError, ValueError) as e:
            unreachable = here and not isinstance(getattr(e, "reason", e), ConnectionRefusedError)
    return None


def until(check, timeout, every=1.0):
    end = time.time() + timeout
    while True:
        if check():
            return True
        if time.time() > end:
            return False
        time.sleep(every)


def healthy(api, view, app, c, want, timeout=180):
    def answers():
        r = fetch(api, c, want["health"], view.url(app))
        return r and r[0] == 200
    return until(answers, timeout)


def routed(api, view, app, c, timeout=40):
    """wait until the app's router sends requests to this replica"""
    r = view.app(app)["router"]
    at = f"{c['address']}:{c['ports'][0]['host_port']}"

    def listed():
        got = fetch(api, r, "/__paas/upstreams", view.url(app), front=True)
        return got and at in got[2].split()
    return not r or until(listed, timeout, 0.5)


# ---------------------------------------------------------------- creating and removing containers
def start(api, body):
    """ask for a container; returns as soon as the service has chosen its host: (job, container)"""
    if api.lock:
        api.lock.check()
    job = api.call("POST", "", body)
    while True:
        c = api.call("GET", "/" + body["name"])
        if c["host"]:
            return job, c
        if c["status"] != "creating":
            api.wait(job)                          # raises with the job's error
        time.sleep(0.2)


def drop(api, name):
    """remove a container and its record; on a lost host the record goes after the 10 s SSH timeout"""
    if api.lock:
        api.lock.check()
    try:
        api.wait(api.call("DELETE", "/" + name))
    except Fail as e:
        if e.http != 404:
            raise


def together(fn, items):
    """fn(item) for all at once -> the errors"""
    errors = []

    def one(x):
        try:
            fn(x)
        except (Fail, OSError, KeyError) as e:
            errors.append(str(e))
    ts = [threading.Thread(target=one, args=(x,)) for x in items]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return errors


def retire(api, c):
    """stop it first (SIGTERM, then 10 s): it finishes its requests, new ones go to the others"""
    if up(c):
        if api.lock:
            api.lock.check()
        try:
            api.call("POST", f"/{c['name']}/stop")
        except Fail:
            pass
    drop(api, c["name"])


class NoRoom(Fail):
    pass


def place(api, view, body, peers, router=False, new_host=True):
    """Create a container on the host we want -> (job, container). The service has no option for that:
    it takes the fullest host with enough memory. So the hosts it would prefer are filled up for a
    moment with a sleeping container each, until the one we want is the service's own choice."""
    mem = body["mem_mb"]
    target = view.choose(mem, peers, router)
    if not target:
        if not new_host:
            raise NoRoom(f"paas: no container host has {mem} MB free for {body['name']}")
        add_host(api, view, f"no container host has {mem} MB free for {body['name']}")
        target = view.choose(mem, peers, router)
        if not target:
            raise NoRoom(f"paas: no container host has {mem} MB free for {body['name']}")
    holds = []
    try:
        for k in range(12):
            pick = view.service_pick(mem)
            if pick["name"] == target["name"]:
                break
            name = HOLD + "abcdefghijkl"[k]
            holds.append(name)
            start(api, {"name": name, "image": ROUTER_IMAGE, "command": ["sleep", "900"], "cpus": 0.1, "mem_mb": pick["free_mb"]})
            view.load_hosts()
        job, c = start(api, body)
    finally:
        together(lambda n: remove_hold(api, n), holds)
        view.load_hosts()
    view.add(c)
    return job, c


def remove_hold(api, name):
    until(lambda: api.call("GET", "/" + name)["status"] != "creating", 120, 0.5)
    drop(api, name)


def add_host(api, view, why):
    limit = api.call("GET", "/config")["max_hosts"]
    if len(view.hosts) >= limit:
        raise NoRoom(f"paas: {why}, and the tenant has all {limit} container hosts it may have (--max-hosts)")
    print(f"{why}: creating a container host (takes minutes)", flush=True)
    before = set(view.hosts)
    try:
        api.wait(api.call("POST", "/hosts"), limit=1600)
    except Fail as e:
        view.load_hosts()
        for h in set(view.hosts) - before:
            if view.hosts[h]["status"] == "error":
                api.call("DELETE", f"/hosts/{h}")
        raise NoRoom(f"paas: could not create a container host: {e}")
    view.load_hosts()
    view.silent -= set(view.hosts) - before
    api.laptops = None
    print("  " + ", ".join(f"{h} is ready (laptop {view.laptop(h)})" for h in sorted(set(view.hosts) - before)), flush=True)


def replica_body(app, i, want):
    body = {"name": f"{app}-{i}", "image": want["image"], "env": want["env"], "ports": [want["port"]],
            "expose": "internal", "mem_mb": want["mem"]}
    if want["command"]:
        body["command"] = want["command"]
    return body


def create_replicas(api, view, items, new_host=True):
    """Start one replica for each (app, want) at the same time, spread out, and wait until each is
    healthy and gets requests -> [(app, want, error)] of those that did not make it"""
    started, failed = [], []
    for app, want in items:
        have = view.app(app)["replicas"]
        i = next(i for i in range(1, 100) if i not in have)
        try:
            job, c = place(api, view, replica_body(app, i, want), [x for x in have.values() if up(x) and same(x, want)],
                           new_host=new_host)
            started.append((app, want, job, c))
        except Fail as e:
            failed.append((app, want, e))
    for app, want, job, c in started:
        try:
            api.wait(job, limit=900)
            c = api.call("GET", "/" + c["name"])
            view.add(c)
            if not healthy(api, view, app, c, want):
                try:
                    api.call("POST", f"/{c['name']}/stop")      # kept for `paas logs`; the next update removes it
                except Fail:
                    pass
                raise Fail(f"paas: {c['name']} did not answer {want['health']} within 3 min: update stopped (paas logs {app})")
            routed(api, view, app, c)
            print(f"  {c['name']} healthy", flush=True)
        except Fail as e:
            failed.append((app, want, e))
    return failed


# ---------------------------------------------------------------- what to change
def to_drop(view, cs, k):
    """k of these replicas to remove, keeping the rest on as many laptops and hosts as possible; on
    a tie from the host with the least on it, so that hosts become empty"""
    rest, out = list(cs), []
    for _ in range(max(0, k)):
        def left(c):
            others = [x["host"] for x in rest if x is not c]
            return (len({view.laptop(h) for h in others}), len(set(others)),
                    -sum(x["mem_mb"] for x in view.containers if x["host"] == c["host"]), c["name"])
        worst = max(rest, key=left)
        rest.remove(worst)
        out.append(worst)
    return out


def index(c):
    return int(c["name"].rsplit("-", 1)[1])


def diff(view, app, want, n):
    """[(op, number)]: + create, ~ replace, - remove. Any n replicas will do, whatever their numbers."""
    have = view.app(app)["replicas"]
    good = [i for i in sorted(have) if same(have[i], want) and up(have[i])]
    bad = [i for i in sorted(have) if i not in good]
    extra = [index(c) for c in to_drop(view, [have[i] for i in good], len(good) - n)]
    need = max(0, n - len(good))
    new = [i for i in range(1, 100) if i not in have][:max(0, need - len(bad))]
    return [("~", i) for i in bad[:need]] + [("+", i) for i in new] + [("-", i) for i in bad[need:] + extra]


WORD = {"+": "create", "~": "replace", "-": "remove"}


def describe(app, steps):
    return "; ".join(f"create {app}-router" if op == "r" else f"{WORD[op]} {app}-{i}" for op, i in steps)


# ---------------------------------------------------------------- routers and the campus port
def router_env(api, app, want, number=None):
    e = {"PAAS_ROUTER": "1", "PAAS_APP": app, "PAAS_PORT": str(want["port"]), "PAAS_HEALTH": want["health"],
         "PAAS_API": api.router_api, "PAAS_LOGIN": api.form, "PAAS_V": ROUTER_VERSION}
    return dict(e, PAAS_CAMPUS_PORT=str(number)) if number else e


def router_ok(api, r, want, level="full"):
    """level: alive = it runs; version = and it is today's router; full = and all its settings match"""
    e = r.get("env") or {}
    keys = {"alive": (), "version": ("PAAS_V", "PAAS_PORT")}.get(level)
    expect = router_env(api, "", want)
    return up(r) and all(e.get(k) == v for k, v in expect.items() if k != "PAAS_APP" and (keys is None or k in keys))


def point(api, view, app, c, number):
    """the app's campus port -> this container, keeping the port's number"""
    cur = next((p for p in view.ports if p["campus_port"] == number), None)
    if cur and serves(cur, c):
        return
    if api.lock:
        api.lock.check()
    body = {"target": c["host"], "port": c["ports"][0]["host_port"]}
    if number:
        body["campus_port"] = number
    for attempt in range(5):
        try:
            if number and (cur or attempt):
                try:
                    api.cloud("DELETE", f"/tenant/ports/{number}")
                except Fail as e:
                    if e.http != 404:
                        raise
            api.cloud("POST", "/tenant/ports", body)
            break
        except Fail:
            if attempt == 4:
                raise
            time.sleep(1)
    view.ports = api.cloud("GET", "/tenant/ports")
    view.build()


def new_router(api, view, app, want, number, new_host=True):
    """start a router and wait until it answers"""
    names = [r["name"] for r in view.app(app)["routers"]]
    name = next(n for n in (f"{app}-router", f"{app}-router-2") if n not in names)
    job, c = place(api, view, {"name": name, "image": ROUTER_IMAGE, "command": ["sh", "-c", ROUTER_SCRIPT],
                               "env": router_env(api, app, want, number), "ports": [80], "expose": "internal", "mem_mb": ROUTER_MEM},
                   [r for r in view.app(app)["routers"] if up(r)], router=True, new_host=new_host)
    api.wait(job)
    c = api.call("GET", "/" + name)
    view.add(c)
    url, serving = view.url(app), [x for x in view.app(app)["replicas"].values() if up(x)]

    def ready():
        got = fetch(api, c, "/__paas/upstreams", url)
        return got and got[0] == 200 and (got[2].strip() or not serving)
    if api.direct or url:
        if not until(ready, 40):
            print(f"  {name} started, but does not list its replicas yet", flush=True)
    else:
        time.sleep(5)                              # reachable only through the campus port it doesn't have yet
    return c


def ensure_router(api, view, app, want, number=None, level="full"):
    """one good router with the campus port on it. An outdated one is replaced after the new one runs."""
    a = view.app(app)
    number = number or view.number(app)
    if want["internal"]:
        for r in a["routers"]:
            drop(api, r["name"])
            view.remove(r["name"])
        p = next((p for p in view.ports if p["campus_port"] == number), None)
        if p:
            api.cloud("DELETE", f"/tenant/ports/{number}")
        return
    good = [r for r in a["routers"] if router_ok(api, r, want, level)]
    bad = [r for r in a["routers"] if r not in good]
    active = a["router"] if a["router"] in good else (good or [None])[0]
    if not active:
        print(f"{app}: {'replace' if bad else 'create'} {app}-router", flush=True)
        if len(bad) == 2:                          # both names are taken: free the one without the campus port
            spare = next(r for r in bad if r is not a["router"])
            drop(api, spare["name"])
            view.remove(spare["name"])
            bad.remove(spare)
        active = new_router(api, view, app, want, number)
    for r in [r for r in bad if r["ports"][0].get("campus_port")]:
        drop(api, r["name"])                       # an older router owns its port: it has to go first
        view.remove(r["name"])
        bad.remove(r)
        view.ports = api.cloud("GET", "/tenant/ports")
    point(api, view, app, active, number)
    for r in bad:
        drop(api, r["name"])
        view.remove(r["name"])


def can_have_standby(view, app):
    """the host a standby router would go to: on another laptop than the one in use, if there is room"""
    a = view.app(app)
    live = [r for r in a["routers"] if up(r)]
    if ROUTERS < 2 or len(live) != 1 or len(a["routers"]) != 1:
        return None
    h = view.choose(ROUTER_MEM, live, router=True)
    return h if h and view.laptop(h["name"]) != view.laptop(live[0]["host"]) else None


def ensure_standby(api, view, app, want):
    if want["internal"] or not can_have_standby(view, app):
        return False
    r = new_router(api, view, app, want, view.number(app), new_host=False)
    print(f"  {r['name']}: standby on {r['host']} (laptop {view.laptop(r['host'])})", flush=True)
    return True


# ---------------------------------------------------------------- making an app what it should be
def run_steps(api, view, app, want, steps):
    new = [(app, want) for op, _ in steps if op == "+"]
    for _, _, e in create_replicas(api, view, new):
        raise e
    for op, i in steps:
        c = view.app(app)["replicas"].get(i)
        if op == "-":
            retire(api, c)
            view.remove(c["name"])
        elif op == "~":
            serving = sum(up(x) for x in view.app(app)["replicas"].values())
            # new before old, if there is room; without room and with other replicas, old before new
            first = not up(c) or (serving > 1 and not view.choose(want["mem"], []))
            if first:
                retire(api, c)
                view.remove(c["name"])
                view.load_hosts()
            for _, _, e in create_replicas(api, view, [(app, want)]):
                raise e
            if not first:
                retire(api, c)
                view.remove(c["name"])
                view.load_hosts()


def converge(api, view, app, want, n, level="full"):
    ensure_router(api, view, app, want, level=level)
    steps = diff(view, app, want, n)
    if steps:
        print(f"{app}: {describe(app, steps)}", flush=True)
    run_steps(api, view, app, want, steps)
    ensure_standby(api, view, app, want)
    return steps


def settled(api):
    """a fresh view to change things from: leftovers of an interrupted command removed, and after a
    recovery if one is needed (a half-finished one, or a host that stays silent)"""
    t0 = time.time()
    view = View(api)
    holds = [c["name"] for c in view.containers if c["name"].startswith(HOLD)]
    if holds:
        together(lambda n: remove_hold(api, n), holds)
        view.refresh(live=True)
    if view.silent or load_journal(api):
        if view.silent:
            print(f"not answering: {', '.join(sorted(view.silent))}: waiting up to {LOST_AFTER} s", flush=True)
        lost, view = wait_for_silent(api, view, since=t0)
        if restore(api, view, lost):
            raise Fail("paas: the recovery is not complete: see above, then run `paas recover`")
        view.refresh(live=True)
    return view


# ---------------------------------------------------------------- recovery
def running_spec(a, router=None):
    """What an app runs, read from its containers alone (no settings of this machine): the newest
    live replica counts, else the newest"""
    c = max(a["replicas"].values(), key=lambda c: (up(c), c["status"] == "running", c["created"]))
    e = ((router or a["router"] or {}).get("env")) or {}
    port = c["ports"][0]["port"]
    return {"image": c["image"], "command": c.get("command") or [], "env": dict(c.get("env") or {}), "port": port,
            "mem": c["mem_mb"], "health": e.get("PAAS_HEALTH") or ("/" if port == 80 else DEFAULTS["health"]),
            "internal": not a["routers"]}


def damaged(view):
    """apps with something to restore"""
    return [app for app, a in view.apps.items() if a["replicas"] and (
        any(not up(c) and c["status"] != "stopped" for c in a["replicas"].values()) or (a["routers"] and not any(map(up, a["routers"]))))]


def one_sided(view, app):
    """all replicas on one laptop although another one has room"""
    cs = [c for c in view.app(app)["replicas"].values() if up(c)]
    if len(cs) < 2 or len({view.laptop(c["host"]) for c in cs}) > 1:
        return False
    h = view.choose(cs[0]["mem_mb"], cs)
    return bool(h) and view.laptop(h["name"]) != view.laptop(cs[0]["host"])


def first_things_first(apps):
    return sorted(apps, key=lambda a: (PRIORITY.index(a) if a in PRIORITY else len(PRIORITY), a))


def quick_failover(api, view, say=print):
    """The same, seconds after a laptop is gone: asking the hosts takes 15 to 30 s then, but a router
    that misses two checks can be seen right away. Needs a view without live=True only."""
    quiet = {}

    def ask(app):
        a = view.app(app)
        if view.port(app) and len(a["routers"]) > 1:
            quiet[app] = not any(fetch(api, a["router"], "/__paas/upstreams", view.url(app), timeout=2, front=True) for _ in range(2))
    together(ask, list(view.apps))
    for app in first_things_first([a for a in quiet if quiet[a]]):
        a, p = view.app(app), view.port(app)
        c = next((r for r in a["routers"] if r["host"] not in (None, a["router"]["host"]) and up(r)), None)
        if c:
            gone = a["router"]["name"]
            point(api, view, app, c, p["campus_port"])
            say(f"{app}: {gone} doesn't answer: campus port {p['campus_port']} now goes to {c['name']} on {c['host']}")


def failover(api, view, say=print):
    """Move campus ports away from silent hosts right away, to a live router or else straight to a
    live replica. Only the port moves, so it does no harm if the host comes back."""
    for app in first_things_first(view.apps):
        a, p = view.app(app), view.port(app)
        if not p or p["target"] not in view.silent:
            continue
        c = next((c for c in a["routers"] + list(a["replicas"].values()) if up(c)), None)
        if c:
            point(api, view, app, c, p["campus_port"])
            say(f"{app}: campus port {p['campus_port']} now goes to {c['name']} on {c['host']}")


def restore(api, view, lost):
    """Everything that ran on lost hosts, again on live ones. Each step that fails is reported and the
    rest goes on; what is still missing stays in the journal, so running it again finishes the job.
    -> the errors"""
    t0, errors = time.time(), []

    def say(text):
        print(f"[{time.time() - t0:4.0f} s] {text}", flush=True)
    # 1. write down what must come back, before anything is removed
    journal = load_journal(api)
    for app in damaged(view):
        a = view.app(app)
        n = sum(c["status"] == "running" for c in a["replicas"].values())
        old = journal.get(app, {})
        journal[app] = {"n": max(n, old.get("n", 0)), "want": running_spec(a), "port": view.number(app) or old.get("port")}
    if journal:
        save_journal(api, journal)
    # 2. traffic to what is still alive
    failover(api, view, say)
    # 3. lost hosts: remove the records on them, then the hosts, so that the service can't pick them
    gone = [c["name"] for c in view.containers if c["host"] in lost or (c["host"] and c["status"] != "stopped" and dead(c))]
    if lost:
        say(f"lost: {', '.join(f'{h} (laptop {view.laptop(h)})' for h in sorted(lost))} with {', '.join(gone) or 'nothing on it'}")
    errors += together(lambda n: drop(api, n), gone)
    broken = [h for h, x in view.hosts.items() if x["status"] in ("error", "deleting") and not x["containers"]]
    deleting = []
    for h in sorted(lost) + broken:
        try:
            deleting.append((h, view.hosts[h].get("ip"), api.call("DELETE", f"/hosts/{h}")))
        except Fail as e:
            errors.append(str(e))
    if lost:
        say("the lost hosts are out of use")
    view.refresh()
    # 4. routers, then replicas: one per app first, the important apps first
    order = first_things_first(journal)

    def routers(new_host):
        for app in order:
            j = journal[app]
            if not j["want"]["internal"] and not any(up(r) for r in view.app(app)["routers"]):
                try:
                    r = new_router(api, view, app, j["want"], j["port"], new_host)
                    point(api, view, app, r, j["port"])
                    say(f"{app}: new router {r['name']} on {r['host']}, campus port {j['port']}")
                except Fail as e:
                    yield e

    def missing():
        short = {app: journal[app]["n"] - sum(up(c) for c in view.app(app)["replicas"].values()) for app in order}
        return [(app, journal[app]["want"]) for k in range(MAX_REPLICAS) for app in order if short[app] > k]
    problems = list(routers(False))
    if missing():
        say("restoring " + ", ".join(dict.fromkeys(app for app, _ in missing())))
    failed = create_replicas(api, view, missing(), new_host=False)
    for app in order:
        ups = [c["name"] for c in view.app(app)["replicas"].values() if up(c)]
        if ups:
            say(f"{app}: {len(ups)}/{journal[app]['n']} replicas up")
    # 5. the old hosts' VMs; their addresses stay reserved: the VM may still run on the laptop, and
    #    come back with it, while a new host would otherwise get the same address
    for h, ip, job in deleting:
        try:
            api.wait(job)
            if h in lost and ip:
                api.cloud("POST", "/tenant/ips", {"ip": ip, "note": f"lost-{h}"})
        except Fail as e:
            print(f"  note: {h}: {e}", flush=True)
    view.refresh()
    # 6. what did not fit, now with a new host
    if problems or failed:
        say("not everything fits on the hosts that are left")
        problems = list(routers(True))
        failed = create_replicas(api, view, missing())
    errors += [str(e) for e in problems] + [str(e) for _, _, e in failed]
    for e in errors:
        print("  " + e, flush=True)
    if not problems and not failed:
        forget(api, JOURNAL)
    return errors


def tidy(api, view):
    """standby routers, and replicas on more than one laptop again, as far as there is room"""
    changed = False
    for app in first_things_first(view.apps):
        a = view.app(app)
        if not a["replicas"]:
            continue
        want = running_spec(a)
        try:
            changed |= ensure_standby(api, view, app, want)
            if one_sided(view, app):
                cs = [c for c in a["replicas"].values() if up(c)]
                print(f"{app}: all replicas are on laptop {view.laptop(cs[0]['host'])}: moving one", flush=True)
                for _, _, e in create_replicas(api, view, [(app, want)], new_host=False):
                    raise e
                old = to_drop(view, cs, 1)[0]
                retire(api, old)
                view.refresh()
                changed = True
        except Fail as e:
            print(f"  {app}: {e}", flush=True)
    return changed


def incomplete(api, view):
    """something is lost"""
    return bool(view.silent or damaged(view) or load_journal(api)
                or [h for h, x in view.hosts.items() if x["status"] in ("error", "deleting") and not x["containers"]])


def untidy(view):
    """nothing is lost, but losing the next laptop would hurt more than it has to"""
    return [app for app in view.apps if one_sided(view, app) or (view.app(app)["replicas"] and can_have_standby(view, app))]


def recover(api, dry_run=False):
    """-> is everything there (again)?"""
    t0 = time.time()
    if not dry_run:
        quick_failover(api, View(api, live=False))
    view = View(api)
    if not incomplete(api, view) and not untidy(view):
        print(f"nothing to recover: {len(view.usable())} container host(s) answer, {len(view.apps)} app(s) complete")
        return True
    if view.silent:
        print(f"not answering: {', '.join(sorted(view.silent))}", flush=True)
    if dry_run:
        for app in damaged(view) + [x for x in view.apps if any(c["silent"] for c in view.app(x)["replicas"].values())]:
            print(f"{app}: would be restored on {', '.join(h['name'] for h in view.usable()) or 'a new host'}")
        return True
    failover(api, view)
    lost, view = wait_for_silent(api, view, since=t0)
    with Lock(api, "recover", stale=30):
        view.refresh(live=True)
        errors = restore(api, view, lost & view.silent)
        tidy(api, view.refresh(live=True))
    print(f"recovery {'NOT complete: run it again' if errors else 'complete'} after {time.time() - t0:.0f} s", flush=True)
    return not errors


def cmd_recover(api, a):
    if not recover(api, a.dry_run):
        sys.exit(1)


def cmd_autoscale(api, a):
    sys.modules["paas"] = sys.modules[__name__]          # autoscale.py uses this very module, not a second copy
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import autoscale
    autoscale.Loop(a).run()


# ---------------------------------------------------------------- container hosts
def empty_hosts(view, keep=1):
    """ready hosts with nothing on them that can go without losing what a recovery needs"""
    out = []
    for h in view.usable():
        if not h["containers"] and not h["stacks"] and len(view.usable()) > max(1, keep) and not (
                set(view.weak_spots(without=h["name"])) - set(view.weak_spots())):
            out.append(h["name"])
            break                                  # one at a time: the next one is judged without it
    return out


def cmd_hosts(api, a):
    if a.action == "add":
        with Lock(api, "hosts add"):
            add_host(api, View(api), "asked for one more")
    elif a.action == "prune":
        with Lock(api, "hosts prune"):
            view = settled(api)
            while empty_hosts(view):
                h = empty_hosts(view)[0]
                api.wait(api.call("DELETE", f"/hosts/{h}"), limit=900)
                print(f"{h}: was empty, removed", flush=True)
                view.refresh(live=True)
    elif a.action == "release":
        for i in api.cloud("GET", "/tenant/ips"):
            if str(i.get("note")).startswith("lost-"):
                api.cloud("DELETE", f"/tenant/ips/{i['ip']}")
                print(f"address of {i['note'][5:]} released")
    view = View(api)
    for n, h in sorted(view.hosts.items()):
        state = "not answering" if n in view.silent else h["status"]
        print(f"{n:14} laptop {view.laptop(n):12} {state:14} {h['free_mb']:4} MB free  {', '.join(h['containers']) or '(empty)'}")
    weak = view.weak_spots()
    for lap, mb in weak.items():
        print(f"if laptop {lap} is lost, {mb} MB of containers have no room: `paas hosts add`, or it takes a new host then")
    if view.hosts and not weak:
        print("any one spoke laptop can be lost: the rest has room for everything on it")


# ---------------------------------------------------------------- imperative commands
def current_spec(a, st):
    """What an app runs now (replicas) overlaid with this machine's settings."""
    if a["replicas"]:
        spec = running_spec(a)
        spec["health"] = st.get("health", spec["health"])
        spec["internal"] = not a["routers"] and st.get("internal", False)
    else:
        spec = make_spec(st.get("image") or "pending", st.get("port"), {}, health=st.get("health"),
                         mem=st.get("mem"), internal=st.get("internal", False))
        spec["command"] = st.get("command", [])
    spec["env"].update(st.get("env", {}))
    for k in [k for k, v in spec["env"].items() if v is None]:
        del spec["env"][k]
    return spec


def cmd_env(api, a):
    st = load_state(a.app)
    env = dict(st.get("env", {}))
    for k, v in parse_env(a.pairs).items():
        env[k] = v if v != "" else None
    changed = env != st.get("env", {})
    st["env"] = env
    save_state(a.app, st)
    if not View(api, live=False).app(a.app)["replicas"]:
        print(f"{a.app}: settings kept for the first deploy" + ("" if changed else " (unchanged)"))
        return
    with Lock(api, f"env {a.app}"):
        view = settled(api)
        app = view.app(a.app)
        if not converge(api, view, a.app, current_spec(app, st), count(app)):
            print(f"{a.app}: unchanged")


def count(a):
    """how many replicas an app is meant to have: those that run, not ones that failed"""
    return sum(c["status"] not in ("error", "stopped") for c in a["replicas"].values()) or len(a["replicas"])


def cmd_deploy(api, a):
    st = load_state(a.app)
    with Lock(api, f"deploy {a.app}"):
        view = settled(api)
        app = view.app(a.app)
        image = a.image or a.image_opt
        if a.git:
            want = make_spec(image, a.port or st.get("port"), {}, a.git, a.rev, a.runtime, a.start_cmd, a.dir,
                             a.health or st.get("health"), a.mem or st.get("mem"), a.internal)
        else:
            base = current_spec(app, st)
            image = image or (base["image"] if base["image"] != "pending" else None)
            want = make_spec(image, a.port or st.get("port") or (base["port"] if app["replicas"] else None), {},
                             health=a.health or (base["health"] if app["replicas"] else st.get("health")), mem=a.mem or st.get("mem") or
                             (base["mem"] if app["replicas"] else None), internal=a.internal or st.get("internal", False))
            want["env"].update({k: v for k, v in base["env"].items() if not k.startswith("PAAS_")})
        want["env"].update({k: v for k, v in st.get("env", {}).items() if v is not None})
        want["env"].update(parse_env(a.env))
        for k in [k for k, v in want["env"].items() if v is None]:
            del want["env"][k]
        n = a.replicas or count(app) or 1
        st.update(image=want["image"], port=want["port"], health=want["health"], mem=want["mem"],
                  internal=want["internal"], command=want["command"])
        save_state(a.app, st)
        if not converge(api, view, a.app, want, n):
            print(f"{a.app}: unchanged")
    if view.url(a.app):
        print(f"  {a.app}: {view.url(a.app)}/")


def cmd_scale(api, a):
    st = load_state(a.app)
    with Lock(api, f"scale {a.app}"):
        view = settled(api)
        app = view.app(a.app)
        if not app["replicas"]:
            raise Fail(f"paas: no app {a.app} (deploy it first)")
        if not converge(api, view, a.app, current_spec(app, st), a.n):
            print(f"{a.app}: unchanged ({a.n} replicas)")


def cmd_list(api, a):
    view = View(api)
    if not view.apps:
        print("no apps")
    for name, x in sorted(view.apps.items()):
        cs = list(x["replicas"].values())
        running = sum(map(up, cs))
        src = cs[0] if cs else {}
        what = re.sub(r"//[^/@]+@", "//***@", (src.get("env") or {}).get("PAAS_GIT") or src.get("image", "-"))
        iac = " (from file)" if (src.get("env") or {}).get("PAAS_IAC") else ""
        print(f"{name:16} {what[:46]:46} replicas {running}/{len(cs)} running{iac}")
        print(f"  {view.url(name) + '/' if view.url(name) else 'internal (no campus URL)'}")


def cmd_url(api, a):
    view = View(api, live=False)
    if a.app not in view.apps:
        sys.exit(f"paas: no app {a.app}")
    print((view.url(a.app) or sys.exit(f"paas: {a.app} has no campus URL (internal)")) + "/")


def cmd_logs(api, a):
    x = View(api, live=False).apps.get(a.app) or sys.exit(f"paas: no app {a.app}")
    for n, c in sorted(x["replicas"].items()):
        print(f"==> {c['name']} <==")
        print(api.call("GET", f"/{c['name']}/logs?tail={a.tail}").get("logs", ""))


def delete_app(api, view, app):
    x = view.app(app)
    number = view.number(app)
    for c in x["routers"] + list(x["replicas"].values()):
        drop(api, c["name"])
    if number:
        try:
            api.cloud("DELETE", f"/tenant/ports/{number}")
        except Fail as e:
            if e.http != 404:
                raise
    print(f"{app}: removed {len(x['replicas'])} replica(s)" + (" and its router" if x["router"] else ""))


def cmd_delete(api, a):
    with Lock(api, f"delete {a.app}"):
        delete_app(api, View(api, live=False), a.app)
    drop_state(a.app)


# ---------------------------------------------------------------- declarative: plan / apply
def load_file(path, revs=None):
    revs = revs or {}
    text = open(path).read()
    try:
        import yaml
        doc = yaml.safe_load(text)
    except ImportError:
        doc = json.loads(text)
    out = {}
    for app, d in ((doc or {}).get("apps") or {}).items():
        if not valid_name(app):
            sys.exit(f"paas: {path}: bad app name {app!r}")
        d = d or {}
        n = int(d.get("replicas", 1))
        if not 1 <= n <= MAX_REPLICAS:
            sys.exit(f"paas: {path}: {app}: replicas 1-{MAX_REPLICAS}")
        env = {str(k): os.path.expandvars(str(v)) for k, v in (d.get("env") or {}).items()}
        git = d.get("git")
        if git:
            git = os.path.expandvars(git)
        for k, v in list(env.items()) + [("git", git or "")]:
            if "${" in v or re.search(r"\$[A-Za-z_]", v):
                sys.exit(f"paas: {path}: {app}: a variable in {k} is not set")
        out[app] = (make_spec(d.get("image"), d.get("port"), env, git, revs.get(app, str(d.get("rev") or "")),
                              d.get("runtime", "static"), d.get("cmd"), str(d.get("dir") or ""), d.get("health"),
                              d.get("mem"), bool(d.get("internal")), iac=True), n)
    for app in revs:
        if app not in out:
            sys.exit(f"paas: --rev {app}=...: no app {app} in {path}")
    return out


def load_scaling(path):
    """the `scaling:` section: {app: {min, max, up, down, ...}}; also for apps deployed without the file"""
    text = open(path).read()
    try:
        import yaml
        doc = yaml.safe_load(text)
    except ImportError:
        doc = json.loads(text)
    out = {}
    for app, d in ((doc or {}).get("scaling") or {}).items():
        c = dict(min=1, max=MAX_REPLICAS, up=10, down=None, hold=30)
        unknown = set(d or {}) - set(c)
        c.update(d or {})
        c["down"] = c["down"] if c["down"] is not None else c["up"] * 0.6
        if unknown or not 1 <= c["min"] <= c["max"] <= MAX_REPLICAS or not 0 < c["down"] < c["up"]:
            sys.exit(f"paas: {path}: scaling: {app}: min and max 1-{MAX_REPLICAS}, 0 < down < up, hold"
                     + (f"; unknown: {', '.join(sorted(unknown))}" if unknown else ""))
        out[app] = c
    return out


def min_hosts(path):
    """`hosts: {min: N}`: container hosts to have from the start, so that replicas can be apart"""
    try:
        import yaml
        doc = yaml.safe_load(open(path))
    except ImportError:
        doc = json.load(open(path))
    return int(((doc or {}).get("hosts") or {}).get("min", 1))


def plan(view, path, revs=None):
    desired, scaling = load_file(path, revs), load_scaling(path)
    todo = []
    for app, (want, n) in sorted(desired.items()):
        a = view.app(app)
        if app in scaling and a["replicas"]:       # the loop decides how many, the file only the limits
            n = min(max(count(a), scaling[app]["min"]), scaling[app]["max"])
        steps = diff(view, app, want, n)
        if not want["internal"] and not (any(router_ok(view.api, r, want) for r in a["routers"]) and view.port(app)):
            steps = [("r", 0)] + steps
        if steps:
            todo.append((app, want, n, steps))
    for app, a in sorted(view.apps.items()):
        if app not in desired and any((c.get("env") or {}).get("PAAS_IAC") for c in a["replicas"].values()):
            todo.append((app, None, 0, [("-", i) for i in sorted(a["replicas"])]))
    others = sorted(a for a, x in view.apps.items() if a not in desired
                    and not any((c.get("env") or {}).get("PAAS_IAC") for c in x["replicas"].values()))
    return todo, others


def cmd_plan(api, a):
    view = View(api)
    todo, others = plan(view, a.file, a.revs)
    if len(view.usable()) < min_hosts(a.file):
        print(f"hosts: {len(view.usable())} of at least {min_hosts(a.file)}: apply creates the rest if the provider allows it")
    if view.silent:
        print(f"not answering: {', '.join(sorted(view.silent))}: apply waits {LOST_AFTER} s for them, then recovers")
    for app, _, _, steps in todo:
        print(f"{app}: {describe(app, steps)}")
    print("no changes: the tenant matches the file" if not todo else f"{len(todo)} app(s) to change")
    if others:
        print("not managed by this file (left alone): " + ", ".join(others))
    if a.exit_code and todo:
        sys.exit(2)


def cmd_apply(api, a):
    load_file(a.file, a.revs)
    with Lock(api, "apply"):
        view = settled(api)
        try:
            while len(view.usable()) < min_hosts(a.file):
                add_host(api, view, f"{len(view.usable())} of at least {min_hosts(a.file)} container hosts")
        except NoRoom as e:
            print(f"  going on with {len(view.usable())}: {e}", flush=True)
        todo, _ = plan(view, a.file, a.revs)
        if not todo:
            print("no changes: the tenant matches the file")
        for app, want, n, steps in todo:
            if want is None:
                print(f"{app}: removed from the file", flush=True)
                delete_app(api, view, app)
                drop_state(app)
                view.refresh()
            else:
                converge(api, view, app, want, n)
        for app, (want, _) in sorted(load_file(a.file, a.revs).items()):
            ensure_standby(api, view, app, want)
    cmd_urls(api, a, prefix=True)


def cmd_urls(api, a, prefix=False):
    view = View(api, live=False)
    for app in sorted(load_file(a.file, a.revs)):
        u = view.url(app)
        if u:
            print(f"  {app}: {u}/" if prefix else u + "/")


# ---------------------------------------------------------------- main
def valid_name(n):
    return bool(NAME.match(n)) and not re.search(r"-(\d+|router)$", n)


def parse_env(pairs):
    env = {}
    for p in pairs or []:
        if "=" not in p:
            sys.exit(f"paas: env must be KEY=VALUE, not {p!r}")
        k, v = p.split("=", 1)
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k):
            sys.exit(f"paas: bad variable name {k!r}")
        env[k] = v
    return env


def load_env_file(path):
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k, v)


def main():
    ap = argparse.ArgumentParser(prog="paas", description=__doc__.split("\n")[0])
    ap.add_argument("--env-file", help="file with VDC_API=..., VDC_CONTAINERS=..., VDC_USER=..., VDC_PASS=...")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("deploy"); d.add_argument("app"); d.add_argument("image", nargs="?")
    d.add_argument("--image", dest="image_opt"); d.add_argument("--git", metavar="URL")
    d.add_argument("--rev", default=""); d.add_argument("--runtime", default="python", choices=sorted(RUNTIMES))
    d.add_argument("--cmd", dest="start_cmd", help="start command for --git (runtime python)"); d.add_argument("--dir", default="")
    d.add_argument("--port", type=int); d.add_argument("--replicas", type=int)
    d.add_argument("--health"); d.add_argument("--mem", type=int); d.add_argument("--internal", action="store_true")
    d.add_argument("--env", action="append", metavar="K=V")
    sub.add_parser("list")
    lg = sub.add_parser("logs"); lg.add_argument("app"); lg.add_argument("--tail", type=int, default=50)
    sc = sub.add_parser("scale"); sc.add_argument("app"); sc.add_argument("n", type=int)
    ev = sub.add_parser("env"); ev.add_argument("app"); ev.add_argument("pairs", nargs="+", metavar="K=V")
    de = sub.add_parser("delete"); de.add_argument("app")
    ur = sub.add_parser("url"); ur.add_argument("app")
    va = sub.add_parser("validate"); va.add_argument("-f", "--file", required=True)
    pl = sub.add_parser("plan"); pl.add_argument("--exit-code", action="store_true")
    apl = sub.add_parser("apply"); us = sub.add_parser("urls")
    re_ = sub.add_parser("recover", help="restore what ran on lost container hosts"); re_.add_argument("--dry-run", action="store_true")
    ho = sub.add_parser("hosts", help="the container hosts"); ho.add_argument("action", nargs="?", default="list", choices=["list", "add", "prune", "release"])
    au = sub.add_parser("autoscale", help="the loop: scales by request rate, recovers by itself")
    au.add_argument("--csv", required=True, metavar="FILE", help="measurements are added to it every 2 s")
    au.add_argument("--observe", action="store_true", help="only measure, change nothing")
    au.add_argument("--no-recover", action="store_true", help="leave lost hosts to `paas recover`")
    au.add_argument("--seconds", type=float, help="stop after this time")
    for p_ in (pl, apl, us, au):
        p_.add_argument("-f", "--file", required=True)
        p_.add_argument("--rev", action="append", default=[], metavar="APP=REF")
    a = ap.parse_args()
    if getattr(a, "app", None) and not valid_name(a.app):
        sys.exit("paas: app names: lowercase letters, digits and '-', start with a letter, at most 20, "
                 "not ending in -<number> or -router")
    if a.cmd == "scale" and not 0 <= a.n <= MAX_REPLICAS:
        sys.exit(f"paas: replicas 0-{MAX_REPLICAS}")
    if a.cmd == "deploy" and a.replicas is not None and not 1 <= a.replicas <= MAX_REPLICAS:
        sys.exit(f"paas: replicas 1-{MAX_REPLICAS}")
    if a.env_file:
        load_env_file(a.env_file)
    if a.cmd in ("validate", "plan", "apply", "urls", "autoscale"):
        a.revs = parse_env(getattr(a, "rev", [])) if a.cmd != "validate" else {}
        apps = load_file(a.file, a.revs)
        load_scaling(a.file)
        if a.cmd == "validate":
            print(f"{a.file}: ok, {len(apps)} app(s): {', '.join(sorted(apps))}")
            return
    signal.signal(signal.SIGTERM, lambda *x: sys.exit("paas: stopped"))       # so that the lock is given back
    api = Api()
    {"deploy": cmd_deploy, "list": cmd_list, "logs": cmd_logs, "scale": cmd_scale, "env": cmd_env, "url": cmd_url,
     "delete": cmd_delete, "plan": cmd_plan, "apply": cmd_apply, "urls": cmd_urls, "recover": cmd_recover,
     "hosts": cmd_hosts, "autoscale": cmd_autoscale}[a.cmd](api, a)


if __name__ == "__main__":
    main()
