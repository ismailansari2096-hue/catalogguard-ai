import hashlib
import io
import json
import logging
import random
import re
import time
from collections import OrderedDict, defaultdict
from pathlib import Path
from threading import Lock
from typing import Any, Dict, Optional, Tuple
from fastapi import HTTPException
from google import genai
from google.genai import types
from PIL import Image
from app.config import settings
from app.schemas import AIExtractionResponse, AIExtractionResult

logger = logging.getLogger("catalogguard.gemini")

_MAX_BACKOFF_SECONDS = 8.0
_MAX_RETRY_AFTER_SECONDS = 15.0
_MAX_ALLOWED_RETRIES = 2
_CACHE_TTL_SECONDS = 900.0
_CACHE_MAX_ENTRIES = 64
_QUOTA_COOLDOWN_SECONDS = 300.0

_STATE_LOCK = Lock()
_RESPONSE_CACHE: "OrderedDict[str, Tuple[float, Any]]" = OrderedDict()
_QUOTA_COOLDOWN_UNTIL: Dict[str, float] = {}
_USAGE_STATS: Dict[str, Any] = {
    "calls_total": 0,
    "calls_succeeded": 0,
    "calls_failed": 0,
    "cache_hits": 0,
    "quota_skips": 0,
    "prompt_tokens": 0,
    "output_tokens": 0,
    "total_tokens": 0,
    "total_latency_ms": 0.0,
    "by_operation": defaultdict(lambda: {"calls": 0, "succeeded": 0, "failed": 0, "tokens": 0}),
    "by_model": defaultdict(lambda: {"calls": 0, "succeeded": 0, "failed": 0, "tokens": 0}),
}

EXTRACTION_PROMPT = """
Extract ONLY factual product attributes visibly or explicitly present in this evidence.
Do NOT invent unsupported attributes.
Return JSON:
- summary: 1-2 sentence factual summary.
- extracted_attributes: [{attribute_name, value, confidence (0.0-1.0), evidence_excerpt}] (use canonical names when applicable: brand, color, material, dimensions, weight, country_of_origin, care_instructions, certification, model_number).
- detected_claims: visible marketing/compliance claims (e.g., "Organic", "Pure Silk", "Waterproof").
- warnings: legibility or cropping issues.
""".strip()


def reset_gemini_runtime_state() -> None:
    """Clears in-memory cache, quota cooldowns, and usage counters (for tests)."""
    with _STATE_LOCK:
        _RESPONSE_CACHE.clear()
        _QUOTA_COOLDOWN_UNTIL.clear()
        _USAGE_STATS.update(
            {
                "calls_total": 0,
                "calls_succeeded": 0,
                "calls_failed": 0,
                "cache_hits": 0,
                "quota_skips": 0,
                "prompt_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "total_latency_ms": 0.0,
            }
        )
        _USAGE_STATS["by_operation"].clear()
        _USAGE_STATS["by_model"].clear()


def get_ai_usage_summary() -> Dict[str, Any]:
    with _STATE_LOCK:
        total = _USAGE_STATS["calls_total"]
        avg_ms = round(_USAGE_STATS["total_latency_ms"] / total, 1) if total else 0.0
        now = time.monotonic()
        active_cooldowns = {
            m: round(until - now, 1)
            for m, until in _QUOTA_COOLDOWN_UNTIL.items()
            if until > now
        }
        return {
            "calls_total": total,
            "calls_succeeded": _USAGE_STATS["calls_succeeded"],
            "calls_failed": _USAGE_STATS["calls_failed"],
            "cache_hits": _USAGE_STATS["cache_hits"],
            "quota_skips": _USAGE_STATS["quota_skips"],
            "prompt_tokens": _USAGE_STATS["prompt_tokens"],
            "output_tokens": _USAGE_STATS["output_tokens"],
            "total_tokens": _USAGE_STATS["total_tokens"],
            "avg_latency_ms": avg_ms,
            "active_quota_cooldowns_sec": active_cooldowns,
            "by_operation": {k: dict(v) for k, v in _USAGE_STATS["by_operation"].items()},
            "by_model": {k: dict(v) for k, v in _USAGE_STATS["by_model"].items()},
        }


