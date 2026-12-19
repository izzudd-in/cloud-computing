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

Declarative, the whole PaaS from a file (rule 3: rebuild from an empty tenant, rerun = no change):
    paas validate|plan|apply|urls -f paas.yaml [--rev APP=REF]   plan --exit-code: 2 if drift

How an app runs:
  * replicas APP-1 .. APP-N, one spec (image, command, env, port); only reachable inside the
    tenant (no campus port of their own);
  * a router APP-router (nginx) with the app's one campus URL. It finds the running replicas
    itself (it asks the container service every 3 s), so its URL never changes; connect
    timeout 1 s, retries the next replica, appends X-Forwarded-For;
  * updates replace one replica at a time and wait for its health path (default /health)
    before the next; a replica that doesn't get healthy stops the update with exit status 1;
  * --internal: no router and no campus URL (e.g. a backing service).
Settings given with `env` are kept on this machine (PAAS_STATE, default ~/.local/share/paas),
so `env` works before `deploy`; the running replicas carry them too.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

NAME = re.compile(r"^[a-z](?:[a-z0-9-]{0,18}[a-z0-9])?$")
MAX_REPLICAS = 5
DEFAULTS = {"port": 8000, "health": "/health", "mem": 192}
ROUTER_IMAGE = "nginx:alpine"
ROUTER_MEM = 64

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
ROUTER_SCRIPT = r'''
apk add --no-cache jq >/dev/null 2>&1 || { echo "router: cannot install jq"; exit 1; }
conf=/etc/nginx/conf.d/default.conf
render() {
  { echo "upstream app {"
    if [ -n "$1" ]; then for s in $1; do echo "  server $s max_fails=1 fail_timeout=5s;"; done
    else echo "  server 127.0.0.1:9 down;"; fi
    echo "}"
    cat <<'EOF'
server {
  listen 80;
  location ~ ^/__paas/probe/(10\.[0-9]+\.20\.[0-9]+):(2[0-9][0-9][0-9][0-9])(/.*)$ {
    proxy_pass http://$1:$2$3;
    proxy_connect_timeout 1s;
    proxy_read_timeout 5s;
  }
  location / {
    proxy_pass http://app;
    proxy_connect_timeout 1s;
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
  last=x
  while true; do
    tok=$(wget -qO- -T 5 --post-data "username=$PAAS_USER&password=$PAAS_PASS" "$PAAS_API/auth/token" 2>/dev/null | jq -r '.access_token // empty')
    if [ -n "$tok" ]; then
      list=$(wget -qO- -T 5 --header "Authorization: Bearer $tok" "$PAAS_API/addon/containers" 2>/dev/null |
        jq -r --arg a "$PAAS_APP" --argjson p "$PAAS_PORT" '.[] | select((.name | test("^" + $a + "-[0-9]+$")) and .status == "running")
          | .address as $ad | .ports[] | select(.port == $p) | "\($ad):\(.host_port)"' | sort | tr '\n' ' ')
      if [ "$list" != "$last" ]; then render "$list"; nginx -s reload 2>/dev/null; echo "router: upstreams: ${list:-none}"; last=$list; fi
    else echo "router: cannot log in to $PAAS_API"; fi
    sleep 3
  done
) &
exec nginx -g "daemon off;"
'''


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
        form = urllib.parse.urlencode({"username": self.user, "password": self.password}).encode()
        tok = self._req("POST", self.api + "/auth/token", form, {"Content-Type": "application/x-www-form-urlencoded"})
        self.auth = {"Authorization": "Bearer " + tok["access_token"]}
        # what the routers (inside the tenant) use to reach the API: the campus URL. Tenants can't
        # reach the cluster's underlay, so on the hub laptop itself (VDC_API=127.0.0.1) we use
        # this machine's campus address instead.
        u = urllib.parse.urlparse(self.api)
        self.router_api = os.environ.get("PAAS_ROUTER_API") or (
            f"http://{campus_address()}:{u.port or 80}" if u.hostname in ("127.0.0.1", "localhost") else self.api)

    @staticmethod
    def _req(method, url, data=None, headers=None):
        req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")
            try:
                detail = json.loads(detail).get("detail", detail)
            except ValueError:
                pass
            raise SystemExit(f"paas: {method} {url.split('/addon')[-1]}: {e.code} {detail}")
        except urllib.error.URLError as e:
            raise SystemExit(f"paas: can't reach {url}: {e.reason}")

    def call(self, method, path="", body=None):
        data = json.dumps(body).encode() if body is not None else None
        h = dict(self.auth, **({"Content-Type": "application/json"} if data else {}))
        return self._req(method, self.ctr + path, data, h)

    def wait(self, job):
        jid = job["job"].split("/")[-1]
        for _ in range(150):
            j = self.call("GET", "/jobs/" + jid)
            if j.get("state") in ("finished", "failed"):
                if j["state"] == "failed":
                    raise SystemExit(f"paas: job {jid} failed: {j.get('error')}")
                return j
            time.sleep(3)
        raise SystemExit(f"paas: job {jid} still running after 7 min")


