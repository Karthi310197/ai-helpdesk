import httpx
import pytest

from app.core.config import settings
from app.services import llm_client
from app.services.llm_client import LLMUnavailable, call_llm_structured


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


@pytest.fixture(autouse=True)
def ollama_mode(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "ollama")
    # Don't write to ai_logs during these tests
    monkeypatch.setattr(llm_client, "_log_call", lambda *args, **kwargs: None)


def call():
    return call_llm_structured(task="triage", system="s", user="u", schema={"type": "object"})


def test_returns_parsed_json(monkeypatch):
    monkeypatch.setattr(
        llm_client.httpx,
        "post",
        lambda *a, **k: FakeResponse({"message": {"content": '{"category": "network"}'}}),
    )
    assert call() == {"category": "network"}


def test_bad_json_is_handled(monkeypatch):
    monkeypatch.setattr(
        llm_client.httpx,
        "post",
        lambda *a, **k: FakeResponse({"message": {"content": "not json"}}),
    )
    with pytest.raises(LLMUnavailable):
        call()


def test_connection_error_is_handled(monkeypatch):
    def boom(*args, **kwargs):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(llm_client.httpx, "post", boom)
    with pytest.raises(LLMUnavailable):
        call()


def test_non_object_is_rejected(monkeypatch):
    monkeypatch.setattr(
        llm_client.httpx,
        "post",
        lambda *a, **k: FakeResponse({"message": {"content": "[1, 2, 3]"}}),
    )
    with pytest.raises(LLMUnavailable):
        call()


def test_other_providers_never_reach_ollama(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "off")
    monkeypatch.setattr(llm_client.time, "sleep", lambda seconds: None)
    with pytest.raises(LLMUnavailable):
        call()
        
def test_simplify_schema_drops_unsupported_keywords():
    schema = {
        "type": "object",
        "title": "TriageResult",
        "required": ["confidence"],
        "properties": {
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "summary": {"type": "string", "minLength": 1, "maxLength": 500},
        },
    }
    simplified = llm_client._simplify_schema(schema)
    assert simplified == {
        "type": "object",
        "required": ["confidence"],
        "properties": {
            "confidence": {"type": "number"},
            "summary": {"type": "string"},
        },
    }