def _hash_contents(target_model: str, operation: str, contents: Any) -> str:
    h = hashlib.sha256()
    h.update(f"{target_model}|{operation}|".encode("utf-8"))
    items = contents if isinstance(contents, (list, tuple)) else [contents]
    for item in items:
        if isinstance(item, str):
            h.update(item.encode("utf-8", errors="ignore"))
        elif isinstance(item, bytes):
            h.update(item)
        else:
            inline = getattr(item, "inline_data", None)
            data = getattr(inline, "data", None) if inline is not None else None
            if isinstance(data, (bytes, bytearray)):
                h.update(bytes(data))
            else:
                h.update(repr(item).encode("utf-8", errors="ignore"))
    return h.hexdigest()


def get_cached_gemini_result(cache_key: str) -> Optional[Any]:
    now = time.monotonic()
    with _STATE_LOCK:
        entry = _RESPONSE_CACHE.get(cache_key)
        if not entry:
            return None
        expires_at, value = entry
        if expires_at <= now:
            _RESPONSE_CACHE.pop(cache_key, None)
            return None
        _RESPONSE_CACHE.move_to_end(cache_key)
        _USAGE_STATS["cache_hits"] += 1
        return value


def set_cached_gemini_result(cache_key: str, value: Any) -> None:
    expires_at = time.monotonic() + _CACHE_TTL_SECONDS
    with _STATE_LOCK:
        _RESPONSE_CACHE[cache_key] = (expires_at, value)
        _RESPONSE_CACHE.move_to_end(cache_key)
        while len(_RESPONSE_CACHE) > _CACHE_MAX_ENTRIES:
            _RESPONSE_CACHE.popitem(last=False)


def _record_usage(operation: str, model: str, succeeded: bool, latency_ms: float, response: Any = None) -> None:
    um = getattr(response, "usage_metadata", None) if response is not None else None
    p_tok = int(getattr(um, "prompt_token_count", 0) or 0)
    o_tok = int(getattr(um, "candidates_token_count", 0) or 0)
    t_tok = int(getattr(um, "total_token_count", 0) or (p_tok + o_tok))
    with _STATE_LOCK:
        _USAGE_STATS["calls_total"] += 1
        if succeeded:
            _USAGE_STATS["calls_succeeded"] += 1
        else:
            _USAGE_STATS["calls_failed"] += 1
        _USAGE_STATS["prompt_tokens"] += p_tok
        _USAGE_STATS["output_tokens"] += o_tok
        _USAGE_STATS["total_tokens"] += t_tok
        _USAGE_STATS["total_latency_ms"] += latency_ms
        op_bucket = _USAGE_STATS["by_operation"][operation]
        op_bucket["calls"] += 1
        op_bucket["succeeded" if succeeded else "failed"] += 1
        op_bucket["tokens"] += t_tok
        m_bucket = _USAGE_STATS["by_model"][model]
        m_bucket["calls"] += 1
        m_bucket["succeeded" if succeeded else "failed"] += 1
        m_bucket["tokens"] += t_tok


def _redact_api_key(raw: str, api_key: str) -> str:
    key = (api_key or "").strip()
    if key and key in raw:
        return raw.replace(key, "[REDACTED]")
    return raw


def _extract_status_code(exc: Exception) -> Optional[int]:
    for attr in ("code", "status_code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int):
            return val
    response = getattr(exc, "response", None)
    if response is not None:
        status_code = getattr(response, "status_code", None)
        if isinstance(status_code, int):
            return status_code
    return None


def _extract_retry_after_seconds(exc: Exception) -> Optional[float]:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) if response is not None else None
    if headers:
        header_val = headers.get("Retry-After") or headers.get("retry-after")
        if header_val is not None:
            try:
                parsed = float(str(header_val).strip())
                if parsed > 0:
                    return min(parsed, _MAX_RETRY_AFTER_SECONDS)
            except ValueError:
                pass

    raw = str(exc)
    match = re.search(
        r"(?:retry[-_\s]*after|retry\s+in)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(?:s|sec|seconds?)?\b",
        raw,
        flags=re.IGNORECASE,
    )
    if match:
        try:
            parsed = float(match.group(1))
            if parsed > 0:
                return min(parsed, _MAX_RETRY_AFTER_SECONDS)
        except ValueError:
            pass
    return None


