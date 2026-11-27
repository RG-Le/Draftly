"""Triage pipelines end-to-end against a REAL Postgres (database `draftly_test` on the bench instance).

The LLM is patched (litellm.acompletion), so no model call and no network beyond localhost Postgres.
Skipped cleanly if the DB is unreachable or not migrated.

Prepare once:
    psql ... -c "create database draftly_test"
    (cd gateway && DB_NAME=draftly_test node --import tsx ../bench/gateway/migrate.mjs)
bench/scripts/collect_tests.py does both automatically.
"""

import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import litellm
import pytest

TEST_DB = "draftly_test"  # hard-coded on purpose: never run this against `draftly` / `draftly_gw`
_CONN = dict(
    host=os.environ.get("DRAFTLY_TEST_DB_HOST", "127.0.0.1"),
    port=int(os.environ.get("DRAFTLY_TEST_DB_PORT", "55432")),
    user=os.environ.get("DRAFTLY_TEST_DB_USER", "draftly"),
    password=os.environ.get("DRAFTLY_TEST_DB_PASSWORD", os.environ.get("DB_PASSWORD", "bench_pw")),
)


def _db_unavailable_reason():
    try:
        import asyncpg
    except ImportError:  # pragma: no cover
        return "asyncpg not installed"

    async def probe():
        conn = await asyncpg.connect(database=TEST_DB, timeout=3, **_CONN)
        try:
            return await conn.fetchval(
                "select count(*) from information_schema.columns "
                "where table_name='email_messages' and column_name='is_draft'")
        finally:
            await conn.close()

    try:
        ok = asyncio.run(probe())
    except Exception as e:  # unreachable, db missing, auth failure ...
        return f"{TEST_DB} unreachable: {type(e).__name__}"
    return None if ok else f"{TEST_DB} is not migrated"


_REASON = _db_unavailable_reason()
pytestmark = [pytest.mark.integration, pytest.mark.skipif(_REASON is not None, reason=_REASON or "")]

