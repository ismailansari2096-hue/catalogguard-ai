import json
import logging
import re
from typing import Dict, List, Optional, Tuple
from google.genai import types
from sqlalchemy.orm import Session
from app.config import settings
from app.models import Product
from app.schemas import ListingOptimizationResult
from app.services.agent_workflows import AgentFindingDraft, AgentStepResult, _target_products
from app.services.claim_detector import CLAIM_RULES
from app.services.csv_templates import get_template
from app.services.gemini_service import (
    _sanitize_error_message,
    build_flash_thinking_config,
    generate_gemini_content,
)

logger = logging.getLogger("catalogguard.optimization_agent")

MARKETPLACE_CONSTRAINTS: Dict[str, dict] = {
    "marketplace_a": {
        "max_title_len": 200,
        "max_desc_len": 2000,
        "style": "Amazon-style concise, keyword-clear title and bullet highlights",
    },
    "marketplace_b": {
        "max_title_len": 150,
        "max_desc_len": 1500,
        "style": "Flipkart/D2C structured title and specification-focused description",
    },
}

RECOMMENDED_ATTRIBUTES = ["brand", "color", "material", "dimensions", "weight"]


def _collect_confirmed_attributes(product: Product) -> Dict[str, dict]:
    """
    Collects ONLY seller-confirmed Product Master attributes.
    Unconfirmed AI extractions and unapproved AgentFindings are strictly excluded.
    """
    confirmed: Dict[str, dict] = {}
    for attr in product.attributes:
        if attr.is_confirmed and attr.value and attr.value.strip():
            confirmed[attr.attribute_name.strip().lower()] = {
                "attribute_name": attr.attribute_name.strip().lower(),
                "value": attr.value.strip(),
                "evidence_id": attr.evidence_id,
            }

    if product.master_confirmed:
        core_fields = {
            "name": product.name,
            "brand": product.brand,
            "category": product.category,
            "color": product.color,
            "material": product.material,
            "dimensions": product.dimensions,
            "weight": product.weight,
        }
        for k, v in core_fields.items():
            if v and str(v).strip() and k not in confirmed:
                confirmed[k] = {
                    "attribute_name": k,
                    "value": str(v).strip(),
                    "evidence_id": None,
                }
    return confirmed


def _validate_and_ground_text(
    text: str,
    confirmed_corpus_lower: str,
    max_len: int,
) -> Tuple[str, List[str]]:
    """
    Ensures generated copy does not introduce ungrounded regulated/material claims
    not present in the confirmed Product Master corpus, and enforces marketplace length limits.
    """
    warnings: List[str] = []
    cleaned = (text or "").strip()

    for rule in CLAIM_RULES:
        for pat in rule.patterns:
            m = re.search(pat, cleaned, flags=re.IGNORECASE)
            if m:
                matched = m.group(0)
                if not any(kw in confirmed_corpus_lower for kw in rule.evidence_keywords):
                    warnings.append(
                        f"Removed ungrounded claim '{matched}' not present in confirmed Product Master attributes."
                    )
                    cleaned = re.sub(pat, "", cleaned, flags=re.IGNORECASE)
                    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,;-")

    if len(cleaned) > max_len:
        warnings.append(f"Trimmed content to marketplace maximum of {max_len} characters.")
        cleaned = cleaned[:max_len].rstrip()

    return cleaned, warnings


