#!/bin/sh
# Pulls the KBTU SMP whitelist from the app and applies it to an offline-mode server; cron runs it every few minutes.
# Writes whitelist.json (app entries plus extra.json) and join-codes.csv (name,code still unused) atomically, and
# reloads the whitelist only when it changed. consumed-codes.csv (name,code per line, appended by whoever checks a
# code) is never rewritten here, so a used code never comes back. Any failed pull leaves the server's files as they are.
set -eu
umask 077  # join codes are secrets: only the server's user reads them
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
. "$DIR/mc-sync.env"
: "${TOKEN:?TOKEN is empty in mc-sync.env}" "${SERVER_DIR:?SERVER_DIR is empty in mc-sync.env}"
APP_URL=${APP_URL:-https://kbtu.sow.kz}
RELOAD_CMD=${RELOAD_CMD:-mcrcon "whitelist reload"}
CONSUMED="$SERVER_DIR/consumed-codes.csv"
EXTRA="$DIR/extra.json"
[ -f "$EXTRA" ] || EXTRA=/dev/null
[ -f "$CONSUMED" ] || : >"$CONSUMED"
tmp=$(mktemp "$SERVER_DIR/.mc-sync.XXXXXX")
trap 'rm -f "$tmp" "$tmp".*' EXIT

# the token goes in a header read from stdin: never in the URL or the process list
printf 'Authorization: Bearer %s\n' "$TOKEN" | curl -fsS --max-time 30 -H @- -o "$tmp" "$APP_URL/api/mc/whitelist"
jq -e 'type == "array" and all(.[]; (.name | test("^[A-Za-z0-9_]{3,16}$")) and (.code | test("^[A-Z0-9]{10}$"))
  and (.uuid | test("^[0-9a-f]{8}-[0-9a-f]{4}-3[0-9a-f]{3}-[0-9a-f]{4}-[0-9a-f]{12}$")))' "$tmp" >/dev/null

jq -n --slurpfile app "$tmp" --slurpfile extra "$EXTRA" \
  '[($extra[0] // [])[], ($app[0][] | {uuid, name})] | unique_by(.uuid)' >"$tmp.wl"
chmod 644 "$tmp.wl"
jq -r '.[] | "\(.name),\(.code)"' "$tmp" >"$tmp.all"
tr -d '\r' <"$CONSUMED" | grep -vxF -f - "$tmp.all" >"$tmp.codes" || true  # a Windows-edited list still matches

mv "$tmp.codes" "$SERVER_DIR/join-codes.csv"
# .reload stays until a reload succeeds, so a failed one is retried on the next run
cmp -s "$tmp.wl" "$SERVER_DIR/whitelist.json" || { : >"$DIR/.reload"; mv "$tmp.wl" "$SERVER_DIR/whitelist.json"; }
if [ -f "$DIR/.reload" ]; then
  eval "$RELOAD_CMD" >/dev/null
  rm -f "$DIR/.reload"
  echo "mc-sync: $(jq length "$SERVER_DIR/whitelist.json") on the whitelist"
fi
