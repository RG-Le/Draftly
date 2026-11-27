# Draftly benchmark harness

Reproducible evaluation of Draftly's triage pipeline (quality, cost, latency), gateway (load, concurrency) and test suite.
Results and interpretation: [RESULTS.md](RESULTS.md). Resume wording: [RESUME_BULLETS.md](RESUME_BULLETS.md). Plan and rules: [PLAN.md](PLAN.md).

Everything runs on one machine against an isolated Docker stack (Postgres `127.0.0.1:55432`, Redis `127.0.0.1:56379`, password `bench_pw`, compose project `draftly-bench`). It never touches dev containers or volumes. The Gmail API is a local mock; nothing reaches Google.

## Prerequisites
- Windows with Git Bash (commands below are bash), Docker Desktop, Python 3.12, Node 22.
- For the triage benchmark only: a working LLM key in `ai-engine/.env` (read automatically by pydantic with cwd=`ai-engine`; the harness never prints it, and `bench/scripts/env.sh` never sources `.env`). The triage benchmark spends roughly half a US dollar in total; every runner has a `--max-llm-calls` guard.
- Run every command from the repo root unless stated. The repo path contains spaces: quote it.

## Setup (once)
```bash
bash bench/scripts/setup.sh          # venv (bench/.venv), JWT + encryption keys (bench/.keys), compose up, real knex migrations on DB `draftly`
source bench/scripts/env.sh          # per shell: exports DB_*/REDIS_URL/model overrides and $BENCH_PY (never sources .env)
# gateway benchmarks use a separate database so the triage seed (which TRUNCATEs) can never collide:
docker exec draftly-bench-postgres psql -U draftly -d postgres -c "CREATE DATABASE draftly_gw"
DB_NAME=draftly_gw bash -c 'cd gateway && npx tsx ../bench/gateway/migrate.mjs'
```
`env.sh` sets `LLM_PRIMARY_MODEL=openai/google/gemini-2.5-flash` and `LLM_FALLBACK_MODEL=openai/google/gemini-2.5-flash-lite` because the app's configured primary model is discontinued on the provider (see RESULTS finding F1). Override the fallback with `BENCH_FALLBACK_MODEL`.

## One command per metric

| Metric | Command (from repo root) | Writes |
|---|---|---|
| Dataset check | `"$BENCH_PY" bench/data/validate.py` | exit code (shape, counts, duplicates) |
| Label audit (M-audit) | `"$BENCH_PY" bench/data/audit/agreement.py` | `results/label_agreement.json`, `data/audit/adjudication.csv` |
| M1-M3 triage quality, cost, latency | see "Triage" below | `results/triage_runs/*`, then `triage_quality.json`, `triage_cost.json`, `triage_calls.jsonl` |
| M4 gateway load | see "Gateway load" below | `results/gateway_load_raw/*`, `gateway_load.json` |
| M5/M6 concurrency (pre-fix) | `bash bench/gateway/concurrency/run_all.sh` | `results/concurrency_parts/*`, `concurrency_before.json` |
| M7 tests and coverage | `"$BENCH_PY" bench/scripts/collect_tests.py` | `results/tests.json` |
| Verify RESULTS.md against the JSON | `python bench/scripts/check_results_refs.py --strict` | exit code |

Re-running a metric **overwrites** its results file. Copy `bench/results/` first if you want to keep the published numbers.

