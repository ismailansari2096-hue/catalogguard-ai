import json
import logging
from pathlib import Path
from typing import Optional
from google import genai
from google.genai import types
from app.config import settings
from app.schemas import AIExtractionResponse, AIExtractionResult

logger = logging.getLogger("catalogguard.gemini")

EXTRACTION_PROMPT = """
You are CatalogGuard AI's product evidence extraction engine.
Analyze the provided product evidence (product photo, label/tag, supplier spec, invoice, or certificate).
Extract ONLY factual attributes visibly or explicitly present in the evidence.
Do NOT guess or invent attributes that are not supported by the evidence.

Return a JSON object matching the schema with:
- summary: concise 1-2 sentence description of what this evidence shows.
- extracted_attributes: list of {attribute_name, value, confidence (0.0-1.0), evidence_excerpt}.
  Use canonical attribute_name values when applicable: brand, color, material, dimensions, weight, country_of_origin, care_instructions, certification, model_number.
- detected_claims: list of marketing or compliance claims visible (e.g., "Organic", "Pure Silk", "Waterproof", "ISO Certified").
- warnings: any legibility issues, cropped labels, or ambiguities.
""".strip()


def _sanitize_error_message(exc: Exception, api_key: str) -> str:
    raw = str(exc)
    key = (api_key or "").strip()
    if key and key in raw:
        raw = raw.replace(key, "[REDACTED]")
    upper = raw.upper()
    if "429" in raw or "RESOURCE_EXHAUSTED" in upper or "RATE" in upper:
        return "Gemini API rate limit exceeded. Please wait a moment and retry."
    if "504" in raw or "DEADLINE_EXCEEDED" in upper or "TIMEOUT" in upper:
        return "Gemini API request timed out. Please retry in a moment."
    if "API_KEY_INVALID" in upper or "401" in raw or "403" in raw:
        return "Gemini API authentication failed. Please verify GEMINI_API_KEY in backend/.env."
    return f"Gemini extraction error ({type(exc).__name__}): {raw[:300]}"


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

    try:
        client = genai.Client(
            api_key=settings.gemini_api_key.strip(),
            http_options=types.HttpOptions(timeout=45000),
        )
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
            contents.append(types.Part.from_bytes(data=raw_bytes, mime_type=img_mime))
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

        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=AIExtractionResult,
                temperature=0.1,
            ),
        )

        raw_text = (response.text or "").strip()
        if not raw_text:
            return AIExtractionResponse(
                evidence_id=evidence_id,
                status="failed",
                provider="google-gemini",
                model=settings.gemini_model,
                result=None,
                error="Gemini returned an empty response.",
            )

        parsed_dict = json.loads(raw_text)
        validated = AIExtractionResult.model_validate(parsed_dict)

        return AIExtractionResponse(
            evidence_id=evidence_id,
            status="completed",
            provider="google-gemini",
            model=settings.gemini_model,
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
            model=settings.gemini_model,
            result=None,
            error=_sanitize_error_message(exc, settings.gemini_api_key),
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
