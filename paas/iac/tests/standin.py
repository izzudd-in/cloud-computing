#!/usr/bin/env python3
"""A stand-in for our cloud on one machine, to test paas/iac against.

Real and unmodified, from the course kit: the cloud API with its worker, the container service and
the portal. The kit's own test double (cloud/tests/fakehub.py) plays the hub. New in this file: every
VM is a small Alpine container with sshd, OpenRC and its own Docker, on the tenant's real subnet, and
the campus ports are forwarded on that subnet's gateway. So Ansible, db.sh, PostgreSQL, the PaaS and
the SaaS all really run; only the hypervisor and the laptops are missing.

    standin.py serve --kit DIR [--first-node hv101]    until stopped; then it removes its containers
    standin.py clean                                   remove what an interrupted run left behind

Run it with a Python that has the packages of the kit's vdc-cluster/cloud/requirements.txt.
Everything it makes in Docker is labelled iac-test=1 (networks and volumes too).
ALPINE_MIRROR=URL takes Alpine's packages from a faster mirror.
Test hooks: POST /sim/place?node=hv201 decides where the next VM goes.
"""
import argparse
import asyncio
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time

NET, SUBNET = "iac-test", "10.100.20"
GATEWAY, MIRROR, REGISTRY = f"{SUBNET}.1", f"{SUBNET}.250", f"{SUBNET}.251"
VM_IMAGE, LABEL = "iac-test-vm:1", "iac-test=1"
PORTAL, API, CONTAINERS, PUSH = 18280, 18281, 18282, 18283
HERE = os.path.dirname(os.path.abspath(__file__))


def docker(*a, check=True):
    r = subprocess.run(["docker", *a], capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"docker {a[0]}: {r.stderr.strip()}")
    return r.stdout.strip()


def clean():
    for c in docker("ps", "-aq", "--filter", f"label={LABEL}").split():
        docker("rm", "-f", "-v", c, check=False)
    docker("network", "rm", NET, check=False)


