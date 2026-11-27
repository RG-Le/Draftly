// Gmail API mock for the Draftly gateway bench. Zero dependencies.
//   node bench/gateway/gmail-mock.mjs            (listens on the port of GMAIL_MOCK_URL, default http://127.0.0.1:4010)
//
// Implements exactly the googleapis calls the gateway makes (gmail.adapter.ts):
//   threads.list, threads.get (metadata|full), messages.send,
//   drafts.create, drafts.update, drafts.delete, drafts.send
// plus harmless stubs for users.getProfile, labels.list, history.list (gateway does not call them).
// Control plane:
//   GET  /__calls[?op=&threadId=&draftId=&summary=1]   every call logged since last reset
//   POST /__reset[?keepConfig=1]                        clear calls, drafts, send counters (and config)
//   GET  /__config   POST /__config                     see below
//   GET  /__health
// Failure injection (for WP7), POST /__config:
//   {"failFirstSend": {"threads": ["thr-u0001-003"] | "*", "status": 500, "times": 1},
//    "latencyMs": 0}
//   The first `times` send attempts (messages.send or drafts.send) for each listed thread get an HTTP `status`
//   Gmail-shaped error and are logged with failedByMode=true; later attempts succeed.
import http from 'node:http';
import { URL } from 'node:url';
import {
  THREADS_PER_USER, parseThreadExtId, parseUserFromToken, threadFixture, userEmail,
} from './fixture.mjs';

const MOCK_URL = process.env.GMAIL_MOCK_URL || 'http://127.0.0.1:4010';
const PORT = Number(new URL(MOCK_URL).port || 4010);
const HOST = '127.0.0.1';

let seq = 0;
let calls = [];
let drafts = new Map();         // draftId -> {threadId, userIdx, raw}
let sendFailCounts = new Map(); // threadId -> failures already injected
let idCounter = 0;
const defaultConfig = () => ({ failFirstSend: null, latencyMs: 0 });
let config = defaultConfig();

const b64url = (s) => Buffer.from(s, 'utf8').toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const newId = (prefix) => `${prefix}-${Date.now().toString(36)}-${(++idCounter).toString(36)}`;

function decodeRaw(raw) {
  try {
    const txt = Buffer.from(String(raw || '').replace(/-/g, '+').replace(/_/g, '/'), 'base64').toString('utf8');
    const [head] = txt.split('\r\n\r\n');
    const h = (n) => (new RegExp(`^${n}: (.*)$`, 'mi').exec(head) || [])[1] || null;
    const bodyText = txt.split(String.fromCharCode(13,10,13,10)).slice(1).join(String.fromCharCode(13,10,13,10)).slice(0, 200);
    return { to: h('To'), subject: h('Subject'), inReplyTo: h('In-Reply-To'), bodyText };
  } catch { return {}; }
}

function gmailError(res, code, message) {
  const reason = code >= 500 ? 'backendError' : 'notFound';
  const body = JSON.stringify({ error: { code, message, errors: [{ message, domain: 'global', reason }], status: code >= 500 ? 'INTERNAL' : 'NOT_FOUND' } });
  res.writeHead(code, { 'content-type': 'application/json' });
  res.end(body);
}
const json = (res, obj, code = 200) => {
  res.writeHead(code, { 'content-type': 'application/json' });
  res.end(JSON.stringify(obj));
};

function shouldFailSend(threadId) {
  const f = config.failFirstSend;
  if (!f) return false;
  const listed = f.threads === '*' || (Array.isArray(f.threads) && f.threads.includes(threadId));
  if (!listed) return false;
  const done = sendFailCounts.get(threadId) || 0;
  if (done >= (f.times ?? 1)) return false;
  sendFailCounts.set(threadId, done + 1);
  return true;
}

function messageResource(msg, threadId, format) {
  const headers = [
    { name: 'From', value: msg.from }, { name: 'To', value: msg.to },
    ...(msg.cc ? [{ name: 'Cc', value: msg.cc }] : []),
    { name: 'Subject', value: msg.subject }, { name: 'Message-ID', value: `<${msg.id}@bench.test>` },
  ];
  const labelIds = [msg.isSentByUser ? 'SENT' : 'INBOX', ...(msg.isDraft ? ['DRAFT'] : [])];
  const out = {
    id: msg.id, threadId, labelIds, snippet: msg.body.slice(0, 80), internalDate: String(msg.receivedMs),
    payload: { mimeType: 'text/plain', headers },
  };
  out.payload.body = format === 'full' ? { size: msg.body.length, data: b64url(msg.body) } : { size: 0 };
  return out;
}