def generate_listing_copy_with_gemini(
    product: Product,
    confirmed_attrs: Dict[str, dict],
    marketplace_key: str,
) -> ListingOptimizationResult:
    tpl = get_template(marketplace_key)
    constraints = MARKETPLACE_CONSTRAINTS.get(marketplace_key, MARKETPLACE_CONSTRAINTS["marketplace_a"])

    facts_lines = [f"- {k}: {v['value']}" for k, v in confirmed_attrs.items()]
    prompt = f"""
You are CatalogGuard AI's Listing Optimization Agent.
Generate marketplace-ready listing copy using ONLY the confirmed Product Master facts below.

STRICT GROUNDING RULES:
1. Use ONLY the confirmed facts listed below.
2. NEVER invent material, dimensions, weight, certifications, organic status, waterproof claims, warranty, or country of origin.
3. NEVER interpret a missing attribute as a positive claim.
4. Keep title <= {constraints['max_title_len']} chars and description <= {constraints['max_desc_len']} chars.
5. Target marketplace: {tpl.display_name} ({constraints['style']}).

Product Name: {product.name}
Category: {product.category}
Confirmed Product Master Facts:
{chr(10).join(facts_lines)}
""".strip()

    response = generate_gemini_content(
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ListingOptimizationResult,
            temperature=0.2,
            max_output_tokens=768,
            thinking_config=build_flash_thinking_config(),
        ),
        operation="listing optimization",
    )
    raw_text = (response.text or "").strip()
    if not raw_text:
        raise ValueError("Gemini returned an empty optimization response.")
    return ListingOptimizationResult.model_validate(json.loads(raw_text))


