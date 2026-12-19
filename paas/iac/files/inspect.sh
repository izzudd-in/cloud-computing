# What is there of the SaaS database on this VM? Read-only. Answers with one JSON object.
# database.yml sends this script over SSH on stdin, after lines that set:
#   DB_DIR, known_production, known_staging      (passwords may be empty)
name=notes-db
server=missing config='' volume=false ip='' production='' staging='' production_state=unknown staging_state=unknown found=''

if command -v docker >/dev/null && docker info >/dev/null 2>&1; then
  docker volume inspect "$name-data" >/dev/null 2>&1 && volume=true
  if docker container inspect "$name" >/dev/null 2>&1; then
    server=$(docker inspect -f '{{.State.Status}}' "$name")
    config=$(docker inspect -f '{{index .Config.Labels "notes.config"}}' "$name")
  fi
fi

# Passwords that an earlier, manual setup left next to its copy of db.sh.
dirs="$DB_DIR/.secrets $(find / -xdev -path /var/lib/docker -prune -o -path /proc -prune -o \
  -type f -path '*/database/.secrets/production' -print 2>/dev/null | sed 's|/production$||')"

if [ "$server" = running ]; then
  for _ in $(seq 60); do docker exec "$name" pg_isready -q -h 127.0.0.1 -U postgres && break; sleep 1; done
  # Not over 127.0.0.1: the image accepts any password there.
  ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$name" | cut -d' ' -f1)
fi
opens() {   # TARGET PASSWORD
  PGPASSWORD=$2 docker exec -e PGPASSWORD "$name" psql -h "$ip" -U "notes_$1" -d "notes_$1" -qAtc 'select 1' >/dev/null 2>&1
}
for target in production staging; do
  eval "known=\$known_$target"
  state=unknown value=''
  for password in "$known" $(for d in $dirs; do cat "$d/$target" 2>/dev/null; echo; done); do
    [ -n "$password" ] || continue
    if [ "$server" != running ]; then value=$password; state=untested; break; fi
    if opens "$target" "$password"; then value=$password; state=works; break; fi
    state=refused
  done
  if [ "$server" = running ] && [ "$state" != works ]; then
    role=$(docker exec "$name" psql -U postgres -qAtc "select count(*) from pg_roles where rolname = 'notes_$target'")
    [ "$role" = 0 ] && state=absent value=$known
  fi
  eval "$target=\$value ${target}_state=\$state"
done
for d in $dirs; do [ -s "$d/postgres" ] && [ -z "$found" ] && found=$(cat "$d/postgres"); done

printf '{"server":"%s","config":"%s","volume":%s,"passwords":{"production":"%s","staging":"%s","postgres":"%s"},' \
  "$server" "$config" "$volume" "$production" "$staging" "$found"
printf '"state":{"production":"%s","staging":"%s"}}\n' "$production_state" "$staging_state"
