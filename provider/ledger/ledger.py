#!/usr/bin/env python3
"""The contribution ledger: for each laptop, the VM-hours it hosted and the VM-hours its owner's work used.

    VDC_API=http://<hub>:36100 VDC_USER=<provider or meter login> VDC_PASS=... \
      python3 provider/ledger/ledger.py -o evidence/provider/ledger

It only reads the cloud API, as a provider. Nothing has to run beforehand: every VM's create job names the
node it went to, and its delete job says when it ended, so the ledger goes back to the first VM.
Writes ledger.md (for the report) and ledger.csv (one line per VM).

owners.json next to this file says whose laptop is whose, and whose work each VM was: patterns on
TENANT/VM, the first match counts, shares add up to 1.

Known limit: a VM counts as hosted from its creation to its deletion, also while its laptop was unplugged.
The total that the cloud metered (only running VMs, every 5 minutes) is printed next to it, so the
difference is visible.
"""
import argparse
import csv
import fnmatch
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))


def when(text):
    t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def laptop(node):
    m = re.fullmatch(r"hub|hv(\d+)\d\d", node or "")
    return (m[1] or "1") if m else "?"


def lives(jobs, vms, until):
    """[(tenant, vm, node, start, end)], from the jobs, oldest first; VMs without a create job are returned apart"""
    open_, done = {}, []
    for j in sorted((j for j in jobs if j["state"] == "finished" and j.get("ended")), key=lambda j: when(j["ended"])):
        if j["kind"] == "vm.create":
            open_[j["target"]] = (j["tenant"], j["target"], (j.get("result") or {}).get("node"), when(j["ended"]))
        elif j["kind"] == "vm.delete" and j["target"] in open_:
            done.append((*open_.pop(j["target"]), when(j["ended"])))
    now = {v["name"] for v in vms}
    gone = [n for n in open_ if n not in now]              # deleted without a job: we can't tell when
    done += [(*v, until) for n, v in open_.items() if n in now]
    return done, sorted(now - set(open_)), gone


def shares(owners, tenant, vm):
    for pattern, share in owners["work"].items():
        if fnmatch.fnmatch(f"{tenant}/{vm}", pattern):
            return share
    return {"?": 1}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("-o", "--out", required=True, help="folder for ledger.md and ledger.csv")
    ap.add_argument("--owners", default=os.path.join(HERE, "owners.json"))
    a = ap.parse_args()
    owners = json.load(open(a.owners))
    api = os.environ["VDC_API"].rstrip("/")
    form = urllib.parse.urlencode({"username": os.environ["VDC_USER"], "password": os.environ["VDC_PASS"]}).encode()
    token = json.load(urllib.request.urlopen(api + "/auth/token", form, timeout=30))["access_token"]

    def get(path):
        return json.load(urllib.request.urlopen(urllib.request.Request(api + path, headers={"Authorization": f"Bearer {token}"}), timeout=60))

    until = datetime.now(timezone.utc)
    jobs = get("/provider/jobs?limit=500")
    if len(jobs) == 500:
        print("warning: the API returns at most 500 jobs, so the oldest VMs may be missing", file=sys.stderr)
    rows, unknown, gone = lives(jobs, get("/provider/vms"), until)
    metered = sum(x["vm_hours"] for x in get("/provider/usage")["lines"])

    hosted, used, guests = defaultdict(float), defaultdict(float), defaultdict(float)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "ledger.csv"), "w", newline="") as f:
        out = csv.writer(f)
        out.writerow(["tenant", "vm", "node", "laptop", "start", "end", "vm_hours", "work_of"])
        for tenant, vm, node, start, end in sorted(rows, key=lambda r: r[3]):
            hours, share = (end - start).total_seconds() / 3600, shares(owners, tenant, vm)
            hosted[laptop(node)] += hours
            for who, part in share.items():
                used[who] += hours * part
                if who != laptop(node):
                    guests[laptop(node)] += hours * part
            out.writerow([tenant, vm, node, laptop(node), f"{start:%F %T}", f"{end:%F %T}", f"{hours:.2f}",
                          " ".join(f"{w}:{p:g}" for w, p in share.items())])
    total = sum(hosted.values())
    lines = [f"From the first VM to {until:%Y-%m-%d %H:%M} UTC. Made by `provider/ledger/ledger.py`; shares of the work: `provider/ledger/owners.json`.", "",
             "| Laptop | Owner | VM-hours hosted | of which for the other's work | VM-hours its owner's work used | hosted − used |",
             "|---|---|---:|---:|---:|---:|"]
    for lap in sorted(set(hosted) | set(used) | set(owners["laptops"])):
        lines.append(f"| {lap} | {owners['laptops'].get(lap, '?')} | {hosted[lap]:.1f} | {guests[lap]:.1f} | {used[lap]:.1f} | {hosted[lap] - used[lap]:+.1f} |")
    lines += [f"| all | | {total:.1f} | | {sum(used.values()):.1f} | |", "",
              f"The cloud metered {metered:.1f} VM-hours: it counts only running VMs. The rest is time in which VMs were off or their laptop was away."]
    if unknown:
        lines.append(f"Not counted, because no job says when they were made: {', '.join(unknown)}.")
    if gone:
        lines.append(f"Not counted, because no job says when they were deleted: {', '.join(gone)}.")
    with open(os.path.join(a.out, "ledger.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
