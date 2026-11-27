#!/usr/bin/env bash
# WP7 runner: reseeds + restarts the gateway before EVERY scenario (DB draftly_gw only), runs the four scripts,
# merges the parts into bench/results/concurrency_before.json. Leaves the gateway/mock running (stop with ctl.sh stop).
#   bash bench/gateway/concurrency/run_all.sh
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
source "$ROOT/bench/scripts/env.sh"; export DB_NAME=draftly_gw BENCH_ROOT="$ROOT"
cd "$ROOT"
rm -rf bench/results/concurrency_parts
for s in dup_send send_retry dup_sync concurrent_edit; do
  echo "=== $s: reseed + restart gateway ==="
  bash bench/gateway/ctl.sh up || exit 1
  node "bench/gateway/concurrency/$s.mjs" || echo "scenario $s exited non-zero"
done
node bench/gateway/concurrency/merge.mjs
