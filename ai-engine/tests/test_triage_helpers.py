"""Pure helpers in triage_pipeline: no-reply heuristic, prompt builders, category config, custom-instruction loader."""

import json

import pytest

from src.pipelines import triage_pipeline as tp
from tests.conftest import FakeResult, FakeSession, make_session_factory


# ── _is_noreply ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("addr", [
    "no-reply@github.com",
    "NoReply@Example.com",
    "Google <noreply@accounts.google.com>",
    "do-not-reply@bank.com",
    "NO-REPLY@UPPER.COM",
    "newsletter+no-reply@x.io",
])
def test_is_noreply_detects_common_automated_senders(addr):
    assert tp._is_noreply(addr) is True


@pytest.mark.parametrize("addr", ["alice@example.com", "reply@example.com", "support@acme.com", "", None])
def test_is_noreply_leaves_human_and_empty_senders_alone(addr):
    assert tp._is_noreply(addr) is False


@pytest.mark.xfail(
    strict=True,
    reason="Heuristic misses the very common 'donotreply@' spelling (only 'do-not-reply' is matched), "
           "so those emails go to the LLM instead of the free no-reply shortcut (triage_pipeline.py:61-63).",
)
def test_is_noreply_detects_donotreply_without_hyphens():
    assert tp._is_noreply("donotreply@service.com") is True


# ── category config ──────────────────────────────────────────────────────────
def test_categories_config_is_internally_consistent():
    cfg = tp._load_categories()
    ids = [c["id"] for c in cfg["categories"]]
    assert len(ids) == len(set(ids))
    assert cfg["default_fallback"] in ids
    assert {"reply_needed", "already_replied", "draft_in_progress", "promotions", "info", "junk"} <= set(ids)
    assert all(c["description"] for c in cfg["categories"])


def test_single_system_prompt_lists_every_category_and_default():
    cfg = tp._load_categories()
    prompt = tp._build_system_prompt(cfg)
    for c in cfg["categories"]:
        assert f"- {c['id']}: {c['description']}" in prompt
    assert "Valid category IDs: " + ", ".join(c["id"] for c in cfg["categories"]) in prompt
    assert f"default to '{cfg['default_fallback']}'" in prompt
    assert '"classification"' in prompt


def test_batch_system_prompt_demands_same_order_and_thread_index():
    cfg = tp._load_categories()
    prompt = tp._build_batch_system_prompt(cfg)
    assert "SAME ORDER" in prompt and "thread_index" in prompt and "'results' array" in prompt
    for c in cfg["categories"]:
        assert c["id"] in prompt


# ── custom instructions loader ───────────────────────────────────────────────
async def _load(monkeypatch, rows):
    session = FakeSession([FakeResult(rows)])
    monkeypatch.setattr(tp, "get_session_factory", make_session_factory(session))
    out = await tp._load_user_custom_instructions("u1")
    return out, session


async def test_custom_instructions_from_json_string(monkeypatch):
    out, session = await _load(monkeypatch, [(json.dumps({"custom_instructions": "Treat invoices as info"}),)])
    assert out == "Treat invoices as info"
    stmt, params = session.executed[0]
    assert "user_preferences" in str(stmt) and params == {"uid": "u1"}


async def test_custom_instructions_from_jsonb_dict(monkeypatch):
    out, _ = await _load(monkeypatch, [({"custom_instructions": "VIP: boss@x.com"},)])
    assert out == "VIP: boss@x.com"


async def test_custom_instructions_none_when_no_row_empty_or_malformed(monkeypatch):
    assert (await _load(monkeypatch, []))[0] is None
    assert (await _load(monkeypatch, [(None,)]))[0] is None
    assert (await _load(monkeypatch, [("{not json",)]))[0] is None
    assert (await _load(monkeypatch, [(json.dumps({"other": 1}),)]))[0] is None


# ── response schemas ─────────────────────────────────────────────────────────
def test_batch_response_schema_roundtrip():
    r = tp.BatchTriageResponse(results=[tp.BatchTriageItem(thread_index=2, classification="junk", confidence=0.7, reasoning="x")])
    assert json.loads(r.model_dump_json())["results"][0]["thread_index"] == 2
