#!/usr/bin/env bash
# Runs the PostgreSQL that the SaaS uses, on the machine that is never unplugged.
# Needs Docker, and nothing else from this repository. See README.md next to this file.
#
#   DB_BIND=<address> ./db.sh up   create or update the server; safe to repeat
#   ./db.sh urls <host>            print the two DATABASE_URL values (these are secrets)
#   ./db.sh status                 is it running, and how much is in it
#   ./db.sh backup                 save both databases to ./backups/
#   ./db.sh restore <file> <production|staging>   replace a database with a backup
#   ./db.sh down                   stop and remove the server, keeping the data
#
# Environment:
#   DB_BIND   address of this machine that the app's containers can reach (for `up`)
#   DB_PORT   port on that address (default: 5432)
set -euo pipefail
cd "$(dirname "$0")"
umask 077

image="postgres:17-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325"
name="${DB_CONTAINER:-notes-db}"
volume="$name-data"
port="${DB_PORT:-5432}"

fail() { echo "FAILED: $*" >&2; exit 1; }
sql() { docker exec -i "$name" psql -qAt -v ON_ERROR_STOP=1 -U postgres "$@"; }
exists() { docker container inspect "$name" >/dev/null 2>&1; }

password() { # creates it on first use
  local file=".secrets/$1"
  if [ ! -s "$file" ]; then
    mkdir -p .secrets
    od -An -N24 -tx1 /dev/urandom | tr -d ' \n' >"$file"
  fi
  cat "$file"
}

check_target() {
  case "$1" in production | staging) ;; *) fail "choose production or staging" ;; esac
}

start() {
  local wanted="$image $DB_BIND $port"
  if exists && [ "$(docker inspect -f '{{index .Config.Labels "notes.config"}}' "$name")" != "$wanted" ]; then
    echo "The settings changed: recreating the container. The data stays in the volume."
    docker stop --time 30 "$name" >/dev/null
    docker rm "$name" >/dev/null
  fi
  if exists; then
    docker start "$name" >/dev/null
  else
    # Passed by name, so the password is not visible in the process list.
    POSTGRES_PASSWORD="$(password postgres)" docker run -d --name "$name" \
      --label "notes.config=$wanted" --restart unless-stopped --memory 512m --shm-size 128m \
      --publish "$DB_BIND:$port:5432" --volume "$volume:/var/lib/postgresql/data" \
      --env POSTGRES_PASSWORD "$image" postgres -c max_connections=200 >/dev/null
  fi
  # Over TCP: while the image prepares a new volume, it listens on the socket only.
  for _ in $(seq 60); do
    docker exec "$name" pg_isready -q -h 127.0.0.1 -U postgres && return
    sleep 1
  done
  fail "PostgreSQL did not start. Look at: docker logs $name"
}

# Each environment has its own role, which owns one database and cannot open the other.
prepare() {
  local role="notes_$1"
  sql <<SQL
SELECT 'CREATE ROLE $role LOGIN' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$role') \gexec
ALTER ROLE $role PASSWORD '$(password "$1")';
SELECT 'CREATE DATABASE $role OWNER $role' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '$role') \gexec
REVOKE ALL ON DATABASE $role FROM PUBLIC;
SQL
}

case "${1:-}" in
  up)
    : "${DB_BIND:?Set DB_BIND to the address the containers can reach. See README.md}"
    command -v docker >/dev/null || fail "Docker is not installed. Read the warning in README.md first."
    start
    prepare production
    prepare staging
    echo "PostgreSQL is ready. Next: ./db.sh urls <host>"
    ;;
  urls)
    host="${2:?Give the host name or address that the containers use}"
    [ -s .secrets/production ] || fail "run ./db.sh up first"
    for target in production staging; do
      echo "${target^^}_DATABASE_URL=postgresql://notes_$target:$(password "$target")@$host:$port/notes_$target"
    done
    ;;
  status)
    exists || fail "there is no container named $name"
    docker ps -a --filter "name=^$name\$" --format '{{.Names}}: {{.Status}}'
    for target in production staging; do
      tables="$(sql -d "notes_$target" -c "SELECT to_regclass('customers') IS NOT NULL")"
      if [ "$tables" = t ]; then
        sql -d "notes_$target" -c "SELECT '$target: ' || (SELECT count(*) FROM customers) || ' customers, ' || (SELECT count(*) FROM notes) || ' notes'"
      else
        echo "$target: empty, the app has not connected yet"
      fi
    done
    ;;
  backup)
    mkdir -p backups
    for target in production staging; do
      file="backups/$target-$(date +%Y%m%d-%H%M%S).dump"
      docker exec "$name" pg_dump -U postgres -Fc "notes_$target" >"$file.part"
      mv "$file.part" "$file"
      echo "$file"
    done
    ;;
  restore)
    file="${2:?file}"
    check_target "${3:-}"
    [ -s "$file" ] || fail "$file is missing or empty"
    read -rp "This replaces everything in $3 with $file. Type $3 to continue: " answer
    [ "$answer" = "$3" ] || fail "nothing was changed"
    docker exec -i "$name" pg_restore -U postgres --clean --if-exists --single-transaction \
      --role "notes_$3" --no-owner -d "notes_$3" <"$file"
    echo "Restored $3 from $file"
    ;;
  down)
    exists || fail "there is no container named $name"
    docker stop --time 30 "$name" >/dev/null
    docker rm "$name" >/dev/null
    echo "Removed the server. The data is still in the Docker volume $volume."
    ;;
  *) sed -n '2,16p' "$0"; exit 2 ;;
esac