async function readBody(req) {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  const s = Buffer.concat(chunks).toString('utf8');
  if (!s) return {};
  try { return JSON.parse(s); } catch { return { _raw: s }; }
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://${HOST}:${PORT}`);
  const p = url.pathname;

  // ---------------- control plane ----------------
  if (p === '/__health') return json(res, { ok: true });
  if (p === '/__calls' && req.method === 'GET') {
    let out = calls;
    const { op, threadId, draftId } = Object.fromEntries(url.searchParams);
    if (op) out = out.filter((c) => c.op === op);
    if (threadId) out = out.filter((c) => c.threadId === threadId);
    if (draftId) out = out.filter((c) => c.draftId === draftId);
    if (url.searchParams.get('summary')) {
      const byOpStatus = {};
      const successfulSendsByThread = {};
      for (const c of calls) {
        const k = `${c.op}:${c.status}`;
        byOpStatus[k] = (byOpStatus[k] || 0) + 1;
        if ((c.op === 'messages.send' || c.op === 'drafts.send') && c.status === 200) {
          successfulSendsByThread[c.threadId] = (successfulSendsByThread[c.threadId] || 0) + 1;
        }
      }
      return json(res, { total: calls.length, byOpStatus, successfulSendsByThread });
    }
    return json(res, { count: out.length, calls: out });
  }
  if (p === '/__reset' && req.method === 'POST') {
    calls = []; drafts = new Map(); sendFailCounts = new Map(); seq = 0;
    if (!url.searchParams.get('keepConfig')) config = defaultConfig();
    return json(res, { ok: true, config });
  }
  if (p === '/__config') {
    if (req.method === 'POST') {
      const b = await readBody(req);
      config = { ...defaultConfig(), ...b };
      sendFailCounts = new Map();
    }
    return json(res, config);
  }

  // ---------------- Gmail API ----------------
  const m = /^(?:\/upload)?\/gmail\/v1\/users\/([^/]+)\/(.*)$/.exec(p);
  if (!m) return gmailError(res, 404, `mock: unknown path ${p}`);
  const rest = m[2].replace(/\/+$/, '');
  const auth = req.headers.authorization || '';
  const token = auth.startsWith('Bearer ') ? auth.slice(7) : '';
  const userIdx = parseUserFromToken(token);
  const rec = { seq: ++seq, ts: new Date().toISOString(), method: req.method, path: p, userIdx, status: 200 };
  const body = (req.method === 'POST' || req.method === 'PUT') ? await readBody(req) : {};
  if (config.latencyMs) await new Promise((r) => setTimeout(r, config.latencyMs));

  const done = (code, payload) => {
    rec.status = code;
    calls.push(rec);
    if (code >= 400) return gmailError(res, code, payload || 'mock error');
    if (code === 204) { res.writeHead(204); return res.end(); }
    return json(res, payload, code);
  };
  const failStatus = () => (config.failFirstSend && config.failFirstSend.status) || 500;

  if (userIdx == null) { rec.op = 'unauthenticated'; return done(401, 'mock: bad or missing bearer token'); }

  let mm;
  // threads.list
  if (req.method === 'GET' && rest === 'threads') {
    rec.op = 'threads.list';
    rec.q = url.searchParams.get('q');
    rec.pageToken = url.searchParams.get('pageToken');
    const max = Math.min(Number(url.searchParams.get('maxResults') || 100), 500);
    const start = Number(url.searchParams.get('pageToken') || 0);
    const end = Math.min(start + max, THREADS_PER_USER);
    const threads = [];
    for (let t = start; t < end; t++) threads.push({ id: threadFixture(userIdx, t).id, snippet: '', historyId: '1' });
    return done(200, { threads, ...(end < THREADS_PER_USER ? { nextPageToken: String(end) } : {}), resultSizeEstimate: THREADS_PER_USER });
  }
  // threads.get
  if (req.method === 'GET' && (mm = /^threads\/([^/]+)$/.exec(rest))) {
    rec.op = 'threads.get'; rec.threadId = mm[1]; rec.format = url.searchParams.get('format') || 'full';
    const pt = parseThreadExtId(mm[1]);
    if (!pt || pt.t >= THREADS_PER_USER) return done(404, `Requested entity was not found: ${mm[1]}`);
    const f = threadFixture(pt.u, pt.t);
    return done(200, { id: f.id, historyId: '1', messages: f.messages.map((x) => messageResource(x, f.id, rec.format)) });
  }
  // messages.send
  if (req.method === 'POST' && rest === 'messages/send') {
    rec.op = 'messages.send';
    rec.threadId = body.threadId || null;
    Object.assign(rec, decodeRaw(body.raw));
    if (shouldFailSend(rec.threadId)) { rec.failedByMode = true; return done(failStatus(), 'Backend Error (injected by mock)'); }
    const id = newId('sent');
    rec.messageId = id;
    return done(200, { id, threadId: rec.threadId, labelIds: ['SENT'] });
  }
  // drafts.send (must be matched before drafts/{id})
  if (req.method === 'POST' && rest === 'drafts/send') {
    rec.op = 'drafts.send'; rec.draftId = body.id || null;
    const d = drafts.get(rec.draftId);
    if (!d) return done(404, `Requested entity was not found (draft ${rec.draftId})`);
    rec.threadId = d.threadId;
    if (shouldFailSend(rec.threadId)) { rec.failedByMode = true; return done(failStatus(), 'Backend Error (injected by mock)'); }
    drafts.delete(rec.draftId);
    const id = newId('sent');
    rec.messageId = id;
    return done(200, { id, threadId: d.threadId, labelIds: ['SENT'] });
  }
  // drafts.create
  if (req.method === 'POST' && rest === 'drafts') {
    rec.op = 'drafts.create';
    const msg = body.message || {};
    rec.threadId = msg.threadId || null;
    Object.assign(rec, decodeRaw(msg.raw));
    const id = newId('draft');
    rec.draftId = id;
    drafts.set(id, { threadId: rec.threadId, userIdx, raw: msg.raw });
    return done(200, { id, message: { id: newId('dmsg'), threadId: rec.threadId, labelIds: ['DRAFT'] } });
  }
  // drafts.update / drafts.delete
  if ((mm = /^drafts\/([^/]+)$/.exec(rest))) {
    const id = mm[1];
    if (req.method === 'PUT') {
      rec.op = 'drafts.update'; rec.draftId = id;
      const d = drafts.get(id);
      if (!d) return done(404, `Requested entity was not found (draft ${id})`);
      const msg = body.message || {};
      d.raw = msg.raw; rec.threadId = d.threadId;
      Object.assign(rec, decodeRaw(msg.raw));
      return done(200, { id, message: { id: newId('dmsg'), threadId: d.threadId, labelIds: ['DRAFT'] } });
    }
    if (req.method === 'DELETE') {
      rec.op = 'drafts.delete'; rec.draftId = id;
      const d = drafts.get(id);
      if (!d) return done(404, `Requested entity was not found (draft ${id})`);
      rec.threadId = d.threadId;
      drafts.delete(id);
      return done(204);
    }
  }
  // harmless stubs
  if (req.method === 'GET' && rest === 'profile') { rec.op = 'users.getProfile'; return done(200, { emailAddress: userEmail(userIdx), messagesTotal: THREADS_PER_USER, threadsTotal: THREADS_PER_USER, historyId: '1' }); }
  if (req.method === 'GET' && rest === 'labels') { rec.op = 'labels.list'; return done(200, { labels: [{ id: 'INBOX', name: 'INBOX', type: 'system' }, { id: 'SENT', name: 'SENT', type: 'system' }, { id: 'DRAFT', name: 'DRAFT', type: 'system' }] }); }
  if (req.method === 'GET' && rest === 'history') { rec.op = 'history.list'; return done(200, { history: [], historyId: '1' }); }

  rec.op = `unhandled ${req.method} ${rest}`;
  return done(404, `mock: unhandled ${req.method} ${rest}`);
});

server.keepAliveTimeout = 30_000;
server.listen(PORT, HOST, () => console.log(`[gmail-mock] listening on http://${HOST}:${PORT}`));