def serve(opt):
    clean()
    docker("build", "-q", "-f", f"{HERE}/vm.Dockerfile", "-t", VM_IMAGE,
           *(["--build-arg", f"MIRROR={os.environ['ALPINE_MIRROR']}"] if os.environ.get("ALPINE_MIRROR") else []), HERE)
    docker("network", "create", "--label", LABEL, "--subnet", f"{SUBNET}.0/24", "--gateway", GATEWAY, NET)
    # Docker Hub's images are downloaded once and kept in a volume; the SaaS image is pushed to the second one.
    docker("run", "-d", "--name", "iac-test-mirror", "--label", LABEL, "--network", NET, "--ip", MIRROR, "--memory", "128m",
           "-v", "iac-test-mirror:/var/lib/registry", "-e", "REGISTRY_PROXY_REMOTEURL=https://registry-1.docker.io", "registry:2")
    docker("run", "-d", "--name", "iac-test-registry", "--label", LABEL, "--network", NET, "--ip", REGISTRY, "--memory", "128m",
           "-p", f"127.0.0.1:{PUSH}:5000", "registry:2")
    daemon = ('{"registry-mirrors": ["http://%s:5000"], "insecure-registries": ["%s:5000", "%s:5000"], "bip": "172.31.0.1/24"}'
              % (MIRROR, MIRROR, REGISTRY))

    tmp = tempfile.mkdtemp(prefix="iac-test-")
    cloud = os.path.join(opt.kit, "vdc-cluster/cloud")
    sys.path.insert(0, cloud)
    sys.dont_write_bytecode = True
    os.environ.update(VDC_QUEUE_BACKEND="sqlite", VDC_DB=f"sqlite:///{tmp}/cloud.db", VDC_JWT_SECRET="iac-test-" + "x" * 32,
                      VDC_ADMIN_USER="admin", VDC_ADMIN_PASSWORD="sim-password", VDC_EDGE_HOST=GATEWAY,
                      VDC_TUNNEL_DIR=tmp, VDC_API_PORT=str(API))
    import uvicorn
    from app import worker
    from app.infra import labhub
    from app.main import app
    from tests.fakehub import FakeHub

    class Hub(FakeHub):
        """the kit's fake hub, with a container behind every VM"""
        def __init__(self):
            super().__init__()
            self.images["alpine"] = "alpine cloud-init 512 1G alpine abc 100"
            self.nodes = [(n, f"10.20.{n[2:-2]}.101", "52:54:00:21:00:01") for n in opt.nodes.split(",")]
            self.next_node = opt.first_node
            self.ssh_ports = {}

        def registry(self, name):
            if name == "ports":                     # the real hub keeps a guest's port; the fake one renumbers
                return "".join(f"{n} {p}\n" for n, p in self.ssh_ports.items() if n in self.vms)
            return super().registry(name)

        def hubctl(self, a):
            if a[:2] == ["vm", "del"] and a[2] in self.vms:
                docker("rm", "-f", "-v", f"iac-vm-{a[2]}", check=False)
                self.ssh_ports.pop(a[2], None)
            out = super().hubctl(a)
            if a[:2] == ["vm", "add"]:
                v = self.vms[a[3]]
                if self.next_node:
                    v["node"], self.next_node = self.next_node, None
                self.ssh_ports[a[3]] = next(p for p in range(46000, 47000) if p not in self.ssh_ports.values())
                keys = "\n".join(k[3] for k in self.keys.get(a[2], []))
                docker("run", "-d", "--name", f"iac-vm-{a[3]}", "--hostname", a[3], "--label", LABEL, "--privileged",
                       "--cgroupns", "private", "--network", NET, "--ip", v["ip"], "--memory", "900m",
                       "-v", "/var/lib/docker", "-e", f"KEYS={keys}", "-e", f"DAEMON_JSON={daemon}", VM_IMAGE)
            elif a[:2] in (["vm", "start"], ["vm", "stop"]):
                docker(a[1], f"iac-vm-{a[2]}")
            return out

    hub = Hub()
    labhub._run = hub.run

    @app.post("/sim/place")
    def place(node: str):
        hub.next_node = node
        return {}

    async def forward(to, r, w):
        ip, port = to() or (None, None)
        try:
            r2, w2 = await asyncio.open_connection(ip, port)
        except (OSError, TypeError):
            return w.transport.abort()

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

    async def edge():
        servers = {}
        while True:
            want = {p: (lambda n=n: (hub.vms[n]["ip"], 22) if n in hub.vms else None) for n, p in list(hub.ssh_ports.items())}
            want.update({int(p): (lambda r=r: (hub.target_addr(r[1], r[2]), int(r[3]))) for p, r in list(hub.tports.items())})
            for p in [p for p in servers if p not in want]:
                servers.pop(p)[0].close()
            for p in want:
                if p in servers:
                    servers[p][1][0] = want[p]
                    continue
                cell = [want[p]]
                servers[p] = (await asyncio.start_server(lambda r, w, c=cell: forward(c[0], r, w), GATEWAY, p), cell)
            await asyncio.sleep(0.1)

    stop = threading.Event()

    def work():
        while not stop.is_set():
            if not worker.run_one():
                time.sleep(0.2)

    server = uvicorn.Server(uvicorn.Config(app, host=GATEWAY, port=API, log_level="warning"))
    server.install_signal_handlers = lambda: None
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:                      # it makes the tables that the worker reads
        time.sleep(0.1)
    for f in (work, lambda: asyncio.run(edge())):
        threading.Thread(target=f, daemon=True).start()

    import httpx
    base = f"http://{GATEWAY}:{API}"
    token = httpx.post(base + "/auth/token", data=dict(username="admin", password="sim-password")).json()["access_token"]
    admin = {"Authorization": f"Bearer {token}"}
    for m, path, body in (
            ("POST", "/provider/tenants", dict(name="paas", admin_username="pipeline", admin_password="sim-password")),
            ("PUT", "/provider/tenants/paas/quota", dict(max_vms=8, max_vcpus=10, max_mem_mb=5120, max_disk_gb=80, max_ports=10))):
        httpx.request(m, base + path, json=body, headers=admin, timeout=30).raise_for_status()

    log = open(os.path.join(opt.log or tmp, "services.log"), "w")
    run = [sys.executable, "-B"]
    procs = [subprocess.Popen(run + [f"{opt.kit}/vdc-containers/vdc_containers.py", "--api", base, "--bind", "127.0.0.1",
                                     "--port", str(CONTAINERS), "--state", tmp + "/containers", "--max-hosts", "3"], stdout=log, stderr=log),
             subprocess.Popen(run + [f"{opt.kit}/vdc-portal/portal.py", "--api", base, "--bind", GATEWAY, "--port", str(PORTAL),
                                     "--quiet", "--addon", f"containers=http://127.0.0.1:{CONTAINERS}"], stdout=log, stderr=log)]
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *a: stop.set())
    time.sleep(1)
    print(f"ready: VDC_API=http://{GATEWAY}:{PORTAL} VDC_USER=pipeline VDC_PASS=sim-password", flush=True)
    while not stop.wait(1):
        if any(p.poll() is not None for p in procs):
            print("a service stopped: see", log.name, file=sys.stderr)
            break
    for p in procs:
        p.terminate()
    clean()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--kit", required=True, help="a clone of the course kit (github.com/rm77/cloud2023)")
    s.add_argument("--nodes", default="hv101,hv201")
    s.add_argument("--first-node", default="hv101", help="where the first VM goes")
    s.add_argument("--log", help="folder for the services' log")
    sub.add_parser("clean")
    a = ap.parse_args()
    serve(a) if a.cmd == "serve" else clean()


if __name__ == "__main__":
    main()
