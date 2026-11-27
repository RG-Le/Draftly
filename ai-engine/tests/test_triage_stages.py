"""Triage pipeline stages with get_session_factory and litellm.acompletion patched (fully offline)."""

import json
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import litellm
import pytest
from sqlalchemy.dialects import postgresql

from src.pipelines import triage_pipeline as tp
from src.pipelines.base import PipelineContext
from tests.conftest import FakeResult, FakeSession, llm_response, make_session_factory, msg

T0 = datetime(2025, 1, 1, 9, 0, tzinfo=timezone.utc)
ME = "Me@Example.com"


def at(minutes):
    return T0 + timedelta(minutes=minutes)


def ctx(**data):
    return PipelineContext(correlation_id="c", user_id="u1", thread_id="t1", data=dict(data))


def use_session(monkeypatch, *results):
    session = FakeSession([r if isinstance(r, FakeResult) else FakeResult(r) for r in results])
    monkeypatch.setattr(tp, "get_session_factory", make_session_factory(session))
    return session


@pytest.fixture
def acompletion(monkeypatch):
    mock = AsyncMock()
    monkeypatch.setattr(litellm, "acompletion", mock)
    monkeypatch.setattr(litellm.cost_calculator, "completion_cost", lambda **kw: 0.001)
    return mock


def prompt_of(mock):
    return mock.await_args.kwargs["messages"][1]["content"]


def system_of(mock):
    return mock.await_args.kwargs["messages"][0]["content"]


def params_of(stmt):
    return stmt.compile(dialect=postgresql.dialect()).params


# ===================== single-thread stages =====================
async def test_load_thread_populates_messages_and_latest(monkeypatch):
    thread = SimpleNamespace(id="t1")
    m1, m2 = msg(id="1"), msg(id="2")
    use_session(monkeypatch, [thread], [m1, m2])
    out = await tp.LoadThreadStage().process(ctx())
    assert out.data["thread"] is thread
    assert out.data["messages"] == [m1, m2]
    assert out.data["latest_message"] is m2


async def test_load_thread_missing_thread_and_empty_thread_raise(monkeypatch):
    use_session(monkeypatch, [])
    with pytest.raises(ValueError, match="not found"):
        await tp.LoadThreadStage().process(ctx())
    use_session(monkeypatch, [SimpleNamespace(id="t1")], [])
    with pytest.raises(ValueError, match="No messages"):
        await tp.LoadThreadStage().process(ctx())


async def test_user_replied_after_last_incoming_short_circuits_as_already_replied(monkeypatch):
    use_session(monkeypatch, [ME])
    messages = [
        msg(to_addresses=["me@example.com"], received_at=at(0)),  # incoming (case differs from user email)
        msg(from_address="me@example.com", to_addresses=["alice@example.com"], is_sent_by_user=True, received_at=at(5)),
    ]
    out = await tp.CheckUserRepliedStage().process(ctx(messages=messages))
    assert out.data["skip_llm"] is True
    r = out.data["triage_result"]
    assert (r["classification"], r["method"], r["confidence"], r["llm_metadata"]) == ("already_replied", "heuristic", 1.0, None)


async def test_new_incoming_after_user_reply_is_not_already_replied(monkeypatch):
    use_session(monkeypatch, [ME])
    messages = [
        msg(to_addresses=["me@example.com"], received_at=at(0)),
        msg(is_sent_by_user=True, to_addresses=["alice@example.com"], received_at=at(5)),
        msg(to_addresses=["me@example.com"], received_at=at(10)),  # follow-up after the reply
    ]
    out = await tp.CheckUserRepliedStage().process(ctx(messages=messages))
    assert "triage_result" not in out.data and "skip_llm" not in out.data


async def test_cc_only_recipient_is_not_treated_as_addressed_to_user(monkeypatch):
    use_session(monkeypatch, [ME])
    messages = [
        msg(to_addresses=["someone@else.com"], cc_addresses=["me@example.com"], received_at=at(0)),
        msg(is_sent_by_user=True, to_addresses=["alice@example.com"], received_at=at(5)),
    ]
    out = await tp.CheckUserRepliedStage().process(ctx(messages=messages))
    assert "skip_llm" not in out.data


