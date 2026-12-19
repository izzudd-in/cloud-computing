#!/usr/bin/env bash
# Shortens an Ansible run for the job summary and the pull request: stdin -> Markdown on stdout.
# Shown: the last lines, then the tasks that change something or fail. Other output passes through.
set -euo pipefail
text=$(sed 's/\x1b\[[0-9;]*m//g')
if ! grep -q '^PLAY RECAP' <<<"$text"; then
  printf '```\n%s\n```\n' "$(tail -n 40 <<<"$text")"
  exit
fi
printf '```\n%s\n```\n' "$(awk '
  /^TASK \[/ { task = $0; sub(/ \*+$/, "", task); sub(/^TASK /, "", task); show = 0; next }
  /^(PLAY|RUNNING)/ { show = 0 }
  /^(changed|fatal|failed):|^\[ERROR\]/ { if (task != "") print task; task = ""; show = 1 }
  /^(ok|skipping|included):/ { show = 0 }
  show && NF { print "  " substr($0, 1, 300) }
  /ok=[0-9]+ +changed=/ || /^(plan|apply|verify): / || /^NOT idempotent/ { print }' <<<"$text" | tail -n 120)"
