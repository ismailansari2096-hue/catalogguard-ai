import time
from datetime import datetime, timezone
from typing import Callable, Optional
from fastapi import BackgroundTasks, HTTPException, status
from sqlalchemy.orm import Session
from app.config import settings
from app.database import SessionLocal
from app.models import ActivityLog, AgentFinding, AgentRun, AgentStepLog, ListingAudit, Product
from app.schemas import AgentRunCreateRequest
from app.services.agent_workflows import (
    AgentStepResult,
    run_catalog_audit_agent,
    run_claim_verification_agent,
    run_evidence_intelligence_agent,
)
from app.services.catalog_monitoring_agent import run_catalog_monitoring_agent
from app.services.catalog_risk_intelligence import run_catalog_risk_intelligence_agent
from app.services.listing_optimization_agent import run_listing_optimization_agent
from app.services.visual_intelligence_agent import run_visual_intelligence_agent


def create_agent_run(
    db: Session,
    payload: AgentRunCreateRequest,
    owner_id: Optional[int] = None,
) -> tuple[AgentRun, bool]:
    """
    Validates target entities, enforces idempotency_key deduplication, and persists a queued AgentRun.
    Returns (run, already_existed).
    """
    if (
        payload.workflow_type not in {"catalog_monitoring", "catalog_risk_intelligence"}
        and payload.product_id is None
        and payload.audit_id is None
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Either product_id or audit_id must be provided.",
        )

    if payload.product_id is not None:
        q = db.query(Product).filter(Product.id == payload.product_id)
        if owner_id is not None:
            q = q.filter(Product.owner_id == owner_id)
        if not q.first():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    if payload.audit_id is not None:
        q = db.query(ListingAudit).filter(ListingAudit.id == payload.audit_id)
        if owner_id is not None:
            q = q.filter(ListingAudit.owner_id == owner_id)
        if not q.first():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing audit not found.")

    if payload.idempotency_key:
        key = payload.idempotency_key.strip()
        q = db.query(AgentRun).filter(AgentRun.idempotency_key == key)
        if owner_id is not None:
            q = q.filter(AgentRun.owner_id == owner_id)
        existing = q.first()
        if existing:
            return existing, True
    else:
        key = None

    run = AgentRun(
        owner_id=owner_id,
        product_id=payload.product_id,
        audit_id=payload.audit_id,
        workflow_type=payload.workflow_type,
        status="queued",
        idempotency_key=key,
        overall_risk_score=0.0,
        summary="Queued for MasterOrchestrator execution.",
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run, False


def dispatch_agent_run(
    db: Session,
    run: AgentRun,
    background_tasks: Optional[BackgroundTasks] = None,
    target_marketplace: str = "marketplace_a",
) -> AgentRun:
    """
    Executes an AgentRun synchronously in serverless mode (e.g. Vercel) so work
    never gets dropped after HTTP response, or via BackgroundTasks in Uvicorn/Docker.
    """
    if settings.is_serverless or background_tasks is None:
        execute_agent_run(run.id, target_marketplace=target_marketplace)
        db.refresh(run)
        return run

    background_tasks.add_task(
        execute_agent_run,
        run.id,
        target_marketplace=target_marketplace,
    )
    return run


def execute_agent_run(
    run_id: int,
    db_factory: Callable[[], Session] = SessionLocal,
    target_marketplace: str = "marketplace_a",
) -> None:
    """
    Deterministic state-machine execution for an AgentRun.
    Runs steps sequentially; continues deterministic steps even if optional AI step fails.
    """
    db = db_factory()
    try:
        run = db.query(AgentRun).filter(AgentRun.id == run_id).first()
        if not run:
            return
        if run.status in {"running", "completed", "partial_failed"}:
            return

        run.status = "running"
        run.started_at = datetime.now(timezone.utc)
        db.commit()

        if run.workflow_type == "visual_audit":
            step_definitions = [
                ("visual_intelligence_agent", True, run_visual_intelligence_agent),
            ]
        elif run.workflow_type == "listing_optimization":
            step_definitions = [
                (
                    "listing_optimization_agent",
                    True,
                    lambda d, pid, aid: run_listing_optimization_agent(d, pid, aid, target_marketplace),
                ),
                ("claim_verification_agent", False, run_claim_verification_agent),
            ]
        elif run.workflow_type == "catalog_monitoring":
            step_definitions = [
                (
                    "catalog_monitoring_agent",
                    False,
                    lambda d, pid, aid: run_catalog_monitoring_agent(d, pid, aid, owner_id=run.owner_id),
                ),
            ]
        elif run.workflow_type == "catalog_risk_intelligence":
            step_definitions = [
                (
                    "catalog_risk_intelligence_agent",
                    False,
                    lambda d, pid, aid: run_catalog_risk_intelligence_agent(d, pid, aid, owner_id=run.owner_id),
                ),
            ]
        elif run.workflow_type == "product_intelligence":
            step_definitions = [
                ("evidence_intelligence_agent", True, run_evidence_intelligence_agent),
                ("visual_intelligence_agent", True, run_visual_intelligence_agent),
                ("catalog_audit_agent", False, run_catalog_audit_agent),
                ("claim_verification_agent", False, run_claim_verification_agent),
            ]
        else:
            step_definitions = [
                ("evidence_intelligence_agent", True, run_evidence_intelligence_agent),
                ("catalog_audit_agent", False, run_catalog_audit_agent),
                ("claim_verification_agent", False, run_claim_verification_agent),
            ]

        all_findings = []
        optional_failed = False
        required_failed = False

        for agent_name, is_optional, fn in step_definitions:
            t0 = time.monotonic()
            try:
                step_res: AgentStepResult = fn(db, run.product_id, run.audit_id)
            except Exception as exc:
                step_res = AgentStepResult(
                    agent_name=agent_name,
                    status="failed",
                    findings=[],
                    error_message=f"Step error ({type(exc).__name__})",
                )
            duration_ms = int((time.monotonic() - t0) * 1000)

            db.add(
                AgentStepLog(
                    run_id=run.id,
                    agent_name=agent_name,
                    status=step_res.status,
                    duration_ms=duration_ms,
                    error_message=step_res.error_message,
                )
            )
            all_findings.extend(step_res.findings)

            if step_res.status == "failed":
                if is_optional:
                    optional_failed = True
                else:
                    required_failed = True

        for f in all_findings:
            db.add(
                AgentFinding(
                    run_id=run.id,
                    product_id=f.product_id,
                    audit_issue_id=f.audit_issue_id,
                    evidence_id=f.evidence_id,
                    agent_name=f.agent_name,
                    finding_type=f.finding_type,
                    attribute_name=f.attribute_name,
                    current_value=f.current_value,
                    recommended_correction=f.recommended_correction,
                    risk_score=f.risk_score,
                    confidence=f.confidence,
                    explanation=f.explanation,
                    metadata_json=f.metadata_json,
                    review_status="pending",
                )
            )

        if required_failed:
            run.status = "failed"
        elif optional_failed:
            run.status = "partial_failed"
        else:
            run.status = "completed"

        run.overall_risk_score = max((f.risk_score for f in all_findings), default=0.0)
        run.summary = (
            f"Completed {run.workflow_type} with {len(all_findings)} finding(s); "
            f"overall risk score {run.overall_risk_score:.0f}/100."
        )
        run.completed_at = datetime.now(timezone.utc)

        db.add(
            ActivityLog(
                owner_id=run.owner_id,
                entity_type="agent_run",
                entity_id=run.id,
                action=f"agent_run_{run.status}",
                summary=run.summary,
            )
        )
        db.commit()
    finally:
        db.close()


def recover_stale_agent_runs(db_factory: Callable[[], Session] = SessionLocal) -> int:
    """
    Marks any runs left in 'queued' or 'running' from a prior crashed/restarted process as 'failed'
    so they never remain permanently stuck and never re-execute an idempotent run twice.
    """
    db = db_factory()
    try:
        stale_runs = (
            db.query(AgentRun)
            .filter(AgentRun.status.in_(["queued", "running"]))
            .all()
        )
        now = datetime.now(timezone.utc)
        for run in stale_runs:
            prev = run.status
            run.status = "failed"
            run.completed_at = now
            run.summary = f"Run interrupted while '{prev}' during server restart; please start a new run."
        if stale_runs:
            db.commit()
        return len(stale_runs)
    finally:
        db.close()
