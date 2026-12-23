#!/bin/sh
# A look the owner approved (web/e2e/approved-looks.md) changes only on his word: exits 1 when the PR changes or deletes
# a listed file, or a row of the list, and its description (stdin) has no dated "Owner asked:" line.
#   gh pr view <n> --json body -q .body | web/tools/looks.sh <base commit> <head commit>
set -ef
list=web/e2e/approved-looks.md
cd "$(git rev-parse --show-toplevel)"
# the base's list, so a PR can't drop a row to get past it
paths=$(git show "$1:$list" 2>/dev/null | sed -n 's/^| *`\([^`]*\)`.*/\1/p') || true
[ -n "$paths" ] || exit 0
hit=$(git diff --no-renames --diff-filter=a --name-only "$1...$2" -- $paths)
rows=$(git diff --no-ext-diff --no-color -U0 "$1...$2" -- "$list" | grep '^-| *`' || true)
[ -n "$hit$rows" ] || exit 0
grep -qE '^ *Owner asked: .*(20[0-9]{2}-[0-9]{2}-[0-9]{2}|(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* [0-9]{1,2})' && exit 0
printf '%s\n' "This PR changes looks the owner approved ($list):" "$hit" "$rows" \
  'If he asked for it, add his words to the description: "Owner asked: <his words> (Dec 23)", and re-run this job.' >&2
exit 1
