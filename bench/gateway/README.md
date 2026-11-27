# Gateway bench fixtures (WP5)

Real gateway (HTTP + BullMQ workers in ONE process) + real Postgres/Redis (bench stack) + a Gmail mock.
Database is `draftly_gw` (never `draftly`).

## One-time
```bash
source bench/scripts/env.sh
docker exec draftly-bench-postgres psql -U draftly -d postgres -c "CREATE DATABASE draftly_gw"   # once
DB_NAME=draftly_gw bash -c 'cd gateway && npx tsx ../bench/gateway/migrate.mjs'                  # 19 migrations, 21 tables
```

## Run (3 steps; stop the gateway before reseeding)
```bash
source bench/scripts/env.sh; export DB_NAME=draftly_gw
(cd gateway && npx tsx ../bench/gateway/seed.ts)              # 300 users x 50 threads; writes bench/.keys/tokens.json (~7 s)
node bench/gateway/gmail-mock.mjs &                           # http://127.0.0.1:4010 (GMAIL_MOCK_URL)
bash bench/gateway/start-gateway.sh &                         # http://localhost:3000, NODE_ENV=production, LOG_LEVEL=warn
# cold start takes ~30 s on this machine (tsx compile); wait for /api/v1/admin/health = 200
node bench/gateway/verify.mjs                                 # acceptance: health, inbox=50, approve -> exactly 1 messages.send
```
`start-gateway.sh` env overrides: `API_PORT`, `LOG_LEVEL` (default `warn`; request logging at `info` distorts load tests),
`RATE_LIMIT_USER_PER_MIN`, `RATE_LIMIT_IP_PER_MIN`, `GMAIL_MOCK_URL`.
Stop: kill the node processes (gateway, mock). There is no separate send-reply process: **the send-reply, gmail-sync and
draft-sync BullMQ workers all run in-process with the gateway** (`index.ts` calls `startSendReplyWorker()` etc.).

## Files
- `fixture.mjs` shared deterministic naming (user idx + thread idx determine every Gmail id/header); used by seed and mock.
- `gmail-mock.mjs` zero-dep Gmail mock. `preload-gmail-mock.mjs` redirects googleapis to it and blocks non-loopback egress.
- `start-gateway.sh`, `seed.ts`, `verify.mjs`, `migrate.mjs` (WP0).
- `bench/.keys/tokens.json` (gitignored): `{meta, users:[{idx,userId,email,connectionId,token,threads:[{id,externalThreadId,draftId,classification}]}]}`.

