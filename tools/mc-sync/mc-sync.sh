#!/bin/sh
# Pulls the KBTU SMP whitelist from the app and applies it to an offline-mode server; cron runs it every few minutes.
# Writes whitelist.json (app entries plus extra.json) and join-codes.csv (name,code still unused) atomically, and
# reloads the whitelist only when it changed. consumed-codes.csv (name,code per line, appended by whoever checks a
# code) survives pulls until season end. Failed pulls keep app entries for at most one hour.
set -eu
umask 077  # join codes are secrets: only the server's user reads them
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
. "$DIR/mc-sync.env"
: "${SERVER_DIR:?SERVER_DIR is empty in mc-sync.env}"
APP_URL=${APP_URL:-https://kbtu.sow.kz}
RELOAD_CMD=${RELOAD_CMD:-mcrcon "whitelist reload"}
# Serialize cron and manual runs, including the freshness stamp and pending reload.
exec 9>"$SERVER_DIR/.mc-sync.lock"
flock -n 9 || exit 0
MAX_STALE=3600
ERASE=1801335600  # January 31, 2027 00:00 Asia/Almaty
now=$(date +%s)
STAMP="$SERVER_DIR/.mc-sync-last-pull"
CONSUMED="$SERVER_DIR/consumed-codes.csv"
EXTRA="$DIR/extra.json"
[ -f "$EXTRA" ] || EXTRA=/dev/null
[ -f "$CONSUMED" ] || : >"$CONSUMED"
tmp=$(mktemp "$SERVER_DIR/.mc-sync.XXXXXX")
trap 'rm -f "$tmp" "$tmp".*' EXIT

apply=false
fresh=false
if [ "$now" -ge "$ERASE" ]; then
  # Local time owns erasure, even with an empty, revoked or unreachable token. Never fetch old season data again.
  : >"$CONSUMED"
  printf '[]\n' >"$tmp"
  apply=true
elif [ -n "${TOKEN:-}" ] &&
  printf 'Authorization: Bearer %s\n' "$TOKEN" | curl -fsS --max-time 30 -H @- -o "$tmp" "$APP_URL/api/mc/whitelist" &&
  jq -e 'type == "array" and all(.[]; (.name | test("^[A-Za-z0-9_]{3,16}$")) and (.code | test("^[A-Z0-9]{10}$"))
    and (.uuid | test("^[0-9a-f]{8}-[0-9a-f]{4}-3[0-9a-f]{3}-[0-9a-f]{4}-[0-9a-f]{12}$")))' "$tmp" >/dev/null; then
  apply=true
  fresh=true
else
  last=$(cat "$STAMP" 2>/dev/null || true)
  case "$last" in ''|*[!0-9]*) last=0 ;; esac
  if [ "$last" -le 0 ] || [ "$last" -gt "$now" ] || [ "$((now - last))" -ge "$MAX_STALE" ]; then
    printf '[]\n' >"$tmp"
    apply=true
    echo 'mc-sync: pull unavailable; app entries expired' >&2
  else
    echo 'mc-sync: pull unavailable; keeping app entries for at most one hour' >&2
  fi
fi

if [ "$apply" = true ]; then
  jq -n --slurpfile app "$tmp" --slurpfile extra "$EXTRA" \
    '[($extra[0] // [])[], ($app[0][] | {uuid, name})] | unique_by(.uuid)' >"$tmp.wl"
  chmod 644 "$tmp.wl"
  jq -r '.[] | "\(.name),\(.code)"' "$tmp" >"$tmp.all"
  tr -d '\r' <"$CONSUMED" | grep -vxF -f - "$tmp.all" >"$tmp.codes" || true  # a Windows-edited list still matches

  mv "$tmp.codes" "$SERVER_DIR/join-codes.csv"
  # .reload stays until a reload succeeds, so a failed one is retried on the next run
  cmp -s "$tmp.wl" "$SERVER_DIR/whitelist.json" || { : >"$DIR/.reload"; mv "$tmp.wl" "$SERVER_DIR/whitelist.json"; }
  if [ "$fresh" = true ]; then
    printf '%s\n' "$now" >"$tmp.stamp"
    mv "$tmp.stamp" "$STAMP"
  fi
fi
if [ -f "$DIR/.reload" ]; then
  # A hung RCON command must not hold the lock past the next cron or seasonal erasure.
  timeout -k 5 30 sh -c "$RELOAD_CMD" >/dev/null
  rm -f "$DIR/.reload"
  echo "mc-sync: $(jq length "$SERVER_DIR/whitelist.json") on the whitelist"
fi