def campus_address():
    import socket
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


def all_apps(api, state=False):
    """{app: {"replicas": {N: c}, "router": c or None}}"""
    apps = {}
    for c in api.call("GET", "?state=true" if state else ""):
        m = re.match(r"^(.+)-(\d+)$", c["name"])
        if m and NAME.match(m.group(1)) and not (c.get("env") or {}).get("PAAS_ROUTER"):
            apps.setdefault(m.group(1), {"replicas": {}, "router": None})["replicas"][int(m.group(2))] = c
        elif c["name"].endswith("-router") and (c.get("env") or {}).get("PAAS_ROUTER"):
            apps.setdefault(c["name"][:-7], {"replicas": {}, "router": None})["router"] = c
    return apps


def dead(c):
    return c.get("status") == "error" or (c.get("state") not in (None, "running", "restarting"))


def diff(have, want, n):
    steps = []
    for i in range(1, n + 1):
        if i not in have:
            steps.append(("+", i))
        elif not same(have[i], want) or dead(have[i]):
            steps.append(("~", i))
    steps += [("-", i) for i in sorted(have) if i > n]
    return steps


WORD = {"+": "create", "~": "replace", "-": "remove", "r": "create router"}


def describe(app, steps):
    return "; ".join(f"create {app}-router" if op == "r" else f"{WORD[op]} {app}-{i}" for op, i in steps)


def router_url(router):
    for p in (router or {}).get("ports") or []:
        if p.get("connect"):
            return f"http://{p['connect']}"
    return None


def ensure_router(api, app, want, router):
    if want["internal"]:
        if router:
            api.wait(api.call("DELETE", "/" + router["name"]))
        return None
    if router_ok(api, router, want):
        return router
    if router:
        api.wait(api.call("DELETE", "/" + router["name"]))
    env = {"PAAS_ROUTER": "1", "PAAS_APP": app, "PAAS_PORT": str(want["port"]),
           "PAAS_API": api.router_api, "PAAS_USER": api.user, "PAAS_PASS": api.password}
    api.wait(api.call("POST", "", {"name": f"{app}-router", "image": ROUTER_IMAGE, "command": ["sh", "-c", ROUTER_SCRIPT],
                                   "env": env, "ports": [80], "expose": "ports", "mem_mb": ROUTER_MEM}))
    return api.call("GET", f"/{app}-router")


def router_ok(api, router, want):
    e = (router or {}).get("env") or {}
    return bool(router) and not dead(router) and e.get("PAAS_PORT") == str(want["port"]) and e.get("PAAS_API") == api.router_api


def healthy(api, c, want, router, timeout=180):
    """Wait until the replica answers its health path: directly (works from the hub laptop,
    which routes to tenant subnets) or through the router's probe path (works from campus)."""
    hp = c["ports"][0]["host_port"]
    urls = [f"http://{c['address']}:{hp}{want['health']}"]
    ru = router_url(router)
    if ru:
        urls.append(f"{ru}/__paas/probe/{c['address']}:{hp}{want['health']}")
    end = time.time() + timeout
    while time.time() < end:
        for u in urls:
            try:
                with urllib.request.urlopen(u, timeout=3) as r:
                    if r.status == 200:
                        return True
            except (urllib.error.URLError, OSError, ValueError):
                pass
        time.sleep(2)
    return False


