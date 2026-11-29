from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.models import AgentFinding, AgentRun, Product, User
from app.schemas import AgentFindingOut, AgentRunCreateRequest, AgentRunOut
from app.services.agent_orchestrator import create_agent_run, dispatch_agent_run
from app.services.auth import get_current_user
from app.services.rate_limit import enforce_rate_limit

router = APIRouter(prefix="/api/monitoring", tags=["monitoring"])


class MonitoringRunRequest(BaseModel):
    product_id: Optional[int] = Field(default=None, gt=0)
    idempotency_key: Optional[str] = Field(default=None, max_length=120)


@router.post("/runs", response_model=AgentRunOut, status_code=status.HTTP_202_ACCEPTED)
def start_monitoring_run(
    payload: MonitoringRunRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    enforce_rate_limit(f"agent_run:{current_user.id}", max_calls=30, window_seconds=60)
    req = AgentRunCreateRequest(
        workflow_type="catalog_monitoring",
        product_id=payload.product_id,
        idempotency_key=payload.idempotency_key,
    )
    run, already_existed = create_agent_run(db, req, owner_id=current_user.id)
    if not already_existed:
        run = dispatch_agent_run(db, run, background_tasks=background_tasks)
    return run


@router.get("/summary")
def get_monitoring_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    alerts = (
        db.query(AgentFinding)
        .filter(
            AgentFinding.agent_name == "catalog_monitoring_agent",
            AgentFinding.run.has(AgentRun.owner_id == current_user.id),
        )
        .order_by(AgentFinding.created_at.desc(), AgentFinding.id.desc())
        .all()
    )
    active = [a for a in alerts if a.review_status == "pending"]
    critical = [a for a in active if (a.metadata_json or {}).get("severity") == "critical"]
    high_risk_pending = [a for a in active if a.finding_type == "high_risk_pending"]
    recurring_conflicts = [a for a in active if a.finding_type == "recurring_conflict"]
    overdue_reviews = [a for a in active if a.finding_type == "sla_overdue"]
    recent_drift = [a for a in active if a.finding_type == "catalog_drift"][:5]

    return {
        "total_active_alerts": len(active),
        "critical_alerts": len(critical),
        "high_risk_pending": len(high_risk_pending),
        "recurring_conflicts": len(recurring_conflicts),
        "overdue_reviews": len(overdue_reviews),
        "sla_hours": settings.monitoring_sla_hours,
        "recent_drift": [AgentFindingOut.model_validate(a).model_dump() for a in recent_drift],
    }


@router.get("/alerts", response_model=List[AgentFindingOut])
def list_monitoring_alerts(
    severity: Optional[str] = Query(default=None),
    alert_type: Optional[str] = Query(default=None),
    review_status: Optional[str] = Query(default=None),
    sku: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(AgentFinding).filter(
        AgentFinding.agent_name == "catalog_monitoring_agent",
        AgentFinding.run.has(AgentRun.owner_id == current_user.id),
    )
    if alert_type:
        query = query.filter(AgentFinding.finding_type == alert_type)
    if review_status:
        query = query.filter(AgentFinding.review_status == review_status)

    rows = query.order_by(AgentFinding.risk_score.desc(), AgentFinding.id.desc()).all()
    if severity:
        rows = [r for r in rows if (r.metadata_json or {}).get("severity") == severity]
    if sku:
        term = sku.strip().lower()
        rows = [r for r in rows if term in str((r.metadata_json or {}).get("sku", "")).lower()]
    return rows


@router.get("/alerts/{alert_id}", response_model=AgentFindingOut)
def get_monitoring_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    alert = (
        db.query(AgentFinding)
        .filter(
            AgentFinding.id == alert_id,
            AgentFinding.agent_name == "catalog_monitoring_agent",
            AgentFinding.run.has(AgentRun.owner_id == current_user.id),
        )
        .first()
    )
    if not alert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Monitoring alert not found.")
    return alert


@router.get("/affected-products")
def list_affected_products(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    active_alerts = (
        db.query(AgentFinding)
        .filter(
            AgentFinding.agent_name == "catalog_monitoring_agent",
            AgentFinding.review_status == "pending",
            AgentFinding.product_id.isnot(None),
            AgentFinding.run.has(AgentRun.owner_id == current_user.id),
        )
        .all()
    )
    counts: dict[int, int] = {}
    for a in active_alerts:
        if a.product_id is not None:
            counts[a.product_id] = counts.get(a.product_id, 0) + 1

    if not counts:
        return []
    products = (
        db.query(Product)
        .filter(Product.owner_id == current_user.id, Product.id.in_(counts.keys()))
        .all()
    )
    return [
        {
            "product_id": p.id,
            "sku": p.sku,
            "name": p.name,
            "category": p.category,
            "active_alerts": counts.get(p.id, 0),
        }
        for p in products
    ]
