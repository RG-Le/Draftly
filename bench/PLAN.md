# Draftly Benchmark Plan (branch: bench/eval-harness)

Planner: Fable. Orchestrator: Opus. Workers: Sonnet/Haiku. ROOT = repo root.
Goal: real, reproducible, defensible numbers for a resume. **Never invent or tune numbers. Report whatever is measured.**

## Global rules for every worker
- NEVER cat/grep/print/copy `.env` or any key. Settings load it automatically: pydantic reads `.env`/`../.env` relative to cwd (run ai-engine code with cwd=ai-engine); process env vars override it. Gateway dotenv does not override existing env vars.
- Don't modify app behavior. The only allowed app edits are the ones listed (gmail rootUrl seam fallback; `test:unit` npm script; WP9 only with approval).
- Bench stack only: Postgres `127.0.0.1:55432`, Redis `127.0.0.1:56379`, password `bench_pw`. Never touch dev volumes or containers.
- LLM hard budget $2. Expected cost is under $0.50. Every runner gets a `--max-llm-calls` guard.
- Quote paths: the repo path has spaces and lives on OneDrive.
- Commit your work on branch bench/eval-harness with clear messages. Do not push.

## Code findings (from reading; benchmarks confirm)
1. Triage never sees the email body.
   - Single mode (`LLMTriageStage`, triage_pipeline.py ~242-255) sends From/Subject/CC flags.
   - Batch mode (`BatchLLMTriageStage` ~449-461) sends one line per thread, `[i] From | Subject | CC`.
   - Gold labels come from the full email, so report this as a "metadata-only classifier".
2. Optimistic locking is NOT implemented.
   - PUT draft (gateway/src/infrastructure/http/routes/connections.ts ~758-840) does an unconditional version+1 update.
   - It returns 409 only for sent/approved drafts.
   - Measure the lost-update rate.
3. There is no Redlock and no Redis NX send lock, despite docs/concurrency-and-reliability.md.
   - The real protections are: a /approve status check-then-act (~845-908, no transaction), BullMQ `jobId: send-reply-${draftId}` (workers/send-reply.worker.ts ~59-66), and the worker's status guard.
4. Recorded cost is probably $0: `_call_model` swallows `completion_cost` errors. Compute $ from tokens × `bench/config/pricing.json`, which records source URL and date.
5. Mock fallback (`_mock_fallback`, model "mock_fallback", 0 tokens).
   - In batch mode it makes the other threads come back as "Missing from LLM response"/info.
   - MUST be detected: patch it to raise `MockFallbackTriggered`, mark those threads invalid, and fail the run if invalid >2%.
6. Latent bug: `thread_messages` in BatchLLMTriageStage is assigned only under `if user_email_lower:` (~407) but used at ~433. Seeds always include the user. Note this in caveats; don't fix it.
7. Host Python has no litellm, so use the venv `bench/.venv`. k6/autocannon are not installed (k6 can run via docker `grafana/k6`). `gateway/package.json` references a missing jest.config.ts.

## Running the real pipeline in isolation
- Use real Postgres and the real pipeline objects. No Celery, no Redis. Do NOT import `src.tasks.*` (it instantiates Celery and enqueues drafts).
- Entry points:
  - `create_triage_pipeline()`: stages LoadThreadStage, CheckUserRepliedStage, CheckDraftInProgressStage, LLMTriageStage, SaveTriageResultStage.
  - `create_batch_triage_pipeline()`: stages LoadBatchThreadsStage, BatchLLMTriageStage, SaveBatchTriageResultsStage. Needs `ctx.data["thread_ids"]`.
  - `await pipeline.execute(PipelineContext(correlation_id, user_id: UUID, thread_id: UUID, data={}))`.
  - Read `ctx.data["triage_result"]` or `["batch_triage_results"]`, `ctx.usage.to_dict()`, `ctx.errors`, and the persisted triage_results row (`llm_metadata.model`).
  - These mirror `_async_classify_thread` and `_async_classify_thread_batch` in ai-engine/src/tasks/triage_tasks.py.
