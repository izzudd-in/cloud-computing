#!/usr/bin/env bash
# Says which tools and settings the pipelines still miss. Prints names, never values. Exit 1 if any is missing.
#
#   check-setup.sh runner     the tools on this machine (run it as the runner's user), and whether it reaches the cloud
#   check-setup.sh infra      the settings of paas.yml, in the environment
#   check-setup.sh saas       the settings of saas.yml, in the environment
#   check-setup.sh github     the same names in the repository's settings, through `gh`. GitHub shows no values
# Several words are allowed: check-setup.sh runner infra
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH="${VDC_CI_VENV:-$HOME/vdc-ci}/bin:$PATH"

both="VDC_API VDC_USER VDC_PASS PRODUCTION_DATABASE_URL PRODUCTION_SECRET_KEY PRODUCTION_USAGE_TOKEN
      STAGING_DATABASE_URL STAGING_SECRET_KEY STAGING_USAGE_TOKEN"
infra="$both TENANT_SSH_KEY"
saas="$both PRODUCTION_URL STAGING_URL"
saas_variables="PAAS_CLI"
repo=${GITHUB_REPOSITORY:-izzudd-in/cloud-computing}

missing=0
ok() { echo "ok       $*"; }
bad() { echo "MISSING  $*"; missing=$((missing + 1)); }
note() { echo "note     $*"; }
have() { if eval "$2" >/dev/null 2>&1; then ok "$1"; else bad "$1: $3"; fi; }

# A value of the wrong form fails later, with a message that is harder to understand.
wrong() {
  local v=${!1}
  case $1 in
    VDC_API | PRODUCTION_URL | STAGING_URL) [[ $v =~ ^http://[^/]+[^/]$ ]] || echo "must look like http://<hub>:PORT, without a slash at the end" ;;
    *_DATABASE_URL) [[ $v =~ ^postgresql://[^:]+:[^@]+@[0-9.]+:[0-9]+/notes_(production|staging)$ ]] || echo "must look like postgresql://notes_...:PASSWORD@ADDRESS:5432/notes_..." ;;
    *_SECRET_KEY) [ ${#v} -ge 32 ] || echo "must have at least 32 characters" ;;
    TENANT_SSH_KEY) ssh-keygen -y -P '' -f /dev/stdin <<<"$v" >/dev/null 2>&1 || echo "is not a private key without a passphrase" ;;
  esac
}

settings() {
  local name problem
  for name in "$@"; do
    if [ -z "${!name:-}" ]; then bad "$name is not set"
    elif problem=$(wrong "$name"); [ -n "$problem" ]; then bad "$name $problem"
    else ok "$name"; fi
  done
}

runner() {
  have "docker, usable without sudo" "docker info" "install docker.io, then: sudo usermod -aG docker \$USER, and log in again"
  have "ansible-playbook" "command -v ansible-playbook" "python3 -m venv ~/vdc-ci && ~/vdc-ci/bin/pip install ansible-core requests PyYAML"
  have "Ansible collection community.general" "ansible-galaxy collection list community.general | grep ^community.general" \
       "~/vdc-ci/bin/ansible-galaxy collection install -r paas/iac/requirements.yml"
  have "python3, 3.10 or newer, with PyYAML" "python3 -c 'import sys, yaml; assert sys.version_info >= (3, 10)'" "~/vdc-ci/bin/pip install PyYAML"
  have "curl" "command -v curl" "sudo apt-get install curl"
  have "git" "command -v git" "sudo apt-get install git"
  have "ssh" "command -v ssh" "sudo apt-get install openssh-client"
  if command -v "${HEY:-hey}" >/dev/null; then ok "hey"; else note "hey is not here: only the load test needs it (sudo apt-get install hey)"; fi
  if [ -z "${VDC_API:-}" ]; then note "VDC_API is not set: can't tell whether this machine reaches the cloud"
  else have "this machine reaches the cloud" "curl -sf --max-time 10 '$VDC_API/'" "no answer at VDC_API. Is the portal up, and is this machine on campus?"; fi
}

github() {
  local secrets variables name
  secrets=$(gh secret list -R "$repo" --json name -q '.[].name') && variables=$(gh variable list -R "$repo" --json name -q '.[].name') \
    || { bad "gh can't read the settings of $repo: gh auth login, with an account that administers it"; return; }
  for name in $(printf '%s\n' $infra $saas | awk '!seen[$0]++'); do
    if grep -qx "$name" <<<"$secrets"; then ok "secret $name"; else bad "secret $name"; fi
  done
  for name in $saas_variables; do
    if grep -qx "$name" <<<"$variables"; then ok "variable $name"; else bad "variable $name"; fi
  done
  grep -qx VDC_API <<<"$variables" && bad "VDC_API is also a variable: delete it. Variables show up in public logs, only the secret counts"
  if grep -qx SAAS_IMAGE <<<"$variables"; then ok "variable SAAS_IMAGE"; else note "variable SAAS_IMAGE is not set: only a rebuild without a running SaaS needs it"; fi
}

[ $# -gt 0 ] || { sed -n '2,8p' ci/check-setup.sh; exit 1; }
names=""
for what in "$@"; do
  case $what in
    runner) runner ;;
    infra) names+=" $infra" ;;
    saas) names+=" $saas $saas_variables" ;;
    github) github ;;
    *) sed -n '2,8p' ci/check-setup.sh; exit 1 ;;
  esac
done
settings $(printf '%s\n' $names | awk '!seen[$0]++')
[ "$missing" = 0 ] && echo "complete" || { echo "$missing missing"; exit 1; }
