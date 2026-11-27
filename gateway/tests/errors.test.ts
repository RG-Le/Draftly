import './_env.ts';
import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import {
  AppError, ValidationError, AuthenticationError, AuthorizationError, NotFoundError,
  ConcurrencyConflictError, DuplicateSendError, RateLimitError, ExternalServiceError,
} from '../src/domain/errors/index.ts';
import { errorHandler } from '../src/infrastructure/http/middleware/error-handler.ts';
import { getCorrelationId, correlationMiddleware } from '../src/infrastructure/http/middleware/correlation.ts';

describe('domain error classes', () => {
  const cases: Array<[string, AppError, number, string]> = [
    ['ValidationError', new ValidationError('bad', { field: 'to' }), 400, 'VALIDATION_ERROR'],
    ['AuthenticationError', new AuthenticationError(), 401, 'AUTHENTICATION_ERROR'],
    ['AuthorizationError', new AuthorizationError(), 403, 'AUTHORIZATION_ERROR'],
    ['NotFoundError', new NotFoundError('Draft', 'abc'), 404, 'NOT_FOUND'],
    ['ConcurrencyConflictError', new ConcurrencyConflictError('stale'), 409, 'CONCURRENCY_CONFLICT'],
    ['DuplicateSendError', new DuplicateSendError('k1'), 409, 'DUPLICATE_SEND'],
    ['RateLimitError', new RateLimitError(30), 429, 'RATE_LIMIT_EXCEEDED'],
    ['ExternalServiceError', new ExternalServiceError('Gmail', 'quota'), 502, 'EXTERNAL_SERVICE_ERROR'],
  ];

  for (const [name, err, status, code] of cases) {
    test(`${name} maps to HTTP ${status} / ${code} and keeps its prototype chain`, () => {
      assert.equal(err.statusCode, status);
      assert.equal(err.code, code);
      assert.equal(err.isOperational, true);
      assert.ok(err instanceof AppError);
      assert.ok(err instanceof Error);
      assert.equal(err.constructor.name, name);
    });
  }

  test('message and details formatting', () => {
    assert.equal(new NotFoundError('Draft', 'abc').message, "Draft 'abc' not found");
    assert.equal(new NotFoundError('Draft').message, 'Draft not found');
    assert.equal(new ExternalServiceError('Gmail', 'quota').message, 'Gmail: quota');
    assert.deepEqual(new ExternalServiceError('Gmail', 'q').details, { service: 'Gmail' });
    assert.deepEqual(new DuplicateSendError('k1').details, { idempotencyKey: 'k1' });
    assert.deepEqual(new ValidationError('bad', { field: 'to' }).details, { field: 'to' });
    assert.equal(new AuthenticationError().message, 'Invalid credentials');
    assert.equal(new AuthenticationError('custom').message, 'custom');
  });

  test('RateLimitError exposes retryAfter both as property and in details', () => {
    const e = new RateLimitError(42);
    assert.equal(e.retryAfter, 42);
    assert.deepEqual(e.details, { retryAfter: 42 });
  });

  test('isOperational can be turned off', () => {
    assert.equal(new AppError('x', 500, 'X', undefined, false).isOperational, false);
  });
});

function fakeRes() {
  const res: any = { statusCode: 0, body: undefined as any, headers: {} as Record<string, string> };
  res.status = (c: number) => { res.statusCode = c; return res; };
  res.json = (b: unknown) => { res.body = b; return res; };
  res.setHeader = (k: string, v: string) => { res.headers[k] = v; };
  return res;
}

describe('errorHandler middleware', () => {
  const req: any = { method: 'GET', path: '/x', correlationId: 'cid-1' };

  test('operational AppError is serialised with its status, code and details', () => {
    const res = fakeRes();
    errorHandler(new ConcurrencyConflictError('Draft was already sent', { id: 'd1' }), req, res, () => {});
    assert.equal(res.statusCode, 409);
    assert.deepEqual(res.body, { error: { code: 'CONCURRENCY_CONFLICT', message: 'Draft was already sent', details: { id: 'd1' } } });
  });

  test('unexpected Error becomes a generic 500 and does not leak its message', () => {
    const res = fakeRes();
    errorHandler(new Error('password=hunter2 connection string'), req, res, () => {});
    assert.equal(res.statusCode, 500);
    assert.deepEqual(res.body, { error: { code: 'INTERNAL_ERROR', message: 'An unexpected error occurred' } });
  });

  test('AppError flagged non-operational is treated as unexpected (500)', () => {
    const res = fakeRes();
    errorHandler(new AppError('internal detail', 418, 'TEAPOT', undefined, false), req, res, () => {});
    assert.equal(res.statusCode, 500);
    assert.ok(!JSON.stringify(res.body).includes('internal detail'));
  });
});

describe('correlation middleware', () => {
  test('reuses incoming X-Correlation-ID and echoes it on the response', () => {
    const req: any = { headers: { 'x-correlation-id': 'abc-123' } };
    const res = fakeRes();
    let called = false;
    correlationMiddleware(req, res, () => { called = true; });
    assert.ok(called);
    assert.equal(getCorrelationId(req), 'abc-123');
    assert.equal(res.headers['x-correlation-id'], 'abc-123');
  });

  test('generates a UUID when absent; getCorrelationId defaults to "unknown"', () => {
    const req: any = { headers: {} };
    correlationMiddleware(req, fakeRes(), () => {});
    assert.match(getCorrelationId(req), /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    assert.equal(getCorrelationId({} as any), 'unknown');
  });
});
