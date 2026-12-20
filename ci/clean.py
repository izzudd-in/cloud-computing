#!/usr/bin/env python3
"""Filter for everything the pipeline prints: its logs are public, our addresses and secrets are not.

Reads stdin, writes stdout. Replaced are the values of the pipeline's secrets, the hub's address, and
any other IPv4 address that isn't one of the lab's own (the rule of mask-ips.pl, which it uses as a model).
GitHub masks secrets in logs by itself, but not in job summaries or comments, and only as whole values.
"""
import os
import re
import sys
import urllib.parse

SECRET = re.compile(r"^(VDC_PASS|VDC_METER_PASSWORD|.*(_SECRET_KEY|_USAGE_TOKEN|_DATABASE_URL)|GH_TOKEN|GITHUB_TOKEN)$")
OWN = re.compile(r"^(10\.20\.|10\.19\.0\.|10\.(1\d\d|2[0-4]\d|25[0-4])\.20\.|127\.|0\.0\.0\.0$|255\.)")

words = {}
for name, value in os.environ.items():
    if SECRET.match(name) and len(value) >= 6:
        words[value] = f"<{name}>"
        password = re.search(r"://[^:/@]+:([^@]+)@", value)
        if password:
            words[password[1]] = "<password>"
for name in ("VDC_API", "VDC_CONTAINERS", "VDC_SSH_HOST", "PRODUCTION_URL", "STAGING_URL"):
    value = os.environ.get(name, "")
    host = urllib.parse.urlparse(value).hostname if "://" in value else value
    if host and host not in ("127.0.0.1", "localhost"):
        words[host] = "<hub>"
replace = re.compile("|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))) if words else None
address = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")

for line in sys.stdin:
    if replace:
        line = replace.sub(lambda m: words[m[0]], line)
    sys.stdout.write(address.sub(lambda m: m[0] if OWN.match(m[0]) else "<ip>", line))
    sys.stdout.flush()
