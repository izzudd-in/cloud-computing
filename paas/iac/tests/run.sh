#!/usr/bin/env bash
# Tests paas/iac on this machine against standin.py, without touching the cluster.
#
#   KIT=/path/to/cloud2023 paas/iac/tests/run.sh empty    an empty tenant, a second run, then as a pipeline runner
#   KIT=/path/to/cloud2023 paas/iac/tests/run.sh adopt    a database and a SaaS made by hand, with data in them
#   KIT=/path/to/cloud2023 paas/iac/tests/run.sh refuse   cases in which it must stop without changing anything
#   KIT=/path/to/cloud2023 paas/iac/tests/run.sh pipeline every stage of ci/pipeline.sh as on the runner, two of them must fail
#   paas/iac/tests/run.sh clean                           remove what an interrupted run left behind
#
# Needs Docker, about 1.5 GB of free memory, Ansible (~/vdc-ci), and a Python with the packages of the
# kit's cloud API (API_PYTHON). One part at a time: they use the same names.
# KEEP_LOGS=DIR keeps the full output of every step there.
set -euo pipefail
cd "$(dirname "$0")/../../.."
part=${1:-} iac=$PWD/paas/iac py=${API_PYTHON:-python3}
tests=$iac/tests
[ "$part" != clean ] || exec python3 "$tests/standin.py" clean
case $part in empty | adopt | refuse | pipeline) ;; *) sed -n '2,13p' "$PWD/paas/iac/tests/run.sh"; exit 1 ;; esac
: "${KIT:?set KIT to a clone of github.com/rm77/cloud2023}"

tmp=$(mktemp -d)
logs=${KEEP_LOGS:-$tmp}; mkdir -p "$logs"
server=
finish() {
  code=$?
  [ -z "$server" ] || { kill "$server" && wait "$server"; } 2>/dev/null || true
  docker image rm -f iac-test-saas:1 >/dev/null 2>&1 || true
  rm -rf "$tmp"
  exit $code
}
trap finish EXIT
trap 'exit 130' INT TERM
say() { printf '\n== [%s] %s\n' "$(date +%T)" "$*"; }
ok() { echo "PASS  $*"; }
bad() { echo "FAIL  $*"; exit 1; }
# STEP EXPECTED-EXIT COMMAND...: full output in $logs/STEP.log, the interesting lines on the screen
step() {
  local log=$logs/$1.log want=$2 rc=0
  shift 2
  "$@" >"$log" 2>&1 || rc=$?
  awk '/^TASK \[/ {task = $0; sub(/ \*+$/, "", task); next}
       /^(changed|fatal|failed):|^\[ERROR\]/ {if (task != "") print task; task = ""; if ($0 !~ /^changed/) print "  " substr($0, 1, 600); body = /=> \{$/; next}
       body && /^}/ {body = 0} body {print "  " substr($0, 1, 160)}
       /ok=[0-9]+ +changed=|^(plan|apply|verify):|^NOT idempotent/' "$log"
  [ "$rc" = "$want" ] || { tail -30 "$log"; bad "exit $rc instead of $want: $*"; }
}

say "stand-in cloud"
ssh-keygen -q -t ed25519 -N '' -C iac-test -f "$tmp/key"
"$py" -B "$tests/standin.py" serve --kit "$KIT" --log "$logs" >"$logs/server.log" 2>&1 & server=$!
for _ in $(seq 300); do
  grep -q ^ready: "$logs/server.log" && break
  kill -0 $server 2>/dev/null || { cat "$logs/server.log"; exit 1; }
  sleep 1
done
export VDC_API=http://10.100.20.1:18280 VDC_USER=pipeline VDC_PASS=sim-password
export VDC_SSH_KEY=$tmp/key VDC_SECRETS_DIR=$tmp/secrets PAAS_STATE=$tmp/paas ANSIBLE_NOCOLOR=1
unset CI PAAS_ENV_FILE SAAS_IMAGE