def _classify_gemini_error(exc: Exception, api_key: str) -> Tuple[str, bool]:
    """
    Classifies a Gemini exception into (category, retryable).
    Never retries auth/permission/400 errors or exhausted daily quota.
    """
    raw = _redact_api_key(str(exc), api_key)
    upper = raw.upper()
    status_code = _extract_status_code(exc)
    exc_name = type(exc).__name__.upper()

    # 1. Authentication / permission failures -> fail immediately
    if (
        status_code in (401, 403)
        or "API_KEY_INVALID" in upper
        or "API KEY NOT VALID" in upper
        or "PERMISSION_DENIED" in upper
        or "UNAUTHENTICATED" in upper
        or re.search(r"\b(401|403)\b", raw) is not None
    ):
        return "auth_error", False

    # 2. Invalid request / schema (400) -> fail immediately
    if status_code == 400 or re.search(r"\b400\b", raw) is not None or "INVALID_ARGUMENT" in upper or "BAD_REQUEST" in upper:
        return "invalid_request", False

    # 3. 429: distinguish exhausted daily/hard quota vs temporary rate limit
    if status_code == 429 or "429" in raw or "RESOURCE_EXHAUSTED" in upper or "RATE_LIMIT" in upper or "TOO MANY REQUESTS" in upper:
        quota_exhausted_markers = (
            "QUOTA_EXHAUSTED",
            "EXCEEDED YOUR CURRENT QUOTA",
            "CHECK YOUR PLAN AND BILLING",
            "DAILY_LIMIT",
            "PER_DAY",
            "QUOTA EXCEEDED",
            "LIMIT: 0",
        )
        if any(marker in upper for marker in quota_exhausted_markers):
            return "quota_exhausted", False
        return "rate_limit", True

    # 4. 504 / Timeout -> permit at most 1 retry
    if (
        status_code == 504
        or isinstance(exc, TimeoutError)
        or "TIMEOUT" in exc_name
        or "504" in raw
        or "DEADLINE_EXCEEDED" in upper
        or "TIMEOUT" in upper
        or "TIMED OUT" in upper
    ):
        return "timeout", True

    # 5. 500 / 502 / 503 temporary provider failures -> retryable
    if (
        status_code in (500, 502, 503)
        or re.search(r"\b(500|502|503)\b", raw) is not None
        or "UNAVAILABLE" in upper
        or "HIGH DEMAND" in upper
        or "BAD GATEWAY" in upper
        or "INTERNAL" in upper
    ):
        return "provider_unavailable", True

    return "unexpected_error", False


def _sanitize_error_message(
    exc: Exception,
    api_key: str,
    operation: str = "evidence extraction",
) -> str:
    if isinstance(exc, HTTPException):
        return _redact_api_key(str(exc.detail), api_key)

    raw = _redact_api_key(str(exc), api_key)
    category, _ = _classify_gemini_error(exc, api_key)

    if category == "auth_error":
        return "Gemini API authentication failed. Please verify GEMINI_API_KEY in backend/.env."
    if category == "quota_exhausted":
        return f"Gemini API quota exhausted during {operation}. Check your Free-tier quota before retrying."
    if category == "rate_limit":
        return f"Gemini API rate limit exceeded during {operation}. Please wait a moment and retry."
    if category == "timeout":
        return f"Gemini API request timed out during {operation}. Please retry in a moment."
    if category == "provider_unavailable":
        return (
            f"Gemini API is temporarily unavailable (high demand or server error) during {operation}. "
            "Please retry in a moment."
        )
    if category == "invalid_request":
        return f"Gemini API rejected the {operation} request (invalid input or schema)."
    return f"Gemini {operation} error ({type(exc).__name__}): {raw[:300]}"


def build_flash_thinking_config(model_name: Optional[str] = None) -> Optional[types.ThinkingConfig]:
    target = (model_name or settings.gemini_model or "").lower()
    if "flash" in target and "lite" not in target:
        return types.ThinkingConfig(thinking_budget=0)
    return None


