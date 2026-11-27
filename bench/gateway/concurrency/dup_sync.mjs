// WP7: K concurrent POST /sync for N users. Counts sync executions at the Gmail mock + DB row effects + Celery dispatches in Redis.
//   node bench/gateway/concurrency/dup_sync.mjs [--users 50] [--k 20]
import { tokens, api, db, redis, mockReset, mockCalls, sleep, countBy, hist, preflight, writePart, arg } from './lib.mjs';

const N = arg('users', 50), K = arg('k', 20);
await preflight();
const pool = db();
const rds = redis();
const users = tokens.users.slice(0, N);
const connIds = users.map((u) => u.connectionId);
await mockReset();
const celeryLen = async () => ({ profile: await rds.llen('profile-queue'), triage: await rds.llen('triage-queue'), draft: await rds.llen('draft-queue') });
const celeryBefore = await celeryLen();
const cnt = async () => (await pool.query(
  `SELECT (SELECT count(*)::int FROM email_threads WHERE connection_id = ANY($1)) AS threads,
          (SELECT count(*)::int FROM email_messages m JOIN email_threads t ON t.id=m.thread_id WHERE t.connection_id = ANY($1)) AS messages`, [connIds])).rows[0];
const before = await cnt();

const t0 = Date.now();
const res = await Promise.all(users.flatMap((u) => Array.from({ length: K }, () => api('POST', '/connections/gmail/sync', u, {}))));
const fireMs = Date.now() - t0;
const jobIds = new Set(res.map((r) => r.json?.jobId));

// settle: wait for mock call count to be stable for ~10 s (queue drained)
let last = -1, stable = 0;
const dl = Date.now() + 240_000;
while (Date.now() < dl) {
  const n = (await mockCalls()).length;
  stable = n === last ? stable + 1 : 0;
  last = n;
  if (stable >= 7) break;
  await sleep(1500);
}
const calls = await mockCalls();
const lists = calls.filter((c) => c.op === 'threads.list');
const mainFirstPage = lists.filter((c) => !c.pageToken && !(c.q || '').includes('in:sent'));
const sentList = lists.filter((c) => (c.q || '').includes('in:sent'));
const perUser = users.map((u) => mainFirstPage.filter((c) => c.userIdx === u.idx).length);
const after = await cnt();
const { rows: dups } = await pool.query(`SELECT count(*)::int n FROM (SELECT connection_id, external_thread_id FROM email_threads WHERE connection_id = ANY($1) GROUP BY 1,2 HAVING count(*)>1) x`, [connIds]);
const celeryAfter = await celeryLen();
const result = {
  scenario: 'dup_sync',
  params: { users: N, concurrentSyncsPerUser: K, totalSyncRequests: N * K },
  http: { statusCounts: hist(res.map((r) => r.status)), distinctJobIdsReturned: jobIds.size, fireMs },
  mock: {
    totalCalls: calls.length, callsByOp: countBy(calls, (c) => c.op),
    syncExecutionsTotal: mainFirstPage.length,
    syncExecutionsPerUserHistogram: hist(perUser),
    usersWithMoreThanOneExecution: perUser.filter((n) => n > 1).length,
    usersWithZeroExecutions: perUser.filter((n) => n === 0).length,
    maxExecutionsForOneUser: Math.max(0, ...perUser),
    sentMailListCalls: sentList.length,
  },
  db: { before, after, duplicateThreadRows: dups[0].n },
  celeryQueue: { lenBefore: celeryBefore, lenAfter: celeryAfter, pushedDuringRun: { profile: celeryAfter.profile - celeryBefore.profile, triage: celeryAfter.triage - celeryBefore.triage, draft: celeryAfter.draft - celeryBefore.draft }, note: 'Redis lists profile-queue/triage-queue/draft-queue (no consumer in bench). A profile-build task is pushed per sync execution while the user has no calibrated profile.' },
  dedupeFactor: { requests: N * K, executions: mainFirstPage.length, requestsPerExecution: +(N * K / Math.max(1, mainFirstPage.length)).toFixed(2) },
  measuredAt: new Date().toISOString(),
  note: 'A sync execution = one first-page threads.list (no pageToken, not q=in:sent) at the mock. enqueueGmailSync dedups only while the job is waiting/active/delayed; a completed job is removed and re-added.',
};
console.log(JSON.stringify(result, null, 2));
writePart('dup_sync', result);
await pool.end();
rds.disconnect();