async def test_user_reply_check_noop_when_user_row_missing(monkeypatch):
    use_session(monkeypatch, [])
    out = await tp.CheckUserRepliedStage().process(ctx(messages=[msg()]))
    assert "triage_result" not in out.data and "skip_llm" not in out.data


async def test_draft_in_progress_detected_and_not_overwriting_earlier_skip():
    out = await tp.CheckDraftInProgressStage().process(ctx(messages=[msg(), msg(is_draft=True)]))
    assert out.data["triage_result"]["classification"] == "draft_in_progress"
    assert out.data["skip_llm"] is True

    earlier = {"classification": "already_replied"}
    out = await tp.CheckDraftInProgressStage().process(
        ctx(messages=[msg(is_draft=True)], skip_llm=True, triage_result=earlier))
    assert out.data["triage_result"] is earlier

    out = await tp.CheckDraftInProgressStage().process(ctx(messages=[msg()]))
    assert "triage_result" not in out.data


async def test_llm_stage_skips_when_skip_llm_set(monkeypatch, acompletion):
    out = await tp.LLMTriageStage().process(ctx(skip_llm=True))
    acompletion.assert_not_awaited()
    assert "triage_result" not in out.data


async def test_llm_stage_noreply_sender_short_circuits_without_llm(monkeypatch, acompletion):
    use_session(monkeypatch, [])
    out = await tp.LLMTriageStage().process(ctx(messages=[msg(from_address="Notifier <noreply@svc.com>")]))
    acompletion.assert_not_awaited()
    r = out.data["triage_result"]
    assert (r["classification"], r["method"], r["confidence"]) == ("info", "heuristic", 1.0)
    assert out.usage.llm_calls == 0


async def test_llm_stage_prompt_contains_metadata_flags_but_never_the_body(monkeypatch, acompletion):
    """Characterises benchmark caveat 1: the classifier is metadata-only."""
    use_session(monkeypatch, [])
    acompletion.return_value = llm_response(json.dumps({"classification": "reply_needed", "confidence": 0.8, "reasoning": "q"}))
    m = msg(from_address="boss@corp.com", subject="Q3 numbers?", body_text="TOP-SECRET-BODY-CONTENT",
            body_html="<p>TOP-SECRET-BODY-CONTENT</p>", cc_addresses=["x@y.com"], raw_headers={"Bcc": "z@z.com"})
    await tp.LLMTriageStage().process(ctx(messages=[m]))
    p = prompt_of(acompletion)
    assert "TOP-SECRET-BODY-CONTENT" not in p and "TOP-SECRET-BODY-CONTENT" not in system_of(acompletion)
    assert "From: boss@corp.com" in p and "Subject: Q3 numbers?" in p
    assert "CC - Flag: True" in p and "BCC - Flag: True" in p
    assert p.startswith("[Latest message]")


async def test_llm_stage_filters_native_drafts_and_labels_history(monkeypatch, acompletion):
    use_session(monkeypatch, [])
    acompletion.return_value = llm_response(json.dumps({"classification": "info", "confidence": 1, "reasoning": ""}))
    msgs = [msg(subject="first"), msg(subject="second"), msg(subject="MY-DRAFT-SUBJECT", is_draft=True)]
    await tp.LLMTriageStage().process(ctx(messages=msgs))
    p = prompt_of(acompletion)
    assert "MY-DRAFT-SUBJECT" not in p
    assert p.index("[Message 1]") < p.index("[Latest message]")
    assert "Subject: second" in p.split("[Latest message]")[1]


async def test_llm_stage_noreply_check_ignores_trailing_draft(monkeypatch, acompletion):
    use_session(monkeypatch, [])
    out = await tp.LLMTriageStage().process(
        ctx(messages=[msg(from_address="no-reply@x.com"), msg(from_address="me@example.com", is_draft=True)]))
    assert out.data["triage_result"]["method"] == "heuristic"
    acompletion.assert_not_awaited()


