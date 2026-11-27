#!/usr/bin/env bash
# Lifecycle helper for the gateway bench (DB draftly_gw only).
#   bash bench/gateway/ctl.sh up      stop gateway, reseed, ensure mock, start gateway, wait for health
#   bash bench/gateway/ctl.sh stop    stop gateway AND mock
#   bash bench/gateway/ctl.sh restart restart gateway only, WITHOUT reseeding (e.g. to change rate-limit env)
# Env passthrough to the gateway: RATE_LIMIT_USER_PER_MIN, RATE_LIMIT_IP_PER_MIN, LOG_LEVEL.
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOGDIR="${BENCH_LOGDIR:-${TMPDIR:-/tmp}/draftly-bench-logs}"; mkdir -p "$LOGDIR"
stop_port() {
  powershell.exe -NoProfile -Command "Get-NetTCPConnection -LocalPort $1 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id \$_.OwningProcess -Force -ErrorAction SilentlyContinue }" >/dev/null 2>&1
}
wait_down() { for i in $(seq 1 30); do curl -s -o /dev/null --max-time 1 "$1" || return 0; sleep 1; done; return 1; }
stop_gateway() { stop_port 3000; wait_down http://localhost:3000/api/v1/admin/ping; }
start_mock() {
  if ! curl -fsS --max-time 2 http://127.0.0.1:4010/__health >/dev/null 2>&1; then
    (cd "$ROOT" && nohup node bench/gateway/gmail-mock.mjs >"$LOGDIR/mock.log" 2>&1 &)
    for i in $(seq 1 20); do curl -fsS --max-time 1 http://127.0.0.1:4010/__health >/dev/null 2>&1 && break; sleep 0.5; done
  fi
}
start_gateway() {
  (cd "$ROOT" && nohup bash bench/gateway/start-gateway.sh >"$LOGDIR/gateway.log" 2>&1 &)
  for i in $(seq 1 120); do
    [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 http://localhost:3000/api/v1/admin/health)" = "200" ] && { echo "gateway healthy after ~${i}s"; return 0; }
    sleep 1
  done
  echo "gateway failed to become healthy; see $LOGDIR/gateway.log" >&2; return 1
}
case "${1:-}" in
  up)
    stop_gateway
    source "$ROOT/bench/scripts/env.sh"; export DB_NAME=draftly_gw
    (cd "$ROOT/gateway" && npx tsx ../bench/gateway/seed.ts) >"$LOGDIR/seed.log" 2>&1 || { echo "seed failed"; tail -5 "$LOGDIR/seed.log"; exit 1; }
    start_mock
    curl -fsS -X POST http://127.0.0.1:4010/__reset >/dev/null
    start_gateway ;;
  restart) stop_gateway; start_mock; start_gateway ;;
  stop) stop_gateway; stop_port 4010; echo stopped ;;
  *) echo "usage: ctl.sh up|restart|stop"; exit 2 ;;
esac
