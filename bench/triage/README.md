# Triage eval harness (WP3)

Drives the REAL `ai-engine` triage pipelines (no Celery, no Redis, no `src.tasks.*`) against the bench Postgres
database `draftly`, using synthetic threads from a dataset JSONL (`bench/data/schema.json`).
The pipeline only ever sees From / Subject / CC-flag, never the email body ("metadata-only classifier").

## Prerequisites
```bash
cd "<repo root>"
source bench/scripts/env.sh        # sets $BENCH_PY, DB_* (draftly @ 127.0.0.1:55432), REDIS_URL, LLM model overrides
cd ai-engine                       # REQUIRED cwd: pydantic loads the LLM key/base URL from .env (never printed)
```
Bench stack must be up (`bench/scripts/setup.sh`). The seed TRUNCATEs the triage tables and refuses to run unless
`DB_NAME=draftly` on `127.0.0.1:55432` (the gateway work uses `draftly_gw`; never share a DB).

## Models
`env.sh` sets `LLM_PRIMARY_MODEL=openai/google/gemini-2.5-flash` and `LLM_FALLBACK_MODEL=openai/google/gemini-2.5-flash-lite`
(overridable with `BENCH_FALLBACK_MODEL`). Verified live on 2026-11-27. The configured app default
(`gemini-2.0-flash-001`) is discontinued on the provider, which is an app bug noted in RESULTS caveats.

## Commands (relative `--dataset` / `--out` paths resolve against the repo root)
Fixture, all three arms, 1 repeat (about 25 LLM calls total):
```bash
for arm in naive_single single batch; do
  "$BENCH_PY" ../bench/triage/run_triage_eval.py --arm $arm --dataset bench/data/fixture_10.jsonl \
     --repeat 1 --limit 10 --max-llm-calls 60 --out bench/results/triage_dev/${arm}_fixture --fresh
done
```
Full dataset (WP4; sequential, 3 repeats, batch@25):
```bash
"$BENCH_PY" ../bench/triage/run_triage_eval.py --arm single --dataset bench/data/triage_gold_v1.jsonl --repeat 3 \
   --max-llm-calls 2500 --out bench/results/triage/single_v1
# arms: naive_single | single | batch (--batch-size 25|10|50). Re-running the same command RESUMES; --fresh restarts.
```
Smoke tests (from anywhere):
```bash
"$BENCH_PY" bench/triage/smoke_test.py          # mock-detection (invalid models => non-zero exit + "MOCK-DETECTED") + metrics self-check
"$BENCH_PY" bench/triage/smoke_test.py --live   # plus all 3 arms on the fixture (~30 calls)
```
Metrics only / compare runs (paired vs the first dir):
```bash
"$BENCH_PY" bench/triage/metrics.py bench/results/triage/single_v1 bench/results/triage/batch_v1 --out bench/results/triage_compare.json
```

## Flags
`--arm` (naive_single|single|batch), `--dataset`, `--batch-size 25`, `--repeat 3`, `--max-llm-calls 2500`
(hard cap on provider attempts, cumulative across resumes; a `BudgetExceeded` BaseException stops the run, progress is kept),
`--limit N` (first N records), `--out DIR`, `--concurrency 1`, `--seed 0` (batch chunk shuffle), `--retries-429 3`
(exponential backoff, each attempt recorded and counted), `--max-mock-events 5`, `--max-invalid-rate 0.02`, `--fresh`.

Exit codes: 0 ok, 1 error, 2 invalid rate above threshold, 3 call budget reached (resumable), 4 mock fallback detected.

## Arms
- `naive_single`: `Pipeline([LoadThreadStage, LLMTriageStage, SaveTriageResultStage])` with `_is_noreply` patched off: every thread goes to the LLM.
- `single`: `create_triage_pipeline()` (heuristics: user-replied, draft-in-progress, no-reply, then LLM per thread).
- `batch`: `create_batch_triage_pipeline()`. Threads are grouped by persona (= one user, as in production), shuffled per repeat with `--seed`,
  chunked by `--batch-size`; heuristics first, then one LLM call per chunk for the rest.

## Output (per run dir)
`threads.jsonl` (per thread-run: gold, pred, method, observed_path, model, valid + invalid_reasons, raw_label),
`calls.jsonl` (per provider attempt: model, role primary|fallback|mock, latency, tokens, recorded cost, error, raw response),
`checkpoint.jsonl` (one line per completed unit, written last; partial units are ignored on resume),
`run_config.json`, `summary.json`.
`summary.json` includes `git_sha`, `git_dirty`, `dataset_sha256`, `llm_calls` (primary/fallback/failed/mock split),
`models.answering`, and the full `metrics` block: accuracy and macro-F1 with 1,000-sample thread-clustered bootstrap CIs, per-class P/R/F1,
confusion matrix, slices (overall, llm_path, heuristic_path, easy, hard, per expected_path), routing check
(observed vs expected path), validity (invalid/omission rates), cost/efficiency (calls, tokens, recorded vs computed $, p50/p95 latency, per 100 thread-runs).
Computed $ uses `bench/config/pricing.json`; models without a price entry are listed under `unpriced_calls_by_model` (currently `gemini-2.5-flash-lite`).

## Label mapping
The dataset's `gold_label` values equal the pipeline's category ids (`reply_needed, already_replied, draft_in_progress, promotions, info, junk`),
so no normalization is needed. What each stage writes:
| stage | classification | method | reasoning marker | dataset `expected_path` |
|---|---|---|---|---|
| CheckUserRepliedStage / batch inline | already_replied | heuristic | "User replied after last incoming..." | heuristic_replied |
| CheckDraftInProgressStage / batch inline | draft_in_progress | heuristic | "A native draft is already in progress..." | heuristic_draft |
| no-reply shortcut (in LLMTriageStage / batch) | info (always) | heuristic | "Sender is a no-reply address" | heuristic_noreply |
| LLM | any of the 6 | llm | model text | llm |
The runner derives `observed_path` from method + reasoning and reports agreement with `expected_path` (`routing.path_agreement`).
The no-reply shortcut always answers `info`, so gold `reply_needed/promotions/junk` threads from no-reply senders are wrong by construction.

## Validity rules (a thread is invalid if)
pipeline error / no result / `llm_error` / mock fallback triggered / LLM answer with mock or zero-token metadata / omitted from the batch response
("Missing from LLM response") / JSON parse error / the raw model label is not one of the 6 ids (the pipeline silently rewrites it to `info`) /
the persisted `triage_results` row disagrees with the in-memory result. Invalid threads still count as wrong in accuracy; the run fails if invalid > 2%.

## Known pipeline quirks (not fixed, by design)
- `BatchLLMTriageStage` assigns `thread_messages` only under `if user_email_lower:` but uses it for the draft check afterwards (NameError if the user row had no email). Seeds always include the user, so it is not triggered.
- Heuristic precedence differs between modes (single: replied, draft, no-reply; batch: no-reply, replied, draft), so the dataset only contains threads where both modes agree.
- `_mock_fallback` returns canned `reply_needed` JSON; in batch mode that makes the other threads "Missing from LLM response". The harness replaces it with `MockFallbackTriggered`.
