"""Isolated OpenAI API client & live model registry.

- OpenAI is the ONLY approved AI provider for this project.
- Model IDs are centralized in env vars and validated against GET /v1/models before use.
- Zero hardcoded obsolete model IDs.
- All extraction calls pass ZERO tools.
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from typing import Any, TypeVar

from openai import APITimeoutError, OpenAI, RateLimitError
from pydantic import BaseModel

from backend.app.config import get_settings

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class ModelSelection:
    """Resolved live OpenAI model IDs for each task role."""

    extract: str
    vision: str
    verify: str
    copilot: str
    analyst: str
    available_count: int


_cached_selection: ModelSelection | None = None
_client: OpenAI | None = None


def get_openai_client() -> OpenAI:
    """Return configured OpenAI client using OPENAI_API_KEY from .env."""
    global _client
    if _client is None:
        settings = get_settings()
        _client = OpenAI(
            api_key=settings.openai_api_key.get_secret_value(),
            timeout=settings.openai_timeout_seconds,
            max_retries=settings.openai_max_retries,
        )
    return _client


def _is_text_chat_candidate(model_id: str) -> bool:
    """Filter out non-chat/audio/image-gen/embedding/moderation models."""
    ml = model_id.lower()
    excluded = (
        "embedding", "whisper", "tts", "dall-e", "gpt-image", "moderation",
        "realtime", "audio", "transcribe", "search", "codex", "babbage", "davinci",
        "sora", "live", "omni", "cyber", "healthcare",
    )
    if any(tok in ml for tok in excluded):
        return False
    return ml.startswith(("gpt-", "o1", "o3", "o4"))


def _pick_best(candidates: list[str], preferred_tokens: tuple[str, ...], fallback: list[str]) -> str:
    """Pick the highest-priority live model matching preferred tokens."""
    for token in preferred_tokens:
        matches = sorted([m for m in candidates if token in m.lower()], reverse=True)
        # Prefer base alias (without date snapshot) if present
        base_matches = [m for m in matches if not any(ch.isdigit() for ch in m.split("-")[-1][:4]) or len(m.split("-")[-1]) <= 4]
        if base_matches:
            return base_matches[0]
        if matches:
            return matches[0]
    return fallback[0]


def resolve_models(*, force_refresh: bool = False) -> ModelSelection:
    """Validate env-configured model IDs or pick best available live OpenAI tiers."""
    global _cached_selection
    if _cached_selection is not None and not force_refresh:
        return _cached_selection

    settings = get_settings()
    client = get_openai_client()
    raw_ids = sorted(m.id for m in client.models.list().data)
    chat_candidates = [m for m in raw_ids if _is_text_chat_candidate(m)]
    if not chat_candidates:
        raise RuntimeError("No compatible OpenAI chat/vision models returned by /v1/models.")

    def _validate_or_pick(env_val: str | None, prefs: tuple[str, ...]) -> str:
        if env_val:
            if env_val not in raw_ids:
                raise RuntimeError(
                    f"Configured OpenAI model {env_val!r} is not available in your account's /v1/models list."
                )
            return env_val
        return _pick_best(chat_candidates, prefs, chat_candidates)

    extract_m = _validate_or_pick(settings.openai_model_extract, ("gpt-5.4-mini", "gpt-6-luna", "gpt-4.1", "gpt-4o"))
    vision_m = _validate_or_pick(settings.openai_model_vision, ("gpt-4.1", "gpt-6-luna", "gpt-5.4-mini", "gpt-4o"))
    # Prefer a DIFFERENT model family for independent Pass-2 verification
    verify_prefs = ("gpt-6-luna", "gpt-5.4-mini", "gpt-4.1", "gpt-4o")
    if settings.openai_model_verify:
        verify_m = _validate_or_pick(settings.openai_model_verify, verify_prefs)
    else:
        alt_candidates = [m for m in chat_candidates if m != vision_m] or chat_candidates
        verify_m = _pick_best(alt_candidates, verify_prefs, alt_candidates)

    copilot_m = _validate_or_pick(settings.openai_model_copilot, ("gpt-6.2-sol", "gpt-6.1-sol", "gpt-5.4-mini", "gpt-4.1", "gpt-4o"))
    analyst_m = _validate_or_pick(settings.openai_model_analyst, ("gpt-6.2-sol", "gpt-6.3-astra", "gpt-6.1-sol", "gpt-5.4", "gpt-4.1", "gpt-4o"))

    _cached_selection = ModelSelection(
        extract=extract_m,
        vision=vision_m,
        verify=verify_m,
        copilot=copilot_m,
        analyst=analyst_m,
        available_count=len(raw_ids),
    )
    return _cached_selection


@dataclass
class StructuredCallResult:
    """Envelope returned from every OpenAI structured-output call."""

    parsed: BaseModel | None
    model_id: str
    latency_ms: int
    status: str  # succeeded | failed | timed_out
    raw_output: dict[str, Any] | None
    token_usage: dict[str, Any] | None
    error_message: str | None = None


def call_structured(
    *,
    model_id: str,
    system_prompt: str,
    user_text: str,
    response_model: type[T],
    images: list[tuple[bytes, str]] | None = None,
) -> StructuredCallResult:
    """Call OpenAI with strict JSON-schema structured output and ZERO tools.

    Args:
        model_id: Validated OpenAI model identifier.
        system_prompt: Boundary & extraction instructions.
        user_text: Untrusted rendered document content wrapped in delimiters.
        response_model: Pydantic model enforced via strict structured outputs.
        images: Optional list of (image_bytes, mime_type) tuples for vision input.
    """
    client = get_openai_client()
    user_content: list[dict[str, Any]] = [{"type": "text", "text": user_text}]
    if images:
        for img_bytes, mime in images:
            b64 = base64.b64encode(img_bytes).decode("ascii")
            user_content.append({
                "type": "image_url",
                "image_url": {"url": f"data:{mime};base64,{b64}", "detail": "high"},
            })

    t0 = time.monotonic()
    extra_kwargs: dict[str, Any] = {}
    if model_id.startswith("gpt-6"):
        extra_kwargs["reasoning_effort"] = "low"
    try:
        # Use Chat Completions strict JSON-schema parse API (zero tools granted)
        completion = client.beta.chat.completions.parse(
            model=model_id,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            response_format=response_model,
            **extra_kwargs,
        )
        latency_ms = int((time.monotonic() - t0) * 1000)
        msg = completion.choices[0].message
        usage = completion.usage.model_dump() if completion.usage else None
        if msg.parsed is None:
            return StructuredCallResult(
                parsed=None,
                model_id=model_id,
                latency_ms=latency_ms,
                status="failed",
                raw_output={"refusal": msg.refusal, "content": msg.content},
                token_usage=usage,
                error_message=msg.refusal or "Structured output returned empty parsed payload.",
            )
        return StructuredCallResult(
            parsed=msg.parsed,
            model_id=model_id,
            latency_ms=latency_ms,
            status="succeeded",
            raw_output=json.loads(msg.parsed.model_dump_json()),
            token_usage=usage,
        )
    except APITimeoutError as exc:
        return StructuredCallResult(
            parsed=None,
            model_id=model_id,
            latency_ms=int((time.monotonic() - t0) * 1000),
            status="timed_out",
            raw_output=None,
            token_usage=None,
            error_message=str(exc),
        )
    except (RateLimitError, Exception) as exc:
        return StructuredCallResult(
            parsed=None,
            model_id=model_id,
            latency_ms=int((time.monotonic() - t0) * 1000),
            status="failed",
            raw_output=None,
            token_usage=None,
            error_message=f"{type(exc).__name__}: {exc}",
        )
