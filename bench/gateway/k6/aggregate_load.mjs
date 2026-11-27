// Aggregate raw k6 summaries (bench/results/gateway_load_raw/*.json) into bench/results/gateway_load.json
//   node bench/gateway/k6/aggregate_load.mjs
// WP9 re-measurement (single 300-VU stage, no overwrite of gateway_load.json):
//   AGG_A_PATTERN='^A_runafter\.json$' AGG_OUT=gateway_load_after.json node bench/gateway/k6/aggregate_load.mjs
import fs from 'node:fs';
import path from 'node:path';

import { fileURLToPath } from 'node:url';
const ROOT = process.env.BENCH_ROOT || path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');
const RAW = path.join(ROOT, 'bench', 'results', 'gateway_load_raw');
const ENDPOINTS = ['inbox', 'thread', 'draft', 'triage', 'usage', 'me'];
const MIX = { inbox: 40, thread: 25, draft: 15, triage: 10, usage: 5, me: 5 };
const r2 = (x) => (x == null ? null : Math.round(x * 100) / 100);
const median = (a) => { const s = a.filter((x) => x != null).sort((x, y) => x - y); if (!s.length) return null; const m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };

function lat(m) { return m ? { count: m.count, p50_ms: r2(m.med), p95_ms: r2(m.p95 ?? m['p(95)']), p99_ms: r2(m['p(99)']), avg_ms: r2(m.avg), max_ms: r2(m.max) } : null; }

function stageStats(metrics, stage, durS) {
  const all = metrics[`http_req_duration{stage:${stage}}`];
  const reqs = metrics[`http_reqs{stage:${stage}}`];
  if (!all || !reqs) return null;
  const byStatus = {};
  for (const [k, v] of Object.entries(metrics)) {
    const m = k.match(new RegExp(`^http_reqs\\{stage:${stage},status:(\\d+)\\}$`));
    if (m && v.count > 0) byStatus[m[1]] = v.count;
  }
  const total = reqs.count;
  const nonOk = Object.entries(byStatus).filter(([s]) => !(Number(s) >= 200 && Number(s) < 400)).reduce((a, [, n]) => a + n, 0);
  const perEndpoint = {};
  for (const e of ENDPOINTS) {
    const d = metrics[`http_req_duration{stage:${stage},endpoint:${e}}`], c = metrics[`http_reqs{stage:${stage},endpoint:${e}}`];
    perEndpoint[e] = { ...lat(d), rps: r2((c?.count || 0) / durS), share_pct: r2(100 * (c?.count || 0) / total), target_share_pct: MIX[e] };
  }
  return {
    duration_s: durS, requests: total, rps: r2(total / durS), ...lat(all),
    errorsByStatus: Object.fromEntries(Object.entries(byStatus).filter(([s]) => !(Number(s) >= 200 && Number(s) < 400))),
    responses429: byStatus['429'] || 0, nonSuccessful: nonOk, errorRatePct: r2(100 * nonOk / total),
    droppedIterations: metrics[`dropped_iterations{stage:${stage}}`]?.count ?? null,
    perEndpoint,
  };
}

const read = (f) => JSON.parse(fs.readFileSync(path.join(RAW, f), 'utf8'));
const snap = (f) => {
  const p = path.join(RAW, f);
  if (!fs.existsSync(p)) return null;
  const b = fs.readFileSync(p);
  return (b.includes(0) ? b.toString('utf16le') : b.toString('utf8')).split('\r').join('');
};

function medianOfStageStats(runs) {
  // metric-by-metric median over runs (numbers only)
  const out = {};
  const walk = (objs, target) => {
    for (const k of Object.keys(objs[0] || {})) {
      const vals = objs.map((o) => o?.[k]);
      if (vals.every((v) => typeof v === 'number' || v == null) && vals.some((v) => typeof v === 'number')) target[k] = r2(median(vals));
      else if (vals.every((v) => v && typeof v === 'object')) { target[k] = {}; walk(vals, target[k]); }
    }
  };
  walk(runs, out);
  return out;
}

