from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple
from sqlalchemy.orm import Session
from app.config import settings
from app.models import AgentFinding, AgentRun, AuditIssue, ListingAudit, Product
from app.services.agent_workflows import AgentFindingDraft, AgentStepResult


def _ensure_aware(dt: Optional[datetime]) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def run_catalog_monitoring_agent(
    db: Session,
    product_id: Optional[int] = None,
    audit_id: Optional[int] = None,
    sla_hours: Optional[int] = None,
    owner_id: Optional[int] = None,
) -> AgentStepResult:
    """
    Deterministic Catalog Monitoring Agent:
      A. Catalog Drift Detection (confirmed Product Master vs marketplace listings)
      B. Recurring Conflict Detection (repeated conflicts per SKU + attribute)
      C. High-Risk Pending Alerts (unresolved high-risk issues & findings)
      D. Review SLA Monitoring (overdue pending reviews beyond configurable threshold)
    Never modifies Product Master, never auto-approves/rejects, and prevents duplicate pending alerts.
    """
    effective_sla = sla_hours if sla_hours is not None else settings.monitoring_sla_hours
    now = datetime.now(timezone.utc)
    sla_cutoff = now - timedelta(hours=effective_sla)

    prod_q = db.query(Product)
    if owner_id is not None:
        prod_q = prod_q.filter(Product.owner_id == owner_id)
    products_by_id: Dict[int, Product] = {p.id: p for p in prod_q.all()}
    if not products_by_id:
        return AgentStepResult(
            agent_name="catalog_monitoring_agent",
            status="completed",
            findings=[],
        )

    issue_query = db.query(AuditIssue)
    if owner_id is not None:
        issue_query = issue_query.filter(AuditIssue.audit.has(ListingAudit.owner_id == owner_id))
    if product_id is not None:
        issue_query = issue_query.filter(AuditIssue.product_id == product_id)
    if audit_id is not None:
        issue_query = issue_query.filter(AuditIssue.audit_id == audit_id)
    all_issues = issue_query.order_by(AuditIssue.created_at.asc()).all()

    finding_query = db.query(AgentFinding).filter(
        AgentFinding.agent_name != "catalog_monitoring_agent"
    )
    if owner_id is not None:
        finding_query = finding_query.filter(AgentFinding.run.has(AgentRun.owner_id == owner_id))
    if product_id is not None:
        finding_query = finding_query.filter(AgentFinding.product_id == product_id)
    non_monitoring_findings = finding_query.order_by(AgentFinding.created_at.asc()).all()

    # Load existing pending monitoring alerts to prevent duplicates
    existing_q = db.query(AgentFinding).filter(
        AgentFinding.agent_name == "catalog_monitoring_agent",
        AgentFinding.review_status == "pending",
    )
    if owner_id is not None:
        existing_q = existing_q.filter(AgentFinding.run.has(AgentRun.owner_id == owner_id))
    existing_pending = existing_q.all()
    existing_by_dedup_key: Dict[Tuple, AgentFinding] = {}
    for ex in existing_pending:
        meta = ex.metadata_json or {}
        d_key = (
            ex.finding_type,
            ex.product_id,
            meta.get("sku"),
            ex.attribute_name,
            ex.current_value,
            ex.recommended_correction,
        )
        existing_by_dedup_key[d_key] = ex

    drafts: List[AgentFindingDraft] = []
    emitted_keys = set(existing_by_dedup_key.keys())

    def _register_alert(
        finding_type: str,
        severity: str,
        risk_score: float,
        prod_id: Optional[int],
        sku: str,
        attribute_name: str,
        expected_val: Optional[str],
        observed_val: Optional[str],
        explanation: str,
        source_refs: List[dict],
        first_dt: datetime,
        last_dt: datetime,
        occurrence_count: int,
        audit_issue_id: Optional[int] = None,
    ) -> None:
        dedup_key = (
            finding_type,
            prod_id,
            sku,
            attribute_name,
            expected_val,
            observed_val,
        )
        if dedup_key in existing_by_dedup_key:
            # Update occurrence count & last_detected_at on existing pending alert without duplicating
            ex = existing_by_dedup_key[dedup_key]
            meta = dict(ex.metadata_json or {})
            meta["occurrence_count"] = max(int(meta.get("occurrence_count", 1)), occurrence_count)
            meta["last_detected_at"] = last_dt.isoformat()
            meta["source_references"] = source_refs
            ex.metadata_json = meta
            return
        if dedup_key in emitted_keys:
            return
        emitted_keys.add(dedup_key)

        drafts.append(
            AgentFindingDraft(
                agent_name="catalog_monitoring_agent",
                finding_type=finding_type,
                attribute_name=attribute_name,
                current_value=expected_val,
                recommended_correction=observed_val,
                risk_score=risk_score,
                confidence=1.0,
                explanation=explanation,
                product_id=prod_id,
                audit_issue_id=audit_issue_id,
                metadata_json={
                    "alert_type": finding_type,
                    "severity": severity,
                    "sku": sku,
                    "expected_value": expected_val,
                    "observed_value": observed_val,
                    "source_references": source_refs,
                    "first_detected_at": first_dt.isoformat(),
                    "last_detected_at": last_dt.isoformat(),
                    "occurrence_count": occurrence_count,
                },
            )
        )

    # A. Catalog Drift Detection (only for confirmed Product Master / confirmed attributes)
    drift_groups: Dict[Tuple, List[AuditIssue]] = defaultdict(list)
    for issue in all_issues:
        if issue.issue_type not in {"exact_conflict", "missing_field", "equivalent_term"}:
            continue
        if not issue.product_id or issue.product_id not in products_by_id:
            continue
        prod = products_by_id[issue.product_id]
        has_confirmed_attr = any(
            a.is_confirmed and a.attribute_name == issue.attribute_name
            for a in prod.attributes
        )
        if not (prod.master_confirmed or has_confirmed_attr):
            continue
        drift_groups[(issue.product_id, issue.sku, issue.attribute_name)].append(issue)

    for (pid, sku, attr_name), grp in drift_groups.items():
        latest = grp[-1]
        first_dt = _ensure_aware(grp[0].created_at)
        last_dt = _ensure_aware(latest.created_at)
        sev = "high" if latest.issue_type in {"exact_conflict", "missing_field"} else "low"
        risk = 85.0 if sev == "high" else 35.0
        _register_alert(
            finding_type="catalog_drift",
            severity=sev,
            risk_score=risk,
            prod_id=pid,
            sku=sku,
            attribute_name=attr_name,
            expected_val=latest.master_value,
            observed_val=latest.marketplace_value,
            explanation=(
                f"Catalog drift detected for SKU '{sku}' on confirmed attribute '{attr_name}': "
                f"marketplace shows '{latest.marketplace_value or '(blank)'}' vs confirmed Product Master '{latest.master_value}'."
            ),
            source_refs=[
                {"type": "audit_issue", "id": i.id, "audit_id": i.audit_id} for i in grp
            ],
            first_dt=first_dt,
            last_dt=last_dt,
            occurrence_count=len(grp),
            audit_issue_id=latest.id,
        )

    # B. Recurring Conflict Detection (2+ exact conflicts for same product, SKU, attribute)
    conflict_groups: Dict[Tuple, List[AuditIssue]] = defaultdict(list)
    for issue in all_issues:
        if issue.issue_type == "exact_conflict":
            conflict_groups[(issue.product_id, issue.sku, issue.attribute_name)].append(issue)

    for (pid, sku, attr_name), grp in conflict_groups.items():
        if len(grp) < 2:
            continue
        latest = grp[-1]
        _register_alert(
            finding_type="recurring_conflict",
            severity="critical",
            risk_score=92.0,
            prod_id=pid,
            sku=sku,
            attribute_name=attr_name,
            expected_val=latest.master_value,
            observed_val=latest.marketplace_value,
            explanation=(
                f"Recurring conflict: '{attr_name}' for SKU '{sku}' has conflicted {len(grp)} times "
                f"across marketplace audits."
            ),
            source_refs=[
                {"type": "audit_issue", "id": i.id, "audit_id": i.audit_id} for i in grp
            ],
            first_dt=_ensure_aware(grp[0].created_at),
            last_dt=_ensure_aware(latest.created_at),
            occurrence_count=len(grp),
            audit_issue_id=latest.id,
        )

    # C. High-Risk Pending Alerts (unresolved high-severity AuditIssues & high-risk AgentFindings)
    for issue in all_issues:
        if issue.review_status == "pending" and issue.severity == "high":
            is_claim = issue.issue_type == "unsupported_claim"
            sev = "critical" if is_claim else "high"
            risk = 95.0 if is_claim else 80.0
            dt = _ensure_aware(issue.created_at)
            _register_alert(
                finding_type="high_risk_pending",
                severity=sev,
                risk_score=risk,
                prod_id=issue.product_id,
                sku=issue.sku,
                attribute_name=issue.attribute_name,
                expected_val=issue.master_value,
                observed_val=issue.marketplace_value,
                explanation=(
                    f"Unresolved high-risk {issue.issue_type.replace('_', ' ')} for SKU '{issue.sku}' "
                    f"({issue.attribute_name}) requires seller review."
                ),
                source_refs=[{"type": "audit_issue", "id": issue.id, "audit_id": issue.audit_id}],
                first_dt=dt,
                last_dt=dt,
                occurrence_count=1,
                audit_issue_id=issue.id,
            )

    for f in non_monitoring_findings:
        if f.review_status == "pending" and f.risk_score >= 75.0:
            prod = products_by_id.get(f.product_id) if f.product_id else None
            sku = prod.sku if prod else f"Product#{f.product_id or 'N/A'}"
            sev = "critical" if f.risk_score >= 90.0 else "high"
            dt = _ensure_aware(f.created_at)
            _register_alert(
                finding_type="high_risk_pending",
                severity=sev,
                risk_score=f.risk_score,
                prod_id=f.product_id,
                sku=sku,
                attribute_name=f.attribute_name,
                expected_val=f.current_value,
                observed_val=f.recommended_correction,
                explanation=f"Unresolved high-risk finding from {f.agent_name.replace('_', ' ')}: {f.explanation}",
                source_refs=[{"type": "agent_finding", "id": f.id, "run_id": f.run_id}],
                first_dt=dt,
                last_dt=dt,
                occurrence_count=1,
                audit_issue_id=f.audit_issue_id,
            )

    # D. Review SLA Monitoring (pending items older than sla_hours)
    for issue in all_issues:
        created = _ensure_aware(issue.created_at)
        if issue.review_status == "pending" and created < sla_cutoff:
            hours_pending = int((now - created).total_seconds() // 3600)
            _register_alert(
                finding_type="sla_overdue",
                severity="high",
                risk_score=85.0,
                prod_id=issue.product_id,
                sku=issue.sku,
                attribute_name=issue.attribute_name,
                expected_val=issue.master_value,
                observed_val=issue.marketplace_value,
                explanation=(
                    f"Review SLA breached: issue for SKU '{issue.sku}' ({issue.attribute_name}) "
                    f"has been pending for {hours_pending}h (threshold: {effective_sla}h)."
                ),
                source_refs=[{"type": "audit_issue", "id": issue.id, "audit_id": issue.audit_id}],
                first_dt=created,
                last_dt=now,
                occurrence_count=1,
                audit_issue_id=issue.id,
            )

    for f in non_monitoring_findings:
        created = _ensure_aware(f.created_at)
        if f.review_status == "pending" and created < sla_cutoff:
            prod = products_by_id.get(f.product_id) if f.product_id else None
            sku = prod.sku if prod else f"Product#{f.product_id or 'N/A'}"
            hours_pending = int((now - created).total_seconds() // 3600)
            _register_alert(
                finding_type="sla_overdue",
                severity="high",
                risk_score=85.0,
                prod_id=f.product_id,
                sku=sku,
                attribute_name=f.attribute_name,
                expected_val=f.current_value,
                observed_val=f.recommended_correction,
                explanation=(
                    f"Review SLA breached: {f.agent_name.replace('_', ' ')} finding for '{f.attribute_name}' "
                    f"has been pending for {hours_pending}h (threshold: {effective_sla}h)."
                ),
                source_refs=[{"type": "agent_finding", "id": f.id, "run_id": f.run_id}],
                first_dt=created,
                last_dt=now,
                occurrence_count=1,
                audit_issue_id=f.audit_issue_id,
            )

    return AgentStepResult(
        agent_name="catalog_monitoring_agent",
        status="completed",
        findings=drafts,
    )
