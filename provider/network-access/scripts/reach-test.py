#!/usr/bin/env python3
"""Campus reachability test for the hub host, before the cluster exists.

Answers: can another campus PC reach the candidate hub host on the ports the kit will use?
(Wi-Fi client isolation and campus firewalls between subnets are the usual blockers.)

On the candidate hub host (no root needed, ports are > 1024):
    python3 reach-test.py listen
On another campus PC (or a remote laptop that will join by WireGuard):
    python3 reach-test.py probe <hub address>

TCP ports: 36100 API, 8080 portal, 45022 hub SSH, 45222 jump host, 45300 ttyd,
46000 guest SSH, 47000 tenant port. UDP 45820: WireGuard (the listener echoes, so a reply
proves the UDP path both ways). Only sample ports of each range are tested.
Stop the listener (Ctrl-C) before the kit uses these ports.
Output prints the address you typed: mask it (<hub>) before it goes into evidence.
"""
import socket
import sys
import threading

TCP_PORTS = {36100: "cloud API", 8080: "portal", 45022: "hub SSH", 45222: "jump host",
             45300: "web console", 46000: "guest SSH", 47000: "tenant port"}
UDP_PORT, UDP_NAME = 45820, "WireGuard"
TOKEN = b"vdc-reach-test"


def serve_tcp(s, port):
    while True:
        conn, (addr, _) = s.accept()
        print(f"  tcp {port:5d} ({TCP_PORTS[port]}): connection from {addr}", flush=True)
        try:
            conn.sendall(TOKEN + b"\n")
        finally:
            conn.close()


def serve_udp(s):
    while True:
        data, peer = s.recvfrom(256)
        print(f"  udp {UDP_PORT} ({UDP_NAME}): datagram from {peer[0]}", flush=True)
        s.sendto(data, peer)


def listen():
    up = []
    for port in TCP_PORTS:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("0.0.0.0", port))
        except OSError as e:
            print(f"  tcp {port}: cannot listen ({e.strerror}), something already uses it")
            continue
        s.listen()
        threading.Thread(target=serve_tcp, args=(s, port), daemon=True).start()
        up.append(str(port))
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        u.bind(("0.0.0.0", UDP_PORT))
        threading.Thread(target=serve_udp, args=(u,), daemon=True).start()
        up.append(f"udp {UDP_PORT}")
    except OSError as e:
        print(f"  udp {UDP_PORT}: cannot listen ({e.strerror})")
    print(f"listening on tcp {', '.join(up)}; Ctrl-C to stop")
    print("also check the host firewall: sudo ufw status (inactive or these ports allowed)")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass


def probe(host):
    ok = 0
    for port, name in TCP_PORTS.items():
        try:
            with socket.create_connection((host, port), timeout=3) as c:
                c.settimeout(3)
                good = c.recv(64).startswith(TOKEN)
            result = "OK" if good else "OPEN, but not our listener"
            ok += good
        except socket.timeout:
            result = "TIMEOUT (filtered: firewall or Wi-Fi isolation)"
        except ConnectionRefusedError:
            result = "REFUSED (host reachable, listener not running?)"
        except OSError as e:
            result = f"ERROR {e.strerror}"
        print(f"tcp {port:5d} {name:12s} {result}")
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    u.settimeout(3)
    try:
        u.sendto(TOKEN, (host, UDP_PORT))
        good = u.recvfrom(256)[0] == TOKEN
        result = "OK (echo received)" if good else "unexpected reply"
        ok += good
    except socket.timeout:
        result = "NO REPLY (UDP blocked: a WireGuard join from here would fail)"
    except OSError as e:
        result = f"ERROR {e.strerror}"
    print(f"udp {UDP_PORT:5d} {UDP_NAME:12s} {result}")
    total = len(TCP_PORTS) + 1
    print(f"\n{ok}/{total} reachable")
    return 0 if ok == total else 1


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "listen":
        listen()
    elif len(sys.argv) == 3 and sys.argv[1] == "probe":
        sys.exit(probe(sys.argv[2]))
    else:
        sys.exit(__doc__)
