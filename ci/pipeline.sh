#!/usr/bin/env bash
# The infrastructure pipeline's stages, so that they run the same on the runner and by hand.
#
#   pipeline.sh check    offline: every script, playbook and workflow is well formed, paas.yaml is valid
#   pipeline.sh plan     what an apply would change; changes nothing. The pull request shows it
#   pipeline.sh apply    make the tenant match this repository, then check that every app answers
#   pipeline.sh verify   idempotence: a new plan has nothing left to do, and a second apply changes nothing.
#                        Exit 2 if not, which fails the pipeline
#   pipeline.sh drift    for the night: exit 2 if the tenant no longer matches main
#
# Environment: what paas/iac/run.sh needs (VDC_API, VDC_USER, VDC_PASS, the SaaS settings), or
# PAAS_ENV_FILE=file by hand. `ci/check-setup.sh` says what is missing.
#   TENANT_SSH_KEY   the private key for the database VM itself (a secret), instead of VDC_SSH_KEY=file
#
# The logs of a public repository are public: everything these stages print goes through `clean`.
set -uo pipefail
cd "$(dirname "$0")/.."

clean() { PYTHONUNBUFFERED=1 python3 ci/clean.py; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
export PATH="${VDC_CI_VENV:-$HOME/vdc-ci}/bin:$PATH"      # Ansible, and a python3 with PyYAML
export PAAS_FILE=${PAAS_FILE:-$PWD/paas/paas.yaml}

if [ -n "${TENANT_SSH_KEY:-}" ]; then
  (umask 077; printf '%s\n' "$TENANT_SSH_KEY" | tr -d '\r' >"$tmp/key")
  export VDC_SSH_KEY=$tmp/key
  unset TENANT_SSH_KEY
fi

# run TITLE COMMAND...: show the output, keep it for the job summary (and the pull request), return its status
run() {
  local title=$1 rc; shift
  echo "== $title"
  "$@" 2>&1 | clean | tee "$tmp/out"; rc=${PIPESTATUS[0]}
  local verdict="exit $rc"
  [ "$rc" = 0 ] && verdict="ok"
  { echo "### $title: $verdict"; echo; ci/summary.sh <"$tmp/out"; } >"$tmp/summary"
  [ -z "${GITHUB_STEP_SUMMARY:-}" ] || cat "$tmp/summary" >>"$GITHUB_STEP_SUMMARY"
  [ -z "${PLAN_FILE:-}" ] || cp "$tmp/summary" "$PLAN_FILE"
  return "$rc"
}

smoke() {
  local urls u code fail=0
  urls=$(python3 paas/paas.py ${PAAS_ENV_FILE:+--env-file "$PAAS_ENV_FILE"} urls -f "$PAAS_FILE") || return 1
  [ -n "$urls" ] || { echo "no URLs"; return 1; }
  for u in $urls; do
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$u"); [ "$code" = 200 ] && break; sleep 6
    done
    if [ "$code" = 200 ]; then echo "ok    $u"; else echo "FAIL  $u ($code)"; fail=1; fi
  done
  return $fail
}

check() {
  local f
  for f in ci/*.sh paas/*.sh paas/iac/*.sh paas/iac/tests/*.sh saas/*.sh saas/*/*.sh; do bash -n "$f" || return 1; done
  sh -n paas/iac/files/inspect.sh || return 1
  # compiled in memory: no __pycache__ in the checkout
  python3 - ci/*.py paas/*.py paas/*/*.py <<'PY' || return 1
import sys
for f in sys.argv[1:]:
    compile(open(f).read(), f, "exec")
print(f"{len(sys.argv) - 1} Python files compile")
PY
  python3 paas/paas.py validate -f "$PAAS_FILE" || return 1
  (cd paas/iac && PYTHONWARNINGS=ignore ansible-playbook --syntax-check site.yml)
}

case ${1:-} in
  check) run "Check" check ;;
  plan)
    run "Plan: what a merge would change" paas/iac/run.sh plan; rc=$?
    [ "$rc" = 2 ] && grep -q '^plan: ' "$tmp/out" && rc=0      # changes to make are no failure here
    exit "$rc" ;;
  apply)
    run "Apply" paas/iac/run.sh apply && run "Every app answers" smoke ;;
  verify)
    run "Idempotence check" paas/iac/run.sh verify; rc=$?
    [ "$rc" = 0 ] || echo "::error::the tenant still differs after an apply: see the steps above"
    exit "$rc" ;;
  drift)
    run "Drift check" paas/iac/run.sh plan; rc=$?
    [ "$rc" = 0 ] || echo "::error::the tenant differs from main: Actions > paas > Run workflow > apply puts it back"
    exit "$rc" ;;
  *) sed -n '2,17p' ci/pipeline.sh; exit 1 ;;
esac
