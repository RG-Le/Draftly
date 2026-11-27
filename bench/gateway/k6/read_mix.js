// WP6 / M4 gateway read-mix load test (k6, run via docker grafana/k6 -> host.docker.internal:3000).
// Mix: inbox 40, thread 25, draft 15, triage 10, usage 5, me 5. Each VU/iteration uses a seeded user's own RS256 token.
//
// SCENARIO=A  closed model, default rate limits. Each VU = a distinct user, 1 s think time (<= 1 rps/user < 100/min limit).
//             Sequential stages (warm-up 30 s @ STAGES[0] VUs, then each stage STAGE_S seconds). Env: STAGES="50,150,300" STAGE_S=120
// SCENARIO=B  open model (constant-arrival-rate steps), run against a gateway started with RATE_LIMIT_USER_PER_MIN=100000.
//             Env: RATES="100,200,..." STEP_S=45   (each step is its own scenario => its own tagged metrics)
//
// Per-(stage,endpoint) latency/RPS/status metrics are exported through handleSummary -> /out/<OUT> (JSON).
import http from 'k6/http';
import { sleep } from 'k6';
import { SharedArray } from 'k6/data';
import exec from 'k6/execution';

const BASE = __ENV.BASE || 'http://host.docker.internal:3000/api/v1';
const SCEN = __ENV.SCENARIO || 'A';
const OUT = __ENV.OUT || `read_mix_${SCEN}.json`;

const users = new SharedArray('users', () => {
  const t = JSON.parse(open('/keys/tokens.json'));
  return t.users.map((u) => ({ token: u.token, threads: u.threads.map((x) => x.id) }));
});

const ENDPOINTS = ['inbox', 'thread', 'draft', 'triage', 'usage', 'me'];
const WEIGHTS = [40, 25, 15, 10, 5, 5];

function pick() {
  let r = Math.random() * 100;
  for (let i = 0; i < WEIGHTS.length; i++) { r -= WEIGHTS[i]; if (r < 0) return ENDPOINTS[i]; }
  return 'inbox';
}

function hit(user, stage) {
  const ep = pick();
  const tid = user.threads[Math.floor(Math.random() * user.threads.length)];
  const path = {
    inbox: '/inbox?limit=50',
    thread: `/connections/gmail/threads/${tid}`,
    draft: `/connections/gmail/threads/${tid}/draft`,
    triage: `/connections/gmail/threads/${tid}/triage`,
    usage: '/usage',
    me: '/auth/me',
  }[ep];
  http.get(BASE + path, { headers: { authorization: `Bearer ${user.token}` }, tags: { endpoint: ep, name: ep } });
}

// ---------------------------------------------------------------- scenarios
const scenarios = {};
const stageNames = [];
if (SCEN === 'A') {
  const stages = (__ENV.STAGES || '50,150,300').split(',').map(Number);
  const dur = Number(__ENV.STAGE_S || 120);
  const warm = Number(__ENV.WARM_S || 30);
  scenarios.warmup = { executor: 'constant-vus', vus: stages[0], duration: `${warm}s`, exec: 'closedModel', tags: { stage: 'warmup' }, startTime: '0s' };
  let t = warm;
  for (const v of stages) {
    const name = `vu${v}`;
    scenarios[name] = { executor: 'constant-vus', vus: v, duration: `${dur}s`, exec: 'closedModel', tags: { stage: name }, startTime: `${t}s` };
    stageNames.push(name); t += dur;
  }
} else {
  const rates = (__ENV.RATES || '100,200,400,600,800,1000').split(',').map(Number);
  const dur = Number(__ENV.STEP_S || 45);
  const warm = Number(__ENV.WARM_S || 20);
  scenarios.warmup = { executor: 'constant-arrival-rate', rate: rates[0], timeUnit: '1s', duration: `${warm}s`, preAllocatedVUs: 200, maxVUs: 400, exec: 'openModel', tags: { stage: 'warmup' }, startTime: '0s' };
  let t = warm;
  for (const r of rates) {
    const name = `rps${r}`;
    scenarios[name] = {
      executor: 'constant-arrival-rate', rate: r, timeUnit: '1s', duration: `${dur}s`,
      preAllocatedVUs: Math.max(100, Math.min(Math.ceil(r / 2), 1500)), maxVUs: Math.max(400, Math.min(r * 2, 3000)),
      exec: 'openModel', tags: { stage: name }, startTime: `${t}s`, gracefulStop: '10s',
    };
    stageNames.push(name); t += dur;
  }
}

// Always-true thresholds: their only purpose is to make k6 keep per-(stage,endpoint,status) sub-metrics in the summary.
const thresholds = {};
const STATUSES = ['200', '401', '403', '404', '409', '429', '500', '502', '503', '504', '0'];
for (const s of stageNames) {
  thresholds[`http_req_duration{stage:${s}}`] = ['max>=0'];
  thresholds[`http_reqs{stage:${s}}`] = ['count>=0'];
  thresholds[`http_req_failed{stage:${s}}`] = ['rate>=0'];
  for (const e of ENDPOINTS) {
    thresholds[`http_req_duration{stage:${s},endpoint:${e}}`] = ['max>=0'];
    thresholds[`http_reqs{stage:${s},endpoint:${e}}`] = ['count>=0'];
  }
  for (const st of STATUSES) thresholds[`http_reqs{stage:${s},status:${st}}`] = ['count>=0'];
}
if (SCEN === 'B') for (const s of stageNames) thresholds[`dropped_iterations{stage:${s}}`] = ['count>=0'];

export const options = {
  scenarios, thresholds,
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max', 'count'],
  discardResponseBodies: true,
  noConnectionReuse: false,
};

export function closedModel() {
  const u = users[(exec.vu.idInTest - 1) % users.length];   // contiguous ids inside a stage -> distinct users per stage
  hit(u);
  sleep(1);
}
export function openModel() {
  hit(users[Math.floor(Math.random() * users.length)]);
}

export function handleSummary(data) {
  const out = { scenario: SCEN, base: BASE, stages: stageNames, startedAt: new Date().toISOString(), testRunDurationMs: data.state && data.state.testRunDurationMs, metrics: {} };
  for (const [k, m] of Object.entries(data.metrics)) {
    if (k.startsWith('http_req_duration') || k.startsWith('http_reqs') || k.startsWith('http_req_failed') || k.startsWith('dropped_iterations') || k === 'iterations' || k === 'vus_max') {
      out.metrics[k] = m.values;
    }
  }
  return { [`/out/${OUT}`]: JSON.stringify(out, null, 1) };
}