sha=$(git log -1 --format=%H -- saas)
image=10.100.20.251:5000/saas:$sha       # what the container hosts pull; pushed through a local port
if [ "$part" != refuse ]; then
  docker build -q --target app --build-arg "GIT_SHA=$sha" -t iac-test-saas:1 saas >/dev/null
  docker tag iac-test-saas:1 "127.0.0.1:18283/saas:$sha"
  docker push -q "127.0.0.1:18283/saas:$sha" >/dev/null
  docker image rm "127.0.0.1:18283/saas:$sha" >/dev/null
fi

vm() { docker exec iac-vm-notesdb "$@"; }
sql() { vm docker exec notes-db psql -U postgres -qAt "$@"; }
# What must survive: the container, the volume, the password hashes (PostgreSQL salts them, so even
# setting the same password again would show), and the data.
fingerprint() {
  vm docker inspect -f 'container {{.Id}} started {{.State.StartedAt}}' notes-db
  vm docker volume inspect -f 'volume created {{.CreatedAt}}' notes-db-data
  sql -F ' password hash ' -c "select rolname, md5(rolpassword) from pg_authid where rolname like 'notes_%' order by 1"
  [ "$part" = refuse ] || sql -F ': ' -d notes_production -c "select 'customers', count(*) from customers union all select 'notes', count(*) from notes order by 1"
}
guest() { ssh -n -i "$tmp/key" -p 46000 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR alpine@10.100.20.1 "$@"; }
database_by_hand() {   # as saas/database/README.md says, in a VM that exists
  for _ in $(seq 60); do guest true 2>/dev/null && break; sleep 1; done
  guest "doas sed -i 's|^#\(http.*community\)|\1|' /etc/apk/repositories && doas apk add -q docker bash && doas rc-update add -q docker default
         doas rc-service docker start >/dev/null; until doas docker info >/dev/null 2>&1; do sleep 1; done; mkdir -p cloud-computing/saas/database" 2>&1 | grep -v "needs non existent\|cgroup2" || true
  docker cp -q saas/database/db.sh iac-vm-notesdb:/home/alpine/cloud-computing/saas/database/db.sh
  guest 'cd cloud-computing/saas/database && doas env DB_BIND=10.100.20.10 ./db.sh up' 2>&1 | tail -n 1
}
sign_up() {   # APP_URL EMAIL WORKSPACE NOTE: a customer with one note, as a browser does it
  local jar=$tmp/jar-$2 csrf
  token() { curl -sf -b "$jar" -c "$jar" "$1" | sed -n 's/.*name="csrf" value="\([^"]*\)".*/\1/p' | head -n 1; }
  touch "$jar"
  csrf=$(token "$1/signup")
  curl -sf -o /dev/null -b "$jar" -c "$jar" "$1/signup" --data-urlencode "csrf=$csrf" --data-urlencode "email=$2" \
    --data-urlencode "workspace=$3" --data-urlencode "password=correct horse battery"
  csrf=$(token "$1/notes/new")
  curl -sf -o /dev/null -b "$jar" "$1/notes" --data-urlencode "csrf=$csrf" --data-urlencode "title=$4" \
    --data-urlencode "body=$4" --data-urlencode "id=$(python3 -c 'import uuid; print(uuid.uuid4())')"
}

case $part in
empty)
  say "plan of an empty tenant"
  step plan-empty 2 env SAAS_IMAGE="$image" "$iac/run.sh" plan
  [ -z "$(docker ps -q --filter name=iac-vm-)" ] && ok "the plan made nothing"
  say "apply from an empty tenant, with one command"
  start=$SECONDS
  step apply-empty 0 env SAAS_IMAGE="$image" "$iac/run.sh" apply
  echo "took $((SECONDS - start)) s"
  sign_up "$(cat "$tmp/secrets/PRODUCTION_URL")" a@example.com Alpha "first note"
  [ "$(sql -d notes_production -c 'select count(*) from notes')" = 1 ] || bad "no note in the database"
  ok "a customer signed up at the campus URL and stored a note"
  before=$(fingerprint)
  say "verify: a plan with nothing left, then a second apply"
  step verify 0 "$iac/run.sh" verify
  [ "$(fingerprint)" = "$before" ] || bad "the database changed"
  ok "container, volume, passwords and data are the same"
  say "a fresh checkout on a pipeline runner: no files, secrets only from the environment"
  runner() {
    (for f in "$tmp"/secrets/[A-Z]*; do export "$(basename "$f")=$(cat "$f")"; done
     export CI=true VDC_SECRETS_DIR=$tmp/fresh PAAS_STATE=$tmp/fresh-paas
     "$iac/run.sh" verify)
  }
  step runner 0 runner
  [ "$(fingerprint)" = "$before" ] || bad "the database changed"
  [ -z "$(ls "$tmp/fresh" | grep -v known_hosts)" ] || bad "the runner kept secrets in its checkout"
  ok "unchanged, and no secret was left on the runner" ;;
