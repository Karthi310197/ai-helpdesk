import math
import re
import time
import zlib

import httpx

from app.core.config import settings
from app.models.knowledge_article import EMBEDDING_DIM


class EmbeddingUnavailable(Exception):
    """Embeddings could not be produced (provider off, model down, or bad output)."""


_STOPWORDS = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "of",
    "to",
    "in",
    "on",
    "at",
    "for",
    "from",
    "with",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "it",
    "its",
    "this",
    "that",
    "these",
    "those",
    "i",
    "me",
    "my",
    "we",
    "our",
    "you",
    "your",
    "can",
    "cannot",
    "not",
    "no",
    "will",
    "would",
    "do",
    "does",
    "did",
    "how",
    "what",
    "why",
    "when",
    "where",
    "which",
    "who",
    "please",
    "need",
    "want",
    "get",
    "got",
    "has",
    "have",
    "had",
    "am",
    "as",
    "by",
    "but",
    "if",
    "so",
    "than",
    "then",
    "too",
    "very",
    "just",
}


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower().replace("-", ""))
    tokens = []
    for word in words:
        if len(word) < 2 or word in _STOPWORDS:
            continue
        if len(word) > 3 and word.endswith("s"):
            word = word[:-1]  # crude plural handling: "times" -> "time"
        tokens.append(word)
    return tokens


def _mock_embed(text: str) -> list[float]:
    """Keyword hashing: a baseline that needs no model. Shared words -> similar vectors."""
    vector = [0.0] * EMBEDDING_DIM
    for token in _tokens(text):
        digest = zlib.crc32(token.encode("utf-8"))  # stable, unlike Python's hash()
        vector[digest % EMBEDDING_DIM] += 1.0 if (digest >> 16) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vector))
    return [v / norm for v in vector] if norm else vector


def _ollama_embed(texts: list[str], kind: str) -> list[list[float]]:
    # nomic-embed-text works best with a task prefix
    prefix = "search_query: " if kind == "query" else "search_document: "
    payload = {"model": settings.embedding_model, "input": [prefix + t for t in texts]}
    last_exc: Exception | None = None
    vectors = None
    for attempt in range(2):  # one retry covers the first call after a model loads
        try:
            response = httpx.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/embed",
                json=payload,
                timeout=settings.ollama_timeout_seconds,
            )
            response.raise_for_status()
            vectors = response.json()["embeddings"]
            break
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(2)
    if vectors is None:
        raise EmbeddingUnavailable(
            f"Ollama embedding error: {last_exc.__class__.__name__}"
        ) from last_exc
    if (
        not isinstance(vectors, list)
        or len(vectors) != len(texts)
        or any(not isinstance(v, list) or len(v) != EMBEDDING_DIM for v in vectors)
    ):
        raise EmbeddingUnavailable(f"Expected {EMBEDDING_DIM}-dimension vectors")
    return vectors


def embed_texts(texts: list[str], kind: str = "document") -> list[list[float]]:
    """kind is "document" (articles) or "query" (what the user typed)."""
    if not texts:
        return []
    if settings.embedding_provider == "mock":
        return [_mock_embed(t) for t in texts]
    if settings.embedding_provider == "ollama":
        return _ollama_embed(texts, kind)
    raise EmbeddingUnavailable("Embeddings are turned off")
