"""Instrumentation patches for the triage eval (applied inside the bench process only).

Nothing in ai-engine/ is edited. We monkey-patch three things on LLMService:

* ``_execute_with_fallback`` : marks the start of one logical generate() so the first
  ``_call_model`` attempt is tagged "primary" and the second "fallback".
* ``_call_model``            : records every provider attempt (model, role, latency, tokens,
  recorded cost, error, raw response text), enforces the ``--max-llm-calls`` guard and
  optionally retries 429s with exponential backoff (each attempt is its own record).
* ``_mock_fallback``         : raises MockFallbackTriggered instead of returning canned JSON, and
  counts the event. (Real pipeline would silently turn this into a fake "reply_needed".)

It can also patch ``triage_pipeline._is_noreply`` to always return False (naive_single arm).
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import time
from typing import Any

# Which logical unit (thread or batch chunk) the current task is working on.
CURRENT_UNIT: contextvars.ContextVar[str | None] = contextvars.ContextVar("bench_unit", default=None)
# Attempt counter for the current LLMService._execute_with_fallback invocation.
_ATTEMPT: contextvars.ContextVar[list | None] = contextvars.ContextVar("bench_attempt", default=None)

RESPONSE_TEXT_LIMIT = 30000


class MockFallbackTriggered(Exception):
    """Raised instead of the app's silent mock answer. Threads that hit it are invalid."""


class BudgetExceeded(BaseException):
    """--max-llm-calls reached. BaseException so Pipeline/LLMService `except Exception` can't swallow it."""


class Recorder:
    def __init__(self, max_calls: int, retries_429: int = 3, backoff_base_s: float = 2.0,
                 initial_calls: int = 0):
        self.max_calls = max_calls
        self.retries_429 = retries_429
        self.backoff_base_s = backoff_base_s
        self.total_calls = initial_calls     # provider attempts, cumulative incl. earlier runs on resume
        self.session_calls = 0
        self.mock_events = 0
        self.calls: list[dict] = []          # drained by the runner (appended to calls.jsonl)
        self.mock_log: list[dict] = []

    def drain(self) -> list[dict]:
        out, self.calls = self.calls, []
        return out


REC: Recorder | None = None
_ORIG: dict[str, Any] = {}
_INSTALLED = False


def _is_429(exc: BaseException) -> bool:
    s = f"{type(exc).__name__} {exc}".lower()
    return "429" in s or "ratelimit" in s or "rate limit" in s or "rate_limit" in s


def quiet_logging() -> None:
    """Silence structlog INFO/DEBUG and litellm's provider-list banner (output-only; no behaviour change)."""
    import structlog
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.WARNING))
    import litellm
    litellm.suppress_debug_info = True
    logging.getLogger("LiteLLM").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def install(recorder: Recorder) -> None:
    """Patch LLMService. Idempotent per process; just swaps the recorder if called again."""
    global REC, _INSTALLED
    REC = recorder
    if _INSTALLED:
        return
    from src.infrastructure.llm.llm_service import LLMService

    _ORIG["_call_model"] = LLMService._call_model
    _ORIG["_execute_with_fallback"] = LLMService._execute_with_fallback
    _ORIG["_mock_fallback"] = LLMService._mock_fallback

    async def execute_with_fallback(self, messages, response_format=None, max_tokens=1000):
        _ATTEMPT.set([0])
        return await _ORIG["_execute_with_fallback"](self, messages, response_format=response_format,
                                                     max_tokens=max_tokens)

    async def call_model(self, model, kwargs):
        rec = REC
        counter = _ATTEMPT.get()
        if counter is None:          # direct _call_model use outside generate(); treat as primary
            counter = [0]
        role = "primary" if counter[0] == 0 else "fallback"
        counter[0] += 1
        retry = 0
        while True:
            if rec.total_calls >= rec.max_calls:
                raise BudgetExceeded(f"--max-llm-calls {rec.max_calls} reached")
            rec.total_calls += 1
            rec.session_calls += 1
            t0 = time.perf_counter()
            entry = {"ts": time.time(), "unit": CURRENT_UNIT.get(), "model": model, "role": role,
                     "retry": retry, "max_tokens": kwargs.get("max_tokens")}
            try:
                content, metrics = await _ORIG["_call_model"](self, model, kwargs)
            except BaseException as e:      # noqa: BLE001 - we re-raise everything
                entry.update(latency_ms=round((time.perf_counter() - t0) * 1000, 1), ok=False,
                             input_tokens=0, output_tokens=0, recorded_cost=0.0,
                             error=f"{type(e).__name__}: {str(e)[:300]}")
                rec.calls.append(entry)
                if isinstance(e, Exception) and _is_429(e) and retry < rec.retries_429:
                    await asyncio.sleep(rec.backoff_base_s * (2 ** retry))
                    retry += 1
                    continue
                raise
            entry.update(latency_ms=round((time.perf_counter() - t0) * 1000, 1), ok=True,
                         input_tokens=int(metrics.get("input_tokens") or 0),
                         output_tokens=int(metrics.get("output_tokens") or 0),
                         recorded_cost=float(metrics.get("cost") or 0.0), error=None,
                         response_text=(content or "")[:RESPONSE_TEXT_LIMIT])
            rec.calls.append(entry)
            return content, metrics

    async def mock_fallback(self, response_format):
        rec = REC
        rec.mock_events += 1
        info = {"ts": time.time(), "unit": CURRENT_UNIT.get(),
                "response_format": getattr(response_format, "__name__", None)}
        rec.mock_log.append(info)
        rec.calls.append({"ts": info["ts"], "unit": info["unit"], "model": "mock_fallback", "role": "mock",
                          "retry": 0, "ok": False, "latency_ms": 0, "input_tokens": 0, "output_tokens": 0,
                          "recorded_cost": 0.0, "error": "MockFallbackTriggered", "max_tokens": None})
        raise MockFallbackTriggered(
            f"primary={self.primary_model} and fallback={self.fallback_model} both failed; "
            "app would have returned canned mock output")

    LLMService._execute_with_fallback = execute_with_fallback
    LLMService._call_model = call_model
    LLMService._mock_fallback = mock_fallback
    _INSTALLED = True


def patch_noreply_off() -> None:
    """naive_single arm: disable the no-reply heuristic inside LLMTriageStage (module global lookup)."""
    import src.pipelines.triage_pipeline as tp
    if "_is_noreply" not in _ORIG:
        _ORIG["_is_noreply"] = tp._is_noreply
    tp._is_noreply = lambda from_address: False


def restore_noreply() -> None:
    import src.pipelines.triage_pipeline as tp
    if "_is_noreply" in _ORIG:
        tp._is_noreply = _ORIG["_is_noreply"]
