import './_env.ts';
import { test, describe, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { CeleryBridge } from '../src/infrastructure/workers/celery-bridge.ts';

class FakeRedis {
  pushes: Array<{ queue: string; message: string }> = [];
  failNext = false;
  async lpush(queue: string, message: string) {
    if (this.failNext) throw new Error('redis down');
    this.pushes.push({ queue, message });
    return this.pushes.length;
  }
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function decode(message: string) {
  const env = JSON.parse(message);
  const body = JSON.parse(Buffer.from(env.body, 'base64').toString('utf-8'));
  return { env, body };
}

describe('CeleryBridge envelope (celery v2 protocol over redis LPUSH)', () => {
  let redis: FakeRedis;
  let bridge: CeleryBridge;
  beforeEach(() => { redis = new FakeRedis(); bridge = new CeleryBridge(redis as any); });

  test('triage task: queue, task name, positional args order and envelope shape', async () => {
    const id = await bridge.dispatchTriageTask({ threadId: 'T1', userId: 'U1', correlationId: 'C1' });
    assert.match(id, UUID);
    assert.equal(redis.pushes.length, 1);
    const { queue, message } = redis.pushes[0];
    assert.equal(queue, 'triage-queue');
    const { env, body } = decode(message);

    assert.equal(body.task, 'ai.triage.classify');
    assert.deepEqual(body.args, ['T1', 'C1', 'U1']); // (thread_id, correlation_id, user_id) as the python task expects
    assert.deepEqual(body.kwargs, {});
    assert.equal(body.id, id);
    assert.equal(body.retries, 0);
    assert.equal(env['content-type'], 'application/json');
    assert.equal(env.properties.body_encoding, 'base64');
    assert.equal(env.properties.delivery_info.routing_key, 'triage-queue');
    assert.equal(env.properties.delivery_mode, 2);
    assert.equal(env.properties.correlation_id, id);
    assert.equal(env.headers.task, 'ai.triage.classify');
    assert.equal(env.headers.id, id);
    assert.equal(env.headers.root_id, id);
    assert.equal(env.headers.lang, 'py');
    assert.equal(env.headers.argsrepr, JSON.stringify(['T1', 'C1', 'U1']));
  });

  test('every dispatcher targets the right queue and task name with the right arg order', async () => {
    await bridge.dispatchDraftTask({ threadId: 'T', userId: 'U', correlationId: 'C' });
    await bridge.dispatchProfileUpdateTask({ userId: 'U', draftId: 'D', correlationId: 'C' });
    await bridge.dispatchTriageBatchTask({ threadIds: ['a', 'b'], userId: 'U', correlationId: 'C' });
    await bridge.dispatchProfileBuildTask({ userId: 'U', correlationId: 'C' });

    const got = redis.pushes.map((p) => ({ q: p.queue, ...decode(p.message).body }));
    assert.deepEqual(got.map((g) => [g.q, g.task, g.args]), [
      ['draft-queue', 'ai.draft.generate', ['T', 'C', 'U']],
      ['profile-queue', 'ai.profile.update', ['U', 'D', 'C']],
      ['triage-queue', 'ai.triage.classify_batch', [['a', 'b'], 'C', 'U']],
      ['profile-queue', 'ai.profile.build', ['U']],
    ]);
  });

  test('task ids are unique per dispatch and routing_key always equals the pushed queue', async () => {
    const ids = new Set<string>();
    for (let i = 0; i < 5; i++) ids.add(await bridge.dispatchTriageTask({ threadId: `T${i}`, userId: 'U', correlationId: 'C' }));
    assert.equal(ids.size, 5);
    for (const p of redis.pushes) assert.equal(decode(p.message).env.properties.delivery_info.routing_key, p.queue);
  });

  test('body survives unicode and quote characters through base64', async () => {
    await bridge.dispatchTriageTask({ threadId: 'T-é\u{1F600}', userId: 'U"\\', correlationId: 'C' });
    assert.deepEqual(decode(redis.pushes[0].message).body.args, ['T-é\u{1F600}', 'C', 'U"\\']);
  });

  test('a redis failure propagates to the caller (no silent task loss)', async () => {
    redis.failNext = true;
    await assert.rejects(bridge.dispatchDraftTask({ threadId: 'T', userId: 'U', correlationId: 'C' }), /redis down/);
    assert.equal(redis.pushes.length, 0);
  });

  describe('AI worker wake-up ping', () => {
    const realFetch = globalThis.fetch;
    afterEach(() => { globalThis.fetch = realFetch; delete process.env.AI_WORKER_URL; });

    test('no ping when AI_WORKER_URL is unset', async () => {
      let calls = 0;
      globalThis.fetch = (async () => { calls++; return { ok: true }; }) as any;
      await bridge.dispatchTriageTask({ threadId: 'T', userId: 'U', correlationId: 'C' });
      assert.equal(calls, 0);
    });

    test('pings <url>/ping once (trailing slashes stripped) after the push', async () => {
      process.env.AI_WORKER_URL = 'https://worker.example.com//';
      const urls: string[] = [];
      globalThis.fetch = (async (u: string) => { urls.push(u); return { ok: true, status: 200 }; }) as any;
      await bridge.dispatchTriageTask({ threadId: 'T', userId: 'U', correlationId: 'C' });
      await new Promise((r) => setImmediate(r));
      assert.deepEqual(urls, ['https://worker.example.com/ping']);
      assert.equal(redis.pushes.length, 1);
    });
  });
});
