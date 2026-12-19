#!/usr/bin/env bash
# Run the app and a PostgreSQL on this machine with plain `docker run`.
#   local/dev.sh up      build and start, then open http://localhost:8000
#   local/dev.sh down    remove everything it created, including the notes
set -euo pipefail
cd "$(dirname "$0")/.."

down() {
  docker rm -fv notes-dev-app notes-dev-db >/dev/null 2>&1 || true
  docker network rm notes-dev >/dev/null 2>&1 || true
}

case "${1:-}" in
  up)
    docker build --tag notes:dev --build-arg "GIT_SHA=$(git rev-parse HEAD)" .
    down
    docker network create notes-dev >/dev/null
    docker run -d --name notes-dev-db --network notes-dev --memory 256m \
      -e POSTGRES_PASSWORD=dev -e POSTGRES_DB=notes postgres:17-alpine >/dev/null
    docker run -d --name notes-dev-app --network notes-dev --memory 256m -p 127.0.0.1:8000:8000 \
      -e DATABASE_URL=postgresql://postgres:dev@notes-dev-db/notes \
      -e SECRET_KEY=local-development-only-not-a-secret \
      -e USAGE_TOKEN=local-usage-token notes:dev >/dev/null
    echo "Open http://localhost:8000"
    ;;
  down) down ;;
  *) sed -n '2,4p' "$0"; exit 2 ;;
esac
