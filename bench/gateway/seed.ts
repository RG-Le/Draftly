// Gateway bench seed. Run from gateway/ so tsx resolves the gateway toolchain:
//   source bench/scripts/env.sh; export DB_NAME=draftly_gw
//   (cd gateway && npx tsx ../bench/gateway/seed.ts [--users 300] [--threads 50])
// Truncates and reseeds database draftly_gw (refuses any other DB name), flushes bench Redis queue/limiter keys,
// signs RS256 access tokens, writes bench/.keys/tokens.json. Stop the gateway before reseeding.
import { createRequire } from 'node:module';
import path from 'node:path';
import fs from 'node:fs';
import { randomUUID } from 'node:crypto';
import { EncryptionService } from '../../gateway/src/infrastructure/encryption/index.ts';
// @ts-ignore - plain ESM helper shared with the Gmail mock
import {
  BASE_TIME_MS, MESSAGES_PER_THREAD, accessTokenFor, refreshTokenFor, classFor,
  threadFixture, threadExtId, userEmail,
} from './fixture.mjs';

const root = process.env.BENCH_ROOT;
if (!root) throw new Error('BENCH_ROOT not set. Run: source bench/scripts/env.sh');
const require = createRequire(path.join(root, 'gateway', 'package.json'));
const knex = require('knex');
const jwt = require('jsonwebtoken');
const { Redis } = require('ioredis');

const arg = (name: string, def: number) => {
  const i = process.argv.indexOf(`--${name}`);
  return i > 0 ? Number(process.argv[i + 1]) : def;
};
const USERS = arg('users', 300);
const THREADS = arg('threads', 50);
if (THREADS > 50) throw new Error('mock fixture supports at most 50 threads per user');

const DB_NAME = process.env.DB_NAME;
if (DB_NAME !== 'draftly_gw') throw new Error(`Refusing to seed database "${DB_NAME}" (must be draftly_gw)`);
const redisUrl = process.env.REDIS_URL || '';
if (!redisUrl.includes(':56379')) throw new Error(`Refusing: REDIS_URL must point at the bench redis (:56379), got ${redisUrl}`);

const encryption = new EncryptionService(process.env.SECRET_ENCRYPTION_KEY!);
const privateKey = fs.readFileSync(process.env.JWT_PRIVATE_KEY_PATH!, 'utf-8');

const db = knex({
  client: 'pg',
  connection: {
    host: process.env.DB_HOST || '127.0.0.1', port: Number(process.env.DB_PORT || 55432),
    database: DB_NAME, user: process.env.DB_USER || 'draftly', password: process.env.DB_PASSWORD,
  },
  pool: { min: 1, max: 4 },
});

const TOKEN_TTL_DAYS = 30;
const t0 = Date.now();

