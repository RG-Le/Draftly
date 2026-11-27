// Shared helpers for the WP7 concurrency scripts. Only ever talks to DB draftly_gw.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = process.env.BENCH_ROOT || path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');
const require = createRequire(path.join(ROOT, 'gateway', 'package.json'));
const { Pool } = require('pg');
const Redis = require('ioredis');

export const G = process.env.GATEWAY_URL || 'http://localhost:3000/api/v1';
export const M = process.env.GMAIL_MOCK_URL || 'http://127.0.0.1:4010';
export const tokens = JSON.parse(fs.readFileSync(path.join(ROOT, 'bench', '.keys', 'tokens.json'), 'utf8'));
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 ? Number(process.argv[i + 1]) : (process.env[name.toUpperCase()] ? Number(process.env[name.toUpperCase()]) : dflt);
}

export function db() {
  if ((process.env.DB_NAME || '') !== 'draftly_gw') throw new Error('refusing to run: DB_NAME must be draftly_gw');
  return new Pool({
    host: process.env.DB_HOST || '127.0.0.1', port: Number(process.env.DB_PORT || 55432),
    database: 'draftly_gw', user: process.env.DB_USER || 'draftly', password: process.env.DB_PASSWORD, max: 4,
  });
}
export function redis() {
  const url = process.env.REDIS_URL || 'redis://127.0.0.1:56379';
  if (!url.includes(':56379')) throw new Error('refusing non-bench redis');
  return new Redis(url);
}

export async function api(method, urlPath, user, body) {
  const t0 = performance.now();
  try {
    const r = await fetch(G + urlPath, {
      method,
      headers: { authorization: 'Bearer ' + user.token, 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let json = null;
    try { json = await r.json(); } catch { /* no body */ }
    return { status: r.status, json, ms: performance.now() - t0 };
  } catch (e) {
    return { status: 0, json: null, ms: performance.now() - t0, error: String(e.cause?.code || e.message) };
  }
}
export const mockReset = async (keepConfig = false) => (await fetch(`${M}/__reset${keepConfig ? '?keepConfig=1' : ''}`, { method: 'POST' })).json();
export const mockConfig = async (cfg) => (await fetch(`${M}/__config`, { method: 'POST', body: JSON.stringify(cfg) })).json();
export const mockCalls = async () => (await (await fetch(`${M}/__calls`)).json()).calls;

export function countBy(arr, f) { const o = {}; for (const x of arr) { const k = f(x); o[k] = (o[k] || 0) + 1; } return o; }
export const hist = (arr) => countBy(arr, (x) => String(x));

export async function preflight() {
  const h = await fetch(`${G}/admin/health`);
  if (h.status !== 200) throw new Error('gateway not healthy: ' + h.status);
  await fetch(`${M}/__health`);
}

export function writePart(name, obj) {
  const label = process.env.BENCH_LABEL || 'after'; // 'before' parts are the frozen pre-fix raw files
  const dirName = label === 'before' ? 'concurrency_parts' : `concurrency_${label}_parts`;
  const dir = path.join(ROOT, 'bench', 'results', dirName);
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, name + '.json'), JSON.stringify(obj, null, 2));
  console.log(`wrote bench/results/${dirName}/${name}.json`);
}
export const isSend = (c) => c.op === 'messages.send' || c.op === 'drafts.send';
