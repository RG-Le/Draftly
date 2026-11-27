// WP7: K concurrent PUT /draft on the same draft, N trials (distinct drafts). Measures lost updates.
//   node bench/gateway/concurrency/concurrent_edit.mjs [--trials 200] [--k 10] [--batch 20] [--blind]
// Default (versioned) mode is a realistic read-then-write: each client GETs the draft, then PUTs with expectedVersion = the
// version it read. --blind reproduces the original WP7 behaviour (PUT without expectedVersion); it is only meaningful against
// the pre-fix gateway (the fixed gateway answers 428 to every blind write).
import { tokens, api, db, mockReset, mockCalls, sleep, hist, preflight, writePart, arg } from './lib.mjs';

const T = arg('trials', 200), K = arg('k', 10), BATCH = arg('batch', 20);
const BLIND = process.argv.includes('--blind') || process.env.BLIND === '1';
await preflight();
const pool = db();
const trials = tokens.users.slice(0, T).map((u, i) => ({ i, user: u, thread: u.threads[0] })); // K req/user < 100/min
await mockReset();
const draftIds = trials.map((t) => t.thread.draftId);
const { rows: v0 } = await pool.query(`SELECT id, version FROM drafts WHERE id = ANY($1)`, [draftIds]);
const startVersions = hist(v0.map((r) => r.version));

const content = (t, k) => `EDIT t${String(t.i).padStart(3, '0')} k${String(k).padStart(2, '0')} :: ${'x'.repeat(40)}`;
const respByTrial = [];
const t0 = Date.now();
for (let i = 0; i < trials.length; i += BATCH) {
  const batch = trials.slice(i, i + BATCH);
  const res = await Promise.all(batch.map(async (t) => {
    const rs = await Promise.all(Array.from({ length: K }, async (_, k) => {
      let body = { content: content(t, k) };
      let readVersion;
      if (!BLIND) { // read, then write with the version we read
        const g = await api('GET', `/connections/gmail/threads/${t.thread.id}/draft`, t.user);
        readVersion = g.json?.version;
        body = { ...body, expectedVersion: readVersion };
      }
      const r = await api('PUT', `/connections/gmail/threads/${t.thread.id}/draft`, t.user, body);
      return { k, readVersion, ...r };
    }));
    return { t, rs };
  }));
  respByTrial.push(...res);
}
const fireMs = Date.now() - t0;
// let the draft-sync worker drain (it is rate-limited to 10 jobs/s): wait until mock call count is stable for ~10 s
{
  let last = -1, stable = 0;
  const dl = Date.now() + 180_000;
  while (Date.now() < dl) {
    const n = (await mockCalls()).length;
    stable = n === last ? stable + 1 : 0;
    last = n;
    if (stable >= 7) break;
    await sleep(1500);
  }
}

const { rows: drafts } = await pool.query(`SELECT id, version, current_content, status, external_draft_id FROM drafts WHERE id = ANY($1)`, [draftIds]);
const dById = new Map(drafts.map((d) => [d.id, d]));
const { rows: acts } = await pool.query(`SELECT draft_id, snapshot_after, (metadata->>'version')::int AS v, created_at FROM draft_actions WHERE draft_id = ANY($1) AND action_type='edit' ORDER BY created_at`, [draftIds]);
const actsBy = new Map();
for (const a of acts) {
  if (!actsBy.has(a.draft_id)) actsBy.set(a.draft_id, []);
  actsBy.get(a.draft_id).push(a);
}