async function main() {

try {
  // --- reset ---
  await db.raw('TRUNCATE users, user_preferences, usage_records, audit_logs RESTART IDENTITY CASCADE');

  const redis = new Redis(redisUrl, { maxRetriesPerRequest: 3 });
  let flushed = 0;
  for (const pattern of ['bull:*', 'draftly:rl:*', 'draftly:refresh_tokens:*', 'celery*', '*-queue']) {
    let cursor = '0';
    do {
      const [next, keys] = await redis.scan(cursor, 'MATCH', pattern, 'COUNT', 1000);
      cursor = next;
      if (keys.length) { await redis.del(...keys); flushed += keys.length; }
    } while (cursor !== '0');
  }
  await redis.quit();

  // --- rows ---
  const users: any[] = [];
  const conns: any[] = [];
  const threads: any[] = [];
  const messages: any[] = [];
  const triages: any[] = [];
  const drafts: any[] = [];
  const index: any[] = [];

  for (let u = 1; u <= USERS; u++) {
    const userId = randomUUID();
    const connId = randomUUID();
    const email = userEmail(u);
    users.push({ id: userId, email, name: `Bench User ${u}`, auth_provider: 'local', role: 'user', is_active: true });
    conns.push({
      id: connId, user_id: userId, connector_type: 'gmail',
      encrypted_access_token: encryption.encrypt(accessTokenFor(u)),
      encrypted_refresh_token: encryption.encrypt(refreshTokenFor(u)),
      token_expires_at: new Date(BASE_TIME_MS + 365 * 86_400_000), // far future; no expiry_date is passed to the OAuth client anyway
      status: 'active',
      connector_metadata: JSON.stringify({ email, canRead: true, canSend: true, canModify: true, bench: true }),
    });
    const token = jwt.sign({ sub: userId, email, role: 'user', type: 'access' }, privateKey, {
      algorithm: 'RS256', expiresIn: `${TOKEN_TTL_DAYS}d`, jwtid: randomUUID(),
    });
    const ix: any = { idx: u, userId, email, connectionId: connId, token, threads: [] };

    for (let t = 0; t < THREADS; t++) {
      const f = threadFixture(u, t);
      const threadId = randomUUID();
      const draftId = randomUUID();
      threads.push({
        id: threadId, connection_id: connId, external_thread_id: f.id, subject: f.subject,
        participants: JSON.stringify(f.participants.map((e: string) => ({ email: e }))),
        message_count: f.messages.length, last_message_at: new Date(f.lastMs), sync_status: 'synced',
      });
      for (const m of f.messages) {
        messages.push({
          id: randomUUID(), thread_id: threadId, external_message_id: m.id, from_address: m.from,
          to_addresses: JSON.stringify([m.to]), cc_addresses: null, subject: m.subject,
          body_text: m.body, body_html: null, raw_headers: null, received_at: new Date(m.receivedMs),
          is_sent_by_user: m.isSentByUser, is_draft: m.isDraft,
        });
      }
      const cls = classFor(t);
      triages.push({
        thread_id: threadId, classification: cls, method: 'llm', confidence: 0.9,
        reasoning: 'bench seed (synthetic)', llm_metadata: JSON.stringify({ model: 'bench-seed', input_tokens: 0, output_tokens: 0, cost: 0 }),
      });
      drafts.push({
        id: draftId, thread_id: threadId, user_id: userId,
        generated_content: `Hi,\n\nThanks for your note on "${f.subject}". I will get back to you shortly.\n\nBest,\nBench User ${u}`,
        current_content: null, status: 'generated', version: 1,
        generation_metadata: JSON.stringify({ model: 'bench-seed' }), external_draft_id: null,
      });
      ix.threads.push({ id: threadId, externalThreadId: f.id, draftId, classification: cls });
    }
    index.push(ix);
  }

  const ins = async (table: string, rows: any[]) => { await db.batchInsert(table, rows, 1000); };
  await ins('users', users);
  await ins('user_connections', conns);
  await ins('email_threads', threads);
  await ins('email_messages', messages);
  await ins('triage_results', triages);
  await ins('drafts', drafts);

  // --- tokens.json ---
  const keysDir = path.join(root, 'bench', '.keys');
  fs.mkdirSync(keysDir, { recursive: true });
  const issuedAt = new Date();
  fs.writeFileSync(path.join(keysDir, 'tokens.json'), JSON.stringify({
    meta: {
      db: DB_NAME, users: USERS, threadsPerUser: THREADS, messagesPerThread: MESSAGES_PER_THREAD,
      issuedAt: issuedAt.toISOString(), expiresAt: new Date(issuedAt.getTime() + TOKEN_TTL_DAYS * 86_400_000).toISOString(),
      note: 'RS256 access tokens signed with bench/.keys/private.pem; payload {sub,email,role,type:access}',
    },
    users: index,
  }));

  const counts: Record<string, number> = {};
  for (const tb of ['users', 'user_connections', 'email_threads', 'email_messages', 'triage_results', 'drafts']) {
    const r: any = await db(tb).count('* as c').first();
    counts[tb] = Number(r.c);
  }
  console.log(JSON.stringify({ seeded: counts, redisKeysFlushed: flushed, tokensFile: 'bench/.keys/tokens.json', seconds: (Date.now() - t0) / 1000 }, null, 2));
} finally {
  await db.destroy();
}
}

main().catch((e) => { console.error(e); process.exit(1); });
