#!/usr/bin/env python3
"""A small stand-in cluster on one machine, to take laptops away from and watch.

Real and unmodified, from the course kit: the container service (vdc_containers.py) and the portal
(portal.py), and the kit's own `spread` placement policy. Stand-ins, in this file: the cloud API,
the hub, SSH, and the campus edge. Everything that carries traffic is real: every container host is
a small Docker container with the kernel's own port forwarding (iptables DNAT, as Docker does on a
real host), and every replica and router is a Docker container behind it.

    sim.py serve --kit DIR [--port 18080] [...]    run the cluster until stopped (Ctrl-C cleans up)
    sim.py down NODE...  |  up NODE...             cut a node's network, as pulling its laptop does
    sim.py state                                   nodes, VMs, campus ports
    sim.py clean                                   remove what an interrupted run left behind

Timings follow the kit: SSH gives up after 10 s (container service) or 5 s per guest (hub), a lost
node is NotReady after 30 s. Creating a container host is shortened unless --host-seconds says so.
All containers are labelled paas-sim=1; nothing else on this machine is touched.
"""
import argparse
import asyncio
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NET, SUBNET, GATEWAY = "paas-sim", "10.199.20", "10.199.20.1"
VM_IMAGE, APP_IMAGE = "paas-sim-vm:1", "paas-sim-app:1"
IMAGES = {"nginx:alpine": "nginx:1.28-alpine"}           # the same image under the tag this machine has
NODE_MB, RESERVE_MB, NOT_READY_S = 1977, 512, 30
FLAVORS = [dict(name="tiny", vcpus=1, mem_mb=256, disk_gb=2, price_hour=0.005),
           dict(name="medium", vcpus=2, mem_mb=1024, disk_gb=10, price_hour=0.02)]
TENANT = "paas"
USERS = {"paasbot": dict(username="paasbot", role="consumer", tenant=TENANT),
         "meter": dict(username="meter", role="provider", tenant=None)}

VM_DOCKERFILE = "FROM nginx:1.28-alpine\nRUN apk add --no-cache iptables\n"
APP_DOCKERFILE = "FROM python:3.12-alpine\nCOPY app.py /app.py\nCMD [\"python\", \"-u\", \"/app.py\"]\n"
APP_PY = '''
import http.server, os, signal, socket, threading, time
time.sleep(float(os.environ.get("START_DELAY", "0")))
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        time.sleep(float(os.environ.get("WORK", "0.01")))
        b = f"{socket.gethostname()} {os.environ.get('VERSION', '1')}\\n".encode()
        self.send_response(404 if os.environ.get("BROKEN") else 200)
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    do_POST = do_GET
class S(http.server.ThreadingHTTPServer):
    daemon_threads = False          # finish requests in progress, as the SaaS does on SIGTERM
    request_queue_size = 128
s = S(("", 8000), H)
signal.signal(signal.SIGTERM, lambda *a: threading.Thread(target=s.shutdown).start())
s.serve_forever(); s.server_close()
'''
FAKE_SSH = '''
import json, sys, urllib.request
stdin = "" if sys.stdin.isatty() else (sys.stdin.read() if sys.argv[-1].endswith("sh -s") else "")
req = urllib.request.Request(sys.argv[1] + "/sim/ssh", json.dumps({"to": sys.argv[-2], "cmd": sys.argv[-1]}).encode())
r = json.load(urllib.request.urlopen(req, timeout=600))
if r["out"]: print(r["out"], file=sys.stderr if r["code"] == 255 else sys.stdout)
sys.exit(r["code"])
'''


def docker(*a, check=True, stdin=None):
    r = subprocess.run(["docker", *a], capture_output=True, text=True, input=stdin)
    if check and r.returncode:
        raise RuntimeError(f"docker {a[0]}: {r.stderr.strip()}")
    return r.stdout.strip() if check else (r.returncode, (r.stdout + r.stderr).strip())


def clean():
    ids = docker("ps", "-aq", "--filter", "label=paas-sim=1").split()
    if ids:
        docker("rm", "-f", "-v", *ids)
    docker("network", "rm", NET, check=False)


def now():
    return datetime.now(timezone.utc).isoformat()


