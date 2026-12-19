#!/usr/bin/env bash
# pipeline.sh STAGE - the PaaS/SaaS pipeline's logic, so it runs the same on the runner and by hand.
#
#   check   offline: paas.py compiles, paas.yaml is well formed          (every PR and push)
#   plan    what a merge would change, nothing touched                   (PR)
#   apply   make the PaaS tenant match paas.yaml, then smoke             (push to main = release)
#   smoke   every app URL answers HTTP 200                               (after apply)
#   drift   fail (exit 2) if the tenant no longer matches main           (every night)
#
# Needs: python3 with PyYAML, curl. Environment: VDC_API, VDC_CONTAINERS, VDC_USER, VDC_PASS
# (pipeline secrets/variables, or PAAS_ENV_FILE=file by hand).
# PAAS_RELEASE_APPS="saas ..." : git apps that follow this repository; they get --rev APP=$GITHUB_SHA,
#                                so a push to main rolls out exactly that commit.
# PAAS_SMOKE_URLS="u1 u2"      : test hook, check these instead of the apps' URLs.
set -uo pipefail
cd "$(dirname "$0")/.."
FILE=${PAAS_FILE:-paas/paas.yaml}
PAAS=(python3 paas/paas.py)
[ -n "${PAAS_ENV_FILE:-}" ] && PAAS+=(--env-file "$PAAS_ENV_FILE")
REV=()
if [ -n "${GITHUB_SHA:-}" ]; then
  for app in ${PAAS_RELEASE_APPS:-}; do REV+=(--rev "$app=$GITHUB_SHA"); done
fi
summary() {   # TITLE FILE: into the GitHub job summary when there is one
  [ -n "${GITHUB_STEP_SUMMARY:-}" ] || return 0
  { echo "### $1"; echo '```'; cat "$2"; echo '```'; } >>"$GITHUB_STEP_SUMMARY"
}
tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT

smoke() {
  local urls fail=0 u code
  urls=${PAAS_SMOKE_URLS:-$("${PAAS[@]}" urls -f "$FILE" "${REV[@]}")} || return 1
  [ -n "$urls" ] || { echo "smoke: no URLs"; return 1; }
  for u in $urls; do
    for _ in 1 2 3 4 5 6 7 8 9 10; do      # a fresh replica may need a few seconds (git clone, pip)
      code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$u"); [ "$code" = 200 ] && break; sleep 6
    done
    if [ "$code" = 200 ]; then echo "ok    $u"; else echo "FAIL  $u ($code)"; fail=1; fi
  done
  return $fail
}

case ${1:-} in
  check)
    python3 -m py_compile paas/paas.py && "${PAAS[@]}" validate -f "$FILE" ;;
  plan)
    "${PAAS[@]}" plan -f "$FILE" "${REV[@]}" | tee "$tmp"; rc=${PIPESTATUS[0]}
    summary "Plan" "$tmp"; exit "$rc" ;;
  apply)
    "${PAAS[@]}" apply -f "$FILE" "${REV[@]}" | tee "$tmp"; rc=${PIPESTATUS[0]}
    summary "Apply" "$tmp"; [ "$rc" = 0 ] || exit "$rc"
    smoke | tee "$tmp"; rc=${PIPESTATUS[0]}; summary "Smoke test" "$tmp"; exit "$rc" ;;
  smoke)
    smoke ;;
  drift)
    "${PAAS[@]}" plan -f "$FILE" "${REV[@]}" --exit-code | tee "$tmp"; rc=${PIPESTATUS[0]}
    summary "Drift check" "$tmp"
    [ "$rc" = 2 ] && echo "::error::the PaaS tenant differs from main: run the pipeline's apply"
    exit "$rc" ;;
  *) sed -n '2,16p' "$0"; exit 1 ;;
esac