- Use one `asyncio.run()` per run and call `await src.config.database.dispose_engine()` at the end.
- Schema: run the real knex migrations (`npm run migrate` in gateway/ with bench DB env vars). Do not use `create_all`.
- Seeding:
  - Insert `users`.
  - Insert `user_connections` via raw SQL; the NOT NULL encrypted token columns get dummy bytes.
  - Insert `email_threads`/`email_messages`; each message needs a unique `external_message_id`.
  - Leave `user_preferences` empty.
- Instrumentation (patch inside the bench process):
  - Wrap `LLMService._call_model` to log `{model, role primary|fallback, latency_ms, in/out tokens, cost, error}`.
  - Make `_mock_fallback` raise.
  - Assert that every `method=="llm"` result has a model other than mock and input_tokens > 0.
  - Ablation arm "naive_single": `Pipeline([LoadThreadStage(), LLMTriageStage(), SaveTriageResultStage()])` with `_is_noreply` patched to always return False.
- Pre-flight: make one `LLMService().generate(...)` call and abort if the mock answers. Print only the model name.
- Run with cwd=ai-engine, the bench DB_*/REDIS_URL exported, and PYTHONPATH pointing at ai-engine.

## Gateway isolation
- Run the real gateway (`npx tsx src/index.ts`, cwd=gateway) on the host against the bench stack. Set these explicitly:
  - DB_HOST=localhost, DB_PORT=55432, DB_PASSWORD=bench_pw, REDIS_URL
  - a freshly generated SECRET_ENCRYPTION_KEY
  - JWT key paths pointing at bench/.keys
  - dummy GOOGLE_CLIENT_ID/SECRET
  - AI_WORKER_URL left unset
- Gmail mock:
  - Preferred: preload `bench/gateway/preload-gmail-mock.mjs`, which sets `google.options({rootUrl: GMAIL_MOCK_URL})`. The mock server `bench/gateway/gmail-mock.mjs` exposes a `GET /__calls` log.
  - Fallback: a 2-line `rootUrl` env seam in gateway/src/domain/connectors/gmail.adapter.ts ~55.
- Auth: the seed signs RS256 access tokens with the bench key, payload `{sub, email, role, type:'access'}` (see token.service.ts).
- User rate limit is 100/min by default. The primary scenario keeps that limit with each virtual user at ≤1 rps. The capacity scenario sets RATE_LIMIT_USER_PER_MIN=100000 and says so in RESULTS.

## Work packages
Order:
1. WP0 first.
2. Then in parallel: WP1, WP3, WP5, WP8.
3. WP2 after WP1.
4. WP4 after WP2 and WP3.
5. WP6 and WP7 after WP5.
6. WP10 last.

WP9 needs the user's approval. WP11 is optional.

### WP0 Scaffold
Create:
- `bench/docker-compose.bench.yml`: project draftly-bench, postgres:16-alpine and redis:7-alpine on the ports above.
- `bench/requirements.txt`: the ai-engine requirements minus poetry, plus pytest, pytest-asyncio, pytest-cov, scikit-learn.
- `bench/scripts/setup.sh`: venv, compose up, migrate, keys into bench/.keys.
- `bench/scripts/env.sh`: exports the bench variables only; never sources .env.
- `bench/config/pricing.json`: verified prices with source/date, or null plus a flag.
- `bench/common/sysinfo.py`: writes results/environment.json.
- `.gitignore`: add bench/.venv and bench/.keys.

Accept when:
- the stack is healthy and has 13+ tables;
- imports work in the venv;
- the pre-flight call answers with a non-mock model.

### WP1 Dataset
Sonnet writes:
- `bench/data/LABELING_GUIDE.md`, derived from ai-engine/src/config/triage_categories.json, plus tie-breakers;
- `bench/data/schema.json`;
- `bench/data/validate.py`.