## Safety (nothing can reach real Google)
- Dummy `GOOGLE_CLIENT_ID/SECRET`; `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `AI_WORKER_URL` exported empty so `../.env` cannot supply them.
- Seeded tokens are encrypted dummies (`mock-at-uNNNN` / `mock-rt-uNNNN`) via the real `EncryptionService`.
- The preload patches `http/https.request|get` and `fetch` to THROW for any non-loopback host. This fired during development
  (see below) and turned a misrouted call into a failed send instead of a real network request. The mock never returns 401,
  so the OAuth refresh path is not triggered (and would be blocked anyway).
- Seed refuses any DB other than `draftly_gw` and any Redis other than `:56379`.

## Preload vs source seam
**No app code was changed.** PLAN's preferred approach (`google.options({rootUrl})`) does NOT work on its own with
googleapis 144: `googleapis-common` only rewrites URLs when `rootUrl` is in the per-API context (`google.gmail({rootUrl})`),
not in global `google.options`. The preload therefore also wraps `google.gmail()` to inject `rootUrl`; `google` is the same
CJS singleton the gateway imports, so this takes effect in-process. The `gmail.adapter.ts` seam was not needed.

## Seed contents
300 users (`bench-user-NNNN@bench.draftly.test`, role user), 300 active gmail connections, 15,000 threads (50/user,
last_message_at = base - i hours, distinct), 30,000 messages (2/thread, bodies populated so GET thread does not hit Gmail),
15,000 triage_results (classification round-robin reply_needed/info/promotions/junk, method llm), 15,000 drafts
(status `generated`, version 1, `current_content` NULL, `external_draft_id` NULL). Seed also deletes `bull:*`,
`draftly:rl:*`, `draftly:refresh_tokens:*`, `celery*`, `*-queue` keys from the bench Redis. Fresh random UUIDs each seed
(BullMQ jobIds are `send-reply-<draftId>`, so reseeding also avoids stale-job collisions).
Tokens: RS256, 30-day expiry, payload `{sub,email,role:'user',type:'access'}`, no iss/aud (the gateway checks neither).

## Gateway facts verified from the code (paths are under /api/v1)
- Health: `GET /admin/health` (DB+Redis; 200/503), `GET /admin/ping`. Note: not `/health`.
- Auth: `Authorization: Bearer <RS256 JWT>`, `type` must be `access`. Per-user rate limit (Redis, default 100/min) applies to
  every authenticated route except `PUT/DELETE /profile`.
- Inbox: `GET /inbox?limit&offset&category` (default limit 50, max 100). Thread/draft/triage: `GET /connections/gmail/threads/:id[/draft|/triage]`.
  `/me` is `GET /auth/me`; usage is `GET /usage`.
- Draft flow: `PUT /connections/gmail/threads/:id/draft {content}`, `POST .../approve`, `POST .../reject`, `POST .../regenerate`.
- Send path: approve -> `send-reply` BullMQ job (attempts 3, exponential backoff 10 s, concurrency 3, 5 jobs/s limiter).
  If the draft has no `external_draft_id` (all seeded drafts) the worker calls `messages.send`; if a PUT edit has synced a
  Gmail draft first (draft-sync worker -> `drafts.create`) it calls `drafts.send`. Both verified against the mock.

## Mock API
Gmail paths under `/gmail/v1/users/me/`: `threads` (list, paged 20/page), `threads/{id}` (metadata|full), `messages/send`,
`drafts` (create), `drafts/{id}` (PUT update, DELETE), `drafts/send`; stubs for `profile`, `labels`, `history` (unused by the gateway).
Control plane:
- `GET /__calls[?op=messages.send&threadId=&draftId=&summary=1]`: every call (seq, ts, op, threadId, draftId, to, subject, status, failedByMode).
  `summary=1` gives counts by `op:status` and `successfulSendsByThread`.
- `POST /__reset[?keepConfig=1]`: clears calls, mock drafts, fail counters (and config).
- `GET|POST /__config`: `{"failFirstSend":{"threads":["thr-u0001-003"] or "*","status":500,"times":1},"latencyMs":0}`.
  Set it AFTER `__reset`. Example (WP7 send_retry): POST that config, approve, wait ~10 s (BullMQ backoff): calls show
  `messages.send:500(inj)` then `messages.send:200`; `send_attempts` has one `failed` (attempt 1) and one `delivered` (attempt 2).
- Thread external ids are `thr-uNNNN-TTT`; the mock finds the user from the bearer token (`mock-at-uNNNN`).

## Differences from PLAN.md's description
- PUT draft, approve, reject, send-worker match the findings (unconditional `version+1`, status check-then-act, jobId dedupe,
  worker guard `status==='approved'`). Extra detail: a 409 on PUT/approve only covers `sent`/`approved`; after a failed send the
  draft stays `approved`, so the BullMQ retry still passes the worker guard. The worker has no `external_message_id`/idempotency
  check before calling Gmail (the only dedupe is the jobId).
- `draft-sync` jobIds are `draft-sync-<action>-<draftId>` and completed jobs are retained (last 200), so a later identical
  create/update for the same draft inside that window is silently dropped by BullMQ. Relevant to WP7 concurrent_edit
  (Gmail draft sync is coalesced; it is not part of the DB lost-update count).
- Sync (`POST /connections/gmail/sync`) uses jobId `gmail-sync-<connectionId>` with a get-then-add dedupe (race-prone) and a
  user with no sent mail triggers 5 extra `in:sent` Gmail calls. Triage dispatch goes to a Redis Celery queue with no consumer
  in this bench (messages just accumulate; seed clears them).
- Health is `/api/v1/admin/health`, not `/health`. The gateway checks no JWT iss/aud.
- No separate worker process is needed or provided.
