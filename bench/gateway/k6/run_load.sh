#!/usr/bin/env bash
# One k6 run in docker against the gateway on the host (host.docker.internal:3000).
#   bash bench/gateway/k6/run_load.sh A 1              # scenario A (default limits), run #1  (reseeds + restarts gateway first)
#   RATES=... STEP_S=45 bash bench/gateway/k6/run_load.sh B 1   # scenario B (RATE_LIMIT_USER_PER_MIN=100000)
# Output: bench/results/gateway_load_raw/<S>_run<N>.json (+ _peak_snapshot.txt for A)
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"; cd "$ROOT"
S="${1:?A|B}"; N="${2:-1}"

W="$(pwd -W)"
mkdir -p bench/results/gateway_load_raw
if [ "$S" = "B" ]; then export RATE_LIMIT_USER_PER_MIN=100000; fi   # IP limiter is not applied to authenticated routes
bash bench/gateway/ctl.sh up || exit 1
NAME="k6load-$S-$N"; docker rm -f "$NAME" >/dev/null 2>&1
MSYS_NO_PATHCONV=1 docker run -d --name "$NAME" -v "$W/bench/gateway/k6:/scripts:ro" -v "$W/bench/.keys:/keys:ro" -v "$W/bench/results/gateway_load_raw:/out" \
  -e SCENARIO="$S" -e OUT="${S}_run${N}.json" -e STAGES="${STAGES:-50,150,300}" -e STAGE_S="${STAGE_S:-120}" -e WARM_S="${WARM_S:-30}" \
  -e RATES="${RATES:-}" -e STEP_S="${STEP_S:-45}" \
  grafana/k6 run --quiet /scripts/read_mix.js >/dev/null
if [ "$S" = "A" ]; then
  # peak = middle of the last stage: warm + 2 full stages + half of the last, plus ~6 s k6 init
  IFS=, read -ra ST <<< "${STAGES:-50,150,300}"
  OFF=$(( ${WARM_S:-30} + (${#ST[@]}-1) * ${STAGE_S:-120} + ${STAGE_S:-120}/2 + 6 - 5 ))
  sleep "$OFF"
  powershell.exe -NoProfile -File "$(cygpath -w "$ROOT/bench/gateway/k6/peak_snapshot.ps1")" > "bench/results/gateway_load_raw/${S}_run${N}_peak_snapshot.txt" 2>&1
fi
docker wait "$NAME" >/dev/null
docker logs "$NAME" 2>&1 | tail -5
docker rm "$NAME" >/dev/null
echo "done $S run $N"