async def test_llm_stage_appends_user_custom_instructions(monkeypatch, acompletion):
    use_session(monkeypatch, [(json.dumps({"custom_instructions": "Anything from VIP is reply_needed"}),)])
    acompletion.return_value = llm_response(json.dumps({"classification": "info", "confidence": 1, "reasoning": ""}))
    await tp.LLMTriageStage().process(ctx(messages=[msg()]))
    assert system_of(acompletion).endswith("Additional user-specific rules:\nAnything from VIP is reply_needed")


async def test_llm_stage_success_records_result_metadata_and_usage(monkeypatch, acompletion):
    use_session(monkeypatch, [])
    acompletion.return_value = llm_response(
        json.dumps({"classification": "promotions", "confidence": 0.93, "reasoning": "sale"}), 321, 17)
    out = await tp.LLMTriageStage().process(ctx(messages=[msg()]))
    r = out.data["triage_result"]
    assert (r["classification"], r["confidence"], r["method"], r["reasoning"]) == ("promotions", 0.93, "llm", "sale")
    assert r["llm_metadata"]["model"] == "test/primary"
    assert out.usage.to_dict() == {"input_tokens": 321, "output_tokens": 17, "total_cost": 0.001, "llm_calls": 1}


@pytest.mark.parametrize("payload, expected_conf, expected_reason", [
    (json.dumps({"classification": "spam_lol", "confidence": 0.99, "reasoning": "r"}), 0.99, "r"),  # invalid id
    (json.dumps({}), 0.5, ""),                                                                        # missing keys
])
async def test_llm_stage_invalid_or_missing_classification_falls_back_to_default(
        monkeypatch, acompletion, payload, expected_conf, expected_reason):
    use_session(monkeypatch, [])
    acompletion.return_value = llm_response(payload)
    out = await tp.LLMTriageStage().process(ctx(messages=[msg()]))
    r = out.data["triage_result"]
    assert r["classification"] == "info" and r["confidence"] == expected_conf and r["method"] == "llm"
    assert r["reasoning"] == expected_reason


@pytest.mark.parametrize("garbage", ["not json at all", "[1, 2]", ""])
async def test_llm_stage_unparseable_response_gets_zero_confidence_default(monkeypatch, acompletion, garbage):
    use_session(monkeypatch, [])
    acompletion.return_value = llm_response(garbage)
    out = await tp.LLMTriageStage().process(ctx(messages=[msg()]))
    r = out.data["triage_result"]
    assert r["classification"] == "info" and r["confidence"] == 0.0
    assert r["reasoning"].startswith("Failed to parse LLM response")
    assert out.usage.llm_calls == 1  # tokens were still spent


async def test_save_triage_requires_result():
    with pytest.raises(ValueError, match="No triage result"):
        await tp.SaveTriageResultStage().process(ctx())


async def test_save_triage_issues_upsert_keyed_on_thread(monkeypatch):
    session = use_session(monkeypatch)
    result = {"classification": "junk", "confidence": 0.4, "method": "llm", "reasoning": "r", "llm_metadata": {"model": "m"}}
    await tp.SaveTriageResultStage().process(ctx(triage_result=result))
    stmt, _ = session.executed[0]
    sql = str(stmt.compile(dialect=postgresql.dialect()))
    assert "ON CONFLICT (thread_id) DO UPDATE" in sql
    p = params_of(stmt)
    assert p["thread_id"] == "t1" and p["classification"] == "junk" and p["method"] == "llm"
    assert session.commits == 1


async def test_full_single_pipeline_llm_path(monkeypatch, acompletion):
    session = use_session(
        monkeypatch,
        [SimpleNamespace(id="t1")], [msg(from_address="a@b.com", to_addresses=["me@example.com"], received_at=at(0))],  # load
        [ME],  # CheckUserReplied: user email
        [],    # custom instructions
        [],    # save
    )
    acompletion.return_value = llm_response(json.dumps({"classification": "reply_needed", "confidence": 0.9, "reasoning": "ask"}))
    out = await tp.create_triage_pipeline().execute(ctx())
    assert out.errors == []
    assert out.data["triage_result"]["classification"] == "reply_needed"
    assert acompletion.await_count == 1
    assert session.commits == 1


