from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import (
    ActivityLog,
    AgentFinding,
    AgentRun,
    AgentStepLog,
    ApprovalHistory,
    AuditIssue,
    User,
)
from app.schemas import (
    AgentFindingOut,
    AgentFindingReviewRequest,
    AgentRunCreateRequest,
    AgentRunDetailOut,
    AgentRunOut,
    ApprovalHistoryOut,
)
from app.services.agent_orchestrator import create_agent_run, dispatch_agent_run
from app.services.auth import get_current_user
from app.services.rate_limit import enforce_rate_limit

router = APIRouter(prefix="/api/agents", tags=["agents"])


@router.post("/runs", response_model=AgentRunOut, status_code=status.HTTP_202_ACCEPTED)
def start_agent_run(
    payload: AgentRunCreateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    enforce_rate_limit(f"agent_run:{current_user.id}", max_calls=30, window_seconds=60)
    run, already_existed = create_agent_run(db, payload, owner_id=current_user.id)
    if not already_existed:
        run = dispatch_agent_run(
            db,
            run,
            background_tasks=background_tasks,
            target_marketplace=payload.target_marketplace or "marketplace_a",
        )
    return run


@router.get("/runs", response_model=List[AgentRunOut])
def list_agent_runs(
    product_id: Optional[int] = Query(default=None),
    audit_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(AgentRun).filter(AgentRun.owner_id == current_user.id)
    if product_id is not None:
        query = query.filter(AgentRun.product_id == product_id)
    if audit_id is not None:
        query = query.filter(AgentRun.audit_id == audit_id)
    return query.order_by(AgentRun.created_at.desc(), AgentRun.id.desc()).all()


@router.get("/runs/{run_id}", response_model=AgentRunDetailOut)
def get_agent_run(
    run_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    run = (
        db.query(AgentRun)
        .filter(AgentRun.id == run_id, AgentRun.owner_id == current_user.id)
        .first()
    )
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent run not found.")

    steps = (
        db.query(AgentStepLog)
        .filter(AgentStepLog.run_id == run.id)
        .order_by(AgentStepLog.id.asc())
        .all()
    )
    findings = (
        db.query(AgentFinding)
        .filter(AgentFinding.run_id == run.id)
        .order_by(AgentFinding.risk_score.desc(), AgentFinding.id.asc())
        .all()
    )
    return AgentRunDetailOut(
        **AgentRunOut.model_validate(run).model_dump(),
        steps=steps,
        findings=findings,
    )


@router.post("/findings/{finding_id}/approve", response_model=AgentFindingOut)
def approve_finding(
    finding_id: int,
    payload: AgentFindingReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    finding = (
        db.query(AgentFinding)
        .filter(
            AgentFinding.id == finding_id,
            AgentFinding.run.has(AgentRun.owner_id == current_user.id),
        )
        .first()
    )
    if not finding:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent finding not found.")

    # Idempotency: repeated approval does not re-apply or duplicate history
    if finding.review_status == "approved":
        return finding

    if payload.custom_correction is not None:
        cleaned = payload.custom_correction.strip()
        if not cleaned and finding.finding_type != "unsupported_claim":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Custom correction cannot be blank for attribute findings.",
            )
        finding.recommended_correction = cleaned

    now = datetime.now(timezone.utc)
    prev_val = finding.current_value
    finding.review_status = "approved"
    finding.reviewed_at = now
    note = payload.reviewer_note.strip() if payload.reviewer_note else None

    # Never set Product.master_confirmed=True or overwrite confirmed ProductAttributes automatically.
    # Always record seller decision in ApprovalHistory (whether linked to an AuditIssue or standalone finding).
    issue_id = None
    audit_id = None
    if finding.audit_issue_id:
        issue = db.query(AuditIssue).filter(AuditIssue.id == finding.audit_issue_id).first()
        if issue and issue.review_status != "approved":
            if issue.previous_value is None:
                issue.previous_value = issue.marketplace_value
            if finding.recommended_correction is not None:
                issue.recommended_correction = finding.recommended_correction
            issue.review_status = "approved"
            issue.reviewed_at = now
            issue.reviewer_note = note
            issue_id = issue.id
            audit_id = issue.audit_id
            prev_val = issue.previous_value

    db.add(
        ApprovalHistory(
            issue_id=issue_id,
            audit_id=audit_id,
            finding_id=finding.id,
            action="approved",
            previous_value=prev_val,
            new_value=finding.recommended_correction,
            reviewer_note=note,
        )
    )

    db.add(
        ActivityLog(
            owner_id=current_user.id,
            entity_type="agent_finding",
            entity_id=finding.id,
            action="finding_approved",
            summary=f"Approved {finding.agent_name} finding for '{finding.attribute_name}'.",
        )
    )
    db.commit()
    db.refresh(finding)
    return finding


@router.post("/findings/{finding_id}/reject", response_model=AgentFindingOut)
def reject_finding(
    finding_id: int,
    payload: AgentFindingReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    finding = (
        db.query(AgentFinding)
        .filter(
            AgentFinding.id == finding_id,
            AgentFinding.run.has(AgentRun.owner_id == current_user.id),
        )
        .first()
    )
    if not finding:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent finding not found.")

    # Idempotency: repeated rejection preserves state without duplicating history
    if finding.review_status == "rejected":
        return finding

    now = datetime.now(timezone.utc)
    prev_val = finding.current_value
    finding.review_status = "rejected"
    finding.reviewed_at = now
    note = payload.reviewer_note.strip() if payload.reviewer_note else None

    issue_id = None
    audit_id = None
    if finding.audit_issue_id:
        issue = db.query(AuditIssue).filter(AuditIssue.id == finding.audit_issue_id).first()
        if issue and issue.review_status != "rejected":
            if issue.previous_value is None:
                issue.previous_value = issue.marketplace_value
            issue.review_status = "rejected"
            issue.reviewed_at = now
            issue.reviewer_note = note
            issue_id = issue.id
            audit_id = issue.audit_id
            prev_val = issue.previous_value

    db.add(
        ApprovalHistory(
            issue_id=issue_id,
            audit_id=audit_id,
            finding_id=finding.id,
            action="rejected",
            previous_value=prev_val,
            new_value=prev_val,
            reviewer_note=note,
        )
    )

    db.add(
        ActivityLog(
            owner_id=current_user.id,
            entity_type="agent_finding",
            entity_id=finding.id,
            action="finding_rejected",
            summary=f"Rejected {finding.agent_name} finding for '{finding.attribute_name}'; preserved original value.",
        )
    )
    db.commit()
    db.refresh(finding)
    return finding


@router.get("/findings/{finding_id}/history", response_model=List[ApprovalHistoryOut])
def get_finding_history(
    finding_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    finding = (
        db.query(AgentFinding)
        .filter(
            AgentFinding.id == finding_id,
            AgentFinding.run.has(AgentRun.owner_id == current_user.id),
        )
        .first()
    )
    if not finding:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent finding not found.")

    return (
        db.query(ApprovalHistory)
        .filter(ApprovalHistory.finding_id == finding_id)
        .order_by(ApprovalHistory.created_at.desc(), ApprovalHistory.id.desc())
        .all()
    )
