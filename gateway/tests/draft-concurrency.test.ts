import './_env.ts';
import { test, describe, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { EmailRepository, NON_EDITABLE_DRAFT_STATUSES } from '../src/domain/connectors/email.repository.ts';

/**
 * Minimal in-memory stand-in for the knex query builder on the `drafts` table. It honours the same
 * WHERE / WHERE NOT IN / UPDATE ... RETURNING semantics the repository relies on, so these tests pin the
 * conditions of the conditional UPDATE (the real-database race is measured in bench/gateway/concurrency).
 */
class FakeDrafts {
  rows: any[] = [];
  db = (table: string) => {
    assert.equal(table, 'drafts');
    const conds: Array<(r: any) => boolean> = [];
    let patch: any = null;
    let wantRows = false;
    const b: any = {
      where(c: Record<string, unknown>) { conds.push((r) => Object.entries(c).every(([k, v]) => r[k] === v)); return b; },
      whereNotIn(col: string, vals: unknown[]) { conds.push((r) => !vals.includes(r[col])); return b; },
      update(p: any) { patch = p; return b; },
      returning() { wantRows = true; return b; },
      then(resolve: any, reject: any) {
        const hit = this.rows.filter((r: any) => conds.every((c) => c(r)));
        hit.forEach((r: any) => Object.assign(r, patch));
        // knex: update() resolves to a row count unless .returning() was chained
        return Promise.resolve(wantRows ? hit.map((r: any) => ({ ...r })) : hit.length).then(resolve, reject);
      },
    };
    b.rows = this.rows;
    return b;
  };
}

describe('draft optimistic locking and atomic approve', () => {
  let store: FakeDrafts;
  let repo: EmailRepository;
  beforeEach(() => {
    store = new FakeDrafts();
    store.rows.push({ id: 'd1', status: 'generated', version: 1, current_content: null });
    repo = new EmailRepository(store.db as any);
  });

  test('edit with the current version succeeds and bumps the version', async () => {
    const row = await repo.updateDraftContentIfVersion('d1', 1, 'hello');
    assert.equal(row.version, 2);
    assert.equal(row.status, 'edited');
    assert.equal(row.current_content, 'hello');
  });

  test('edit with a stale version updates 0 rows (caller answers 409) and leaves the draft untouched', async () => {
    await repo.updateDraftContentIfVersion('d1', 1, 'first');
    const stale = await repo.updateDraftContentIfVersion('d1', 1, 'second');
    assert.equal(stale, null);
    assert.equal(store.rows[0].current_content, 'first');
    assert.equal(store.rows[0].version, 2);
  });

  test('10 concurrent edits at the same version: exactly one wins', async () => {
    const results = await Promise.all(Array.from({ length: 10 }, (_, k) => repo.updateDraftContentIfVersion('d1', 1, `edit ${k}`)));
    assert.equal(results.filter(Boolean).length, 1);
    assert.equal(store.rows[0].version, 2);
  });

  test('edit is refused once the draft is approved or sent, even at the right version', async () => {
    for (const status of NON_EDITABLE_DRAFT_STATUSES) {
      store.rows[0].status = status;
      assert.equal(await repo.updateDraftContentIfVersion('d1', 1, 'x'), null);
    }
  });

  test('20 concurrent approves: exactly one gets the row, the rest get null', async () => {
    const results = await Promise.all(Array.from({ length: 20 }, () => repo.approveDraftIfEditable('d1')));
    assert.equal(results.filter(Boolean).length, 1);
    assert.equal(store.rows[0].status, 'approved');
  });

  test('approve is refused for sent drafts; a send_failed draft can be re-approved', async () => {
    store.rows[0].status = 'sent';
    assert.equal(await repo.approveDraftIfEditable('d1'), null);
    store.rows[0].status = 'send_failed';
    assert.equal((await repo.approveDraftIfEditable('d1')).status, 'approved');
  });

  test('markDraftSendFailed moves only approved drafts to send_failed', async () => {
    assert.equal(await repo.markDraftSendFailed('d1'), false); // generated: untouched
    assert.equal(store.rows[0].status, 'generated');
    store.rows[0].status = 'approved';
    assert.equal(await repo.markDraftSendFailed('d1'), true);
    assert.equal(store.rows[0].status, 'send_failed');
  });
});