def run_steps(api, app, want, steps, router=None):
    for op, i in steps:
        name = f"{app}-{i}"
        if op in "~-":
            api.wait(api.call("DELETE", "/" + name))
        if op in "+~":
            body = {"name": name, "image": want["image"], "env": want["env"], "ports": [want["port"]],
                    "expose": "internal", "mem_mb": want["mem"]}
            if want["command"]:
                body["command"] = want["command"]
            api.wait(api.call("POST", "", body))
            c = api.call("GET", "/" + name)
            if not healthy(api, c, want, router):
                raise SystemExit(f"paas: {name} did not answer {want['health']} within 3 min: update stopped "
                                 f"(paas logs {app})")
            print(f"  {name} healthy", flush=True)


def converge(api, app, want, n, apps=None):
    a = (apps if apps is not None else all_apps(api, state=True)).get(app, {"replicas": {}, "router": None})
    steps = diff(a["replicas"], want, n)
    router = a["router"]
    if not want["internal"] and not router_ok(api, router, want):
        print(f"{app}: {'replace' if router else 'create'} {app}-router", flush=True)
    router = ensure_router(api, app, want, router)
    if steps:
        print(f"{app}: {describe(app, steps)}", flush=True)
    run_steps(api, app, want, steps, router)
    return steps, router


# ---------------------------------------------------------------- imperative commands
def current_spec(app, a, st):
    """What APP runs now (replicas) overlaid with the local settings."""
    rs = a["replicas"]
    if rs:
        c = rs[min(rs)]
        env = dict(c.get("env") or {})
        spec = {"image": c["image"], "command": c.get("command") or [], "env": env,
                "port": c["ports"][0]["port"], "mem": c.get("mem_mb") or DEFAULTS["mem"],
                "health": st.get("health", DEFAULTS["health"]), "internal": a["router"] is None and st.get("internal", False)}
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
    app = all_apps(api, state=True).get(a.app)
    if not app or not app["replicas"]:
        print(f"{a.app}: settings kept for the first deploy" + ("" if changed else " (unchanged)"))
        return
    want = current_spec(a.app, app, st)
    steps, _ = converge(api, a.app, want, len(app["replicas"]))
    if not steps:
        print(f"{a.app}: unchanged")


def cmd_deploy(api, a):
    st = load_state(a.app)
    apps = all_apps(api, state=True)
    app = apps.get(a.app, {"replicas": {}, "router": None})
    image = a.image or a.image_opt
    if a.git:
        want = make_spec(image, a.port or st.get("port"), {}, a.git, a.rev, a.runtime, a.start_cmd, a.dir,
                         a.health or st.get("health"), a.mem or st.get("mem"), a.internal)
    else:
        base = current_spec(a.app, app, st)
        image = image or (base["image"] if base["image"] != "pending" else None)
        want = make_spec(image, a.port or st.get("port") or (base["port"] if app["replicas"] else None), {},
                         health=a.health or st.get("health"), mem=a.mem or st.get("mem") or
                         (base["mem"] if app["replicas"] else None), internal=a.internal or st.get("internal", False))
        want["env"].update({k: v for k, v in base["env"].items() if not k.startswith("PAAS_")})
    want["env"].update({k: v for k, v in st.get("env", {}).items() if v is not None})
    want["env"].update(parse_env(a.env))
    for k in [k for k, v in want["env"].items() if v is None]:
        del want["env"][k]
    n = a.replicas or len(app["replicas"]) or 1
    st.update(image=want["image"], port=want["port"], health=want["health"], mem=want["mem"],
              internal=want["internal"], command=want["command"])
    save_state(a.app, st)
    steps, router = converge(api, a.app, want, n, apps)
    if not steps:
        print(f"{a.app}: unchanged")
    if router_url(router):
        print(f"  {a.app}: {router_url(router)}/")


def cmd_scale(api, a):
    st = load_state(a.app)
    app = all_apps(api, state=True).get(a.app)
    if not app or not app["replicas"]:
        sys.exit(f"paas: no app {a.app} (deploy it first)")
    want = current_spec(a.app, app, st)
    steps, _ = converge(api, a.app, want, a.n)
    if not steps:
        print(f"{a.app}: unchanged ({a.n} replicas)")


