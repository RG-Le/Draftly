import './_env.ts';
import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import * as crypto from 'node:crypto';
import { EncryptionService } from '../src/infrastructure/encryption/index.ts';

const KEY = crypto.randomBytes(32).toString('hex');
const svc = new EncryptionService(KEY);

describe('EncryptionService', () => {
  test('round-trips ascii, unicode and empty strings', () => {
    for (const s of ['ya29.a0AfH6SMB-token', 'héllo wörld \u{1F512} 日本語', '', 'x'.repeat(10_000)]) {
      assert.equal(svc.decrypt(svc.encrypt(s)), s);
    }
  });

  test('storage layout is IV(12) || ciphertext || tag(16)', () => {
    const plain = 'refresh-token-value';
    const blob = svc.encrypt(plain);
    assert.equal(blob.length, 12 + Buffer.byteLength(plain) + 16);
    assert.ok(!blob.includes(Buffer.from(plain)), 'plaintext must not appear in the blob');
  });

  test('same plaintext encrypts differently each time (random IV) yet both decrypt', () => {
    const a = svc.encrypt('same');
    const b = svc.encrypt('same');
    assert.notDeepEqual(a, b);
    assert.notDeepEqual(a.subarray(0, 12), b.subarray(0, 12));
    assert.equal(svc.decrypt(a), 'same');
    assert.equal(svc.decrypt(b), 'same');
  });

  test('flipping a bit at ANY byte position (IV, ciphertext or auth tag) is detected', () => {
    const blob = svc.encrypt('super secret oauth token');
    for (let i = 0; i < blob.length; i++) {
      const tampered = Buffer.from(blob);
      tampered[i] ^= 0x01;
      assert.throws(() => svc.decrypt(tampered), undefined, `tamper at byte ${i} was not detected`);
    }
  });

  test('truncated or appended data is rejected', () => {
    const blob = svc.encrypt('payload');
    assert.throws(() => svc.decrypt(blob.subarray(0, blob.length - 1)));
    assert.throws(() => svc.decrypt(Buffer.concat([blob, Buffer.from([0])])));
  });

  test('data shorter than IV+tag is rejected with a clear error', () => {
    assert.throws(() => svc.decrypt(Buffer.alloc(27)), /too short/);
    assert.throws(() => svc.decrypt(Buffer.alloc(0)), /too short/);
  });

  test('decrypting with a different key fails authentication', () => {
    const other = new EncryptionService(crypto.randomBytes(32).toString('hex'));
    assert.throws(() => other.decrypt(svc.encrypt('secret')));
  });

  test('constructor rejects keys that are not exactly 32 bytes', () => {
    assert.throws(() => new EncryptionService('ab'.repeat(16)), /32 bytes.*got 16/);
    assert.throws(() => new EncryptionService('ab'.repeat(33)), /32 bytes.*got 33/);
    assert.throws(() => new EncryptionService(''), /32 bytes/);
    assert.doesNotThrow(() => new EncryptionService('ab'.repeat(32)));
  });
});