async def test_full_single_pipeline_already_replied_never_calls_llm(monkeypatch, acompletion):
    session = use_session(
        monkeypatch,
        [SimpleNamespace(id="t1")],
        [msg(to_addresses=["me@example.com"], received_at=at(0)),
         msg(is_sent_by_user=True, from_address="me@example.com", to_addresses=["a@b.com"], received_at=at(3))],
        [ME], [],
    )
    out = await tp.create_triage_pipeline().execute(ctx())
    acompletion.assert_not_awaited()
    assert out.data["triage_result"]["classification"] == "already_replied"
    assert params_of(session.executed[-1][0])["method"] == "heuristic"


async def test_full_single_pipeline_missing_thread_reports_error_and_skips_llm(monkeypatch, acompletion):
    use_session(monkeypatch, [])
    out = await tp.create_triage_pipeline().execute(ctx())
    assert out.errors and out.errors[0].startswith("LoadThreadStage:")
    acompletion.assert_not_awaited()


# ===================== batch stages =====================
def thread(*msgs):
    return {"thread": SimpleNamespace(id="x"), "latest": msgs[-1] if msgs else None, "messages": list(msgs)}


def batch_ctx(tids, data):
    return ctx(thread_ids=list(tids), batch_thread_data=data)


def batch_session(monkeypatch, email=ME, custom=None):
    rows = [FakeResult([email] if email else []), FakeResult([(custom,)] if custom else [])]
    session = FakeSession(rows)
    monkeypatch.setattr(tp, "get_session_factory", make_session_factory(session))
    return session


def batch_reply(items):
    return llm_response(json.dumps({"results": items}), 200, 60)


def item(i, cls, conf=0.9, why="w"):
    return {"thread_index": i, "classification": cls, "confidence": conf, "reasoning": why}


def incoming(frm, mins, **kw):
    return msg(from_address=frm, to_addresses=["me@example.com"], subject=f"s-{frm}", received_at=at(mins), **kw)


async def test_load_batch_groups_messages_per_thread_and_keeps_latest(monkeypatch):
    ta, tb = SimpleNamespace(id=uuid.uuid4()), SimpleNamespace(id=uuid.uuid4())
    ma1, ma2, mb = msg(thread_id=ta.id), msg(thread_id=ta.id), msg(thread_id=tb.id)
    use_session(monkeypatch, [ta, tb], [ma1, mb, ma2])
    out = await tp.LoadBatchThreadsStage().process(ctx(thread_ids=[str(ta.id), str(tb.id)]))
    d = out.data["batch_thread_data"]
    assert d[str(ta.id)]["messages"] == [ma1, ma2] and d[str(ta.id)]["latest"] is ma2
    assert d[str(tb.id)]["latest"] is mb


async def test_load_batch_without_thread_ids_stops_pipeline():
    out = await tp.LoadBatchThreadsStage().process(ctx())
    assert out.should_stop is True


