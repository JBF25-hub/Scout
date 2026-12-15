#!/usr/bin/env bash
# Fire follow-up events the run asked for (demo builds, Phase 2 report).
set -euo pipefail
f="work/followups.txt"
[ -f "$f" ] || exit 0
while read -r kind value; do
  [ -z "$kind" ] && continue
  echo "dispatch $kind $value"
  gh api "repos/$GITHUB_REPOSITORY/dispatches" -f event_type="$kind" -f "client_payload[id]=$value" >/dev/null
done < "$f"
