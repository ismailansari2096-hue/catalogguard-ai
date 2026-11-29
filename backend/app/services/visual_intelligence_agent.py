import json
import logging
from typing import Dict, List, Optional
from google.genai import types
from sqlalchemy.orm import Session
from app.config import settings
from app.models import AuditIssue, Evidence, Product
from app.schemas import VisualAnalysisResult
from app.services.agent_workflows import AgentFindingDraft, AgentStepResult, _target_products
from app.services.gemini_service import (
    _sanitize_error_message,
    build_flash_thinking_config,
    generate_gemini_content,
    optimize_image_for_gemini,
)
from app.services.storage import read_evidence_bytes

logger = logging.getLogger("catalogguard.visual_agent")

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

RISK_BY_VISUAL_TYPE: Dict[str, float] = {
    "visual_product_type_mismatch": 90.0,
    "visual_color_mismatch": 75.0,
    "visual_design_mismatch": 70.0,
    "visual_variant_inconsistency": 70.0,
    "multi_image_inconsistency": 65.0,
    "visual_quality_inconclusive": 40.0,
    "visual_match_confirmed": 10.0,
}

VISUAL_PROMPT = """
You are CatalogGuard AI's Visual Intelligence Agent.
Compare the provided product evidence images against the Product Master attributes and any marketplace listing values.

STRICT RULES:
1. Distinguish clearly between:
   - "clear_observation": clearly visible in the image(s)
   - "possible_mismatch": appears different but lighting/angle could be a factor
   - "inconclusive": image is blurry, cropped, low-res, or text-only without clear product appearance
2. Do NOT infer material composition (e.g., 100% cotton vs polyester), exact physical dimensions, authenticity, organic status, certifications, or regulatory compliance from appearance alone.
3. For each finding, use one of these finding_type values:
   - visual_color_mismatch
   - visual_design_mismatch
   - visual_product_type_mismatch
   - visual_variant_inconsistency
   - multi_image_inconsistency
   - visual_quality_inconclusive
   - visual_match_confirmed
4. Reference the exact numeric evidence_id provided in the image label. Never invent an evidence_id.
5. Set comparison_source to "product_master", "marketplace_listing", or "multi_image".
""".strip()


def _is_image_evidence(ev: Evidence) -> bool:
    if (ev.mime_type or "").lower().startswith("image/"):
        return True
    name = (ev.original_filename or "").lower()
    return any(name.endswith(ext) for ext in IMAGE_EXTENSIONS)


def analyze_product_images_with_gemini(
    product: Product,
    image_items: List[Evidence],
    listing_context: str,
    db: Optional[Session] = None,
) -> VisualAnalysisResult:
    confirmed_attrs = [
        f"{a.attribute_name}: {a.value}"
        for a in product.attributes
        if a.is_confirmed
    ]
    master_summary = (
        f"Product Name: {product.name}\n"
        f"Category: {product.category}\n"
        f"Brand: {product.brand or 'N/A'}\n"
        f"Color: {product.color or 'N/A'}\n"
        f"Confirmed Attributes: {', '.join(confirmed_attrs) if confirmed_attrs else 'None confirmed yet'}\n"
        f"Marketplace Listing Context: {listing_context or 'None provided'}"
    )

    contents: list = [f"{VISUAL_PROMPT}\n\n{master_summary}"]
    for ev in image_items:
        img_bytes = read_evidence_bytes(ev.stored_filename, db=db, owner_id=product.owner_id)
        mime = ev.mime_type if (ev.mime_type or "").startswith("image/") else "image/png"
        if mime == "image/jpg":
            mime = "image/jpeg"
        opt_bytes, opt_mime = optimize_image_for_gemini(img_bytes, mime)
        contents.append(
            f"[Image Evidence ID={ev.id}, Filename='{ev.original_filename}', Role='{ev.evidence_type}']"
        )
        contents.append(types.Part.from_bytes(data=opt_bytes, mime_type=opt_mime))

    response = generate_gemini_content(
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=VisualAnalysisResult,
            temperature=0.1,
            max_output_tokens=512,
            thinking_config=build_flash_thinking_config(settings.gemini_vision_model),
        ),
        model=settings.gemini_vision_model,
        operation="visual intelligence",
        timeout_seconds=settings.gemini_vision_timeout_seconds,
    )
    raw_text = (response.text or "").strip()
    if not raw_text:
        raise ValueError("Gemini Vision returned an empty response.")
    return VisualAnalysisResult.model_validate(json.loads(raw_text))


