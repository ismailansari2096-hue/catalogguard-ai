from datetime import datetime, timezone
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import ActivityLog, ApprovalHistory, AuditIssue, ListingAudit, User
from app.schemas import ApprovalHistoryOut, AuditIssueOut, IssueReviewRequest
from app.services.auth import get_current_user

router = APIRouter(prefix="/api/issues", tags=["approvals"])


@router.post("/{issue_id}/approve", response_model=AuditIssueOut)
def approve_issue(
    issue_id: int,
    payload: IssueReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    issue = (
        db.query(AuditIssue)
        .filter(
            AuditIssue.id == issue_id,
            AuditIssue.audit.has(ListingAudit.owner_id == current_user.id),
        )
        .first()
    )
    if not issue:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audit issue not found.")

    now = datetime.now(timezone.utc)
    if issue.previous_value is None:
        issue.previous_value = issue.marketplace_value

    if payload.custom_correction is not None and payload.custom_correction.strip():
        issue.recommended_correction = payload.custom_correction.strip()

    issue.review_status = "approved"
    issue.reviewed_at = now
    issue.reviewer_note = payload.reviewer_note.strip() if payload.reviewer_note else None

    db.add(
        ApprovalHistory(
            issue_id=issue.id,
            audit_id=issue.audit_id,
            action="approved",
            previous_value=issue.previous_value,
            new_value=issue.recommended_correction,
            reviewer_note=issue.reviewer_note,
        )
    )
    db.add(
        ActivityLog(
            owner_id=current_user.id,
            entity_type="approval",
            entity_id=issue.id,
            action="issue_approved",
            summary=(
                f"Approved {issue.attribute_name} fix for SKU '{issue.sku}' "
                f"('{issue.previous_value or ''}' -> '{issue.recommended_correction or ''}')."
            ),
        )
    )
    db.commit()
    db.refresh(issue)
    return issue


@router.post("/{issue_id}/reject", response_model=AuditIssueOut)
def reject_issue(
    issue_id: int,
    payload: IssueReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    issue = (
        db.query(AuditIssue)
        .filter(
            AuditIssue.id == issue_id,
            AuditIssue.audit.has(ListingAudit.owner_id == current_user.id),
        )
        .first()
    )
    if not issue:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audit issue not found.")

    now = datetime.now(timezone.utc)
    if issue.previous_value is None:
        issue.previous_value = issue.marketplace_value

    issue.review_status = "rejected"
    issue.reviewed_at = now
    issue.reviewer_note = payload.reviewer_note.strip() if payload.reviewer_note else None

    db.add(
        ApprovalHistory(
            issue_id=issue.id,
            audit_id=issue.audit_id,
            action="rejected",
            previous_value=issue.previous_value,
            new_value=issue.previous_value,
            reviewer_note=issue.reviewer_note,
        )
    )
    db.add(
        ActivityLog(
            owner_id=current_user.id,
            entity_type="approval",
            entity_id=issue.id,
            action="issue_rejected",
            summary=f"Rejected {issue.attribute_name} suggestion for SKU '{issue.sku}'; preserved original value.",
        )
    )
    db.commit()
    db.refresh(issue)
    return issue


@router.get("/{issue_id}/history", response_model=List[ApprovalHistoryOut])
def get_issue_history(
    issue_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    issue = (
        db.query(AuditIssue)
        .filter(
            AuditIssue.id == issue_id,
            AuditIssue.audit.has(ListingAudit.owner_id == current_user.id),
        )
        .first()
    )
    if not issue:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audit issue not found.")

    return (
        db.query(ApprovalHistory)
        .filter(ApprovalHistory.issue_id == issue_id)
        .order_by(ApprovalHistory.created_at.desc(), ApprovalHistory.id.desc())
        .all()
    )
