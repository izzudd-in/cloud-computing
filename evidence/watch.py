#!/usr/bin/env python3
"""Asks the app one question per second and says how long it was away. For the laptop pull.

    APP_URL=http://<hub>:47xxx evidence/watch.py -o evidence/paas/cluster-laptop-pull/watch.csv

Start it before the pull, stop it with Ctrl-C when all is well again. /ready goes through the router and a
replica to the database, so 200 means that the whole app works. The file has no address in it.
The summary is also written next to it, as watch.txt. Every question is a new connection with at most 3 seconds, like a browser that tries again.
"""
import argparse
import os
import sys
import time
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser(description="How long was the app away?")
    parser.add_argument("-o", "--out", required=True, help="CSV: time, status (0 = no answer), seconds")
    parser.add_argument("--path", default="/ready")
    options = parser.parse_args()
    url = os.environ.get("APP_URL") or sys.exit("Set APP_URL")
    os.makedirs(os.path.dirname(options.out) or ".", exist_ok=True)
    asked = failed = 0
    away_since = None
    outages = []
    with open(options.out, "x") as out:
        print("time,status,seconds", file=out)
        try:
            while True:
                start = time.time()
                try:
                    with urllib.request.urlopen(url.rstrip("/") + options.path, timeout=3) as answer:
                        status = answer.status
                except urllib.error.HTTPError as error:
                    status = error.code
                except OSError:
                    status = 0
                took = time.time() - start
                clock = time.strftime("%H:%M:%S", time.localtime(start))
                print(f"{clock},{status},{took:.2f}", file=out, flush=True)
                asked += 1
                if status != 200:
                    failed += 1
                    if away_since is None:
                        away_since = start
                        print(f"{clock}  DOWN (status {status})", flush=True)
                elif away_since is not None:
                    outages.append((away_since, start))
                    print(f"{clock}  back after {start - away_since:.0f} s", flush=True)
                    away_since = None
                time.sleep(max(0, 1 - took))
        except KeyboardInterrupt:
            pass
    summary = [f"{asked} questions, {failed} not answered with 200"]
    for since, until in outages:
        summary.append(f"away from {time.strftime('%H:%M:%S', time.localtime(since))} for {until - since:.0f} s")
    if away_since is not None:
        summary.append("STILL AWAY when stopped")
    summary.append(f"longest time away: {max((b - a for a, b in outages), default=0):.0f} s")
    with open(os.path.splitext(options.out)[0] + ".txt", "w") as out:
        print("\n".join(summary), file=out)
    print("\n" + "\n".join(summary))


if __name__ == "__main__":
    main()
