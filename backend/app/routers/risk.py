from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import AuditIssue, ListingAudit, Product, User
from app.schemas import AgentRunCreateRequest, AgentRunOut
from app.services.agent_orchestrator import create_agent_run, dispatch_agent_run
from app.services.auth import get_current_user
from app.services.catalog_risk_intelligence import (
    compute_catalog_risk_summary,
    compute_product_risk,
)
from app.services.rate_limit import enforce_rate_limit

router = APIRouter(prefix="/api/risk", tags=["risk"])


class RiskAnalyzeRequest(BaseModel):
    product_id: Optional[int] = Field(default=None, gt=0)
    idempotency_key: Optional[str] = Field(default=None, max_length=120)


@router.post("/analyze", response_model=AgentRunOut, status_code=status.HTTP_202_ACCEPTED)
def analyze_catalog_risk(
    payload: RiskAnalyzeRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    enforce_rate_limit(f"agent_run:{current_user.id}", max_calls=30, window_seconds=60)
    req = AgentRunCreateRequest(
        workflow_type="catalog_risk_intelligence",
        product_id=payload.product_id,
        idempotency_key=payload.idempotency_key,
    )
    run, already_existed = create_agent_run(db, req, owner_id=current_user.id)
    if not already_existed:
        run = dispatch_agent_run(db, run, background_tasks=background_tasks)
    return run


@router.get("/summary")
def get_risk_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return compute_catalog_risk_summary(db, owner_id=current_user.id)


@router.get("/products")
def list_prioritized_products(
    risk_level: Optional[str] = Query(default=None),
    marketplace: Optional[str] = Query(default=None),
    issue_category: Optional[str] = Query(default=None),
    review_status: Optional[str] = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    products = db.query(Product).filter(Product.owner_id == current_user.id).all()
    assessments = [compute_product_risk(db, p) for p in products]

    if risk_level:
        rl = risk_level.strip().lower()
        assessments = [a for a in assessments if a["risk_level"].lower() == rl]

    if marketplace:
        mp = marketplace.strip().lower()
        assessments = [
            a
            for a in assessments
            if any((f.get("marketplace") or "").lower() == mp for f in a["factors"])
        ]

    if issue_category:
        cat = issue_category.strip().lower()
        assessments = [
            a
            for a in assessments
            if any((f.get("category") or "").lower() == cat for f in a["factors"])
        ]

    if review_status:
        rs = review_status.strip().lower()
        if rs == "pending":
            assessments = [
                a for a in assessments if any(f.get("review_status") == "pending" for f in a["factors"])
            ]
        elif rs == "clean":
            assessments = [a for a in assessments if a["unresolved_issues_count"] == 0]

    assessments.sort(key=lambda x: (-x["risk_score"], x["product_id"]))
    total = len(assessments)
    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "items": assessments[skip : skip + limit],
    }


@router.get("/products/{product_id}")
def get_product_risk_detail(
    product_id: int,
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
    return compute_product_risk(db, product)


@router.get("/factors/{product_id}")
def get_product_risk_factors(
    product_id: int,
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
    return compute_product_risk(db, product)["factors"]
