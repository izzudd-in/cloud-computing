#!/usr/bin/env bash
# Lint and test the app against a real PostgreSQL. Needs only Docker.
# The pipeline runs this same script. Arguments are passed to pytest.
set -euo pipefail
cd "$(dirname "$0")/.."

name="notes-test-$$"
image="notes-test:$$"
cleanup() {
  docker rm -fv "$name-db" >/dev/null 2>&1 || true
  docker network rm "$name" >/dev/null 2>&1 || true
  docker image rm "$image" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker build --quiet --target test --tag "$image" . >/dev/null
docker network create "$name" >/dev/null
docker run -d --name "$name-db" --network "$name" --memory 256m \
  -e POSTGRES_PASSWORD=test -e POSTGRES_DB=notes postgres:17-alpine >/dev/null

# Over TCP, because the image's first, temporary server listens on the socket only.
for _ in $(seq 60); do
  docker exec "$name-db" pg_isready -q -h 127.0.0.1 -U postgres && break
  sleep 0.5
done

run=(docker run --rm --network "$name" --memory 512m
  -e "TEST_DATABASE_URL=postgresql://postgres:test@$name-db/notes" "$image")
if [ $# -gt 0 ]; then
  "${run[@]}" pytest -p no:cacheprovider "$@"
else
  "${run[@]}"
fi
