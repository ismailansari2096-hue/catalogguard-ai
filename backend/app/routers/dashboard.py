from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.models import ActivityLog, AuditIssue, Evidence, ListingAudit, Product, User
from app.schemas import DashboardStatsOut
from app.services.auth import get_current_user

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/dashboard", response_model=DashboardStatsOut)
def get_dashboard_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    uid = current_user.id
    total_products = (
        db.query(func.count(Product.id)).filter(Product.owner_id == uid).scalar() or 0
    )
    confirmed_products = (
        db.query(func.count(Product.id))
        .filter(Product.owner_id == uid, Product.master_confirmed.is_(True))
        .scalar()
        or 0
    )
    total_evidence = (
        db.query(func.count(Evidence.id))
        .filter(Evidence.product.has(Product.owner_id == uid))
        .scalar()
        or 0
    )
    total_audits = (
        db.query(func.count(ListingAudit.id))
        .filter(ListingAudit.owner_id == uid)
        .scalar()
        or 0
    )
    total_audited_listings = (
        db.query(func.sum(ListingAudit.total_rows))
        .filter(ListingAudit.owner_id == uid)
        .scalar()
        or 0
    )

    owner_issue = AuditIssue.audit.has(ListingAudit.owner_id == uid)
    issues_detected = db.query(func.count(AuditIssue.id)).filter(owner_issue).scalar() or 0
    pending_issues = (
        db.query(func.count(AuditIssue.id))
        .filter(owner_issue, AuditIssue.review_status == "pending")
        .scalar()
        or 0
    )
    approved_issues = (
        db.query(func.count(AuditIssue.id))
        .filter(owner_issue, AuditIssue.review_status == "approved")
        .scalar()
        or 0
    )
    rejected_issues = (
        db.query(func.count(AuditIssue.id))
        .filter(owner_issue, AuditIssue.review_status == "rejected")
        .scalar()
        or 0
    )

    missing_attributes = (
        db.query(func.count(AuditIssue.id))
        .filter(owner_issue, AuditIssue.issue_type == "missing_field")
        .scalar()
        or 0
    )
    exact_conflicts = (
        db.query(func.count(AuditIssue.id))
        .filter(owner_issue, AuditIssue.issue_type == "exact_conflict")
        .scalar()
        or 0
    )
    equivalent_terms = (
        db.query(func.count(AuditIssue.id))
        .filter(owner_issue, AuditIssue.issue_type == "equivalent_term")
        .scalar()
        or 0
    )
    unsupported_claims = (
        db.query(func.count(AuditIssue.id))
        .filter(owner_issue, AuditIssue.issue_type == "unsupported_claim")
        .scalar()
        or 0
    )

    recent_activity = (
        db.query(ActivityLog)
        .filter(ActivityLog.owner_id == uid)
        .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(12)
        .all()
    )

    return DashboardStatsOut(
        total_products=total_products,
        confirmed_products=confirmed_products,
        total_evidence=total_evidence,
        total_audited_listings=int(total_audited_listings),
        total_audits=total_audits,
        issues_detected=issues_detected,
        pending_issues=pending_issues,
        approved_issues=approved_issues,
        rejected_issues=rejected_issues,
        missing_attributes=missing_attributes,
        exact_conflicts=exact_conflicts,
        equivalent_terms=equivalent_terms,
        unsupported_claims=unsupported_claims,
        gemini_configured=settings.gemini_configured,
        recent_activity=recent_activity,
    )
