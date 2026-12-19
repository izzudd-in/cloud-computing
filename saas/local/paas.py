#!/usr/bin/env python3
"""A stand-in for the team's PaaS CLI, for this machine only.

It has the commands the assignment defines, so deploy.sh and the drills can run before the
real PaaS exists. It is not part of any deployment: on the cluster, the SaaS uses the real
CLI and never touches Docker. Its behaviour is what the SaaS expects from the real one:

  * `env` works before the first `deploy`, and setting an unchanged value does nothing.
  * `deploy` on a running app replaces one replica at a time and keeps their number.
    It waits for each new replica's /health and stops if one does not answer.
  * `scale` also replaces replicas that died.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

STATE = Path(os.environ.get("LOCAL_PAAS_STATE", Path.home() / ".cache/notes-local-paas"))
NETWORK = "notes-local"
PORTS = {"saas": 8080, "saas-staging": 8081}
NGINX = "nginx:1.28-alpine"

ROUTER = """
log_format replica '$msec $status $request_method $uri $upstream_addr';
access_log /var/log/nginx/replica.log replica;
upstream app {
%s
}
server {
    listen 80;
    location / {
        proxy_pass http://app;
        proxy_connect_timeout 1s;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
"""


def docker(*args, check=True, **options):
    result = subprocess.run(["docker", *args], capture_output=True, text=True, **options)
    if check and result.returncode:
        sys.exit(f"docker {args[0]}: {result.stderr.strip()}")
    return result.stdout.strip()


class App:
    def __init__(self, name):
        if name not in PORTS:
            sys.exit(f"The local stand-in only knows these apps: {', '.join(PORTS)}")
        self.name = name
        self.file = STATE / f"{name}.json"
        self.state = {"image": None, "env": {}, "replicas": 0}
        if self.file.exists():
            self.state = json.loads(self.file.read_text())

    def save(self):
        STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.file.write_text(json.dumps(self.state))
        self.file.chmod(0o600)

    @property
    def router(self):
        return f"notes-local-{self.name}-router"

    def replica(self, number):
        return f"notes-local-{self.name}-{number}"

    def running(self):
        names = docker("ps", "--format", "{{.Names}}").splitlines()
        return [n for n in range(1, 100) if self.replica(n) in names]

    def start(self, number):
        docker("rm", "-f", self.replica(number), check=False)
        # Values go through the environment, so they do not show up in the process list.
        flags = [flag for key in self.state["env"] for flag in ("-e", key)]
        limits = ("--memory", "192m", "--cpus", "1")
        command = ("run", "-d", "--name", self.replica(number), "--network", NETWORK)
        env = os.environ | self.state["env"]
        docker(*command, *limits, *flags, self.state["image"], env=env)

    def healthy(self, number):
        probe = "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/health', timeout=2)"
        for _ in range(40):
            command = ["docker", "exec", self.replica(number), "python", "-c", probe]
            if subprocess.run(command, capture_output=True).returncode == 0:
                return True
            time.sleep(0.5)
        return False

    def route(self):
        servers = [
            f"    server {self.replica(n)}:8000 max_fails=1 fail_timeout=3s;"
            for n in self.running()
        ]
        if not servers:
            return
        if not docker("ps", "-q", "-f", f"name=^{self.router}$"):
            docker("rm", "-f", self.router, check=False)
            port = f"127.0.0.1:{PORTS[self.name]}:80"
            docker("run", "-d", "--name", self.router, "--network", NETWORK, "-p", port, NGINX)
        write = ["exec", "-i", self.router, "sh", "-c", "cat > /etc/nginx/conf.d/default.conf"]
        docker(*write, input=ROUTER % "\n".join(servers))
        docker("exec", self.router, "nginx", "-s", "reload")

    def replace_all(self):
        for number in self.running():
            docker("stop", self.replica(number))
            self.start(number)
            if not self.healthy(number):
                sys.exit(f"replica {number} did not become healthy; the others were left alone")
            self.route()
            print(f"replica {number} replaced")


def deploy(app, image):
    if app.state["image"] == image and app.running():
        return print("nothing to change")
    app.state["image"] = image
    app.state["replicas"] = app.state["replicas"] or 1
    app.save()
    if app.running():
        app.replace_all()
    else:
        scale(app, app.state["replicas"])


def scale(app, count):
    app.state["replicas"] = int(count)
    app.save()
    running = app.running()
    for number in range(1, int(count) + 1):
        if number not in running:
            app.start(number)
            if not app.healthy(number):
                sys.exit(f"replica {number} did not become healthy")
    extra = [number for number in running if number > int(count)]
    app.route()
    for number in extra:
        docker("stop", app.replica(number))
        docker("rm", app.replica(number))
    if extra:
        app.route()
    print(f"{app.name}: {len(app.running())} replicas")


def env(app, pair):
    key, _, value = pair.partition("=")
    if app.state["env"].get(key) == value:
        return print("nothing to change")
    app.state["env"][key] = value
    app.save()
    app.replace_all()


def logs(app):
    for number in app.running():
        result = subprocess.run(
            ["docker", "logs", app.replica(number)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for line in result.stdout.splitlines():
            print(f"{number} | {line}")


def delete(app):
    for number in range(1, 100):
        if docker("ps", "-aq", "-f", f"name=^{app.replica(number)}$"):
            docker("rm", "-f", app.replica(number))
    docker("rm", "-f", app.router, check=False)
    app.file.unlink(missing_ok=True)


def show():
    for name, port in PORTS.items():
        app = App(name)
        if app.state["image"]:
            url = f"http://localhost:{port}"
            print(f"{name}\t{app.state['image']}\t{len(app.running())} replicas\t{url}")


COMMANDS = {"deploy": deploy, "scale": scale, "env": env, "logs": logs, "delete": delete}

if __name__ == "__main__":
    command, *arguments = sys.argv[1:] or ["help"]
    if command == "list":
        show()
    elif command in COMMANDS and arguments:
        COMMANDS[command](App(arguments[0]), *arguments[1:])
    else:
        sys.exit("usage: paas.py deploy|scale|logs|env|delete <app> [argument], or paas.py list")
