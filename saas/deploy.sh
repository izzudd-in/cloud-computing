#!/usr/bin/env bash
# Deploys the SaaS through the PaaS CLI. Every call to that CLI is in this file.
#
#   deploy.sh setup <app> <image> [replicas]   from nothing to running; safe to repeat
#   deploy.sh configure <app>                  pass the settings below to the PaaS
#   deploy.sh deploy <app> <image>             rolling update to <image>
#   deploy.sh smoke <version>                  check that APP_URL serves <version>
#   deploy.sh version                          print the version APP_URL serves now
#   deploy.sh scale <app> <replicas>
#   deploy.sh logs <app>
#
# Environment:
#   PAAS_CLI        the CLI's name or path, with arguments if needed (default: paas)
#   APP_URL         the app's campus URL, for setup, smoke and version
#   DATABASE_URL, SECRET_KEY, USAGE_TOKEN, COOKIE_SECURE, DB_POOL_MAX
#                   settings for the app; the first two are required to configure it
#   SMOKE_TIMEOUT   seconds to wait for the new version everywhere (default: 120)
set -euo pipefail

read -ra paas_cli <<<"${PAAS_CLI:-paas}"
paas() { "${paas_cli[@]}" "$@"; }

say() { echo "[$(date +%H:%M:%S)] $*"; }
fail() { say "FAILED: $*" >&2; exit 1; }
fetch() { curl --silent --show-error --fail --max-time 5 "${APP_URL:?Set APP_URL}$1"; }

version() {
  fetch /health 2>/dev/null | sed -n 's/.*"version": *"\([0-9a-zA-Z._-]*\)".*/\1/p'
}

configure() {
  : "${DATABASE_URL:?Set DATABASE_URL}" "${SECRET_KEY:?Set SECRET_KEY}"
  local key
  for key in DATABASE_URL SECRET_KEY USAGE_TOKEN COOKIE_SECURE DB_POOL_MAX; do
    if [ -n "${!key:-}" ]; then
      say "env $1 $key=(hidden)"
      paas env "$1" "$key=${!key}" >/dev/null || fail "the PaaS refused $key"
    fi
  done
}

deploy() {
  say "deploy $1 ${2##*/}"
  # The PaaS keeps an app's settings across deploys. An APP_VERSION from an earlier deploy from git would
  # hide the one the image has, and the smoke test would never see the new version: the tag says it.
  paas deploy "$1" "$2" --env "APP_VERSION=${2##*:}"
}

smoke() {
  local wanted="$1" seen streak=0 deadline=$((SECONDS + ${SMOKE_TIMEOUT:-120}))
  # Replicas take turns answering, so one good reply says little about the others.
  while [ "$streak" -lt 10 ]; do
    [ "$SECONDS" -lt "$deadline" ] || fail "expected version $wanted, last saw '${seen:-no answer}'"
    seen="$(version || true)"
    if [ "$seen" = "$wanted" ]; then streak=$((streak + 1)); else streak=0; sleep 1; fi
  done
  say "/health: 10 replies in a row from version $wanted"
  fetch /ready >/dev/null || fail "/ready: the app cannot reach its database"
  say "/ready: the database answers"
  local page
  page="$(fetch /login)" || fail "/login does not load"
  grep -q '<h1>Log in to Notes</h1>' <<<"$page" || fail "/login is not the login page"
  say "/login: the page is complete"
}

command="${1:-}"
[ $# -gt 0 ] && shift
case "$command" in
  setup)
    app="${1:?app}" image="${2:?image}"
    running="$(version || true)"
    configure "$app"
    deploy "$app" "$image"
    # Only on creation. Afterwards the number of replicas belongs to the scaling loop.
    [ -n "$running" ] || paas scale "$app" "${3:-2}"
    smoke "${image##*:}"
    ;;
  configure) configure "${1:?app}" ;;
  deploy) deploy "${1:?app}" "${2:?image}" ;;
  smoke) smoke "${1:?version}" ;;
  version) version ;;
  scale) paas scale "${1:?app}" "${2:?replicas}" ;;
  logs) paas logs "${1:?app}" ;;
  *) sed -n '2,20p' "$0"; exit 2 ;;
esac
