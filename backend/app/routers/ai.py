from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.models import ActivityLog, Evidence, Product, ProductAttribute, User
from app.schemas import AIExtractionResponse, AIExtractionResult
from app.services.auth import get_current_user
from app.services.gemini_service import extract_evidence_attributes, get_ai_usage_summary
from app.services.rate_limit import enforce_rate_limit
from app.services.storage import read_evidence_bytes

router = APIRouter(prefix="/api", tags=["ai"])


@router.get("/ai/usage")
def read_ai_usage(current_user: User = Depends(get_current_user)):
    return get_ai_usage_summary()


@router.post("/evidence/{evidence_id}/extract", response_model=AIExtractionResponse)
def run_ai_extraction(
    evidence_id: int,
    force: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    enforce_rate_limit(f"ai_extract:{current_user.id}", max_calls=20, window_seconds=60)
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id).first()
    if not evidence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence not found.")

    product = (
        db.query(Product)
        .filter(Product.id == evidence.product_id, Product.owner_id == current_user.id)
        .first()
    )
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent product not found.")

    # Reuse already-completed extraction to avoid duplicate Gemini API calls/tokens
    if not force and evidence.ai_extraction_status == "completed" and evidence.ai_extracted_json:
        is_vision = (evidence.mime_type or "").lower().startswith("image/") or (evidence.original_filename or "").lower().endswith(".pdf")
        return AIExtractionResponse(
            evidence_id=evidence.id,
            status="completed",
            provider="google-gemini",
            model=settings.gemini_vision_model if is_vision else settings.gemini_model,
            result=AIExtractionResult.model_validate(evidence.ai_extracted_json),
            error=None,
        )

    file_bytes = read_evidence_bytes(evidence.stored_filename, db=db, owner_id=current_user.id)
    extraction = extract_evidence_attributes(
        evidence_id=evidence.id,
        file_bytes=file_bytes,
        original_filename=evidence.original_filename,
        mime_type=evidence.mime_type,
        evidence_type=evidence.evidence_type,
        product_name=product.name,
    )

    evidence.ai_extraction_status = extraction.status
    evidence.ai_error = extraction.error
    evidence.ai_extracted_json = extraction.result.model_dump() if extraction.result else None

    if extraction.status == "completed" and extraction.result:
        # Store extracted attributes as UNCONFIRMED suggestions for seller review
        for item in extraction.result.extracted_attributes:
            attr_name = item.attribute_name.strip().lower()
            attr_val = item.value.strip()
            if not attr_name or not attr_val:
                continue

            existing = (
                db.query(ProductAttribute)
                .filter(
                    ProductAttribute.product_id == product.id,
                    ProductAttribute.attribute_name == attr_name,
                    ProductAttribute.is_confirmed.is_(False),
                )
                .first()
            )
            if existing:
                existing.value = attr_val
                existing.source = "ai_extracted"
                existing.confidence = item.confidence
                existing.evidence_id = evidence.id
            else:
                db.add(
                    ProductAttribute(
                        product_id=product.id,
                        attribute_name=attr_name,
                        value=attr_val,
                        source="ai_extracted",
                        confidence=item.confidence,
                        evidence_id=evidence.id,
                        is_confirmed=False,
                    )
                )

    db.add(
        ActivityLog(
            owner_id=current_user.id,
            entity_type="ai_extraction",
            entity_id=evidence.id,
            action=f"ai_extraction_{extraction.status}",
            summary=(
                f"AI extraction {extraction.status} for '{evidence.original_filename}' "
                f"(Product: {product.sku})."
            ),
        )
    )
    db.commit()
    return extraction