def optimize_image_for_gemini(
    raw_bytes: bytes,
    mime_type: str,
    max_dim: int = 1280,
    max_raw_bytes: int = 750_000,
) -> Tuple[bytes, str]:
    """
    Downscales oversized product images to keep serverless Vision payloads fast
    while preserving crisp label legibility. Small images are passed unchanged.
    """
    if not raw_bytes:
        return raw_bytes, mime_type
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            w, h = img.size
            needs_resize = max(w, h) > max_dim
            needs_compress = len(raw_bytes) > max_raw_bytes
            if not needs_resize and not needs_compress:
                return raw_bytes, mime_type
            if needs_resize:
                img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=85, optimize=True)
            optimized = out.getvalue()
            if len(optimized) < len(raw_bytes) or needs_resize:
                return optimized, "image/jpeg"
    except Exception:
        pass
    return raw_bytes, mime_type


def generate_gemini_content(
    contents: Any,
    config: types.GenerateContentConfig,
    model: Optional[str] = None,
    operation: str = "evidence extraction",
    timeout_seconds: Optional[int] = None,
    max_retries_override: Optional[int] = None,
):
    """
    Shared Gemini API caller enforcing centralized timeout, bounded retries with
    exponential backoff + jitter, Retry-After support, and fail-fast rules.
    """
    api_key = settings.gemini_api_key.strip()
    effective_timeout = timeout_seconds if timeout_seconds is not None else settings.gemini_timeout_seconds
    timeout_ms = effective_timeout * 1000
    max_retries = min(settings.gemini_max_retries, _MAX_ALLOWED_RETRIES)
    if max_retries_override is not None:
        max_retries = min(max_retries, max(0, max_retries_override))
    if settings.is_serverless:
        max_retries = min(max_retries, 1)
    target_model = model or settings.gemini_model

    now = time.monotonic()
    with _STATE_LOCK:
        cooldown_until = _QUOTA_COOLDOWN_UNTIL.get(target_model, 0.0)
        if cooldown_until > now:
            _USAGE_STATS["quota_skips"] += 1
            raise RuntimeError(
                "429 RESOURCE_EXHAUSTED: You exceeded your current quota (cooldown active)."
            )

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms),
    )

    timeout_retries_used = 0
    for attempt in range(max_retries + 1):
        t0 = time.perf_counter()
        try:
            resp = client.models.generate_content(
                model=target_model,
                contents=contents,
                config=config,
            )
            _record_usage(operation, target_model, True, (time.perf_counter() - t0) * 1000.0, resp)
            return resp
        except Exception as exc:
            _record_usage(operation, target_model, False, (time.perf_counter() - t0) * 1000.0)
            category, retryable = _classify_gemini_error(exc, api_key)

            if category == "quota_exhausted":
                with _STATE_LOCK:
                    _QUOTA_COOLDOWN_UNTIL[target_model] = time.monotonic() + _QUOTA_COOLDOWN_SECONDS
                raise

            if not retryable or attempt >= max_retries:
                raise
            if category == "timeout" and timeout_retries_used >= 1:
                raise

            if category == "timeout":
                timeout_retries_used += 1

            backoff = min(_MAX_BACKOFF_SECONDS, 1.0 * (2 ** attempt)) + random.uniform(0.0, 0.5)
            retry_after = _extract_retry_after_seconds(exc)
            delay = max(backoff, retry_after) if retry_after is not None else backoff
            delay = min(delay, _MAX_RETRY_AFTER_SECONDS)

            logger.warning(
                "Gemini %s transient failure (%s, %s); retrying in %.2fs (attempt %d/%d)",
                operation,
                type(exc).__name__,
                category,
                delay,
                attempt + 1,
                max_retries,
            )
            time.sleep(delay)


