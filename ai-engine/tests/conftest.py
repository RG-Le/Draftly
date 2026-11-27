"""Shared fixtures. Unit tests run fully offline: no network, no real DB, no real LLM."""

import os
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

_ENGINE_ROOT = Path(__file__).resolve().parent.parent
if str(_ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_ENGINE_ROOT))

# Settings requires DB_PASSWORD; never used by unit tests (the DB layer is patched).
os.environ.setdefault("DB_PASSWORD", "unit-test-not-a-real-password")


# ── Fake SQLAlchemy session machinery ─────────────────────────────────────────
class FakeResult:
    """Mimics the subset of sqlalchemy Result used by the pipelines."""

    def __init__(self, rows):
        self._rows = list(rows)

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None

    def scalars(self):
        return self

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None


class FakeSession:
    """Scripted session: each execute() pops the next prepared FakeResult and records the statement."""

    def __init__(self, results=None):
        self._results = list(results or [])
        self.executed = []
        self.added = []
        self.commits = 0

    async def execute(self, stmt, params=None):
        self.executed.append((stmt, params))
        if self._results:
            return self._results.pop(0)
        return FakeResult([])

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.commits += 1

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def make_session_factory(*sessions):
    """Return a callable usable as get_session_factory(): each factory() call yields the next session."""
    queue = list(sessions)
    handed_out = []

    def factory():
        session = queue.pop(0) if len(queue) > 1 else queue[0]
        handed_out.append(session)
        return session

    factory.handed_out = handed_out
    return lambda: factory


def msg(**kw):
    """Fake EmailMessage row (attribute bag with the columns the pipelines read)."""
    base = dict(
        id="m", thread_id="t", from_address="alice@example.com", to_addresses=["me@example.com"],
        cc_addresses=None, subject="Hello", body_text="BODY", raw_headers=None, received_at=None,
        is_sent_by_user=False, is_draft=False,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def llm_response(content, prompt_tokens=10, completion_tokens=5, usage=True):
    """Fake litellm completion response object."""
    message = SimpleNamespace(content=content)
    resp = SimpleNamespace(choices=[SimpleNamespace(message=message)])
    resp.usage = SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens) if usage else None
    return resp


@pytest.fixture(autouse=True)
def _offline_settings(monkeypatch):
    """LLMService reads settings in __init__; hand it fixed values so no .env / env state matters."""
    from src.infrastructure.llm import llm_service

    fake = SimpleNamespace(
        llm_primary_model="test/primary", llm_fallback_model="test/fallback",
        gemini_api_key=None, openrouter_api_key=None, openai_api_key=None, openai_base_url=None,
        llm_timeout_seconds=30.0,
    )
    monkeypatch.setattr(llm_service, "get_settings", lambda: fake)
    return fake


@pytest.fixture
def no_sleep(monkeypatch):
    """Replace asyncio.sleep inside llm_service (mock fallback sleeps 2s) and record the delays."""
    from src.infrastructure.llm import llm_service

    delays = []

    async def fake_sleep(d, *a, **k):
        delays.append(d)

    fake_asyncio = types.SimpleNamespace(sleep=fake_sleep)
    monkeypatch.setattr(llm_service, "asyncio", fake_asyncio)
    return delays