class Cluster:
    def __init__(self, opt):
        self.opt, self.lock = opt, threading.RLock()
        self.nodes = {n: dict(name=n, laptop=1 if n == "hub" else int(n[2:-2]), down=None) for n in opt.nodes.split(",")}
        self.vms, self.jobs, self.ports, self.ips, self.keys, self.tunnels = {}, {}, {}, {}, [], []
        self.ready_at, self.calls = {}, []
        for spec in filter(None, opt.guests.split(",")):           # NAME:NODE:MB, guests that only take up room
            n, node, mb = spec.split(":")
            self.vms[n] = dict(name=n, node=node, mem=int(mb), vcpus=2, flavor="medium", ip=f"{SUBNET}.{self.free_ip()}",
                               status="active", power="running", filler=True, containers={}, created=now())

    # ---- the hub
    def free_ip(self):
        used = {v["ip"] for v in self.vms.values()} | set(self.ips)
        return next(i for i in range(10, 120) if f"{SUBNET}.{i}" not in used)

    def lost(self, vm):
        return self.nodes[vm["node"]]["down"] is not None

    def place(self, name, mem, vcpus):
        """the kit's own spread policy, with the input the hub would give it"""
        lines = [f"REQUEST name={name} tenant={TENANT} mem={mem} vcpus={vcpus} disk=10240 image=alpine policy=spread group=-"]
        for n in self.nodes.values():
            vms = [v for v in self.vms.values() if v["name"] != name]
            on = [v for v in vms if v["node"] == n["name"]]
            same = [v for v in vms if self.nodes[v["node"]]["laptop"] == n["laptop"]]
            booked = sum(v["mem"] for v in on)
            ready = n["down"] is None or time.time() - n["down"] < NOT_READY_S
            safe = ready and NODE_MB - RESERVE_MB - booked >= mem
            why = "-" if safe else (f"booked_ram_{NODE_MB - RESERVE_MB - booked}<{mem}" if ready else "not_ready")
            mine, mine_pc = ([v for v in vs if not v["name"].startswith("d1")] for vs in (on, same))     # d1*: another tenant
            lines.append(f"NODE name={n['name']} host={n['laptop']} safe={int(safe)} why={why} cpus=2 mem_total={NODE_MB} "
                         f"reserve={RESERVE_MB} booked_mem={booked} booked_vcpus={sum(v['vcpus'] for v in on)} "
                         f"guests={len(on)} running={len(on)} tenant_guests={len(mine)} host_tenant_guests={len(mine_pc)} "
                         "group_guests=0 host_group_guests=0")
        r = subprocess.run(["sh", os.path.join(self.opt.kit, "vdc-cluster/scheduler/spread.sh")],
                           input="\n".join(lines) + "\n", capture_output=True, text=True)
        m = re.search(r"^CHOICE (\S+)", r.stdout, re.M)
        return m.group(1) if m else None

    def job(self, kind, target, fn):
        jid = f"{kind.replace('.', '-')}-{len(self.jobs)}"
        j = self.jobs[jid] = dict(id=jid, kind=kind, target=target, tenant=TENANT, username="paasbot", state="started",
                                  created=now(), ended=None, result=None, error=None)

        def run():
            try:
                j["result"] = fn()
                j["state"] = "finished"
            except Exception as e:                                # noqa: BLE001
                j["state"], j["error"] = "failed", str(e)
            j["ended"] = now()
        threading.Thread(target=run, daemon=True).start()
        return 202, {"job": jid, "status_url": f"/tenant/jobs/{jid}"}

    def create_vm(self, name, f):
        try:
            with self.lock:
                node = self.place(name, f["mem_mb"], f["vcpus"])
                if not node:
                    raise RuntimeError(f"no Ready node has {f['mem_mb']} MB RAM free (hubctl nodes)")
                if self.nodes[node]["down"] is not None:          # not yet NotReady: the hub still believes in it
                    raise RuntimeError(f"creating {name} on {node} failed: ssh: connect to host {node}: timed out")
                v = self.vms[name]
                v.update(node=node, ip=f"{SUBNET}.{self.free_ip()}")
            time.sleep(self.opt.host_seconds * 0.2)
            docker("run", "-d", "--name", f"psim-vm-{name}", "--label", "paas-sim=1", "--network", NET, "--ip", v["ip"],
                   "--cap-add", "NET_ADMIN", "--sysctl", "net.ipv4.ip_forward=1", "--memory", "32m", "--init",
                   VM_IMAGE, "sleep", "infinity")
            docker("exec", f"psim-vm-{name}", "iptables", "-t", "nat", "-A", "POSTROUTING", "-j", "MASQUERADE")
            self.ready_at[name] = time.time() + self.opt.host_seconds * 0.4
            v.update(status="active", power="running")
            return dict(name=name, tenant=TENANT, node=node, ip=v["ip"], placement=dict(policy="spread", mode="active"))
        except Exception:
            self.vms[name]["status"] = "error"
            raise

    def delete_vm(self, name):
        v = self.vms[name]
        if self.lost(v):
            time.sleep(5)                                         # "warning: NODE unreachable, removing from registry"
        for c in list(v["containers"].values()):
            docker("rm", "-f", c["docker"], check=False)
        docker("rm", "-f", f"psim-vm-{name}", check=False)
        with self.lock:
            del self.vms[name]
            for p in [p for p, d in self.ports.items() if d["target"] == name]:
                del self.ports[p]                                 # the hub: "tenant ports released"
        return dict(deleted=name)

    def set_node(self, name, down):
        n = self.nodes[name]
        if (n["down"] is not None) == down:
            return
        n["down"] = time.time() if down else None
        for v in [v for v in self.vms.values() if v["node"] == name and not v.get("filler")]:
            for cn, ip in [(f"psim-vm-{v['name']}", v["ip"])] + [(c["docker"], c["ip"]) for c in v["containers"].values()]:
                if down:
                    docker("network", "disconnect", "-f", NET, cn, check=False)
                else:
                    docker("network", "connect", "--ip", ip, NET, cn, check=False)

    # ---- SSH to a container host: vdc-host
    def ssh(self, to, cmd):
        ip = to.split("@")[1]
        v = next((v for v in self.vms.values() if v["ip"] == ip and not v.get("filler")), None)
        if v is None or self.lost(v) or v["power"] != "running":
            time.sleep(10)                                        # ConnectTimeout=10
            return 255, f"ssh: connect to host {ip} port 22: Connection timed out"
        if time.time() < self.ready_at.get(v["name"], 0):
            return 255, f"ssh: connect to host {ip} port 22: Connection refused"
        if cmd.startswith("id -u"):
            return 0, "1000\n/usr/bin/doas"
        if cmd == "doas -n true":
            return 0, ""
        if cmd == "doas -n sh -s":
            time.sleep(self.opt.host_seconds * 0.4)               # installing Docker
            return 0, "ok docker (simulated)"
        w = shlex.split(cmd)[3:]
        cs = v["containers"]
        if w[0] == "ps":
            names = {c["docker"]: n for n, c in cs.items()}
            rows = [r.split("\t") for r in docker("ps", "-a", "--filter", "label=paas-sim=1",
                                                  "--format", "{{.Names}}\t{{.State}}\t{{.Status}}").splitlines()]
            return 0, "\n".join(f"{names[r[0]]}\t{r[1]}\t{r[2]}" for r in rows if r[0] in names)
        if w[0] == "run":
            return self.run(v, w[1:])
        c = cs.get(w[1])
        if w[0] == "rm":
            if c:
                docker("rm", "-f", "-v", c["docker"], check=False)
                self.nat(v, c, "-D")
                cs.pop(w[1], None)
            return 0, ""
        if not c:
            return 1, f"Error: No such container: {w[1]}"
        if w[0] in ("start", "stop", "restart"):
            return docker(w[0], c["docker"], check=False)[0], ""
        if w[0] == "logs":
            return docker("logs", "--tail", w[2] if len(w) > 2 else "100", "--timestamps", c["docker"], check=False)
        return 2, f"not simulated: {w}"

    def nat(self, v, c, op):
        for host_port, port in c["ports"]:
            docker("exec", f"psim-vm-{v['name']}", "iptables", "-t", "nat", op, "PREROUTING", "-p", "tcp",
                   "--dport", host_port, "-j", "DNAT", "--to-destination", f"{c['ip']}:{port}", check=False)

    def run(self, v, w):
        name, ports, args, i = None, [], [], 0
        while w[i].startswith("-"):
            k, val = w[i], w[i + 1]
            if k == "--name":
                name = val
            elif k == "-p":
                hp, _, rest = val.partition(":")
                ports.append((hp, rest.split("/")[0]))
            elif k != "--label":
                args += [k, val]
            i += 2
        image, command = IMAGES.get(w[i], w[i]), w[i + 1:]
        if docker("image", "inspect", image, check=False)[0]:
            return 125, f"docker: Error response from daemon: pull access denied for {w[i]}"
        with self.lock:
            used = {c["ip"] for x in self.vms.values() for c in x["containers"].values()}
            ip = next(f"{SUBNET}.{i}" for i in range(128, 250) if f"{SUBNET}.{i}" not in used)
            c = v["containers"][name] = dict(docker=f"psim-{v['name']}-{name}", ip=ip, ports=ports)
        code, out = docker("run", "-d", "--name", c["docker"], "--label", "paas-sim=1", "--network", NET, "--ip", ip,
                           *args, image, *command, check=False)
        if code:
            v["containers"].pop(name, None)
            return code, out
        self.nat(v, c, "-A")
        return 0, out

    # ---- the cloud API
    def vm_out(self, v, state=False, node=False):
        return dict(name=v["name"], tenant=TENANT, flavor=v["flavor"], image="alpine", status=v["status"], ip=v["ip"],
                    vcpus=v["vcpus"], mem_mb=v["mem"], node=v["node"] if node else None, owner="paasbot", error="",
                    created=v["created"], state=("unknown" if self.lost(v) else v["power"]) if state else None)

    def port_out(self, p, d):
        return dict(campus_port=p, protocol="tcp", tenant=TENANT, target=d["target"], port=d["port"],
                    address=self.vms.get(d["target"], {}).get("ip"), connect=f"127.0.0.1:{p}")

    def api(self, m, path, q, body, me):
        p = path.strip("/").split("/")
        if path == "/auth/me":
            return 200, me
        if p[0] == "provider" and me["role"] == "provider" or p[0] == "tenant" and me["role"] == "consumer":
            side, p = p[0], p[1:]
        else:
            return 403, {"detail": "not for this role"}
        state = q.get("state") == "true"
        if p == ["me"]:
            return 200, dict(name=TENANT, subnet=f"{SUBNET}.0/24",
                             quota=dict(max_vms=8, max_vcpus=10, max_mem_mb=5120, max_ports=10, max_ips=2))
        if p == ["flavors"]:
            return 200, FLAVORS
        if p == ["tenants"]:
            return 200, [dict(name=TENANT, internet=True)]
        if p == ["tunnels"]:
            return 200, self.tunnels
        if p == ["access"]:
            return 200, {"guests": [dict(name=n, user="alpine") for n in self.vms]}
        if p == ["keys"]:
            if m == "POST":
                self.keys.append(dict(id="k", comment=body["key"].split()[-1]))
            return (201 if m == "POST" else 200), self.keys
        if p == ["jobs"]:
            return 200, sorted(self.jobs.values(), key=lambda j: j["created"], reverse=True)[:int(q.get("limit", 50))]
        if p[0] == "jobs":
            return (200, self.jobs[p[1]]) if p[1] in self.jobs else (404, {"detail": "no job"})
        if p == ["vms"] and m == "GET":
            vms = list(self.vms.values())
            if state:
                time.sleep(5 * sum(self.lost(v) for v in vms))    # hubctl vms asks every guest's node in turn
            return 200, [self.vm_out(v, state, side == "provider") for v in vms]
        if p == ["vms"]:
            f = next(f for f in FLAVORS if f["name"] == body["flavor"])
            with self.lock:
                if body["name"] in self.vms:
                    return 409, {"detail": f"VM name {body['name']} is taken"}
                if sum(v["mem"] for v in self.vms.values() if v["status"] != "error") + f["mem_mb"] > 5120:
                    return 403, {"detail": "quota exceeded: RAM"}
                self.vms[body["name"]] = dict(name=body["name"], node="hub", mem=0, vcpus=f["vcpus"], flavor=f["name"], ip=None,
                                              status="creating", power="", containers={}, created=now())
            self.vms[body["name"]]["mem"] = f["mem_mb"]
            return self.job("vm.create", body["name"], lambda: self.create_vm(body["name"], f))
        if p[0] == "vms":
            v = self.vms.get(p[1])
            if not v:
                return 404, {"detail": f"no VM {p[1]}"}
            if m == "DELETE":
                v["status"] = "deleting"
                return self.job("vm.delete", p[1], lambda: self.delete_vm(p[1]))
            if p[2:] == ["start"]:
                return self.job("vm.start", p[1], lambda: self.power(v, True))
            if state or m == "GET":
                time.sleep(5 if self.lost(v) else 0)
            return 200, self.vm_out(v, True)
        if p == ["ports"] and m == "GET":
            return 200, [self.port_out(k, d) for k, d in sorted(self.ports.items())]
        if p == ["ports"]:
            time.sleep(0.5)                                       # hubctl over SSH, then the edge is refreshed
            with self.lock:
                if body["target"] not in self.vms:
                    return 409, {"detail": f"{body['target']} is not a guest or address of tenant {TENANT}"}
                if len(self.ports) >= 10:
                    return 403, {"detail": "quota exceeded: ports 11/10"}
                cp = body.get("campus_port") or next(i for i in range(47000, 48000) if i not in self.ports)
                if cp in self.ports:
                    return 409, {"detail": f"campus port {cp} is taken"}
                self.ports[cp] = dict(target=body["target"], port=body["port"])
            return 201, self.port_out(cp, self.ports[cp])
        if p[0] == "ports":
            time.sleep(0.5)
            return (204, None) if self.ports.pop(int(p[1]), None) else (404, {"detail": "no campus port"})
        if p == ["ips"]:
            if m == "POST":
                if len(self.ips) >= 2:
                    return 403, {"detail": "quota exceeded: ips 3/2"}
                if body["ip"] in self.ips or body["ip"] in {v["ip"] for v in self.vms.values()}:
                    return 409, {"detail": f"{body['ip']} is already used"}
                self.ips[body["ip"]] = body.get("note")
            return 200, [dict(ip=i, tenant=TENANT, note=n) for i, n in self.ips.items()]
        if p[0] == "ips":
            return (204, None) if self.ips.pop(p[1], "-") != "-" else (404, {"detail": "no address"})
        return 404, {"detail": f"stand-in API: no {m} {path}"}

    def power(self, v, on):
        v["power"] = "running" if on else "shut off"
        for c in v["containers"].values():
            docker("start" if on else "kill", c["docker"], check=False)
        return {}

    # ---- the campus edge: 127.0.0.1:47xxx -> container host
    async def edge(self):
        servers = {}
        while True:
            for p in [p for p in servers if p not in self.ports]:
                servers.pop(p).close()                            # open connections carry on, as with NAT
            for p in [p for p in list(self.ports) if p not in servers]:
                try:
                    servers[p] = await asyncio.start_server(lambda r, w, p=p: self.forward(p, r, w), "127.0.0.1", p, backlog=512)
                except OSError as e:
                    print("edge:", e, file=sys.stderr)
            await asyncio.sleep(0.05)

    async def forward(self, p, r, w):
        d = self.ports.get(p)
        ip = d and self.vms.get(d["target"], {}).get("ip")
        try:
            r2, w2 = await asyncio.open_connection(ip, d["port"])
        except (OSError, TypeError):
            w.transport.abort()
            return

        async def pump(a, b):
            try:
                while data := await a.read(65536):
                    b.write(data)
                    await b.drain()
            except OSError:
                pass
            finally:
                b.close()
        await asyncio.gather(pump(r, w2), pump(r2, w), return_exceptions=True)