Haiku shards write `bench/data/raw/shard_{1..4}.jsonl`, about 360 threads in total. Record format:
```
{id, persona_id, messages:[{from,to[],cc[],subject,body_text,received_at,is_sent_by_user,is_draft}],
 gold_label, expected_path: llm|heuristic_noreply|heuristic_replied|heuristic_draft,
 difficulty: easy|hard, notes}
```
Target mix:
- about 90 reply_needed, 70 info, 60 promotions, 40 junk
- about 40 no-reply senders
- about 30 already-replied threads
- about 20 drafts in progress
- about 10 adversarial structures
- at least 25% hard

Use no real people. Accept when validate.py passes, there are no duplicate ids or subjects, and counts are within ±10% of target.

### WP2 Label audit
1. A blind Sonnet relabel sees the guide and the full email, with gold/notes/difficulty/expected_path stripped. Output goes to `audit/blind_labels.jsonl`.
2. `audit/agreement.py` writes results/label_agreement.json: kappa and per-class agreement.
3. Disagreements go to adjudication.csv. A fresh context that has only the guide adjudicates them. Drop items that stay ambiguous.
4. `audit/human_spotcheck.csv` holds 50 stratified items for the user to label.
5. Freeze `data/triage_gold_v1.jsonl` and record its sha256 in data/MANIFEST.json BEFORE any eval.
6. If kappa < 0.75, revise the guide and re-audit.

### WP3 Triage harness
Files:
- `bench/triage/seed.py`
- `instrument.py` (patches plus MockFallbackTriggered)
- `run_triage_eval.py`
  - flags: `--arm naive_single|single|batch --batch-size 25 --dataset --repeat 3 --max-llm-calls 2500 --limit --out`
  - per-thread and per-call records
  - checkpoint/resume
- `metrics.py`, using sklearn:
  - accuracy and macro-F1, each with a 1,000-sample bootstrap CI
  - per-class precision, recall and F1, plus the confusion matrix
  - slices: overall, LLM-path, heuristic-path, hard, single vs batch
- `bench/data/fixture_10.jsonl`
- `smoke_test.py`: set the LLM model env vars to invalid models and assert a non-zero exit plus a mock-detected message.

Accept when the `--limit 10` smoke run and the mock smoke test pass, and the output includes the primary/fallback split and the git SHA.

### WP4 Run M1–M3
1. Run the naive_single, single and batch@25 arms, 3 repeats each, sequentially, with backoff on 429.
2. Optionally run batch@10 and batch@50 once each.
3. Write `results/triage_quality.json`, `triage_cost.json` and `triage_calls.jsonl`.

For each arm report:
- calls, tokens, $ per 100 threads, wall time per 100 threads, and mean and p95 call latency
- batch-vs-single reduction measured on the same LLM-routed subset
- heuristic resolution % together with the dataset mix
- omission and invalid rates
- recorded vs computed $

Accept when there are 0 mock answers and invalid is under 2%.

### WP5 Gateway fixtures
Files:
- gmail-mock.mjs and preload-gmail-mock.mjs
- start-gateway.sh, run with NODE_ENV=production
- `bench/gateway/seed.ts`, run with tsx from gateway/ and using EncryptionService and knex. It seeds:
  - 300 users, each with an active gmail connection that has encrypted dummy tokens and connector_metadata.email
  - 50 threads per user, each with messages, a triage result and a draft in status generated with a null external_draft_id
  - `bench/.keys/tokens.json`

Accept when:
- /api/v1/inbox returns 50 threads
- health returns 200
- a manual approve produces exactly 1 mock send

### WP6 Load test (M4)
- Use k6 via `docker run grafana/k6` against host.docker.internal:3000. Fall back to autocannon.
- `bench/gateway/k6/read_mix.js` sends:
  - inbox 40%
  - thread 25%
  - draft 15%
  - triage 10%
  - usage 5%
  - me 5%