async def test_batch_index_mapping_survives_heuristic_filtering_and_shuffled_llm_order(monkeypatch, acompletion):
    """Threads 1,2,4 are resolved by heuristics, so LLM indexes are compacted (0,1,2) and must map back to 0,3,5."""
    data = {
        "T0": thread(incoming("a@x.com", 0)),
        "T1": thread(incoming("noreply@x.com", 0)),
        "T2": thread(incoming("c@x.com", 0),
                     msg(is_sent_by_user=True, from_address="me@example.com", to_addresses=["c@x.com"], received_at=at(9))),
        "T3": thread(incoming("d@x.com", 0, cc_addresses=["cc@x.com"])),
        "T4": thread(incoming("e@x.com", 0), msg(is_draft=True, from_address="me@example.com", received_at=at(2))),
        "T5": thread(incoming("f@x.com", 0)),
    }
    batch_session(monkeypatch)
    acompletion.return_value = batch_reply([item(2, "promotions"), item(0, "reply_needed"), item(1, "junk")])
    out = await tp.BatchLLMTriageStage().process(batch_ctx(data.keys(), data))

    assert prompt_of(acompletion).split("\n") == [
        "[0] From: a@x.com | Subject: s-a@x.com | CC: no",
        "[1] From: d@x.com | Subject: s-d@x.com | CC: yes",
        "[2] From: f@x.com | Subject: s-f@x.com | CC: no",
    ]
    res = out.data["batch_triage_results"]
    assert [r["thread_id"] for r in res] == ["T0", "T1", "T2", "T3", "T4", "T5"]  # input order preserved
    assert [(r["classification"], r["method"]) for r in res] == [
        ("reply_needed", "llm"), ("info", "heuristic"), ("already_replied", "heuristic"),
        ("junk", "llm"), ("draft_in_progress", "heuristic"), ("promotions", "llm"),
    ]
    assert acompletion.await_count == 1  # one call for the whole batch
    assert out.usage.llm_calls == 1 and out.usage.input_tokens == 200


async def test_batch_missing_out_of_range_and_invalid_items_are_handled(monkeypatch, acompletion):
    data = {t: thread(incoming(f"{t}@x.com", 0)) for t in "ABCD"}
    batch_session(monkeypatch)
    acompletion.return_value = batch_reply([
        item(0, "reply_needed"),
        item(1, "made_up_category", 0.8),  # invalid id -> default
        item(7, "junk"),                   # out of range -> ignored
        item(-1, "junk"),                  # negative -> ignored
        {"classification": "junk"},        # no thread_index -> ignored
    ])                                     # indexes 2 and 3 absent
    out = await tp.BatchLLMTriageStage().process(batch_ctx("ABCD", data))
    r = {x["thread_id"]: x for x in out.data["batch_triage_results"]}
    assert r["A"]["classification"] == "reply_needed"
    assert r["B"]["classification"] == "info" and r["B"]["confidence"] == 0.8
    for t in "CD":
        assert r[t]["classification"] == "info" and r[t]["confidence"] == 0.0
        assert r[t]["reasoning"] == "Missing from LLM response" and r[t]["method"] == "llm"


async def test_batch_unparseable_llm_output_marks_every_candidate_llm_error(monkeypatch, acompletion):
    data = {t: thread(incoming(f"{t}@x.com", 0)) for t in "AB"}
    batch_session(monkeypatch)
    acompletion.return_value = llm_response("sorry, here is prose not json")
    out = await tp.BatchLLMTriageStage().process(batch_ctx("AB", data))
    res = out.data["batch_triage_results"]
    assert [(r["method"], r["classification"], r["confidence"], r["llm_metadata"]) for r in res] == [("llm_error", "info", 0.0, None)] * 2
    assert all(r["reasoning"].startswith("LLM call failed") for r in res)


async def test_batch_unknown_thread_id_becomes_error_row(monkeypatch, acompletion):
    batch_session(monkeypatch)
    out = await tp.BatchLLMTriageStage().process(batch_ctx(["ghost"], {}))
    (r,) = out.data["batch_triage_results"]
    assert (r["method"], r["classification"], r["reasoning"]) == ("error", "info", "Thread data not found")
    acompletion.assert_not_awaited()


async def test_batch_all_heuristic_makes_no_llm_call(monkeypatch, acompletion):
    batch_session(monkeypatch)
    data = {"A": thread(msg(from_address="no-reply@x.com"))}
    out = await tp.BatchLLMTriageStage().process(batch_ctx("A", data))
    acompletion.assert_not_awaited()
    assert out.data["batch_triage_results"][0]["method"] == "heuristic"


