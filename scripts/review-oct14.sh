#!/usr/bin/env bash
# Review the Oct 14 build (docs/peps/0005, 0006) from this checkout: the home on :4487 and its Storybook on :6140.
# Idempotent: a port that already answers is left alone, so pressing it twice is harmless. Ctrl-C stops what it started.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
started=()
start() {
  local port=$1; shift
  if ss -ltn 2>/dev/null | grep -q ":$port "; then echo "already serving on :$port"; return; fi
  "$@" >/dev/null 2>&1 &
  started+=($!)
}
start 4487 python3 "$ROOT/clank/backend/server.py" --port 4487 --workspace "$ROOT/workspace"
[ -d "$ROOT/storybook/node_modules" ] || npm --prefix "$ROOT/storybook" ci --no-audit --no-fund >/dev/null
start 6140 env -C "$ROOT/storybook" npx storybook dev -p 6140 --no-open --ci
echo "home (grasping): http://127.0.0.1:4487/home/#/track/grasping"
echo "storybook:       http://127.0.0.1:6140/"
trap 'kill "${started[@]}" 2>/dev/null' INT TERM EXIT
wait