### Triage (M1-M3)
Smoke tests first (mock-fallback detection must fail loudly; the live variant makes about 30 LLM calls):
```bash
"$BENCH_PY" bench/triage/smoke_test.py            # offline: invalid models => non-zero exit + "MOCK-DETECTED", metrics self-check
"$BENCH_PY" bench/triage/smoke_test.py --live     # plus the three arms on the 10-thread fixture
```
Full run, sequential. Re-running a command RESUMES from its checkpoint; add `--fresh` to restart. Exit codes: 0 ok, 1 error, 2 invalid rate above 2%, 3 call budget reached, 4 mock fallback detected.
```bash
source bench/scripts/env.sh && cd ai-engine
D=bench/data/triage_gold_v1.jsonl
"$BENCH_PY" ../bench/triage/run_triage_eval.py --arm naive_single --dataset $D --repeat 3 --max-llm-calls 1300 --out bench/results/triage_runs/naive_single
"$BENCH_PY" ../bench/triage/run_triage_eval.py --arm single       --dataset $D --repeat 3 --max-llm-calls 1000 --out bench/results/triage_runs/single
"$BENCH_PY" ../bench/triage/run_triage_eval.py --arm batch --batch-size 25 --dataset $D --repeat 3 --max-llm-calls 200 --out bench/results/triage_runs/batch25
"$BENCH_PY" ../bench/triage/run_triage_eval.py --arm batch --batch-size 10 --dataset $D --repeat 1 --max-llm-calls 100 --out bench/results/triage_runs/batch10
"$BENCH_PY" ../bench/triage/run_triage_eval.py --arm batch --batch-size 50 --dataset $D --repeat 1 --max-llm-calls 60  --out bench/results/triage_runs/batch50
cd .. && "$BENCH_PY" bench/triage/aggregate.py
```
The dataset is frozen: `bench/data/triage_gold_v1.jsonl`, sha256 in `bench/data/MANIFEST.json`. More options: [triage/README.md](triage/README.md). Note that the model (`gemini-2.5-flash`) reroutes after 2026-12-01, so later re-runs will answer with a different model and will not reproduce the published numbers exactly.

### Gateway load (M4)
Needs Docker (k6 runs as `grafana/k6`). Each `run_load.sh` call reseeds `draftly_gw`, restarts the gateway and the Gmail mock, runs k6, and (scenario A) captures a peak resource snapshot.
```bash
for i in 1 2 3; do bash bench/gateway/k6/run_load.sh A $i; done                    # 50/150/300 VUs x 120 s each, default rate limits
RATES=200,400,600,800,1000,1300,1600 STEP_S=45 bash bench/gateway/k6/run_load.sh B 1   # open-model coarse sweep (rate limit raised)
RATES=220,250,280,300,320,350         STEP_S=45 bash bench/gateway/k6/run_load.sh B 2   # fine sweep around the knee
node bench/gateway/k6/aggregate_load.mjs                                            # -> results/gateway_load.json
```
The docker-overhead cross-check (host-native autocannon vs k6-in-docker) is recorded under `autocannon_compare` in `gateway_load.json`; it was produced manually (raw file `results/gateway_load_raw/autocannon_compare.json`, merged by `aggregate_load.mjs`); the equivalent is e.g. `npx autocannon -c 50 -d 15 -H "Authorization: Bearer <token from bench/.keys/tokens.json>" "http://localhost:3000/api/v1/inbox?limit=50"` against a gateway started with `RATE_LIMIT_USER_PER_MIN=100000`. Details and the gateway/mocks layout: [gateway/README.md](gateway/README.md).

### Concurrency (M5/M6, pre-fix)
`run_all.sh` reseeds and restarts the gateway before every scenario (`dup_send`, `send_retry`, `dup_sync`, `concurrent_edit`) and merges the parts. It takes several minutes (retry backoff is real time). It leaves the gateway and mock running; stop them with the teardown below. Output is labelled `BEFORE (no optimistic locking, WP9 not applied)`.

## Teardown
```bash
bash bench/gateway/ctl.sh stop       # stop the gateway (port 3000) and the Gmail mock (port 4010)
bash bench/scripts/teardown.sh       # docker compose down -v: removes the bench containers AND their data (Postgres is tmpfs-backed anyway)
```
`bench/.venv` and `bench/.keys` are git-ignored local artifacts; delete them to start from scratch.

## Layout
- `data/` synthetic dataset, schema, labelling guide, validator, `audit/` (blind relabels, agreement script, human spot-check CSV: PENDING)
- `triage/` eval harness (real pipelines, mock detection, call cap) and aggregator
- `gateway/` Gmail mock, fixtures/seed, k6 scripts, concurrency scenarios
- `scripts/` setup, env, teardown, test/coverage collector, `check_results_refs.py`
- `results/` raw and aggregated outputs (the only source RESULTS.md may quote)
- `config/pricing.json` price table with source and date (the gateway block is marked unverified)