adopt)
  say "by hand, as on the real tenant: key, VM, Docker, db.sh, paas apply, deploy.sh"
  token=$(curl -s "$VDC_API/auth/token" -d username=$VDC_USER -d password=$VDC_PASS | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
  api() { curl -sf -o /dev/null -H "Authorization: Bearer $token" -H 'Content-Type: application/json' "$@"; }
  api "$VDC_API/tenant/keys" -d "{\"key\": \"$(cat "$tmp/key.pub")\"}"
  api "$VDC_API/tenant/vms" -d '{"name": "notesdb", "flavor": "medium", "image": "alpine"}'
  database_by_hand
  export PAAS_CLI="python3 $PWD/paas/paas.py"
  $PAAS_CLI apply -f paas/paas.yaml | tail -n 3
  export "$(guest 'cd cloud-computing/saas/database && doas ./db.sh urls 10.100.20.10' | sed -n 's/^PRODUCTION_//p')"
  SECRET_KEY=$(openssl rand -hex 32); USAGE_TOKEN=$(openssl rand -hex 32); export SECRET_KEY USAGE_TOKEN
  saas/deploy.sh configure saas
  saas/deploy.sh deploy saas "$image"
  unset DATABASE_URL SECRET_KEY USAGE_TOKEN
  url=$($PAAS_CLI url saas)
  sign_up "${url%/}" b@example.com Beta "made before the playbook"
  replicas() {
    for h in 1 2; do docker exec "iac-vm-ctr-paas-$h" docker ps --no-trunc --format '{{.Names}} {{.ID}}' 2>/dev/null; done | grep -E '^saas-[0-9]+ ' | sort
  }
  before=$(fingerprint) running=$(replicas)
  echo "$before"
  say "plan, with nothing known on this machine"
  step plan-adopt 2 env SAAS_IMAGE="$image" "$iac/run.sh" plan
  [ "$(fingerprint)" = "$before" ] || bad "the plan changed the database"
  say "apply: adopts them, and adds only saas-staging"
  step apply-adopt 0 env SAAS_IMAGE="$image" "$iac/run.sh" apply
  fingerprint
  [ "$(fingerprint)" = "$before" ] || bad "the database changed"
  ok "the same container, volume, password hashes and data as before"
  [ "$(replicas)" = "$running" ] || bad "the running SaaS replicas changed"
  ok "the running SaaS replicas were not touched"
  say "verify"
  step verify-adopt 0 "$iac/run.sh" verify
  [ "$(fingerprint)" = "$before" ] || bad "the database changed"
  ok "still the same" ;;
pipeline)
  say "the tenant, built by hand as ci/README.md says"
  step first-apply 0 env SAAS_IMAGE="$image" "$iac/run.sh" apply
  paas="python3 paas/paas.py"
  by_hand() { CI='' $paas "$@"; }
  stage() {   # STEP EXPECTED-EXIT NAME [PAAS_FILE]: as the workflow calls it, with everything from the environment
    local rc=0 log=$logs/$1.log
    echo "\$ ci/pipeline.sh $3"
    (for f in "$tmp"/secrets/[A-Z]*; do export "$(basename "$f")=$(cat "$f")"; done
     TENANT_SSH_KEY=$(cat "$tmp/key"); export TENANT_SSH_KEY CI=true PAAS_FILE=${4:-$PWD/paas/paas.yaml}
     export VDC_SECRETS_DIR=$tmp/fresh PAAS_STATE=$tmp/fresh-paas PLAN_FILE=$tmp/plan.md
     unset VDC_SSH_KEY
     exec ci/pipeline.sh "$3") >"$log" 2>&1 || rc=$?
    ci/summary.sh <"$log" | grep -v '^```$'
    grep '^::error' "$log" || true
    echo "exit $rc"
    [ "$rc" = "$2" ] || { tail -40 "$log"; bad "expected exit $2"; }
  }
  say "check, and a plan for a pull request that changes one setting of the app hello"
  stage check 0 check
  sed 's/GREETING: hello/GREETING: halo/' paas/paas.yaml >"$tmp/changed.yaml"
  stage plan 0 plan "$tmp/changed.yaml"
  say "the plan as a comment, on a stand-in for GitHub's API: the first time, then after another push"
  python3 "$tests/github.py" 18290 & github=$!
  comment() { GITHUB_API_URL=http://127.0.0.1:18290 GITHUB_REPOSITORY=team/repo GITHUB_REF_NAME=a-branch GITHUB_SHA=$sha GITHUB_TOKEN=x python3 ci/comment.py "$tmp/plan.md"; }
  sleep 1; comment; comment; kill "$github"
  say "the merge: apply, then the idempotence check"
  stage apply 0 apply "$tmp/changed.yaml"
  stage verify 0 verify "$tmp/changed.yaml"
  ok "the tenant matches, and nothing is left to do"
  say "someone removes a replica by hand; at night:"
  by_hand scale hello 1
  stage drift 2 drift "$tmp/changed.yaml"
  ok "the drift check fails"
  say "a merge that asks for more than the provider allows: 4 container hosts, the limit is 3"
  sed 's/^hosts: {min: 2}/hosts: {min: 4}/' "$tmp/changed.yaml" >"$tmp/toomuch.yaml"
  stage apply-toomuch 0 apply "$tmp/toomuch.yaml"
  stage verify-toomuch 2 verify "$tmp/toomuch.yaml"
  ok "the apply itself ended well, but the tenant still differs: the idempotence check fails the pipeline"
  say "nothing secret in what the stages printed"
  for f in "$tmp"/secrets/[A-Z]*SECRET_KEY "$tmp"/secrets/[A-Z]*TOKEN "$tmp"/secrets/[A-Z]*DATABASE_URL; do
    grep -qF "$(cat "$f")" "$logs"/{check,plan,apply,verify,drift,apply-toomuch,verify-toomuch}.log && bad "$(basename "$f") is in a log"
  done
  grep -qF "${VDC_API#http://}" "$logs"/{check,plan,apply,verify,drift,apply-toomuch,verify-toomuch}.log && bad "the hub's address is in a log"
  ok "no setting of the SaaS and no hub address" ;;
refuse)
  say "the scheduler puts the database VM on another laptop"
  curl -sf -X POST "http://10.100.20.1:18281/sim/place?node=hv201" >/dev/null
  step other-laptop 2 "$iac/run.sh" apply
  grep -q 'is on hv201, laptop 2' "$logs/other-laptop.log" || bad "another error than expected"
  vm which docker >/dev/null 2>&1 && bad "it installed something"
  ok "it stopped before installing anything"
  say "a plan, now that the VM exists"
  step other-laptop-plan 2 "$iac/run.sh" plan
  grep -q 'is on hv201, laptop 2' "$logs/other-laptop-plan.log" || bad "another error than expected"
  ok "the plan stops too"
  say "a database is there, its password files are not, and the password that we are given is wrong"
  database_by_hand
  vm mv /home/alpine/cloud-computing/saas/database/.secrets /root/aside
  before=$(fingerprint)
  step wrong-password 2 env DB_VM_NODE=hv101 PRODUCTION_DATABASE_URL=postgresql://notes_production:wrong@10.100.20.10:5432/notes_production "$iac/run.sh" apply
  grep -q 'no password that opens it' "$logs/wrong-password.log" || bad "another error than expected"
  [ "$(fingerprint)" = "$before" ] || bad "the database changed"
  ok "it stopped, and changed nothing in the database" ;;
esac
say "done: $part"