const expectedFinal = 1 + K; // blind mode: every PUT is acknowledged, so a serialised history would end at 1 + K
let trialsFinalLtExpected = 0, lostIncrements = 0, trialsWithDupVersions = 0, dupVersionRowsTotal = 0, distinctVersionsSum = 0;
let ackedTotal = 0, ackDupTrials = 0, finalContentIsOneOfPuts = 0, finalMatchesHighestAcked = 0, finalMatchesLastRow = 0;
const finalVersions = [], successes = [], http = [];
for (const { t, rs } of respByTrial) {
  const d = dById.get(t.thread.draftId);
  const ok = rs.filter((r) => r.status === 200);
  http.push(...rs.map((r) => r.status));
  successes.push(ok.length);
  finalVersions.push(d.version);
  const expectedForTrial = 1 + ok.length; // every acknowledged (HTTP 200) edit must add exactly one version
  if (d.version < expectedForTrial) { trialsFinalLtExpected++; lostIncrements += expectedForTrial - d.version; }
  const rows = actsBy.get(d.id) || [];
  const vs = rows.map((r) => r.v);
  const distinct = new Set(vs).size;
  distinctVersionsSum += distinct;
  if (distinct < vs.length) { trialsWithDupVersions++; dupVersionRowsTotal += vs.length - distinct; }
  const acked = ok.map((r) => r.json?.version);
  if (new Set(acked).size < acked.length) ackDupTrials++;
  const contents = new Set(Array.from({ length: K }, (_, k) => content(t, k)));
  if (contents.has(d.current_content)) finalContentIsOneOfPuts++;
  ackedTotal += ok.length;
  const maxAck = Math.max(...acked);
  if (ok.filter((r) => r.json?.version === maxAck).some((r) => content(t, r.k) === d.current_content)) finalMatchesHighestAcked++;
  if (rows.length && rows[rows.length - 1].snapshot_after === d.current_content) finalMatchesLastRow++;
}
const calls = await mockCalls();
const upd = calls.filter((c) => c.op === 'drafts.update'), cre = calls.filter((c) => c.op === 'drafts.create');
const { rows: ext } = await pool.query(`SELECT count(*)::int n FROM drafts WHERE id = ANY($1) AND external_draft_id IS NOT NULL`, [draftIds]);
// is the Gmail-side draft content (last mock write per thread) equal to the final DB content?
const lastGmailBody = new Map();
for (const c of calls.filter((c) => c.op === 'drafts.create' || c.op === 'drafts.update')) lastGmailBody.set(c.threadId, c.bodyText);
let gmailMatchesFinal = 0, gmailHasAnyDraft = 0;
for (const { t } of respByTrial) {
  const b = lastGmailBody.get(t.thread.externalThreadId);
  if (b !== undefined) {
    gmailHasAnyDraft++;
    if (String(b).trim() === (dById.get(t.thread.draftId).current_content || '').trim()) gmailMatchesFinal++;
  }
}
const totalPuts = T * K;
const conflictsWithVersion = respByTrial.flatMap(({ rs }) => rs).filter((r) => r.status === 409 && Number.isInteger(r.json?.error?.details?.currentVersion)).length;
const result = {
  scenario: 'concurrent_edit',
  params: { mode: BLIND ? 'blind_write' : 'read_then_write_expectedVersion', trials: T, concurrentPutsPerTrial: K, totalPuts, startVersionHistogram: startVersions, expectedFinalVersionIfSerialised: expectedFinal, requestsInFlightPerBatch: BATCH * K },
  http: { statusCounts: hist(http), fireMs, successfulPutsPerTrialHistogram: hist(successes), conflict409WithCurrentVersion: conflictsWithVersion },
  lostUpdates: {
    finalVersionHistogram: hist(finalVersions),
    meanFinalVersion: +(finalVersions.reduce((a, b) => a + b, 0) / T).toFixed(3),
    trialsWithFinalVersionBelowExpected: trialsFinalLtExpected,
    trialsWithFinalVersionBelowExpectedRate: +(trialsFinalLtExpected / T).toFixed(4),
    versionIncrementsLostTotal: lostIncrements,
    versionIncrementsLostRate: +(lostIncrements / totalPuts).toFixed(4),
    meanDistinctVersionStampsInDraftActionsPerTrial: +(distinctVersionsSum / T).toFixed(3),
    editRowsInDraftActionsTotal: acts.length,
    trialsWithDuplicateVersionNumbersInDraftActions: trialsWithDupVersions,
    trialsWithDuplicateVersionNumbersRate: +(trialsWithDupVersions / T).toFixed(4),
    duplicateVersionRowsTotal: dupVersionRowsTotal,
    trialsWhereClientsWereAckedTheSameVersionTwice: ackDupTrials,
  },
  contentSurvival: {
    distinctPutContentsPerTrial: K, survivingContentsPerTrial: 1,
    note: 'Acknowledged (HTTP 200) edits that did not survive: all but the last committed one per trial. Rejected PUTs (409/428) were never acknowledged, so they are not lost updates.',
    acknowledgedEditsTotal: ackedTotal,
    acknowledgedEditsOverwrittenTotal: ackedTotal - T, acknowledgedEditsOverwrittenRate: +((ackedTotal - T) / totalPuts).toFixed(4),
    rejectedWritesTotal: totalPuts - ackedTotal,
    finalContentIsOneOfThePuts: finalContentIsOneOfPuts,
    finalContentEqualsPutAckedWithHighestVersion: finalMatchesHighestAcked,
    finalContentEqualsLastEditRowSnapshot: finalMatchesLastRow,
  },
  draftSync: {
    note: 'draft-sync jobId = draft-sync-<action>-<draftId>; BullMQ drops later identical ids while the job exists (completed jobs retained, last 200). So K PUTs coalesce into <=1 create (+ <=1 update) per draft.',
    mockDraftsCreate: cre.length, mockDraftsUpdate: upd.length, mockDraftsCreateOrUpdateTotal: cre.length + upd.length,
    expectedCallsIfNoDedup: totalPuts, settledAfterMs: Date.now() - t0, putsPerMockCall: +(totalPuts / Math.max(1, cre.length + upd.length)).toFixed(2),
    draftsWithExternalDraftIdSet: ext[0].n,
    gmailDraftsReceivingAnyWrite: gmailHasAnyDraft,
    gmailDraftBodyEqualsFinalDbContent: gmailMatchesFinal,
    gmailDraftBodyStaleVsFinalDb: gmailHasAnyDraft - gmailMatchesFinal,
  },
  measuredAt: new Date().toISOString(),
};
console.log(JSON.stringify(result, null, 2));
writePart('concurrent_edit', result);
await pool.end();
