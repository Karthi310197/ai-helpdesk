import math

import httpx
import pytest

from app.core.config import settings
from app.services import embedding_service
from app.services.embedding_service import EMBEDDING_DIM, EmbeddingUnavailable, embed_texts


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(embedding_service.time, "sleep", lambda seconds: None)


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b))


def test_mock_embedding_shape_and_norm():
    [vector] = embed_texts(["VPN will not connect"])
    assert len(vector) == EMBEDDING_DIM
    assert math.isclose(sum(v * v for v in vector), 1.0, rel_tol=1e-6)


def test_mock_embedding_is_deterministic():
    assert embed_texts(["printer jam"]) == embed_texts(["printer jam"])


def test_similar_text_scores_higher():
    a, b, c = embed_texts(["vpn will not connect", "vpn connection timed out", "pizza for lunch"])
    assert cosine(a, b) > cosine(a, c)


def test_text_with_only_stopwords_gives_zero_vector():
    [vector] = embed_texts(["the and of"])
    assert not any(vector)


def test_empty_input_returns_empty_list():
    assert embed_texts([]) == []


def test_provider_off_raises(monkeypatch):
    monkeypatch.setattr(settings, "embedding_provider", "off")
    with pytest.raises(EmbeddingUnavailable):
        embed_texts(["hello"])


def test_ollama_parses_response(monkeypatch):
    monkeypatch.setattr(settings, "embedding_provider", "ollama")
    vector = [0.1] * EMBEDDING_DIM
    monkeypatch.setattr(
        embedding_service.httpx, "post", lambda *a, **k: FakeResponse({"embeddings": [vector]})
    )
    assert embed_texts(["hello"]) == [vector]


def test_ollama_wrong_dimension_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "embedding_provider", "ollama")
    monkeypatch.setattr(
        embedding_service.httpx, "post", lambda *a, **k: FakeResponse({"embeddings": [[0.1, 0.2]]})
    )
    with pytest.raises(EmbeddingUnavailable):
        embed_texts(["hello"])


def test_ollama_connection_error_is_handled(monkeypatch):
    monkeypatch.setattr(settings, "embedding_provider", "ollama")

    def boom(*args, **kwargs):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(embedding_service.httpx, "post", boom)
    with pytest.raises(EmbeddingUnavailable):
        embed_texts(["hello"])
