#!/usr/bin/env bash
# All PaaS tests, on this machine, without touching the cluster:
#   paas/tests/run.sh                 everything (about 40 minutes)
#   paas/tests/run.sh Recovery        one class, or Class.test_name
#   KIT=/path/to/cloud2023 paas/tests/run.sh     use this clone of the course kit instead of fetching it
# Needs Docker, Python 3 with PyYAML, git, and about 500 MB of free memory.
set -euo pipefail
cd "$(dirname "$0")"
if [ -z "${KIT:-}" ]; then
  KIT=$(mktemp -d); trap 'rm -rf "$KIT"' EXIT
  git clone -q https://github.com/rm77/cloud2023 "$KIT" && git -C "$KIT" checkout -q 5c4bb73
fi
export KIT PYTHONDONTWRITEBYTECODE=1
echo "# $(date -Iseconds)  $(git rev-parse --short HEAD)$(git diff --quiet HEAD -- .. || echo ' + local changes')  kit $(git -C "$KIT" rev-parse --short HEAD)"
for t in test_*.py; do
  if [ $# -gt 0 ]; then
    grep -q "class ${1%%.*}(" "$t" || continue
  fi
  python3 -u "$t" "$@"
done
