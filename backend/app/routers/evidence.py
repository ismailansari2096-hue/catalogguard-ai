from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import ActivityLog, Evidence, Product, User
from app.schemas import EvidenceOut
from app.services.auth import get_current_user
from app.services.storage import (
    delete_evidence_file,
    link_stored_file_evidence,
    read_evidence_bytes,
    save_evidence_file,
)

router = APIRouter(prefix="/api", tags=["evidence"])

VALID_EVIDENCE_TYPES = {
    "product_image",
    "label_tag",
    "supplier_spec",
    "invoice",
    "certificate",
}


@router.post(
    "/products/{product_id}/evidence",
    response_model=EvidenceOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_evidence(
    product_id: int,
    file: UploadFile = File(...),
    evidence_type: str = Form(default="product_image"),
    notes: str = Form(default=""),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    product = (
        db.query(Product)
        .filter(Product.id == product_id, Product.owner_id == current_user.id)
        .first()
    )
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    ev_type = evidence_type.strip().lower()
    if ev_type not in VALID_EVIDENCE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid evidence_type '{ev_type}'. Allowed: {', '.join(sorted(VALID_EVIDENCE_TYPES))}",
        )

    stored_filename, mime_type, size_bytes = await save_evidence_file(
        file, db=db, owner_id=current_user.id
    )
    original_name = Path(file.filename or "evidence").name

    evidence = Evidence(
        product_id=product.id,
        evidence_type=ev_type,
        original_filename=original_name,
        stored_filename=stored_filename,
        mime_type=mime_type,
        file_size_bytes=size_bytes,
        notes=notes.strip(),
        ai_extraction_status="pending",
    )
    db.add(evidence)
    db.flush()
    link_stored_file_evidence(db, stored_filename, evidence.id)

    db.add(
        ActivityLog(
            owner_id=current_user.id,
            entity_type="evidence",
            entity_id=evidence.id,
            action="evidence_uploaded",
            summary=f"Uploaded {ev_type} '{original_name}' for product '{product.name}'.",
        )
    )
    db.commit()
    db.refresh(evidence)
    return evidence


@router.get("/evidence/{evidence_id}/file")
def get_evidence_file(
    evidence_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    evidence = (
        db.query(Evidence)
        .filter(Evidence.id == evidence_id, Evidence.product.has(Product.owner_id == current_user.id))
        .first()
    )
    if not evidence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence not found.")

    data = read_evidence_bytes(evidence.stored_filename, db=db, owner_id=current_user.id)
    safe_dl = (evidence.original_filename or "evidence").replace('"', "").replace("\r", "").replace("\n", "")
    return Response(
        content=data,
        media_type=evidence.mime_type,
        headers={"Content-Disposition": f'inline; filename="{safe_dl}"'},
    )


@router.delete("/evidence/{evidence_id}")
def delete_evidence(
    evidence_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    evidence = (
        db.query(Evidence)
        .filter(Evidence.id == evidence_id, Evidence.product.has(Product.owner_id == current_user.id))
        .first()
    )
    if not evidence:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence not found.")

    stored = evidence.stored_filename
    original = evidence.original_filename
    db.delete(evidence)
    db.add(
        ActivityLog(
            owner_id=current_user.id,
            entity_type="evidence",
            entity_id=evidence_id,
            action="evidence_deleted",
            summary=f"Deleted evidence '{original}'.",
        )
    )
    db.commit()
    delete_evidence_file(stored, db=db, owner_id=current_user.id)
    db.commit()
    return {"deleted": True, "id": evidence_id}
