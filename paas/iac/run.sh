#!/usr/bin/env bash
# The whole tenant from one command: database VM, PostgreSQL, PaaS, SaaS. README.md explains it.
#
#   run.sh plan      what an apply would change; changes nothing. Exit 2 if there is something to change
#   run.sh apply     make it so; a second run changes nothing
#   run.sh verify    after an apply: a plan shows nothing left, and another apply changes nothing. Else exit 2
#
# Environment: VDC_API, VDC_USER, VDC_PASS (or PAAS_ENV_FILE=file with those lines)
#   VDC_SSH_KEY      private key that the database VM accepts (default ~/.ssh/id_ed25519)
#   VDC_SSH_DIRECT=1 on the hub laptop, where the campus ports don't work
#   SAAS_IMAGE       only to create a SaaS app that doesn't exist yet
set -euo pipefail
cd "$(dirname "$0")"

if [ -n "${PAAS_ENV_FILE:-}" ]; then      # as paas.py reads it: what is set already wins
  case $PAAS_ENV_FILE in /*) file=$PAAS_ENV_FILE ;; *) file=$OLDPWD/$PAAS_ENV_FILE ;; esac
  while IFS='=' read -r key value; do
    [[ $key =~ ^[A-Z_]+$ ]] && [ -z "${!key:-}" ] && export "$key=$value"
  done <"$file"
fi
PATH="${VDC_CI_VENV:-$HOME/vdc-ci}/bin:$PATH"       # where the kit's setup-runner.sh puts Ansible
command -v ansible-playbook >/dev/null || { echo "no ansible-playbook: see paas/iac/README.md" >&2; exit 1; }
ansible-galaxy collection list community.general 2>/dev/null | grep -q '^community.general' \
  || ansible-galaxy collection install -r requirements.yml >/dev/null
mkdir -p -m 700 "${VDC_SECRETS_DIR:-.secrets}"
export PYTHONWARNINGS=ignore PYTHONDONTWRITEBYTECODE=1

log=$(mktemp); trap 'rm -f "$log"' EXIT
changes() { sed 's/\x1b\[[0-9;]*m//g' "$log" | awk '/changed=/ { for (i = 1; i <= NF; i++) if ($i ~ /^changed=/) n += substr($i, 9) } END { print n + 0 }'; }
play() { ansible-playbook site.yml "$@" | tee "$log"; }

case ${1:-} in
  plan)
    play --check --diff
    n=$(changes)
    if [ "$n" = 0 ]; then echo "plan: nothing to change"; else echo "plan: $n step(s) to change"; exit 2; fi ;;
  apply)
    play
    echo "apply: $(changes) step(s) changed" ;;
  verify)
    play --check --diff
    n=$(changes)
    [ "$n" = 0 ] || { echo "NOT idempotent: after the apply, a plan still has $n step(s) to change"; exit 2; }
    play
    n=$(changes)
    [ "$n" = 0 ] || { echo "NOT idempotent: a second apply changed $n step(s)"; exit 2; }
    echo "verify: a plan shows nothing left to do, and a second apply changed=0" ;;
  *) sed -n '2,13p' run.sh; exit 1 ;;
esac
