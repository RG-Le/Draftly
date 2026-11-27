import './_env.ts';
import { test, describe, before, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import * as crypto from 'node:crypto';
import jwt from 'jsonwebtoken';
import { Redis } from 'ioredis';
import { TokenService } from '../src/domain/auth/token.service.ts';
import { AuthenticationError } from '../src/domain/errors/index.ts';
import { createRedis } from '../src/infrastructure/redis/connection.ts';

// ---- offline fake redis: block the real connect(), then stub the 4 commands TokenService uses ----
(Redis.prototype as any).connect = async () => {};
const store = new Map<string, string>();
const redis: any = createRedis('redis://127.0.0.1:1');
redis.setex = async (k: string, _ttl: number, v: string) => { store.set(k, v); return 'OK'; };
redis.get = async (k: string) => store.get(k) ?? null;
redis.del = async (...ks: string[]) => { let n = 0; for (const k of ks) if (store.delete(k)) n++; return n; };
redis.keys = async (pattern: string) => {
  const re = new RegExp('^' + pattern.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*') + '$');
  return [...store.keys()].filter((k) => re.test(k));
};

const pair = () => crypto.generateKeyPairSync('rsa', {
  modulusLength: 2048,
  publicKeyEncoding: { type: 'spki', format: 'pem' },
  privateKeyEncoding: { type: 'pkcs8', format: 'pem' },
});

const user: any = { id: 'user-1', email: 'u@example.com', role: 'user' };
const b64 = (o: unknown) => Buffer.from(JSON.stringify(o)).toString('base64url');

let keys: { privateKey: string; publicKey: string };
let svc: TokenService;

before(() => { keys = pair(); });
beforeEach(() => {
  store.clear();
  svc = new TokenService({ JWT_ACCESS_EXPIRY: '15m', JWT_REFRESH_EXPIRY: '7d' } as any, keys);
});

describe('access tokens', () => {
  test('payload carries sub/email/role/type=access, is RS256, has a unique jti and 15m expiry', () => {
    const t1 = svc.generateAccessToken(user);
    const t2 = svc.generateAccessToken(user);
    const d: any = jwt.decode(t1, { complete: true });
    assert.equal(d.header.alg, 'RS256');
    assert.deepEqual([d.payload.sub, d.payload.email, d.payload.role, d.payload.type], ['user-1', 'u@example.com', 'user', 'access']);
    assert.equal(d.payload.exp - d.payload.iat, 15 * 60);
    assert.notEqual(d.payload.jti, (jwt.decode(t2) as any).jti);
  });

  test('verifyToken round-trips an access token', () => {
    const p = svc.verifyToken(svc.generateAccessToken(user), 'access');
    assert.equal(p.sub, 'user-1');
    assert.equal(p.role, 'user');
  });
});

describe('token type rejection', () => {
  test('refresh token presented as access token is rejected', async () => {
    const refresh = await svc.generateRefreshToken(user);
    assert.throws(() => svc.verifyToken(refresh, 'access'), AuthenticationError);
  });

  test('access token presented as refresh token is rejected', () => {
    assert.throws(() => svc.verifyToken(svc.generateAccessToken(user), 'refresh'), AuthenticationError);
  });

  test('consumeRefreshToken refuses an access token and does not touch redis', async () => {
    store.set('draftly:refresh_tokens:user-1:keep', 'valid');
    await assert.rejects(svc.consumeRefreshToken(svc.generateAccessToken(user)), /Not a refresh token/);
    assert.equal(store.size, 1);
  });
});

describe('signature and claim validation', () => {
  test('token signed by a different RSA key is rejected', () => {
    const evil = jwt.sign({ sub: 'user-1', email: 'u@example.com', role: 'admin', type: 'access' }, pair().privateKey, { algorithm: 'RS256' });
    assert.throws(() => svc.verifyToken(evil, 'access'), AuthenticationError);
  });

  test('expired token is rejected', () => {
    const past = Math.floor(Date.now() / 1000) - 60;
    const t = jwt.sign({ sub: 'user-1', email: 'e', role: 'user', type: 'access', exp: past }, keys.privateKey, { algorithm: 'RS256' });
    assert.throws(() => svc.verifyToken(t, 'access'), AuthenticationError);
  });

  test('payload tampering (role escalation) invalidates the signature', () => {
    const [h, , s] = svc.generateAccessToken(user).split('.');
    const forged = `${h}.${b64({ sub: 'user-1', email: 'u@example.com', role: 'admin', type: 'access' })}.${s}`;
    assert.throws(() => svc.verifyToken(forged, 'access'), AuthenticationError);
  });

  test('alg=none token is rejected', () => {
    const t = `${b64({ alg: 'none', typ: 'JWT' })}.${b64({ sub: 'user-1', role: 'admin', type: 'access' })}.`;
    assert.throws(() => svc.verifyToken(t, 'access'), AuthenticationError);
  });

  test('HS256 key-confusion token (HMAC keyed with the public key) is rejected', () => {
    const head = b64({ alg: 'HS256', typ: 'JWT' });
    const body = b64({ sub: 'user-1', email: 'e', role: 'admin', type: 'access' });
    const sig = crypto.createHmac('sha256', keys.publicKey).update(`${head}.${body}`).digest('base64url');
    assert.throws(() => svc.verifyToken(`${head}.${body}.${sig}`, 'access'), AuthenticationError);
  });

  test('garbage input is rejected as AuthenticationError', () => {
    for (const t of ['', 'abc', 'a.b.c']) assert.throws(() => svc.verifyToken(t, 'access'), AuthenticationError);
  });
});

describe('refresh-token rotation (fake redis)', () => {
  test('generateRefreshToken whitelists its jti in redis under the user namespace', async () => {
    const t = await svc.generateRefreshToken(user);
    const decoded: any = jwt.decode(t);
    assert.equal(store.get(`draftly:refresh_tokens:user-1:${decoded.jti}`), 'valid');
    assert.equal(decoded.type, 'refresh');
  });

  test('consume succeeds once, removes the whitelist entry, and returns the payload', async () => {
    const t = await svc.generateRefreshToken(user);
    const p = await svc.consumeRefreshToken(t);
    assert.equal(p.sub, 'user-1');
    assert.equal(store.size, 0);
  });

  test('reuse of a consumed token is detected and revokes ALL of that user sessions (not other users)', async () => {
    const t1 = await svc.generateRefreshToken(user);
    await svc.generateRefreshToken(user); // second device
    await svc.generateRefreshToken({ ...user, id: 'user-2' });
    assert.equal(store.size, 3);

    await svc.consumeRefreshToken(t1);
    await assert.rejects(svc.consumeRefreshToken(t1), /reuse detected/);

    assert.deepEqual([...store.keys()].filter((k) => k.includes(':user-1:')), []);
    assert.equal([...store.keys()].filter((k) => k.includes(':user-2:')).length, 1);
  });

  test('revokeAllUserRefreshTokens only removes the given user keys', async () => {
    await svc.generateRefreshToken(user);
    await svc.generateRefreshToken(user);
    await svc.generateRefreshToken({ ...user, id: 'user-2' });
    await svc.revokeAllUserRefreshTokens('user-1');
    assert.equal(store.size, 1);
    await svc.revokeAllUserRefreshTokens('nobody'); // no-op, must not throw
    assert.equal(store.size, 1);
  });

  test('refresh token with a valid signature but never whitelisted is treated as theft', async () => {
    const stray = jwt.sign({ sub: 'user-1', email: 'e', role: 'user', type: 'refresh' }, keys.privateKey, { algorithm: 'RS256', jwtid: 'unknown-jti' });
    await assert.rejects(svc.consumeRefreshToken(stray), AuthenticationError);
  });

  test('an invalid or expired refresh token should surface as AuthenticationError (HTTP 401)', {
    todo: 'BUG token.service.ts:81 - consumeRefreshToken calls jwt.verify unguarded, so a malformed/expired token throws a raw JsonWebTokenError; the error handler maps non-AppError to HTTP 500 instead of 401 (verifyToken wraps it, consumeRefreshToken does not).',
  }, async () => {
    await assert.rejects(svc.consumeRefreshToken('not-a-jwt'), AuthenticationError);
  });
});
