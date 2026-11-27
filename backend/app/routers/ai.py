from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import ActivityLog, Evidence, Product, ProductAttribute
from app.schemas import AIExtractionResponse
from app.services.gemini_service import extract_evidence_attributes
from app.services.storage import get_evidence_file_path

router = APIRouter(prefix="/api", tags=["ai"])


@router.post("/evidence/{evidence_id}/extract", response_model=AIExtractionResponse)
def run_ai_extraction(evidence_id: int, db: Session = Depends(get_db)):
    evidence = db.query(Evidence).filter(Evidence.id == evidence_id).first()
    if not evidence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence not found.")

    product = db.query(Product).filter(Product.id == evidence.product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent product not found.")

    file_path = get_evidence_file_path(evidence.stored_filename)
    extraction = extract_evidence_attributes(
        evidence_id=evidence.id,
        file_path=file_path,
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