def extract_evidence_attributes(
    evidence_id: int,
    file_path: Optional[Path] = None,
    mime_type: str = "image/png",
    evidence_type: str = "product_image",
    product_name: str = "",
    file_bytes: Optional[bytes] = None,
    original_filename: str = "",
) -> AIExtractionResponse:
    if not settings.gemini_configured:
        return AIExtractionResponse(
            evidence_id=evidence_id,
            status="unavailable",
            provider="google-gemini",
            model=settings.gemini_model,
            result=None,
            error=(
                "Gemini API is not configured. Set a valid GEMINI_API_KEY in backend/.env "
                "to run AI Vision extraction. You can still enter and confirm Product Master attributes manually."
            ),
        )

    target_model = settings.gemini_model
    try:
        context_note = (
            f"Product context: '{product_name}'. Evidence type: '{evidence_type}'.\n"
            f"{EXTRACTION_PROMPT}"
        )

        contents: list = [context_note]
        ext = (
            file_path.suffix.lower()
            if file_path is not None
            else Path(original_filename or "file.png").suffix.lower()
        )
        raw_bytes = file_bytes if file_bytes is not None else (file_path.read_bytes() if file_path else b"")

        if ext in {".jpg", ".jpeg", ".png", ".webp"}:
            img_mime = mime_type if mime_type.startswith("image/") else f"image/{ext.lstrip('.')}"
            if img_mime == "image/jpg":
                img_mime = "image/jpeg"
            opt_bytes, opt_mime = optimize_image_for_gemini(raw_bytes, img_mime)
            contents.append(types.Part.from_bytes(data=opt_bytes, mime_type=opt_mime))
        elif ext == ".pdf":
            contents.append(
                types.Part.from_bytes(data=raw_bytes, mime_type="application/pdf")
            )
        elif ext == ".txt":
            text_content = raw_bytes.decode("utf-8", errors="replace")[:15000]
            contents.append(f"Document text:\n{text_content}")
        else:
            return AIExtractionResponse(
                evidence_id=evidence_id,
                status="failed",
                provider="google-gemini",
                model=settings.gemini_model,
                result=None,
                error=f"Unsupported file type '{ext}' for Gemini extraction.",
            )

        is_vision_payload = ext in {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
        target_model = settings.gemini_vision_model if is_vision_payload else settings.gemini_model
        cache_key = _hash_contents(target_model, "evidence_extraction", contents)
        cached = get_cached_gemini_result(cache_key)
        if isinstance(cached, AIExtractionResult):
            return AIExtractionResponse(
                evidence_id=evidence_id,
                status="completed",
                provider="google-gemini",
                model=target_model,
                result=cached,
                error=None,
            )

        response = generate_gemini_content(
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=AIExtractionResult,
                temperature=0.1,
                max_output_tokens=512,
                thinking_config=build_flash_thinking_config(target_model),
            ),
            model=target_model,
            operation="evidence extraction",
            timeout_seconds=settings.gemini_vision_timeout_seconds if is_vision_payload else None,
        )

        raw_text = (response.text or "").strip()
        if not raw_text:
            return AIExtractionResponse(
                evidence_id=evidence_id,
                status="failed",
                provider="google-gemini",
                model=target_model,
                result=None,
                error="Gemini returned an empty response.",
            )

        parsed_dict = json.loads(raw_text)
        validated = AIExtractionResult.model_validate(parsed_dict)
        set_cached_gemini_result(cache_key, validated)

        return AIExtractionResponse(
            evidence_id=evidence_id,
            status="completed",
            provider="google-gemini",
            model=target_model,
            result=validated,
            error=None,
        )

    except Exception as exc:
        # Never log API keys; log only exception type and sanitized message
        logger.warning("Gemini extraction failed for evidence %s: %s", evidence_id, type(exc).__name__)
        return AIExtractionResponse(
            evidence_id=evidence_id,
            status="failed",
            provider="google-gemini",
            model=target_model,
            result=None,
            error=_sanitize_error_message(
                exc, settings.gemini_api_key, operation="evidence extraction"
            ),
        )


def generate_seller_explanation(
    attribute_name: str,
    issue_type: str,
    marketplace_value: Optional[str],
    master_value: Optional[str],
    deterministic_reason: str,
) -> str:
    """
    Returns a clear, seller-friendly explanation.
    Uses deterministic explanation as the authoritative baseline and never fabricates AI output.
    """
    if issue_type == "missing_field":
        return (
            f"The marketplace listing is missing '{attribute_name}', whereas your confirmed Product Master "
            f"specifies '{master_value}'. Adding this value improves catalog completeness and search visibility."
        )
    if issue_type == "equivalent_term":
        return (
            f"{deterministic_reason} Standardizing to '{master_value}' keeps all marketplace channels consistent "
            f"without changing the underlying product meaning."
        )
    if issue_type == "exact_conflict":
        return (
            f"{deterministic_reason} Publishing '{marketplace_value}' can cause customer returns or listing suppression. "
            f"Approve the correction to update it to '{master_value}'."
        )
    return deterministic_reason