def handler(sim):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *a):
            pass

        def route(self):
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            u = urllib.parse.urlparse(self.path)
            q = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}
            if u.path == "/sim/ssh":
                b = json.loads(raw)
                code, out = sim.ssh(b["to"], b["cmd"])
                return self.ans(200, dict(code=code, out=out))
            if u.path in ("/sim/down", "/sim/up"):
                for name in q["node"].split(","):
                    sim.set_node(name, u.path == "/sim/down")
                return self.ans(200, {})
            if u.path == "/sim/poweroff":
                sim.power(sim.vms[q["vm"]], False)
                return self.ans(200, {})
            if u.path == "/sim/tunnel":
                sim.tunnels.append(dict(vm=q["vm"], protocol="http"))
                return self.ans(200, {})
            if u.path == "/sim/state":
                return self.ans(200, dict(nodes=sim.nodes, vms=sim.vms, ports=sim.ports, ips=sim.ips))
            if u.path == "/auth/token":
                f = urllib.parse.parse_qs(raw.decode())
                user = f.get("username", [""])[0]
                if user not in USERS or f.get("password") != ["sim-password"]:
                    return self.ans(401, {"detail": "wrong username or password"})
                return self.ans(200, {"access_token": "tok-" + user, "token_type": "bearer"})
            me = USERS.get((self.headers.get("Authorization") or "")[len("Bearer tok-"):])
            if not me:
                return self.ans(401, {"detail": "Not authenticated"})
            return self.ans(*sim.api(self.command, u.path, q, json.loads(raw) if raw else {}, me))

        def ans(self, code, obj=None):
            b = json.dumps(obj).encode() if obj is not None else b""
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        do_GET = do_POST = do_DELETE = route
    return H


