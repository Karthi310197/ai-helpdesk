import json
import logging
import time
from typing import Any

import httpx

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import AILog

logger = logging.getLogger(__name__)


class LLMUnavailable(Exception):
    """The model could not be used (not running, timed out, or unusable output)."""


def active_model() -> str:
    return "mock-rules" if settings.llm_provider == "mock" else settings.ollama_model


def llm_enabled() -> bool:
    return settings.llm_provider in ("ollama", "mock")


def _log_call(task: str, user_input: str, output: str | None, started: float) -> None:
    """Save every model call to ai_logs. Logging must never break the app."""
    try:
        with SessionLocal() as db:
            db.add(
                AILog(
                    task=task,
                    input=user_input[:2000],  # truncated; ticket text can be sensitive
                    output=output[:2000] if output else None,
                    latency_ms=int((time.monotonic() - started) * 1000),
                    model=active_model(),
                )
            )
            db.commit()
    except Exception:
        logger.exception("Could not write ai_logs row")


def _simplify_schema(schema: Any) -> Any:
    """Keep only what Ollama's output grammar needs: types, enums, required fields."""
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for key in ("type", "enum", "required"):
        if key in schema:
            out[key] = schema[key]
    if "properties" in schema:
        out["properties"] = {
            name: _simplify_schema(sub) for name, sub in schema["properties"].items()
        }
    if "items" in schema:
        out["items"] = _simplify_schema(schema["items"])
    return out


def _call_ollama(
    *, system: str, user: str, schema: dict[str, Any], max_tokens: int
) -> dict[str, Any]:
    """Local model. The `format` field forces output that matches the JSON schema.
    One retry covers the first request after a model has been (re)loaded."""
    payload = {
        "model": settings.ollama_model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "format": _simplify_schema(schema),
        "stream": False,
        "options": {"temperature": 0, "num_predict": max_tokens},
    }
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            response = httpx.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                json=payload,
                timeout=settings.ollama_timeout_seconds,
            )
            response.raise_for_status()
            result = json.loads(response.json()["message"]["content"])
            if not isinstance(result, dict):
                raise ValueError("not a JSON object")
            return result
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(3)
    raise LLMUnavailable(f"Ollama error: {last_exc.__class__.__name__}") from last_exc


def call_llm_structured(
    *, task: str, system: str, user: str, schema: dict[str, Any], max_tokens: int = 400
) -> dict[str, Any]:
    """Ask the local model for JSON matching `schema`. Every call is logged."""
    if settings.llm_provider != "ollama":
        raise LLMUnavailable("The Ollama provider is not active")

    started = time.monotonic()
    output: str | None = None
    try:
        result = _call_ollama(system=system, user=user, schema=schema, max_tokens=max_tokens)
        output = json.dumps(result)
        return result
    except LLMUnavailable as exc:
        output = f"ERROR: {exc}"
        raise
    finally:
        _log_call(task, user, output, started)