def cmd_list(api, a):
    apps = all_apps(api, state=True)
    if not apps:
        print("no apps")
    for name, x in sorted(apps.items()):
        cs = list(x["replicas"].values())
        running = sum(1 for c in cs if not dead(c))
        src = cs[0] if cs else {}
        what = re.sub(r"//[^/@]+@", "//***@", (src.get("env") or {}).get("PAAS_GIT") or src.get("image", "-"))
        iac = " (from file)" if (src.get("env") or {}).get("PAAS_IAC") else ""
        print(f"{name:16} {what[:46]:46} replicas {running}/{len(cs)} running{iac}")
        print(f"  {router_url(x['router']) + '/' if router_url(x['router']) else 'internal (no campus URL)'}")


def cmd_url(api, a):
    x = all_apps(api).get(a.app) or sys.exit(f"paas: no app {a.app}")
    u = router_url(x["router"]) or sys.exit(f"paas: {a.app} has no campus URL (internal)")
    print(u + "/")


def cmd_logs(api, a):
    x = all_apps(api).get(a.app) or sys.exit(f"paas: no app {a.app}")
    for n, c in sorted(x["replicas"].items()):
        print(f"==> {c['name']} <==")
        print(api.call("GET", f"/{c['name']}/logs?tail={a.tail}").get("logs", ""))


def cmd_delete(api, a):
    x = all_apps(api).get(a.app, {"replicas": {}, "router": None})
    for n, c in sorted(x["replicas"].items()):
        api.wait(api.call("DELETE", "/" + c["name"]))
    if x["router"]:
        api.wait(api.call("DELETE", "/" + x["router"]["name"]))
    drop_state(a.app)
    print(f"{a.app}: removed {len(x['replicas'])} replica(s)" + (" and its router" if x["router"] else ""))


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


def plan(api, path, revs=None):
    desired = load_file(path, revs)
    actual = all_apps(api, state=True)
    todo = []
    for app, (want, n) in sorted(desired.items()):
        a = actual.get(app, {"replicas": {}, "router": None})
        steps = diff(a["replicas"], want, n)
        if not want["internal"] and not router_ok(api, a["router"], want):
            steps = [("r", 0)] + steps
        if steps:
            todo.append((app, want, n, steps))
    for app, a in sorted(actual.items()):
        if app not in desired and any((c.get("env") or {}).get("PAAS_IAC") for c in a["replicas"].values()):
            todo.append((app, None, 0, [("-", i) for i in sorted(a["replicas"])]))
    others = sorted(a for a, x in actual.items() if a not in desired
                    and not any((c.get("env") or {}).get("PAAS_IAC") for c in x["replicas"].values()))
    return todo, others


def cmd_plan(api, a):
    todo, others = plan(api, a.file, a.revs)
    for app, _, _, steps in todo:
        print(f"{app}: {describe(app, steps)}")
    print("no changes: the tenant matches the file" if not todo else f"{len(todo)} app(s) to change")
    if others:
        print("not managed by this file (left alone): " + ", ".join(others))
    if a.exit_code and todo:
        sys.exit(2)


def cmd_apply(api, a):
    todo, _ = plan(api, a.file, a.revs)
    if not todo:
        print("no changes: the tenant matches the file")
    for app, want, n, steps in todo:
        if want is None:
            print(f"{app}: removed from the file", flush=True)
            cmd_delete(api, argparse.Namespace(app=app))
        else:
            converge(api, app, want, n)
    cmd_urls(api, a, prefix=True)


def cmd_urls(api, a, prefix=False):
    apps = all_apps(api)
    for app in sorted(load_file(a.file, a.revs)):
        u = router_url(apps.get(app, {}).get("router"))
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
    for p_ in (pl, apl, us):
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
    if a.cmd in ("validate", "plan", "apply", "urls"):
        a.revs = parse_env(getattr(a, "rev", [])) if a.cmd != "validate" else {}
        apps = load_file(a.file, a.revs)
        if a.cmd == "validate":
            print(f"{a.file}: ok, {len(apps)} app(s): {', '.join(sorted(apps))}")
            return
    api = Api()
    {"deploy": cmd_deploy, "list": cmd_list, "logs": cmd_logs, "scale": cmd_scale, "env": cmd_env, "url": cmd_url,
     "delete": cmd_delete, "plan": cmd_plan, "apply": cmd_apply, "urls": cmd_urls}[a.cmd](api, a)


if __name__ == "__main__":
    main()
