// WP7 / M6: inject Gmail send failures at the mock; verify what is delivered after BullMQ retries.
//   node bench/gateway/concurrency/send_retry.mjs [--per-group 10]
import { tokens, api, db, mockReset, mockConfig, mockCalls, sleep, countBy, hist, preflight, writePart, isSend, arg } from './lib.mjs';

const PER = arg('per-group', 10);
await preflight();
const pool = db();
const groups = [
  { name: 'fail_once', times: 1, approvesPerDraft: 1, expect: 'delivered after 1 retry (10 s backoff)', waitMs: 75_000 },
  { name: 'fail_twice', times: 2, approvesPerDraft: 1, expect: 'delivered on attempt 3 (10 s + 20 s backoff)', waitMs: 100_000 },
  { name: 'fail_once_5x_concurrent_approve', times: 1, approvesPerDraft: 5, expect: 'exactly 1 delivered', waitMs: 75_000 },
  { name: 'fail_all_3_attempts', times: 3, approvesPerDraft: 1, expect: 'retries exhausted: 0 delivered', waitMs: 100_000 },
];
const out = [];
let off = 0;
for (const g of groups) {
  const tg = tokens.users.slice(off, off + PER).map((u) => ({ user: u, thread: u.threads[0] }));
  off += PER;
  const draftIds = tg.map((t) => t.thread.draftId);
  await mockReset();
  await mockConfig({ failFirstSend: { threads: tg.map((t) => t.thread.externalThreadId), status: 500, times: g.times } });
  const t0 = Date.now();
  const http = (await Promise.all(tg.flatMap((t) => Array.from({ length: g.approvesPerDraft }, () => api('POST', `/connections/gmail/threads/${t.thread.id}/approve`, t.user))))).map((r) => r.status);
  const exhaust = g.times >= 3;
  // wait for terminal state: all sent, or (exhaustion case) 3 failed attempts per draft
  while (Date.now() - t0 < g.waitMs) {
    const { rows } = await pool.query(`SELECT d.id, d.status, (SELECT count(*) FROM send_attempts s WHERE s.draft_id=d.id AND s.status='failed')::int f FROM drafts d WHERE d.id = ANY($1)`, [draftIds]);
    const done = rows.every((r) => (exhaust ? r.f >= 3 : r.status === 'sent'));
    if (done) break;
    await sleep(1000);
  }
  await sleep(4000);
  const elapsedMs = Date.now() - t0;
  const calls = await mockCalls();
  const sends = calls.filter(isSend);
  const per = tg.map((t) => {
    const c = sends.filter((x) => x.threadId === t.thread.externalThreadId);
    return { injectedFailures: c.filter((x) => x.failedByMode).length, successes: c.filter((x) => x.status === 200).length };
  });
  const { rows: sa } = await pool.query(`SELECT draft_id, status, attempt_number FROM send_attempts WHERE draft_id = ANY($1) ORDER BY draft_id, attempt_number`, [draftIds]);
  const { rows: st } = await pool.query(`SELECT status, count(*)::int n FROM drafts WHERE id = ANY($1) GROUP BY 1`, [draftIds]);
  const saBy = new Map();
  for (const r of sa) {
    if (!saBy.has(r.draft_id)) saBy.set(r.draft_id, []);
    saBy.get(r.draft_id).push(`${r.status}#${r.attempt_number}`);
  }
  const rec = {
    group: g.name, expect: g.expect, injectedFailuresPerThread: g.times, drafts: PER, approveRequestsPerDraft: g.approvesPerDraft,
    httpStatusCounts: hist(http), elapsedMs,
    mock: {
      sendCallsByStatus: countBy(sends, (c) => `${c.op}:${c.status}${c.failedByMode ? '(inj)' : ''}`),
      successfulSendsPerDraftHistogram: hist(per.map((p) => p.successes)),
      draftsWithExactlyOneSuccessfulSend: per.filter((p) => p.successes === 1).length,
      draftsWithMoreThanOneSuccessfulSend: per.filter((p) => p.successes > 1).length,
      draftsWithZeroSuccessfulSends: per.filter((p) => p.successes === 0).length,
      duplicateSends: per.reduce((a, p) => a + Math.max(0, p.successes - 1), 0),
      successfulSendsTotal: per.reduce((a, p) => a + p.successes, 0),
    },
    db: {
      draftFinalStatus: Object.fromEntries(st.map((r) => [r.status, r.n])),
      sendAttemptSequencesHistogram: hist(draftIds.map((d) => (saBy.get(d) || []).join(','))),
    },
  };
  const { rows: sf } = await pool.query(`SELECT count(*)::int n FROM draft_actions WHERE draft_id = ANY($1) AND action_type='send_failed'`, [draftIds]);
  rec.db.sendFailedActionRows = sf[0].n;
  if (exhaust) {
    // Recovery (post-WP9): the mock no longer injects failures; re-approve each exhausted draft and expect exactly one delivery.
    await mockReset();
    const t1 = Date.now();
    const rhttp = (await Promise.all(tg.map((t) => api('POST', `/connections/gmail/threads/${t.thread.id}/approve`, t.user)))).map((r) => r.status);
    while (Date.now() - t1 < 30_000) {
      const { rows } = await pool.query(`SELECT count(*)::int n FROM drafts WHERE id = ANY($1) AND status='sent'`, [draftIds]);
      if (rows[0].n === PER) break;
      await sleep(1000);
    }
    await sleep(3000);
    const rs = (await mockCalls()).filter(isSend);
    const rper = tg.map((t) => rs.filter((x) => x.threadId === t.thread.externalThreadId && x.status === 200).length);
    const { rows: rst } = await pool.query(`SELECT status, count(*)::int n FROM drafts WHERE id = ANY($1) GROUP BY 1`, [draftIds]);
    rec.recovery = {
      note: 're-approve after retry exhaustion',
      reApproveHttpStatusCounts: hist(rhttp),
      draftFinalStatus: Object.fromEntries(rst.map((r) => [r.status, r.n])),
      successfulSendsTotal: rper.reduce((a, b) => a + b, 0),
      duplicateSends: rper.reduce((a, n) => a + Math.max(0, n - 1), 0),
    };
  }
  console.log(JSON.stringify(rec));
  out.push(rec);
}
const result = {
  scenario: 'send_retry', params: { drafts_per_group: PER }, groups: out, measuredAt: new Date().toISOString(),
  note: 'send-reply BullMQ: attempts 3, exponential backoff base 10 s. Retry re-runs the Gmail send; the only dedupe is jobId send-reply-<draftId>.',
};
writePart('send_retry', result);
await pool.end();
