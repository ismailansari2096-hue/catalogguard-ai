import io
from pathlib import Path
from typing import List
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import AuditIssue, ListingAudit, User
from app.schemas import ListingAuditDetailOut, ListingAuditOut
from app.services.audit_engine import export_corrected_csv, run_listing_audit
from app.services.auth import get_current_user
from app.services.csv_templates import MARKETPLACE_TEMPLATES, get_template
from app.services.storage import delete_audit_csv_file, save_audit_csv

router = APIRouter(prefix="/api/audits", tags=["audits"])


@router.get("/templates")
def list_marketplace_templates():
    return [
        {
            "key": tpl.key,
            "display_name": tpl.display_name,
            "description": tpl.description,
            "sku_column": tpl.sku_column,
            "required_columns": tpl.required_columns,
        }
        for tpl in MARKETPLACE_TEMPLATES.values()
    ]


@router.get("/templates/{template_key}/sample")
def download_sample_template(template_key: str):
    tpl = get_template(template_key)
    if template_key == "marketplace_a":
        csv_content = (
            "seller_sku,item_name,brand_name,category,color_name,material_type,item_dimensions,product_description,claims\n"
            "CG-SHIRT-001,Organic Cotton Classic Shirt,NordicThread,Apparel,Dark Blue,100% Cotton,30 x 22 x 2 cm,Breathable everyday button-down shirt.,Organic\n"
            "CG-JACKET-002,Alpine Shell Jacket,PeakGear,Outerwear,Black,,65 x 50 x 5 cm,Waterproof all-weather outdoor jacket.,Waterproof; Certified\n"
        )
    else:
        csv_content = (
            "sku_id,product_title,brand,vertical,primary_color,fabric_or_material,dimensions_cm,listing_description,certifications_and_claims\n"
            "CG-SHIRT-001,Classic Cotton Shirt,NordicThread,Apparel,Black,Cotton,30x22x2 cm,Tailored cotton shirt for daily wear.,\n"
            "CG-SCARF-003,Royal Mulberry Scarf,LoomCraft,Accessories,Crimson,Pure Silk,180 x 45 cm,Hand-finished pure silk evening scarf.,Pure Silk\n"
        )

    return StreamingResponse(
        io.BytesIO(csv_content.encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{tpl.key}_sample.csv"'},
    )


@router.get("", response_model=List[ListingAuditOut])
def list_audits(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return (
        db.query(ListingAudit)
        .filter(ListingAudit.owner_id == current_user.id)
        .order_by(ListingAudit.created_at.desc(), ListingAudit.id.desc())
        .all()
    )


@router.post("/run", response_model=ListingAuditDetailOut, status_code=status.HTTP_201_CREATED)
async def create_and_run_audit(
    file: UploadFile = File(...),
    marketplace_template: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_template(marketplace_template)
    stored_filename, csv_bytes = await save_audit_csv(file, db=db, owner_id=current_user.id)
    original_name = Path(file.filename or "listings.csv").name

    try:
        audit = run_listing_audit(
            db=db,
            template_key=marketplace_template,
            original_filename=original_name,
            stored_csv_filename=stored_filename,
            csv_bytes=csv_bytes,
            owner_id=current_user.id,
        )
    except Exception:
        delete_audit_csv_file(stored_filename, db=db, owner_id=current_user.id)
        db.commit()
        raise
    issues = (
        db.query(AuditIssue)
        .filter(AuditIssue.audit_id == audit.id)
        .order_by(AuditIssue.row_index.asc(), AuditIssue.id.asc())
        .all()
    )
    return ListingAuditDetailOut(
        **ListingAuditOut.model_validate(audit).model_dump(),
        issues=issues,
    )


@router.get("/{audit_id}", response_model=ListingAuditDetailOut)
def get_audit_detail(
    audit_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    audit = (
        db.query(ListingAudit)
        .filter(ListingAudit.id == audit_id, ListingAudit.owner_id == current_user.id)
        .first()
    )
    if not audit:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audit not found.")

    issues = (
        db.query(AuditIssue)
        .filter(AuditIssue.audit_id == audit.id)
        .order_by(AuditIssue.row_index.asc(), AuditIssue.id.asc())
        .all()
    )
    return ListingAuditDetailOut(
        **ListingAuditOut.model_validate(audit).model_dump(),
        issues=issues,
    )


@router.get("/{audit_id}/export")
def export_audit_csv(
    audit_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    audit = (
        db.query(ListingAudit)
        .filter(ListingAudit.id == audit_id, ListingAudit.owner_id == current_user.id)
        .first()
    )
    if not audit:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audit not found.")

    exported_bytes, export_filename = export_corrected_csv(db, audit)
    safe_dl = (export_filename or "corrected.csv").replace('"', "").replace("\r", "").replace("\n", "")
    return StreamingResponse(
        io.BytesIO(exported_bytes),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{safe_dl}"'},
    )