def build_images():
    for tag, dockerfile, files in ((VM_IMAGE, VM_DOCKERFILE, {}), (APP_IMAGE, APP_DOCKERFILE, {"app.py": APP_PY})):
        if docker("image", "inspect", tag, check=False)[0]:
            with tempfile.TemporaryDirectory() as d:
                for n, t in dict(files, Dockerfile=dockerfile).items():
                    with open(os.path.join(d, n), "w") as f:
                        f.write(t)
                docker("build", "-q", "-t", tag, d)


def serve(opt):
    clean()
    build_images()
    docker("network", "create", "--label", "paas-sim=1", "--subnet", f"{SUBNET}.0/24", "--gateway", GATEWAY, NET)
    tmp = tempfile.mkdtemp(prefix="paas-sim-")
    sim = Cluster(opt)
    api = ThreadingHTTPServer(("127.0.0.1", opt.port + 1), handler(sim))
    api.daemon_threads = True
    threading.Thread(target=api.serve_forever, daemon=True).start()
    threading.Thread(target=lambda: asyncio.run(sim.edge()), daemon=True).start()
    with open(os.path.join(tmp, "ssh.py"), "w") as f:
        f.write(FAKE_SSH)
    base = f"http://127.0.0.1:{opt.port + 1}"
    env = dict(os.environ, VDC_CONTAINERS_SSH=f"{sys.executable} {tmp}/ssh.py {base}")
    log = open(os.path.join(opt.log or tmp, "service.log"), "w")
    procs = [subprocess.Popen([sys.executable, os.path.join(opt.kit, "vdc-containers/vdc_containers.py"), "--api", base, "--bind",
                               "127.0.0.1", "--port", str(opt.port + 2), "--state", tmp + "/state", "--max-hosts", str(opt.max_hosts)],
                              env=env, stdout=log, stderr=log),
             subprocess.Popen([sys.executable, os.path.join(opt.kit, "vdc-portal/portal.py"), "--api", base, "--bind", GATEWAY,
                               "--port", str(opt.port), "--quiet", "--addon", f"containers=http://127.0.0.1:{opt.port + 2}"],
                              stdout=log, stderr=log)]
    stop = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *a: stop.set())
    for _ in range(100):
        try:
            socket.create_connection((GATEWAY, opt.port), 1).close()
            socket.create_connection(("127.0.0.1", opt.port + 2), 1).close()
            break
        except OSError:
            time.sleep(0.1)
    print(f"ready: VDC_API=http://{GATEWAY}:{opt.port} VDC_USER=paasbot VDC_PASS=sim-password", flush=True)
    try:
        while not stop.wait(1):
            if any(p.poll() is not None for p in procs):
                print("a service stopped: see", log.name, file=sys.stderr)
                break
    finally:
        for p in procs:
            p.terminate()
        clean()
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--kit", required=True, help="a clone of the course kit (github.com/rm77/cloud2023)")
    s.add_argument("--nodes", default="hub,hv101,hv102,hv201,hv202")
    s.add_argument("--guests", default="d1vm:hub:256,notesdb:hv101:1024", help="NAME:NODE:MB of guests that take up room")
    s.add_argument("--max-hosts", type=int, default=4)
    s.add_argument("--host-seconds", type=float, default=5, help="how long a new container host takes")
    s.add_argument("--log", help="folder for the services' log")
    for p in (s, sub.add_parser("down"), sub.add_parser("up"), sub.add_parser("state")):
        p.add_argument("--port", type=int, default=18080)
        if p is not s:
            p.add_argument("node", nargs="*")
    sub.add_parser("clean")
    a = ap.parse_args()
    if a.cmd == "serve":
        return serve(a)
    if a.cmd == "clean":
        return clean()
    url = f"http://127.0.0.1:{a.port + 1}/sim/{a.cmd}?node=" + ",".join(a.node)
    print(urllib.request.urlopen(url, timeout=120).read().decode())


if __name__ == "__main__":
    main()
