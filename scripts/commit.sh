#!/usr/bin/env bash
# Commit run results and push, merging safely with any run that finished first.
set -uo pipefail
msg="${1:-scout update}"
git config user.name "scout-bot"
git config user.email "scout-bot@users.noreply.github.com"
for d in ideas knowledge data; do [ -e "$d" ] && git add -A -- "$d" 2>/dev/null; done
git diff --cached --quiet && { echo "nothing to commit"; exit 0; }
git commit -q -m "$msg"
for attempt in 1 2 3 4 5 6; do
  if git pull -q --rebase origin main; then
    git push -q origin HEAD:main && exit 0
  else
    while [ -d .git/rebase-merge ] || [ -d .git/rebase-apply ]; do
      python -m scout.merge
      GIT_EDITOR=true git rebase --continue || true
    done
    git push -q origin HEAD:main && exit 0
  fi
  sleep $((attempt * 3))
done
echo "push failed after retries" >&2
exit 1
