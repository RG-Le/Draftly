"""Draft pipeline: context formatting (truncation, persona), prompt rendering, NO_REPLY handling, upsert."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import litellm
import pytest

from src.infrastructure.llm import prompt_manager as pm_mod
from src.infrastructure.llm.prompt_manager import PromptManager, _FALLBACK_PROMPTS
from src.pipelines import draft_pipeline as dp
from src.pipelines.base import PipelineContext
from tests.conftest import FakeResult, FakeSession, llm_response, make_session_factory, msg

D = datetime(2025, 3, 4, 14, 30, tzinfo=timezone.utc)


def ctx(**data):
    return PipelineContext(correlation_id="c", user_id="u1", thread_id="t1", data=dict(data))


async def fmt(messages, profile=None, user_email="me@example.com"):
    return await dp.FormatContextStage().process(ctx(messages=messages, user_profile=profile, user_email=user_email))


# ===================== FormatContextStage =====================
async def test_context_is_chronological_and_marks_user_replies():
    out = await fmt([
        msg(from_address="alice@x.com", body_text="Can we meet?", received_at=D),
        msg(from_address="me@example.com", body_text="Sure, Tuesday?", is_sent_by_user=True, received_at=D),
    ])
    c = out.data["thread_context"]
    assert c == (
        "--- On 2025-03-04 14:30, alice@x.com wrote ---\nCan we meet?\n\n"
        "--- On 2025-03-04 14:30, [YOU replied] ---\nSure, Tuesday?"
    )


async def test_reply_target_is_last_incoming_message_not_the_users_own():
    out = await fmt([
        msg(from_address="alice@x.com"),
        msg(from_address="bob@x.com"),
        msg(from_address="me@example.com", is_sent_by_user=True),
    ])
    assert out.data["reply_to_sender"] == "bob@x.com"


async def test_reply_target_unknown_when_only_user_messages():
    out = await fmt([msg(from_address="me@example.com", is_sent_by_user=True)])
    assert out.data["reply_to_sender"] == "Unknown"


async def test_blank_body_and_missing_date_and_sender_use_placeholders():
    out = await fmt([msg(from_address=None, body_text=None, received_at=None)])
    assert out.data["thread_context"] == "--- On Unknown Date, Unknown wrote ---\n[Blank Email]"
    assert out.data["reply_to_sender"] == "Unknown"


async def test_long_thread_is_truncated_to_the_most_recent_6000_chars():
    old = "OLDEST-MARKER " + "x" * 5000
    new = "y" * 5000 + " NEWEST-MARKER"
    out = await fmt([msg(body_text=old, received_at=D), msg(body_text=new, received_at=D)])
    c = out.data["thread_context"]
    assert len(c) == 6003  # "..." prefix + last 6000 chars
    assert c.startswith("...")
    assert "NEWEST-MARKER" in c and "OLDEST-MARKER" not in c


async def test_thread_at_exact_limit_is_not_truncated():
    # header is "--- On Unknown Date, Unknown wrote ---\n" (39 chars); body sized so total == 6000
    header = "--- On Unknown Date, Unknown wrote ---\n"
    out = await fmt([msg(from_address=None, received_at=None, body_text="z" * (6000 - len(header)))])
    c = out.data["thread_context"]
    assert len(c) == 6000 and not c.startswith("...")


async def test_default_persona_when_no_profile():
    out = await fmt([msg(from_address="alice@x.com")], profile=None)
    assert out.data["persona_context"] == "No user profile available. Use a professional, concise tone.\nReply to: alice@x.com"


async def test_persona_includes_only_populated_profile_fields_in_order():
    profile = SimpleNamespace(
        preferred_tone="warm", greeting_style={"opener": "Hey"}, closing_style="Cheers",
        communication_norms={"emoji": False}, personalized_profile="Short sentences.", signature_template="-- R",
    )
    out = await fmt([msg(from_address="alice@x.com")], profile=profile)
    lines = out.data["persona_context"].split("\n")
    assert lines == [
        "Preferred tone: warm",
        'Greeting style: {"opener": "Hey"}',   # dicts are JSON-encoded
        "Closing style: Cheers",               # non-dicts are str()'d
        'Communication norms: {"emoji": false}',
        "Writing style instructions: Short sentences.",
        "Signature: -- R",
        "Reply to: alice@x.com",
    ]


async def test_persona_skips_empty_fields():
    profile = SimpleNamespace(preferred_tone=None, greeting_style=None, closing_style=None,
                              communication_norms=None, personalized_profile="", signature_template="-- R")
    out = await fmt([msg(from_address="a@x.com")], profile=profile)
    assert out.data["persona_context"] == "Signature: -- R\nReply to: a@x.com"


# ===================== Load stages =====================
async def test_load_history_returns_messages_and_user_email(monkeypatch):
    m = [msg(id="1"), msg(id="2")]
    session = FakeSession([FakeResult(m), FakeResult(["me@example.com"])])
    monkeypatch.setattr(dp, "get_session_factory", make_session_factory(session))
    out = await dp.LoadThreadHistoryStage().process(ctx())
    assert out.data["messages"] == m and out.data["user_email"] == "me@example.com"
    assert "is_draft" in str(session.executed[0][0])  # native drafts excluded at query level


async def test_load_history_empty_thread_raises(monkeypatch):
    monkeypatch.setattr(dp, "get_session_factory", make_session_factory(FakeSession([FakeResult([])])))
    with pytest.raises(ValueError, match="No messages"):
        await dp.LoadThreadHistoryStage().process(ctx())


# ===================== PromptManager fallback chain =====================
class _FakeRedis:
    def __init__(self, cached=None, fail=False):
        self.cached, self.fail, self.set_calls = cached, fail, []

    async def get(self, key):
        if self.fail:
            raise ConnectionError("redis down")
        return self.cached

    async def setex(self, key, ttl, value):
        self.set_calls.append((key, ttl, value))


def _pm(monkeypatch, redis, session):
    monkeypatch.setattr(pm_mod, "get_redis", lambda: redis)
    monkeypatch.setattr(pm_mod, "get_session_factory", make_session_factory(session))
    return PromptManager()


async def test_prompt_manager_prefers_redis_cache(monkeypatch):
    payload = {"system_prompt": "S", "user_prompt_template": "U"}
    pm = _pm(monkeypatch, _FakeRedis(cached=json.dumps(payload)), FakeSession())
    assert await pm.get_template("draft_v1") == payload


async def test_prompt_manager_uses_db_row_and_populates_cache(monkeypatch):
    row = SimpleNamespace(system_prompt="DBS", user_prompt_template="DBU")
    redis = _FakeRedis()
    pm = _pm(monkeypatch, redis, FakeSession([FakeResult([row])]))
    out = await pm.get_template("draft_v1")
    assert out == {"system_prompt": "DBS", "user_prompt_template": "DBU"}
    assert redis.set_calls[0][0] == "prompt_template:draft_v1" and redis.set_calls[0][1] == 300


async def test_prompt_manager_falls_back_to_code_when_redis_and_db_unavailable(monkeypatch):
    class BrokenSession(FakeSession):
        async def execute(self, *a, **k):
            raise ConnectionError("db down")

    pm = _pm(monkeypatch, _FakeRedis(fail=True), BrokenSession())
    assert await pm.get_template("draft_v1") == _FALLBACK_PROMPTS["draft_v1"]


async def test_prompt_manager_unknown_template_without_fallback_raises(monkeypatch):
    pm = _pm(monkeypatch, _FakeRedis(), FakeSession([FakeResult([])]))
    with pytest.raises(ValueError, match="no fallback"):
        await pm.get_template("does_not_exist")


# ===================== LLMDraftGenerationStage =====================
@pytest.fixture
def draft_stage(monkeypatch):
    """LLMDraftGenerationStage with the prompt manager pinned to the in-code draft_v2 template."""
    acompletion = AsyncMock()
    monkeypatch.setattr(litellm, "acompletion", acompletion)
    monkeypatch.setattr(litellm.cost_calculator, "completion_cost", lambda **kw: 0.002)
    stage = dp.LLMDraftGenerationStage.__new__(dp.LLMDraftGenerationStage)
    from src.infrastructure.llm.llm_service import LLMService
    stage.llm_service = LLMService()
    stage.prompt_manager = SimpleNamespace(get_template=AsyncMock(return_value=_FALLBACK_PROMPTS["draft_v2"]))
    return stage, acompletion


def _draft_ctx():
    return ctx(thread_context="--- ctx ---", persona_context="Preferred tone: warm",
               reply_to_sender="alice@x.com", user_email="me@example.com")


async def test_draft_prompt_is_rendered_with_sender_user_and_persona(draft_stage):
    stage, acompletion = draft_stage
    acompletion.return_value = llm_response("Hi Alice,\n\nTuesday works.", 400, 40)
    out = await stage.process(_draft_ctx())
    user_prompt = acompletion.await_args.kwargs["messages"][1]["content"]
    assert "You are writing on behalf of: me@example.com" in user_prompt
    assert "--- ctx ---" in user_prompt and "Preferred tone: warm" in user_prompt
    assert "Draft a reply FROM me@example.com TO alice@x.com." in user_prompt
    assert "[NO_REPLY_NEEDED]" in acompletion.await_args.kwargs["messages"][0]["content"]
    assert out.data["draft_content"] == "Hi Alice,\n\nTuesday works."
    assert out.data["llm_metadata"]["input_tokens"] == 400
    assert out.usage.llm_calls == 1 and out.should_stop is False


async def test_draft_stage_requests_the_v2_prompt_and_it_forbids_placeholders(draft_stage):
    stage, acompletion = draft_stage
    acompletion.return_value = llm_response("Hi Alice,\n\nThanks.", 400, 40)
    await stage.process(_draft_ctx())
    stage.prompt_manager.get_template.assert_awaited_once_with("draft_v2")
    system = acompletion.await_args.kwargs["messages"][0]["content"]
    assert "Never use bracket placeholders" in system and "insert time" in system  # named only to forbid it
    assert "Never commit the user to a decision" in system and "earlier replies" in system


def test_draft_v2_code_fallback_matches_migration_020():
    """The code fallback must stay identical to the text seeded by gateway migration 020."""
    import re
    from pathlib import Path
    mig = next(Path(__file__).resolve().parents[2].glob("gateway/src/infrastructure/database/migrations/020_*.ts")).read_text(encoding="utf-8")
    sysp = re.search(r"system_prompt: `(.*?)`,\n", mig, re.S).group(1)
    usr = re.search(r"user_prompt_template: `(.*?)`,\n", mig, re.S).group(1)
    assert _FALLBACK_PROMPTS["draft_v2"] == {"system_prompt": sysp, "user_prompt_template": usr}


async def test_no_reply_needed_marker_stops_pipeline_and_discards_content(draft_stage):
    stage, acompletion = draft_stage
    acompletion.return_value = llm_response("[NO_REPLY_NEEDED]")
    out = await stage.process(_draft_ctx())
    assert out.should_stop is True and out.data["no_reply_needed"] is True
    assert out.data["draft_content"] is None
    assert out.usage.llm_calls == 1  # the call was still billed


# ===================== SaveDraftStage =====================
def _save_ctx():
    return ctx(draft_content="Hello", llm_metadata={"model": "m"})


async def test_save_draft_requires_content():
    with pytest.raises(ValueError, match="no content"):
        await dp.SaveDraftStage().process(ctx())


async def test_save_draft_creates_new_draft_with_version_1_and_unique_key(monkeypatch):
    session = FakeSession([FakeResult([])])
    monkeypatch.setattr(dp, "get_session_factory", make_session_factory(session))
    out = await dp.SaveDraftStage().process(_save_ctx())
    (draft,) = session.added
    assert (draft.status, draft.version, draft.generated_content, draft.current_content) == ("generated", 1, "Hello", "Hello")
    assert draft.thread_id == "t1" and draft.user_id == "u1" and draft.generation_metadata == {"model": "m"}
    assert draft.idempotency_key.startswith("ai_gen_t1_") and session.commits == 1
    assert "draft_id" in out.data


async def test_save_draft_updates_existing_in_place_and_resets_status(monkeypatch):
    existing = SimpleNamespace(id="d1", generated_content="old", current_content="user edit", status="approved",
                               generation_metadata=None)
    session = FakeSession([FakeResult([existing])])
    monkeypatch.setattr(dp, "get_session_factory", make_session_factory(session))
    out = await dp.SaveDraftStage().process(_save_ctx())
    assert session.added == []  # no duplicate row
    assert (existing.generated_content, existing.current_content, existing.status) == ("Hello", "Hello", "generated")
    assert out.data["draft_id"] == "d1" and session.commits == 1