T0 = datetime(2025, 1, 1, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
async def db(monkeypatch):
    """Point the app's real settings/engine at draftly_test; yields the real session factory."""
    for k, v in {"DB_HOST": _CONN["host"], "DB_PORT": str(_CONN["port"]), "DB_NAME": TEST_DB,
                 "DB_USER": _CONN["user"], "DB_PASSWORD": _CONN["password"], "DB_SSL": "false"}.items():
        monkeypatch.setenv(k, v)
    from src.config import database, settings

    monkeypatch.setattr(settings, "_settings", None)
    database.reset_engine()
    assert settings.get_settings().db_name == TEST_DB  # safety guard
    yield database.get_session_factory()
    await database.dispose_engine()
    monkeypatch.setattr(settings, "_settings", None)


@pytest.fixture
async def seed(db):
    """Factory that inserts a user + connection and returns helpers; cleans up (cascade) afterwards."""
    from sqlalchemy import text

    user_ids = []

    class Seeder:
        email = f"it-{uuid.uuid4().hex[:8]}@example.com"

        async def user(self):
            uid = uuid.uuid4()
            user_ids.append(uid)
            async with db() as s:
                await s.execute(text("insert into users (id, email, name) values (:i, :e, 'IT User')"),
                                {"i": uid, "e": self.email})
                cid = uuid.uuid4()
                await s.execute(text(
                    "insert into user_connections (id, user_id, connector_type, encrypted_access_token, "
                    "encrypted_refresh_token, token_expires_at) values (:c, :u, 'gmail', :b, :b, now())"),
                    {"c": cid, "u": uid, "b": b"\x00"})
                await s.commit()
            self.uid, self.cid = uid, cid
            return uid

        async def thread(self, messages):
            """messages: list of dicts(from_, to, minutes, sent=False, draft=False, subject=...)"""
            tid = uuid.uuid4()
            async with db() as s:
                await s.execute(text(
                    "insert into email_threads (id, connection_id, external_thread_id, subject) "
                    "values (:t, :c, :x, 's')"), {"t": tid, "c": self.cid, "x": uuid.uuid4().hex})
                for m in messages:
                    await s.execute(text(
                        "insert into email_messages (id, thread_id, external_message_id, from_address, to_addresses, "
                        "subject, body_text, received_at, is_sent_by_user, is_draft) values "
                        "(:i, :t, :x, :f, cast(:to as jsonb), :s, 'BODY', :r, :sent, :d)"),
                        {"i": uuid.uuid4(), "t": tid, "x": uuid.uuid4().hex, "f": m["from_"],
                         "to": json.dumps(m.get("to", [self.email])), "s": m.get("subject", "Subject"),
                         "r": T0 + timedelta(minutes=m.get("minutes", 0)), "sent": m.get("sent", False),
                         "d": m.get("draft", False)})
                await s.commit()
            return str(tid)

        async def triage_rows(self):
            async with db() as s:
                rows = (await s.execute(text(
                    "select t.id::text, r.classification, r.method, r.llm_metadata, r.confidence "
                    "from email_threads t join triage_results r on r.thread_id = t.id where t.connection_id = :c"),
                    {"c": self.cid})).all()
            return {r[0]: r for r in rows}

    yield Seeder()
    async with db() as s:
        for uid in user_ids:
            await s.execute(text("delete from users where id = :u"), {"u": uid})
        await s.commit()


@pytest.fixture
def llm(monkeypatch):
    mock = AsyncMock()
    monkeypatch.setattr(litellm, "acompletion", mock)
    monkeypatch.setattr(litellm.cost_calculator, "completion_cost", lambda **kw: 0.0)
    return mock


def _ctx(user_id, thread_id, **data):
    from src.pipelines.base import PipelineContext

    return PipelineContext(correlation_id="it", user_id=user_id, thread_id=thread_id, data=data)


async def test_single_pipeline_persists_llm_result_and_upserts_on_rerun(seed, llm):
    from src.pipelines.triage_pipeline import create_triage_pipeline
    from tests.conftest import llm_response

    uid = await seed.user()
    tid = await seed.thread([{"from_": "alice@corp.com", "minutes": 0}])
    llm.return_value = llm_response(
        json.dumps({"classification": "reply_needed", "confidence": 0.9, "reasoning": "asks a question"}), 150, 20)

    ctx = await create_triage_pipeline().execute(_ctx(uid, tid))
    assert ctx.errors == []
    row = (await seed.triage_rows())[tid]
    assert (row[1], row[2]) == ("reply_needed", "llm")
    assert row[3]["model"] == "test/primary" and row[3]["input_tokens"] == 150

    llm.return_value = llm_response(json.dumps({"classification": "promotions", "confidence": 0.7, "reasoning": "x"}))
    await create_triage_pipeline().execute(_ctx(uid, tid))
    rows = await seed.triage_rows()
    assert len(rows) == 1 and rows[tid][1] == "promotions"  # ON CONFLICT updated, no duplicate


async def test_single_pipeline_already_replied_uses_real_query_and_skips_llm(seed, llm):
    from src.pipelines.triage_pipeline import create_triage_pipeline

    uid = await seed.user()
    tid = await seed.thread([
        {"from_": "alice@corp.com", "minutes": 0},
        {"from_": seed.email, "to": ["alice@corp.com"], "minutes": 10, "sent": True},
    ])
    await create_triage_pipeline().execute(_ctx(uid, tid))
    llm.assert_not_awaited()
    row = (await seed.triage_rows())[tid]
    assert (row[1], row[2], float(row[4])) == ("already_replied", "heuristic", 1.0)


async def test_single_pipeline_native_draft_detected_from_db(seed, llm):
    from src.pipelines.triage_pipeline import create_triage_pipeline

    uid = await seed.user()
    tid = await seed.thread([
        {"from_": "alice@corp.com", "minutes": 0},
        {"from_": seed.email, "to": ["alice@corp.com"], "minutes": 5, "draft": True},
    ])
    await create_triage_pipeline().execute(_ctx(uid, tid))
    llm.assert_not_awaited()
    assert (await seed.triage_rows())[tid][1] == "draft_in_progress"


async def test_batch_pipeline_maps_llm_indexes_back_to_the_right_threads_in_db(seed, llm):
    from src.pipelines.triage_pipeline import create_batch_triage_pipeline
    from tests.conftest import llm_response

    uid = await seed.user()
    t_a = await seed.thread([{"from_": "a@corp.com"}])
    t_noreply = await seed.thread([{"from_": "noreply@shop.com"}])
    t_b = await seed.thread([{"from_": "b@corp.com"}])
    t_replied = await seed.thread([
        {"from_": "c@corp.com", "minutes": 0},
        {"from_": seed.email, "to": ["c@corp.com"], "minutes": 4, "sent": True},
    ])
    t_c = await seed.thread([{"from_": "d@corp.com"}])
    order = [t_a, t_noreply, t_b, t_replied, t_c]
    # LLM sees 3 candidates (a, b, d) as indexes 0,1,2 and answers out of order
    llm.return_value = llm_response(json.dumps({"results": [
        {"thread_index": 2, "classification": "junk", "confidence": 0.6, "reasoning": "r"},
        {"thread_index": 0, "classification": "reply_needed", "confidence": 0.9, "reasoning": "r"},
        {"thread_index": 1, "classification": "promotions", "confidence": 0.8, "reasoning": "r"},
    ]}), 90, 40)

    ctx = await create_batch_triage_pipeline().execute(_ctx(uid, order[0], thread_ids=order))
    assert ctx.errors == []
    assert llm.await_count == 1
    got = {tid: (r[1], r[2]) for tid, r in (await seed.triage_rows()).items()}
    assert got == {
        t_a: ("reply_needed", "llm"),
        t_noreply: ("info", "heuristic"),
        t_b: ("promotions", "llm"),
        t_replied: ("already_replied", "heuristic"),
        t_c: ("junk", "llm"),
    }

    await create_batch_triage_pipeline().execute(_ctx(uid, order[0], thread_ids=order))  # idempotent rerun
    assert len(await seed.triage_rows()) == 5


async def test_mock_fallback_leaves_a_detectable_trail_in_persisted_rows(seed, llm, no_sleep):
    """If both models fail, rows are still written (as plausible-looking data) but carry model=mock_fallback."""
    from src.pipelines.triage_pipeline import create_batch_triage_pipeline

    uid = await seed.user()
    tids = [await seed.thread([{"from_": f"s{i}@corp.com"}]) for i in range(3)]
    llm.side_effect = RuntimeError("provider outage")

    ctx = await create_batch_triage_pipeline().execute(_ctx(uid, tids[0], thread_ids=tids))
    assert ctx.errors == []  # the pipeline reports success despite no real LLM answer
    rows = await seed.triage_rows()
    assert {r[3]["model"] for r in rows.values()} == {"mock_fallback"}
    assert rows[tids[0]][1] == "reply_needed"            # mock's fabricated answer for index 0
    assert rows[tids[1]][1] == rows[tids[2]][1] == "info"  # the rest silently defaulted
    assert all(r[3]["input_tokens"] == 0 for r in rows.values())
