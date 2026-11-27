// Acceptance check for WP5 (gateway + mock + seed must be running). Exits non-zero on failure.
//   node bench/gateway/verify.mjs
// Uses a random seeded user's thread; consumes that draft (reseed to reset).
import fs from 'node:fs';
import path from 'node:path';

const root = process.env.BENCH_ROOT || process.cwd();
const t = JSON.parse(fs.readFileSync(path.join(root, 'bench', '.keys', 'tokens.json'), 'utf8'));
const G = process.env.GATEWAY_URL || 'http://localhost:3000/api/v1';
const M = process.env.GMAIL_MOCK_URL || 'http://127.0.0.1:4010';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const u = t.users[Math.floor(Math.random() * t.users.length)];
const th = u.threads[Math.floor(Math.random() * u.threads.length)];
const H = { authorization: 'Bearer ' + u.token, 'content-type': 'application/json' };
let ok = true;
const check = (name, pass, detail) => { console.log(`${pass ? 'PASS' : 'FAIL'} ${name} ${detail ?? ''}`); ok = ok && pass; };

await fetch(M + '/__reset', { method: 'POST' });
let r = await fetch(`${G}/admin/health`);
check('health 200', r.status === 200, r.status);
r = await fetch(`${G}/inbox`, { headers: H });
const inbox = await r.json();
check('inbox returns 50 threads', r.status === 200 && inbox.threads.length === 50, `${r.status} n=${inbox.threads?.length}`);
r = await fetch(`${G}/connections/gmail/threads/${th.id}/approve`, { method: 'POST', headers: H });
check('approve 200', r.status === 200, r.status);
let sent = false;
for (let i = 0; i < 40 && !sent; i++) {
  await sleep(500);
  const d = await (await fetch(`${G}/connections/gmail/threads/${th.id}/draft`, { headers: H })).json();
  sent = d.status === 'sent';
}
check('draft reached status=sent (queue drained)', sent);
const calls = (await (await fetch(M + '/__calls')).json()).calls;
const sends = calls.filter((c) => (c.op === 'messages.send' || c.op === 'drafts.send') && c.status === 200);
check('exactly 1 successful send in /__calls', sends.length === 1 && calls.filter((c) => c.op === 'messages.send').length === 1, `sends=${sends.length} calls=${calls.map((c) => c.op + ':' + c.status).join(',')}`);
process.exit(ok ? 0 : 1);
