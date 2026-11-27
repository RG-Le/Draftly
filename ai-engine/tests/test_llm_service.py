"""LLMService: primary -> fallback -> mock chain, with litellm.acompletion patched (no network)."""

import json
from unittest.mock import AsyncMock

import litellm
import pytest

from src.infrastructure.llm.llm_service import LLMService
from src.pipelines.triage_pipeline import BatchTriageResponse, TriageResponse
from tests.conftest import llm_response


class SoftTimeLimitExceeded(Exception):
    """Same class name as celery's; LLMService matches on type(e).__name__."""


@pytest.fixture
def acompletion(monkeypatch):
    mock = AsyncMock()
    monkeypatch.setattr(litellm, "acompletion", mock)
    # completion_cost on a fake response object raises for unknown models; make it deterministic
    monkeypatch.setattr(litellm.cost_calculator, "completion_cost", lambda **kw: 0.00042)
    return mock


def _models_called(mock):
    return [c.kwargs["model"] for c in mock.await_args_list]


async def test_primary_success_uses_only_primary_and_reports_metrics(acompletion):
    acompletion.return_value = llm_response("hi", 120, 30)
    content, m = await LLMService().generate("sys", "user")
    assert content == "hi"
    assert _models_called(acompletion) == ["test/primary"]
    assert m == {"model": "test/primary", "input_tokens": 120, "output_tokens": 30, "cost": 0.00042}


async def test_generate_sends_system_then_user_message_with_low_temperature(acompletion):
    acompletion.return_value = llm_response("ok")
    await LLMService().generate("SYSTEM", "USER")
    kw = acompletion.await_args.kwargs
    assert kw["messages"] == [{"role": "system", "content": "SYSTEM"}, {"role": "user", "content": "USER"}]
    assert kw["temperature"] == 0.2
    assert "response_format" not in kw


async def test_structured_forwards_response_format_and_max_tokens(acompletion):
    acompletion.return_value = llm_response("{}")
    await LLMService().generate_structured("s", "u", TriageResponse, max_tokens=777)
    kw = acompletion.await_args.kwargs
    assert kw["response_format"] is TriageResponse
    assert kw["max_tokens"] == 777


async def test_every_call_carries_the_configured_timeout(acompletion, _offline_settings):
    acompletion.return_value = llm_response("ok")
    await LLMService().generate("s", "u")
    assert acompletion.await_args.kwargs["timeout"] == 30.0  # default (settings.llm_timeout_seconds)
    _offline_settings.llm_timeout_seconds = 7.5
    await LLMService().generate("s", "u")
    assert acompletion.await_args.kwargs["timeout"] == 7.5


async def test_hung_primary_times_out_and_fails_over_to_fallback_with_timeout(acompletion):
    acompletion.side_effect = [litellm.Timeout("hung", model="test/primary", llm_provider="test"), llm_response("rescued", 5, 2)]
    content, m = await LLMService().generate("s", "u")
    assert content == "rescued" and m["model"] == "test/fallback"
    assert [c.kwargs["timeout"] for c in acompletion.await_args_list] == [30.0, 30.0]


async def test_primary_failure_falls_back_in_order_and_reports_fallback_model(acompletion):
    acompletion.side_effect = [RuntimeError("404 model discontinued"), llm_response("from fallback", 7, 3)]
    content, m = await LLMService().generate("s", "u")
    assert content == "from fallback"
    assert _models_called(acompletion) == ["test/primary", "test/fallback"]  # exact order, one call each
    assert m["model"] == "test/fallback"
    assert m["model"] != "mock_fallback"


async def test_fallback_receives_identical_request_payload(acompletion):
    acompletion.side_effect = [RuntimeError("x"), llm_response("ok")]
    await LLMService().generate_structured("s", "u", TriageResponse, max_tokens=321)
    first, second = (c.kwargs for c in acompletion.await_args_list)
    assert {k: v for k, v in first.items() if k != "model"} == {k: v for k, v in second.items() if k != "model"}


async def test_both_models_fail_returns_mock_marker_with_zero_tokens(acompletion, no_sleep):
    acompletion.side_effect = RuntimeError("down")
    content, m = await LLMService().generate("s", "u")
    assert _models_called(acompletion) == ["test/primary", "test/fallback"]
    # Fields a benchmark harness can use to detect that the mock answered
    assert m["model"] == "mock_fallback"
    assert m["input_tokens"] == 0 and m["output_tokens"] == 0 and m["cost"] == 0.0
    assert content.startswith("⚠️ LLM API Error")
    assert no_sleep == [2]  # simulated latency, patched out


async def test_mock_for_single_triage_is_valid_but_fabricated_reply_needed(acompletion, no_sleep):
    acompletion.side_effect = RuntimeError("down")
    content, m = await LLMService().generate_structured("s", "u", TriageResponse)
    parsed = TriageResponse(**json.loads(content))  # satisfies the downstream schema
    assert parsed.classification == "reply_needed" and parsed.confidence == 0.9
    assert m["model"] == "mock_fallback"


async def test_mock_for_batch_only_answers_index_zero(acompletion, no_sleep):
    """Documents why mock output corrupts batches: N threads, exactly one result entry."""
    acompletion.side_effect = RuntimeError("down")
    content, _ = await LLMService().generate_structured("s", "u", BatchTriageResponse)
    parsed = BatchTriageResponse(**json.loads(content))
    assert [r.thread_index for r in parsed.results] == [0]


async def test_mock_for_unknown_schema_is_empty_object(acompletion, no_sleep):
    from pydantic import BaseModel

    class Other(BaseModel):
        x: int = 0

    acompletion.side_effect = RuntimeError("down")
    content, _ = await LLMService().generate_structured("s", "u", Other)
    assert json.loads(content) == {}


async def test_soft_time_limit_from_primary_is_reraised_without_fallback(acompletion, no_sleep):
    acompletion.side_effect = SoftTimeLimitExceeded()
    with pytest.raises(SoftTimeLimitExceeded):
        await LLMService().generate("s", "u")
    assert _models_called(acompletion) == ["test/primary"]  # no fallback call, no mock
    assert no_sleep == []


async def test_soft_time_limit_from_fallback_is_reraised_not_mocked(acompletion, no_sleep):
    acompletion.side_effect = [RuntimeError("primary down"), SoftTimeLimitExceeded()]
    with pytest.raises(SoftTimeLimitExceeded):
        await LLMService().generate("s", "u")
    assert _models_called(acompletion) == ["test/primary", "test/fallback"]
    assert no_sleep == []


async def test_missing_usage_block_yields_zero_tokens(acompletion):
    acompletion.return_value = llm_response("x", usage=False)
    _, m = await LLMService().generate("s", "u")
    assert m["input_tokens"] == 0 and m["output_tokens"] == 0


async def test_cost_calculation_error_is_swallowed_as_zero(acompletion, monkeypatch):
    def boom(**kw):
        raise ValueError("model not in cost map")

    monkeypatch.setattr(litellm.cost_calculator, "completion_cost", boom)
    acompletion.return_value = llm_response("x", 100, 100)
    _, m = await LLMService().generate("s", "u")
    assert m["cost"] == 0.0 and m["input_tokens"] == 100  # real tokens kept, $ silently zero


async def test_models_come_from_settings(acompletion, _offline_settings):
    _offline_settings.llm_primary_model = "p/x"
    _offline_settings.llm_fallback_model = "f/y"
    acompletion.side_effect = [RuntimeError("x"), llm_response("ok")]
    await LLMService().generate("s", "u")
    assert _models_called(acompletion) == ["p/x", "f/y"]