const result = {
  generatedAt: new Date().toISOString(),
  topology: 'k6 (grafana/k6 docker container, Docker Desktop VM) -> host.docker.internal:3000 -> gateway (node/tsx, NODE_ENV=production, LOG_LEVEL=warn, HTTP + 3 BullMQ workers in ONE process, on the Windows host) -> Postgres 16 + Redis 7 (docker containers, published ports). Gmail mock on host :4010 (not hit by read endpoints). Single laptop; load generator co-located.',
  environment: JSON.parse(fs.readFileSync(path.join(ROOT, 'bench', 'results', 'environment.json'), 'utf8')),
  mix: MIX,
  seed: '300 users x 50 threads (draftly_gw), distinct RS256 token per user',
};

// ---- scenario A
const aFiles = fs.readdirSync(RAW).filter((f) => new RegExp(process.env.AGG_A_PATTERN || '^A_run\\d+\\.json$').test(f)).sort();
if (aFiles.length) {
  const runs = aFiles.map((f) => ({ file: f, ...read(f) }));
  const stageNames = runs[0].stages;
  const stageDur = Number(process.env.STAGE_S || 120);
  const perRun = runs.map((r) => ({ file: r.file, stages: Object.fromEntries(stageNames.map((s) => [s, stageStats(r.metrics, s, stageDur)])) }));
  result.scenarioA = {
    description: 'Closed model, DEFAULT rate limits (100 req/min/user), each VU = a distinct user with its own token, 1 s think time (<= 1 rps/user). 30 s warm-up (excluded) then 120 s per stage.',
    rateLimits: { RATE_LIMIT_USER_PER_MIN: 100, RATE_LIMIT_IP_PER_MIN: 200, note: 'IP limiter is not applied to authenticated routes' },
    runsCount: runs.length,
    medianOfRuns: Object.fromEntries(stageNames.map((s) => [s, medianOfStageStats(perRun.map((r) => r.stages[s]))])),
    runs: perRun,
    peakSnapshots: aFiles.map((f) => ({ run: f, text: snap(f.replace('.json', '_peak_snapshot.txt')) })),
  };
}

// ---- scenario B
const bFiles = process.env.AGG_A_PATTERN ? [] : fs.readdirSync(RAW).filter((f) => /^B_run\d+\.json$/.test(f)).sort();
if (bFiles.length) {
  const runs = bFiles.map((f) => ({ file: f, ...read(f) }));
  const stepDur = Number(process.env.STEP_S || 45);
  result.scenarioB = {
    description: 'Open model (constant-arrival-rate steps, random user per iteration among the 300), RATE_LIMIT_USER_PER_MIN=100000 (per-user limiter effectively off; IP limiter is not applied to authenticated routes so it was left at the default 200).',
    stepSeconds: stepDur,
    knee_definition: 'first step where p95 > 500 ms OR error rate > 1%',
    runs: runs.map((r) => {
      const steps = Object.fromEntries(r.stages.map((s) => [s, stageStats(r.metrics, s, stepDur)]));
      let knee = null;
      for (const s of r.stages) {
        const st = steps[s];
        if (st && (st.p95_ms > 500 || st.errorRatePct > 1)) { knee = { firstFailingStep: s, targetRps: Number(s.replace('rps', '')), achievedRps: st.rps, p95_ms: st.p95_ms, errorRatePct: st.errorRatePct, droppedIterations: st.droppedIterations, reason: [st.p95_ms > 500 ? 'p95>500ms' : null, st.errorRatePct > 1 ? 'errors>1%' : null].filter(Boolean).join('+') }; break; }
      }
      const idx = knee ? r.stages.indexOf(knee.firstFailingStep) : r.stages.length;
      const lastGood = idx > 0 ? r.stages[idx - 1] : null;
      return { file: r.file, steps, knee, lastPassingStep: lastGood, lastPassingStepStats: lastGood ? { targetRps: Number(lastGood.replace('rps', '')), achievedRps: steps[lastGood].rps, p95_ms: steps[lastGood].p95_ms, errorRatePct: steps[lastGood].errorRatePct } : null };
    }),
  };
}

// ---- extra files (autocannon comparison etc.) if present
for (const f of process.env.AGG_A_PATTERN ? [] : ['autocannon_compare.json']) {
  const p = path.join(RAW, f);
  if (fs.existsSync(p)) result[f.replace('.json', '')] = JSON.parse(fs.readFileSync(p, 'utf8'));
}
const OUT_FILE = process.env.AGG_OUT || 'gateway_load.json';
fs.writeFileSync(path.join(ROOT, 'bench', 'results', OUT_FILE), JSON.stringify(result, null, 2));
console.log(`wrote bench/results/${OUT_FILE}`);
