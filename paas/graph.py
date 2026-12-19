#!/usr/bin/env python3
"""One graph of a load test: request rate, replicas and container hosts over the same time.

    graph.py --scaling scaling.csv --load DIR/timeline.csv --app saas --title "..." -o scaling.svg

scaling.csv comes from `paas autoscale --csv`, timeline.csv from saas/scripts/loadtest.sh. Only what
is in those files is drawn. Writes an SVG (open it in a browser; Inkscape or a browser makes a PDF).
loadgraph.sh runs the load test and calls this. Standard library only.
"""
import argparse
import csv
import math
import time
from html import escape

BLUE, ORANGE, AQUA, RED = "#257de0", "#f47230", "#00b894", "#dc3c3d"
INK, SOFT, GRID, WASH = "#191919", "#666666", "#e6e6e6", "#d9d9d9"
W, LEFT, RIGHT = 960, 60, 130
PANELS = ((96, 190), (336, 90), (476, 90))                  # (top, height)


def nice(top):
    """round axis steps, about four"""
    raw = max(top, 1) / 4
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    step = max(1, step)
    return step, step * math.ceil(max(top, 1) / step)


def steps(points, x, y, end):
    """a line for a whole number: level until it changes"""
    d = f"M{x(points[0][0]):.1f},{y(points[0][1]):.1f}"
    for t, v in points[1:]:
        d += f"H{x(t):.1f}V{y(v):.1f}"
    return d + f"H{x(end):.1f}"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--scaling", required=True)
    ap.add_argument("--load", help="timeline.csv of loadtest.sh")
    ap.add_argument("--app", required=True)
    ap.add_argument("--title", default="Load test")
    ap.add_argument("-o", "--out", default="scaling.svg")
    a = ap.parse_args()
    with open(a.scaling, newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["app"] == a.app]
    if len(rows) < 2:
        raise SystemExit(f"graph: {a.scaling} has no measurements of {a.app}")
    load = []
    if a.load:
        with open(a.load, newline="") as f:
            load = [(int(r["second"]), int(r["responses"]), int(r["failures"])) for r in csv.DictReader(f)]
    t0, t1 = float(rows[0]["time"]), float(rows[-1]["time"])
    if load and (load[-1][0] < t0 or load[0][0] > t1):
        raise SystemExit("graph: the two files are from different times")
    rate = [(float(r["time"]), float(r["requests_per_second"])) for r in rows if r["requests_per_second"]]
    replicas = [(float(r["time"]), int(r["replicas"])) for r in rows]
    hosts = [(float(r["time"]), int(r["hosts"])) for r in rows]
    by_second = {s: n for s, n, _ in load}
    # 5 s means of the load test, so that both rates are about as smooth; no responses = 0
    sent = [(s, sum(by_second.get(s + k, 0) for k in range(-2, 3)) / 5) for s in range(load[0][0], load[-1][0] + 1)] if load else []

    def x(t):
        return LEFT + (W - LEFT - RIGHT) * (min(max(t, t0), t1) - t0) / (t1 - t0)
    out = []

    def text(px, py, s, size=12, color=SOFT, anchor="start", weight=400):
        out.append(f'<text x="{px:.1f}" y="{py:.1f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" '
                   f'font-weight="{weight}">{escape(str(s))}</text>')

    def panel(k, name, top):
        y0, h = PANELS[k]
        step, limit = nice(top)

        def y(v):
            return y0 + h - h * v / limit
        text(LEFT, y0 - 12, name, 13, INK, weight=600)
        for i in range(round(limit / step) + 1):
            v = i * step
            out.append(f'<path d="M{LEFT},{y(v):.1f}H{W - RIGHT}" stroke="{GRID}"/>')
            text(LEFT - 8, y(v) + 4, f"{v:,.0f}", anchor="end")
        return y

    def line(d, color):
        out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')

    def peak(points, y, what):
        t, v = max(points, key=lambda p: p[1])
        text(W - RIGHT + 12, y(v) + 4, f"{what} {v:,.0f}", color=INK)

    text(LEFT, 30, a.title, 18, INK, weight=600)
    failed = sum(n for _, _, n in load)
    start = time.strftime("%Y-%m-%d %H:%M:%S %z", time.localtime(t0))
    text(LEFT, 50, f"App {a.app}, from {start}" + (f". {sum(by_second.values()):,} responses to the load test, {failed:,} not 200" if load else ""))

    y = panel(0, "Requests per second", max([v for _, v in rate + sent] or [1]))
    if sent:
        out.append(f'<path d="M{x(sent[0][0]):.1f},{y(0):.1f}' + "".join(f"L{x(t):.1f},{y(v):.1f}" for t, v in sent)
                   + f'L{x(sent[-1][0]):.1f},{y(0):.1f}Z" fill="{WASH}"/>')
        ly = PANELS[0][0] - 16
        out.append(f'<rect x="{LEFT + 190}" y="{ly - 4}" width="16" height="10" fill="{WASH}"/>')
        text(LEFT + 212, ly + 5, "answered, load generator (5 s mean)")
        out.append(f'<path d="M{LEFT + 440},{ly + 1}h16" stroke="{BLUE}" stroke-width="2"/>')
        text(LEFT + 462, ly + 5, "measured at the router")
    if rate:
        line("M" + "L".join(f"{x(t):.1f},{y(v):.1f}" for t, v in rate), BLUE)
        peak(rate, y, "peak")
    bad = [(s, n) for s, _, n in load if n]
    for s, n in bad:
        out.append(f'<path d="M{x(s):.1f},{y(0):.1f}v8" stroke="{RED}" stroke-width="2"><title>{n} failed</title></path>')
    if bad:
        text(W - RIGHT + 12, y(0) + 10, "| failed requests", color=INK, size=11)
    for k, (name, points, color) in enumerate((("Replicas", replicas, ORANGE), ("Container hosts", hosts, AQUA)), 1):
        y = panel(k, name, max(v for _, v in points))
        line(steps(points, x, y, t1), color)
        peak(points, y, "max")
    # time axis, in minutes since the start
    bottom = PANELS[-1][0] + PANELS[-1][1]
    minutes = (t1 - t0) / 60
    every = next((s for s in (0.5, 1, 2, 5, 10, 15, 30) if minutes / s <= 12), 60)
    for i in range(int(minutes / every) + 1):
        px = x(t0 + i * every * 60)
        out.append(f'<path d="M{px:.1f},{bottom}v5" stroke="{SOFT}"/>')
        text(px, bottom + 20, f"{i * every:g}", anchor="middle")
    text(LEFT, bottom + 42, "Minutes since the start")
    with open(a.out, "w") as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {bottom + 56}" role="img" aria-label="{escape(a.title, quote=True)}" '
                'font-family="system-ui, sans-serif"><rect width="100%" height="100%" fill="#ffffff"/>\n' + "\n".join(out) + "\n</svg>\n")
    print(f"{a.out}: {minutes:.1f} min, replicas {min(v for _, v in replicas)}-{max(v for _, v in replicas)}, "
          f"hosts {min(v for _, v in hosts)}-{max(v for _, v in hosts)}, {failed} failed responses")


if __name__ == "__main__":
    main()
