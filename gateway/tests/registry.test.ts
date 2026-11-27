import './_env.ts';
import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { connectorRegistry, type ConnectorDefinition } from '../src/domain/connectors/registry.ts';

const def = (over: Partial<ConnectorDefinition> = {}): ConnectorDefinition => ({
  type: 'test_cal', displayName: 'Test Calendar', scopes: ['cal.read'], category: 'calendar',
  enabled: true, description: 'd', ...over,
});

describe('ConnectorRegistry', () => {
  test('gmail is pre-registered with the three mail scopes, enabled, category email', () => {
    const g = connectorRegistry.get('gmail');
    assert.ok(g);
    assert.equal(g!.category, 'email');
    assert.equal(g!.enabled, true);
    assert.deepEqual([...g!.scopes].sort(), [
      'https://www.googleapis.com/auth/gmail.modify',
      'https://www.googleapis.com/auth/gmail.readonly',
      'https://www.googleapis.com/auth/gmail.send',
    ]);
  });

  test('register adds a connector retrievable by type; duplicates are rejected', () => {
    assert.equal(connectorRegistry.isRegistered('test_cal'), false);
    connectorRegistry.register(def());
    assert.equal(connectorRegistry.isRegistered('test_cal'), true);
    assert.equal(connectorRegistry.get('test_cal')!.displayName, 'Test Calendar');
    assert.throws(() => connectorRegistry.register(def({ displayName: 'other' })), /already registered/);
    assert.equal(connectorRegistry.get('test_cal')!.displayName, 'Test Calendar');
  });

  test('getEnabled excludes disabled connectors but getAll includes them', () => {
    connectorRegistry.register(def({ type: 'test_disabled', enabled: false }));
    const all = connectorRegistry.getAll().map((c) => c.type);
    const enabled = connectorRegistry.getEnabled().map((c) => c.type);
    assert.ok(all.includes('test_disabled'));
    assert.ok(!enabled.includes('test_disabled'));
    assert.ok(enabled.includes('gmail') && enabled.includes('test_cal'));
  });

  test('unknown types return undefined / false', () => {
    assert.equal(connectorRegistry.get('nope'), undefined);
    assert.equal(connectorRegistry.isRegistered('nope'), false);
  });
});