@pytest.mark.parametrize("n, expected_max_tokens", [(3, 1000), (12, 1000), (13, 1040), (25, 2000)])
async def test_batch_output_token_budget_scales_with_candidates(monkeypatch, acompletion, n, expected_max_tokens):
    data = {f"T{i}": thread(incoming(f"s{i}@x.com", 0)) for i in range(n)}
    batch_session(monkeypatch)
    acompletion.return_value = batch_reply([item(i, "info") for i in range(n)])
    await tp.BatchLLMTriageStage().process(batch_ctx(data.keys(), data))
    assert acompletion.await_args.kwargs["max_tokens"] == expected_max_tokens
    assert acompletion.await_args.kwargs["response_format"] is tp.BatchTriageResponse


async def test_batch_custom_instructions_appended_to_system_prompt(monkeypatch, acompletion):
    data = {"A": thread(incoming("a@x.com", 0))}
    batch_session(monkeypatch, custom=json.dumps({"custom_instructions": "Bosses first"}))
    acompletion.return_value = batch_reply([item(0, "info")])
    await tp.BatchLLMTriageStage().process(batch_ctx("A", data))
    assert system_of(acompletion).endswith("Additional user-specific rules:\nBosses first")


async def test_batch_mock_fallback_is_detectable_and_corrupts_all_but_first_thread(monkeypatch, acompletion, no_sleep):
    """When both models fail the mock answers: model/tokens flag it, and N-1 threads come back as 'Missing'."""
    data = {t: thread(incoming(f"{t}@x.com", 0)) for t in "ABC"}
    batch_session(monkeypatch)
    acompletion.side_effect = RuntimeError("provider down")
    out = await tp.BatchLLMTriageStage().process(batch_ctx("ABC", data))
    res = out.data["batch_triage_results"]
    assert all(r["llm_metadata"]["model"] == "mock_fallback" for r in res)
    assert all(r["llm_metadata"]["input_tokens"] == 0 for r in res)
    assert out.usage.input_tokens == 0 and out.usage.output_tokens == 0 and out.usage.llm_calls == 1
    assert res[0]["classification"] == "reply_needed" and res[0]["reasoning"] == "Mock fallback"
    assert [r["reasoning"] for r in res[1:]] == ["Missing from LLM response"] * 2
    assert acompletion.await_count == 2  # primary + fallback, then mock


@pytest.mark.xfail(
    strict=True, raises=UnboundLocalError,
    reason="BatchLLMTriageStage assigns `thread_messages` only inside `if user_email_lower:` but reads it afterwards "
           "(triage_pipeline.py:408 vs :433); a user row that cannot be found crashes the whole batch.",
)
async def test_batch_survives_when_user_email_not_found(monkeypatch, acompletion):
    data = {"A": thread(incoming("a@x.com", 0))}
    batch_session(monkeypatch, email=None)
    acompletion.return_value = batch_reply([item(0, "info")])
    out = await tp.BatchLLMTriageStage().process(batch_ctx("A", data))
    assert out.data["batch_triage_results"][0]["thread_id"] == "A"


async def test_save_batch_upserts_every_row_in_one_commit(monkeypatch):
    session = use_session(monkeypatch)
    rows = [
        {"thread_id": f"t{i}", "classification": "info", "method": "llm", "confidence": 0.5, "reasoning": None, "llm_metadata": None}
        for i in range(3)
    ]
    await tp.SaveBatchTriageResultsStage().process(ctx(batch_triage_results=rows))
    assert len(session.executed) == 3 and session.commits == 1
    assert [params_of(s)["thread_id"] for s, _ in session.executed] == ["t0", "t1", "t2"]
    assert all("ON CONFLICT (thread_id) DO UPDATE" in str(s.compile(dialect=postgresql.dialect())) for s, _ in session.executed)


async def test_save_batch_noop_when_empty_or_stopped(monkeypatch):
    session = use_session(monkeypatch)
    await tp.SaveBatchTriageResultsStage().process(ctx(batch_triage_results=[]))
    stopped = ctx(batch_triage_results=[{"thread_id": "t"}])
    stopped.should_stop = True
    await tp.SaveBatchTriageResultsStage().process(stopped)
    assert session.executed == [] and session.commits == 0
