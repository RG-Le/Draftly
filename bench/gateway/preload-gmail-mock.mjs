// Preload for the gateway process: node --import <this file> ...   (see start-gateway.sh)
// 1) Points the googleapis client at the Gmail mock via google.options({rootUrl}).
// 2) Fails CLOSED: any outbound http/https/fetch to a non-loopback host throws, so the gateway cannot
//    reach real Google (OAuth token refresh, Gmail API, ...) even if something is misconfigured.
// No app code is modified. googleapis is resolved from gateway/node_modules (same CJS singleton the gateway imports).
import { createRequire } from 'node:module';
import http from 'node:http';
import https from 'node:https';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const mockUrl = process.env.GMAIL_MOCK_URL;
if (!mockUrl) throw new Error('[preload-gmail-mock] GMAIL_MOCK_URL is required (refusing to start without a mock)');

const here = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(path.resolve(here, '..', '..', 'gateway', 'package.json'));
const { google } = require('googleapis');
const rootUrl = mockUrl.replace(/\/+$/, '') + '/';
// NOTE: google.options({rootUrl}) alone does NOT work: googleapis-common only rewrites the URL when rootUrl is in the
// per-API context (google.gmail({rootUrl})), not the global google-level options. So we wrap google.gmail() to inject it.
google.options({ rootUrl });
const origGmail = google.gmail;
google.gmail = function (versionOrOptions) {
  const o = typeof versionOrOptions === 'string' ? { version: versionOrOptions } : { ...(versionOrOptions || {}) };
  o.rootUrl = rootUrl;
  return origGmail.call(this, o);
};

const LOOPBACK = new Set(['127.0.0.1', 'localhost', '::1', '[::1]']);
function hostOf(args) {
  const a = args[0];
  if (typeof a === 'string') { try { return new URL(a).hostname; } catch { return a; } }
  if (a instanceof URL) return a.hostname;
  const o = a || {};
  return o.hostname || (o.host ? String(o.host).split(':')[0] : 'localhost');
}
function guard(mod, name) {
  const orig = mod[name];
  mod[name] = function (...args) {
    const h = hostOf(args);
    if (!LOOPBACK.has(h)) throw new Error(`[preload-gmail-mock] blocked outbound ${name} to non-loopback host "${h}"`);
    return orig.apply(this, args);
  };
}
for (const mod of [http, https]) { guard(mod, 'request'); guard(mod, 'get'); }
const origFetch = globalThis.fetch;
globalThis.fetch = (input, init) => {
  const u = new URL(typeof input === 'string' ? input : (input.url ?? String(input)));
  if (!LOOPBACK.has(u.hostname)) return Promise.reject(new Error(`[preload-gmail-mock] blocked fetch to non-loopback host "${u.hostname}"`));
  return origFetch(input, init);
};
console.log(`[preload-gmail-mock] googleapis rootUrl -> ${mockUrl}; non-loopback egress blocked`);