- Each virtual user uses its own token and a 1 s think time.
- Stages: 50, 150 and 300 virtual users, 2 min each, after a 30 s warm-up.
- A second scenario raises the limiter and ramps until p95 > 500 ms or errors > 1%.
- Write results/gateway_load.json with p50/p95/p99, RPS, errors by status, and 429s per stage and per endpoint.
- Run the 300-user stage 3 times and report the median.
- Caveat: single laptop, with the load generator co-located.

### WP7 Concurrency (M5, M6)
Scripts in `bench/gateway/concurrency/`:
- `dup_send.mjs`: 200 drafts × 20 concurrent approves. Count mock sends per thread, send_attempts delivered, and approve rows.
- `send_retry.mjs`: the first send fails with a 500. Expect exactly 1 delivered after retry.
- `dup_sync.mjs`: 20 concurrent syncs for 50 users. Count sync jobs.
- `concurrent_edit.mjs`: 10 concurrent PUTs, 200 trials. Measure the final version vs expected, duplicate versions, 409s and the lost-update rate.

Write results/concurrency.json. Reseed for every run. If duplicate sends are above 0, STOP and report to the orchestrator.

### WP8 Tests (M7)
ai-engine/tests/:
- `test_base_pipeline.py`
- `test_llm_service.py`: patch `litellm.acompletion`. Cover primary, fallback, mock, and the SoftTimeLimit re-raise.
- `test_triage_helpers.py`
- `test_triage_stages.py`: patch get_session_factory and the LLM.
- `test_draft_format.py`
- `integration/test_triage_pg.py`, marked integration

gateway/tests/, using `node --import tsx --test`:
- Encryption round-trip and tamper detection
- TokenService
- CeleryBridge envelope (fake redis)
- ConnectorRegistry
- error classes
- Add an npm `test:unit` script.

Write results/tests.json with counts, pass/fail and coverage, generated by a script. Unit tests must run offline.

### WP9 (APPROVAL REQUIRED)
- Add real optimistic locking: an expectedVersion check, with 409 when 0 rows update.
- Wrap /approve in a transaction.
- Produce before/after results: concurrency_before.json vs concurrency.json.

### WP10 Results
- `bench/RESULTS.md`, per metric: what, how, command, n and hash, the model ids that answered, date, hardware, and the raw file.
- A caveats section.
- `bench/README.md` with reproduction steps.
- `scripts/check_results_refs.py`: every number must trace back to a key in a results JSON file.

### WP11 (optional) Draft quality
- 4 personas × 8 sent emails, and 40 drafts.
- Run deterministic checks.
- Blind persona attribution against a 25% chance baseline, with a binomial CI. Label it exploratory.

## Resume claims: DO NOT claim
circuit breakers, redlock/distributed locks, "3-layer idempotency", optimistic locking (unless WP9 is done), real-user numbers, or draft-quality scores as headline numbers.

## Orchestrator decisions (after WP0)
- WP0 finding: the configured primary model `openai/google/gemini-2.0-flash-001` is DISCONTINUED on the provider. Every call fails over to `gemini-2.5-flash`, which is a real app bug. Record it in the RESULTS caveats.
  - For benchmarking, bench/scripts/env.sh sets `LLM_PRIMARY_MODEL=openai/google/gemini-2.5-flash` (an env override, so no app edit).
  - It also sets LLM_FALLBACK_MODEL to a live model that WP3 verifies (e.g. `openai/google/gemini-2.5-flash-lite`).
  - Gemini 2.5 Flash reroutes after 2026-12-01, so the WP4 runs must finish before then, or record the actual answering model.
- Results go under `bench/results/`, not the repo-root `results/`.
- DB isolation between workers:
  - The triage eval (WP3/WP4) uses database `draftly`.
  - The gateway work (WP5–WP7) uses a separate database `draftly_gw` on the same bench Postgres: create it and run migrate.mjs against it with DB_NAME=draftly_gw.
  - The triage seed truncates tables, so the two must never share a DB.