def run_listing_optimization_agent(
    db: Session,
    product_id: Optional[int],
    audit_id: Optional[int],
    target_marketplace: str = "marketplace_a",
) -> AgentStepResult:
    """
    Generates evidence-grounded listing title, descriptions, highlights, and missing-attribute recommendations
    using ONLY confirmed Product Master attributes.
    """
    products = _target_products(db, product_id, audit_id)
    if not products:
        return AgentStepResult(
            agent_name="listing_optimization_agent",
            status="skipped",
            findings=[],
        )

    tpl = get_template(target_marketplace)
    constraints = MARKETPLACE_CONSTRAINTS.get(target_marketplace, MARKETPLACE_CONSTRAINTS["marketplace_a"])

    findings: List[AgentFindingDraft] = []
    errors: List[str] = []

    for product in products:
        confirmed_attrs = _collect_confirmed_attributes(product)
        missing_attrs = [a for a in RECOMMENDED_ATTRIBUTES if a not in confirmed_attrs]

        # Deterministic missing-attribute recommendation (always runs even if Gemini fails)
        if missing_attrs:
            findings.append(
                AgentFindingDraft(
                    agent_name="listing_optimization_agent",
                    finding_type="optimization_missing_info",
                    attribute_name="missing_attributes",
                    current_value=", ".join(confirmed_attrs.keys()) or "None confirmed",
                    recommended_correction=f"Confirm missing attributes: {', '.join(missing_attrs)}",
                    risk_score=45.0,
                    confidence=1.0,
                    explanation=(
                        f"Confirmed Product Master for '{product.name}' is missing recommended marketplace "
                        f"attributes: {', '.join(missing_attrs)}. Confirming these improves listing completeness."
                    ),
                    product_id=product.id,
                    metadata_json={
                        "content_type": "missing_attributes",
                        "marketplace": tpl.key,
                        "original_content": ", ".join(confirmed_attrs.keys()) or "None",
                        "suggested_content": f"Add & confirm: {', '.join(missing_attrs)}",
                        "supporting_attribute_references": list(confirmed_attrs.values()),
                        "warnings": [f"Missing confirmed attribute: {a}" for a in missing_attrs],
                    },
                )
            )

        if not confirmed_attrs:
            findings.append(
                AgentFindingDraft(
                    agent_name="listing_optimization_agent",
                    finding_type="optimization_insufficient_data",
                    attribute_name="product_master",
                    current_value="Unconfirmed",
                    recommended_correction=None,
                    risk_score=60.0,
                    confidence=1.0,
                    explanation=(
                        f"Cannot generate grounded listing copy for '{product.name}' because no Product Master "
                        "attributes are confirmed yet. Confirm attributes in Product Master first."
                    ),
                    product_id=product.id,
                    metadata_json={
                        "content_type": "insufficient_data",
                        "marketplace": tpl.key,
                        "original_content": product.name,
                        "suggested_content": None,
                        "supporting_attribute_references": [],
                        "warnings": ["Product Master has zero confirmed attributes."],
                    },
                )
            )
            continue

        if not settings.gemini_configured:
            errors.append(
                "Gemini API is not configured. Set GEMINI_API_KEY in backend/.env to generate AI listing copy."
            )
            continue

        try:
            opt = generate_listing_copy_with_gemini(product, confirmed_attrs, tpl.key)
        except Exception as exc:
            logger.warning(
                "Listing optimization failed for product %s: %s",
                product.id,
                type(exc).__name__,
            )
            errors.append(
                _sanitize_error_message(
                    exc, settings.gemini_api_key, operation="listing optimization"
                )
            )
            continue

        confirmed_corpus_lower = " ".join(
            f"{k} {v['value']}" for k, v in confirmed_attrs.items()
        ).lower()
        all_refs = list(confirmed_attrs.values())

        # Title suggestion
        if opt.marketplace_title.strip():
            clean_title, title_warnings = _validate_and_ground_text(
                opt.marketplace_title, confirmed_corpus_lower, constraints["max_title_len"]
            )
            findings.append(
                AgentFindingDraft(
                    agent_name="listing_optimization_agent",
                    finding_type="optimization_title",
                    attribute_name="name",
                    current_value=product.name,
                    recommended_correction=clean_title,
                    risk_score=15.0 if not title_warnings else 45.0,
                    confidence=0.88,
                    explanation=f"Grounded {tpl.display_name} title suggestion using confirmed Product Master attributes.",
                    product_id=product.id,
                    metadata_json={
                        "content_type": "title",
                        "marketplace": tpl.key,
                        "original_content": product.name,
                        "suggested_content": clean_title,
                        "supporting_attribute_references": all_refs,
                        "warnings": title_warnings,
                    },
                )
            )

        # Short description suggestion
        if opt.short_description.strip():
            clean_short, short_warnings = _validate_and_ground_text(
                opt.short_description, confirmed_corpus_lower, 500
            )
            findings.append(
                AgentFindingDraft(
                    agent_name="listing_optimization_agent",
                    finding_type="optimization_short_description",
                    attribute_name="description",
                    current_value=product.description or "",
                    recommended_correction=clean_short,
                    risk_score=15.0 if not short_warnings else 45.0,
                    confidence=0.86,
                    explanation="Concise marketplace summary grounded in confirmed Product Master attributes.",
                    product_id=product.id,
                    metadata_json={
                        "content_type": "short_description",
                        "marketplace": tpl.key,
                        "original_content": product.description or "",
                        "suggested_content": clean_short,
                        "supporting_attribute_references": all_refs,
                        "warnings": short_warnings,
                    },
                )
            )

        # Detailed description + highlights
        if opt.detailed_description.strip():
            clean_det, det_warnings = _validate_and_ground_text(
                opt.detailed_description, confirmed_corpus_lower, constraints["max_desc_len"]
            )
            clean_highlights: List[str] = []
            for h in opt.highlights:
                ch, hw = _validate_and_ground_text(h, confirmed_corpus_lower, 250)
                if ch:
                    clean_highlights.append(ch)
                det_warnings.extend(hw)

            findings.append(
                AgentFindingDraft(
                    agent_name="listing_optimization_agent",
                    finding_type="optimization_detailed_description",
                    attribute_name="description",
                    current_value=product.description or "",
                    recommended_correction=clean_det,
                    risk_score=15.0 if not det_warnings else 45.0,
                    confidence=0.85,
                    explanation="Detailed marketplace description and key highlights grounded in confirmed attributes.",
                    product_id=product.id,
                    metadata_json={
                        "content_type": "detailed_description",
                        "marketplace": tpl.key,
                        "original_content": product.description or "",
                        "suggested_content": clean_det,
                        "highlights": clean_highlights,
                        "specifications": {k: v["value"] for k, v in confirmed_attrs.items()},
                        "supporting_attribute_references": all_refs,
                        "warnings": det_warnings,
                    },
                )
            )

    if errors and not findings:
        return AgentStepResult(
            agent_name="listing_optimization_agent",
            status="failed",
            findings=[],
            error_message="; ".join(errors)[:500],
        )

    return AgentStepResult(
        agent_name="listing_optimization_agent",
        status="completed",
        findings=findings,
        error_message="; ".join(errors)[:500] if errors else None,
    )