def run_visual_intelligence_agent(
    db: Session,
    product_id: Optional[int],
    audit_id: Optional[int],
) -> AgentStepResult:
    """
    Compares product evidence images against Product Master and marketplace listings.
    Never modifies confirmed Product Master values or certifies material/authenticity.
    """
    products = _target_products(db, product_id, audit_id)
    if not products:
        return AgentStepResult(
            agent_name="visual_intelligence_agent",
            status="skipped",
            findings=[],
        )

    findings: List[AgentFindingDraft] = []
    errors: List[str] = []

    for product in products:
        image_items = [ev for ev in product.evidence_items if _is_image_evidence(ev)]
        if not image_items:
            findings.append(
                AgentFindingDraft(
                    agent_name="visual_intelligence_agent",
                    finding_type="visual_quality_inconclusive",
                    attribute_name="image_evidence",
                    current_value=None,
                    recommended_correction=None,
                    risk_score=40.0,
                    confidence=1.0,
                    explanation=(
                        f"No product image evidence is uploaded for '{product.name}' (SKU: {product.sku}). "
                        "Upload at least one product image to run visual comparison."
                    ),
                    product_id=product.id,
                    evidence_id=None,
                    metadata_json={
                        "supporting_image_references": [],
                        "comparison_source": "product_master",
                        "expected_value": product.color or product.name,
                        "observed_visual_value": None,
                        "observation_certainty": "inconclusive",
                    },
                )
            )
            continue

        if not settings.gemini_configured:
            errors.append(
                "Gemini API is not configured. Set GEMINI_API_KEY in backend/.env to run Visual Intelligence."
            )
            continue

        # Gather any marketplace listing context for this product
        issue_rows = (
            db.query(AuditIssue)
            .filter(AuditIssue.product_id == product.id)
            .order_by(AuditIssue.id.desc())
            .limit(8)
            .all()
        )
        listing_context = "; ".join(
            f"{ir.attribute_name}='{ir.marketplace_value}'"
            for ir in issue_rows
            if ir.marketplace_value
        )

        try:
            analysis = analyze_product_images_with_gemini(
                product, image_items, listing_context, db=db
            )
        except Exception as exc:
            logger.warning(
                "Visual Intelligence failed for product %s: %s",
                product.id,
                type(exc).__name__,
            )
            errors.append(
                _sanitize_error_message(
                    exc, settings.gemini_api_key, operation="visual intelligence"
                )
            )
            continue

        ev_by_id = {ev.id: ev for ev in image_items}
        default_ev = image_items[0]

        for item in analysis.findings:
            matched_ev = ev_by_id.get(item.evidence_id) if item.evidence_id else default_ev
            if matched_ev is None:
                matched_ev = default_ev

            base_risk = RISK_BY_VISUAL_TYPE.get(item.finding_type, 55.0)
            if item.observation_certainty == "inconclusive":
                base_risk = min(base_risk, 45.0)
            elif item.confidence < 0.5:
                base_risk = min(base_risk, 50.0)

            image_refs = [
                {
                    "evidence_id": matched_ev.id,
                    "original_filename": matched_ev.original_filename,
                    "evidence_type": matched_ev.evidence_type,
                    "product_id": product.id,
                }
            ]
            if item.finding_type == "multi_image_inconsistency" and len(image_items) > 1:
                image_refs = [
                    {
                        "evidence_id": ev.id,
                        "original_filename": ev.original_filename,
                        "evidence_type": ev.evidence_type,
                        "product_id": product.id,
                    }
                    for ev in image_items
                ]

            findings.append(
                AgentFindingDraft(
                    agent_name="visual_intelligence_agent",
                    finding_type=item.finding_type,
                    attribute_name=item.attribute_name,
                    current_value=item.expected_value,
                    recommended_correction=item.observed_visual_value,
                    risk_score=base_risk,
                    confidence=item.confidence,
                    explanation=item.explanation,
                    product_id=product.id,
                    evidence_id=matched_ev.id,
                    metadata_json={
                        "supporting_image_references": image_refs,
                        "comparison_source": item.comparison_source,
                        "expected_value": item.expected_value,
                        "observed_visual_value": item.observed_visual_value,
                        "observation_certainty": item.observation_certainty,
                    },
                )
            )

    if errors and not findings:
        return AgentStepResult(
            agent_name="visual_intelligence_agent",
            status="failed",
            findings=[],
            error_message="; ".join(errors)[:500],
        )

    return AgentStepResult(
        agent_name="visual_intelligence_agent",
        status="completed",
        findings=findings,
        error_message="; ".join(errors)[:500] if errors else None,
    )
