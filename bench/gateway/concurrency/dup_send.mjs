// WP7 / M5: N drafts x K concurrent POST /approve. Counts external effects at the Gmail mock and in DB rows.
//   node bench/gateway/concurrency/dup_send.mjs [--drafts 200] [--k 20] [--batch 20]
import { tokens, api, db, mockReset, mockCalls, sleep, countBy, hist, preflight, writePart, isSend, arg } from './lib.mjs';

const N = arg('drafts', 200), K = arg('k', 20), BATCH = arg('batch', 20);
await preflight();
const pool = db();
const targets = tokens.users.slice(0, N).map((u) => ({ user: u, thread: u.threads[0] })); // 1 draft per user -> K req/user < 100/min limit
await mockReset();
const draftIds = targets.map((t) => t.thread.draftId);

const httpStatuses = [];
const t0 = Date.now();
for (let i = 0; i < targets.length; i += BATCH) {
  const batch = targets.slice(i, i + BATCH);
  const res = await Promise.all(batch.flatMap((t) => Array.from({ length: K }, () => api('POST', `/connections/gmail/threads/${t.thread.id}/approve`, t.user))));
  for (const r of res) httpStatuses.push(r.status);
}
const fireMs = Date.now() - t0;

// wait for the send-reply queue to drain: no draft left in 'approved' (or 240 s)
let lastCalls = -1, stable = 0, drainMs = null;
const dl = Date.now() + 240_000;
while (Date.now() < dl) {
  const { rows } = await pool.query(`SELECT count(*)::int AS n FROM drafts WHERE id = ANY($1) AND status='approved'`, [draftIds]);
  const calls = (await mockCalls()).filter(isSend).length;
  if (rows[0].n === 0) {
    if (drainMs === null) drainMs = Date.now() - t0;
    stable = calls === lastCalls ? stable + 1 : 0;
    if (stable >= 4) break;
  }
  lastCalls = calls;
  await sleep(1500);
}
await sleep(5000); // trailing-duplicate window

const calls = await mockCalls();
const sends = calls.filter(isSend);
const okByThread = countBy(sends.filter((c) => c.status === 200), (c) => c.threadId);
const anyByThread = countBy(sends, (c) => c.threadId);
const perDraft = targets.map((t) => okByThread[t.thread.externalThreadId] || 0);
const duplicateSends = perDraft.reduce((a, n) => a + Math.max(0, n - 1), 0);

const [sa, da, st] = await Promise.all([
  pool.query(`SELECT draft_id, status, count(*)::int n FROM send_attempts WHERE draft_id = ANY($1) GROUP BY 1,2`, [draftIds]),
  pool.query(`SELECT draft_id, count(*)::int n FROM draft_actions WHERE draft_id = ANY($1) AND action_type='approve' GROUP BY 1`, [draftIds]),
  pool.query(`SELECT status, count(*)::int n FROM drafts WHERE id = ANY($1) GROUP BY 1`, [draftIds]),
]);
const delivered = new Map(), failed = new Map();
for (const r of sa.rows) (r.status === 'delivered' ? delivered : failed).set(r.draft_id, r.n);
const deliveredPerDraft = draftIds.map((d) => delivered.get(d) || 0);
const approveRows = new Map(da.rows.map((r) => [r.draft_id, r.n]));
const approveRowsPerDraft = draftIds.map((d) => approveRows.get(d) || 0);

const result = {
  scenario: 'dup_send',
  params: { drafts: N, concurrentApprovesPerDraft: K, totalApproveRequests: N * K, requestsInFlightPerBatch: BATCH * K },
  http: { statusCounts: hist(httpStatuses), fireMs },
  mock: {
    totalCallsByOpStatus: countBy(calls, (c) => `${c.op}:${c.status}`),
    successfulSendsTotal: perDraft.reduce((a, b) => a + b, 0),
    sendCallsAnyStatusTotal: sends.length,
    draftsWithZeroSends: perDraft.filter((n) => n === 0).length,
    draftsWithExactlyOneSend: perDraft.filter((n) => n === 1).length,
    draftsWithMoreThanOneSend: perDraft.filter((n) => n > 1).length,
    successfulSendsPerDraftHistogram: hist(perDraft),
    maxSendsOnOneThread: Math.max(0, ...perDraft),
    anyStatusSendsPerThreadHistogram: hist(targets.map((t) => anyByThread[t.thread.externalThreadId] || 0)),
  },
  duplicateSends,
  db: {
    draftFinalStatus: Object.fromEntries(st.rows.map((r) => [r.status, r.n])),
    deliveredSendAttemptsPerDraftHistogram: hist(deliveredPerDraft),
    draftsWithMoreThanOneDelivered: deliveredPerDraft.filter((n) => n > 1).length,
    failedSendAttemptsTotal: [...failed.values()].reduce((a, b) => a + b, 0),
    approveActionRowsPerDraftHistogram: hist(approveRowsPerDraft),
    approveActionRowsTotal: approveRowsPerDraft.reduce((a, b) => a + b, 0),
    draftsWithMoreThanOneApproveRow: approveRowsPerDraft.filter((n) => n > 1).length,
  },
  drainMs,
  measuredAt: new Date().toISOString(),
  note: 'duplicateSends = sum over drafts of max(0, successful mock sends - 1). approveActionRows >1 means several requests passed the non-transactional status check.',
};
console.log(JSON.stringify(result, null, 2));
writePart('dup_send', result);
await pool.end();
