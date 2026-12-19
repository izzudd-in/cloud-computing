#!/usr/bin/env python3
"""Print usage per customer, read from the running app.

    APP_URL=... USAGE_TOKEN=... scripts/usage.py                        the whole report as JSON
    scripts/usage.py --metric requests                                  one number, all customers
    scripts/usage.py --metric notes --customer <customer_id>            one number, one customer
    scripts/usage.py --since 2026-12-21T01:00Z --until 2026-12-21T04:00Z

Requests are counted per UTC hour, so --since and --until should be whole hours.
Exits with status 1 and a message on stderr if the usage cannot be read.
Needs only Python, no packages.
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


def main():
    parser = argparse.ArgumentParser(description="Print usage per customer.")
    parser.add_argument("--metric", choices=["requests", "notes"])
    parser.add_argument("--customer", help="a customer_id from the report")
    parser.add_argument("--since", help="start, for example 2026-12-21T01:00Z")
    parser.add_argument("--until", help="end, not included")
    options = parser.parse_args()
    if options.customer and not options.metric:
        parser.error("--customer needs --metric")
    for name in ("APP_URL", "USAGE_TOKEN"):
        if not os.environ.get(name):
            sys.exit(f"Set {name}")

    period = {k: v for k in ("since", "until") if (v := getattr(options, k))}
    request = urllib.request.Request(
        f"{os.environ['APP_URL']}/usage?{urllib.parse.urlencode(period)}",
        headers={"Authorization": f"Bearer {os.environ['USAGE_TOKEN']}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            report = json.load(response)
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        sys.exit(f"Could not read the usage: {error}")

    if not options.metric:
        print(json.dumps(report, indent=2))
    elif not options.customer:
        print(report["total"][options.metric])
    else:
        rows = [r for r in report["customers"] if r["customer_id"] == options.customer]
        if not rows:
            sys.exit("No such customer")
        print(rows[0][options.metric])


if __name__ == "__main__":
    main()
