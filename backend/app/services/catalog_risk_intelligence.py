from datetime import datetime, timezone
from typing import Dict, List, Optional, Set, Tuple
from sqlalchemy.orm import Session
from app.models import AgentFinding, AgentRun, AuditIssue, ListingAudit, Product
from app.services.agent_workflows import AgentFindingDraft, AgentStepResult

# Configurable deterministic risk weights (0-100 scale)
RISK_WEIGHTS: Dict[str, float] = {
    "unsupported_claim": 25.0,
    "exact_conflict": 20.0,
    "visual_mismatch": 18.0,
    "recurring_conflict": 15.0,
    "sla_overdue": 12.0,
    "missing_field": 10.0,
    "missing_evidence": 15.0,
    "unconfirmed_master": 15.0,
    "equivalent_term": 5.0,
}

CATEGORY_CAPS: Dict[str, float] = {
    "unsupported_claim": 35.0,
    "exact_conflict": 30.0,
    "visual_mismatch": 25.0,
    "missing_field": 20.0,
}

VISUAL_MISMATCH_TYPES = {
    "visual_color_mismatch",
    "visual_design_mismatch",
    "visual_product_type_mismatch",
    "visual_variant_inconsistency",
    "multi_image_inconsistency",
}


def classify_risk_level(score: float) -> str:
    if score >= 75.0:
        return "Critical"
    if score >= 50.0:
        return "High"
    if score >= 25.0:
        return "Medium"
    return "Low"


def classify_health_level(score: float, total_products: int) -> str:
    if total_products == 0:
        return "No Products"
    if score >= 80.0:
        return "Healthy"
    if score >= 55.0:
        return "Needs Attention"
    if score >= 30.0:
        return "At Risk"
    return "Critical"


def compute_product_risk(db: Session, product: Product) -> dict:
    """
    Deterministically computes an explainable 0-100 risk score for a single Product
    from confirmed Master status, evidence completeness, AuditIssues, and AgentFindings.
    Never uses unconfirmed AI extractions as authoritative facts and avoids double-counting.
    """
    factors: List[dict] = []
    category_totals: Dict[str, float] = {}
    seen_issue_ids: Set[int] = set()
    seen_semantic_keys: Set[Tuple[str, str]] = set()

    def _add_factor(
        factor_key: str,
        category: str,
        title: str,
        points: float,
        severity: str,
        explanation: str,
        source_type: str,
        source_id: int,
        attribute_name: Optional[str] = None,
        marketplace: Optional[str] = None,
        review_status: str = "pending",
    ) -> None:
        cap = CATEGORY_CAPS.get(category)
        current_cat = category_totals.get(category, 0.0)
        if cap is not None:
            remaining = max(0.0, cap - current_cat)
            applied = min(points, remaining)
        else:
            applied = points
        if applied <= 0.0:
            return
        category_totals[category] = current_cat + applied
        factors.append(
            {
                "factor_key": factor_key,
                "category": category,
                "title": title,
                "points": round(applied, 1),
                "severity": severity,
                "explanation": explanation,
                "source_type": source_type,
                "source_id": source_id,
                "attribute_name": attribute_name,
                "marketplace": marketplace,
                "review_status": review_status,
            }
        )

    confirmed_attrs = [a for a in product.attributes if a.is_confirmed]
    has_evidence = len(product.evidence_items) > 0
    insufficient_data = (not has_evidence) and (not product.master_confirmed) and (len(confirmed_attrs) == 0)

    if not product.master_confirmed:
        _add_factor(
            factor_key=f"product:{product.id}:unconfirmed_master",
            category="unconfirmed_master",
            title="Product Master Unconfirmed",
            points=RISK_WEIGHTS["unconfirmed_master"],
            severity="medium",
            explanation="Product Master has not been confirmed by the seller; attributes cannot be treated as verified.",
            source_type="product",
            source_id=product.id,
            attribute_name="master_confirmed",
        )

    if not has_evidence:
        _add_factor(
            factor_key=f"product:{product.id}:missing_evidence",
            category="missing_evidence",
            title="Missing Supporting Evidence",
            points=RISK_WEIGHTS["missing_evidence"],
            severity="medium",
            explanation="No product images, care labels, specs, or certificates are uploaded for this product.",
            source_type="product",
            source_id=product.id,
            attribute_name="evidence",
        )

    # AuditIssues for this product
    issues = (
        db.query(AuditIssue)
        .filter(AuditIssue.product_id == product.id)
        .order_by(AuditIssue.id.desc())
        .all()
    )
    audit_templates: Dict[int, str] = {
        a.id: a.marketplace_template for a in db.query(ListingAudit).all()
    }

    unresolved_count = 0
    for issue in issues:
        if issue.review_status != "pending":
            continue
        unresolved_count += 1
        seen_issue_ids.add(issue.id)
        mp = audit_templates.get(issue.audit_id)
        sem_key = (issue.issue_type, issue.attribute_name)
        if sem_key in seen_semantic_keys:
            continue
        seen_semantic_keys.add(sem_key)

        if issue.issue_type == "unsupported_claim":
            _add_factor(
                factor_key=f"issue:{issue.id}:unsupported_claim",
                category="unsupported_claim",
                title=f"Unsupported Claim: {issue.marketplace_value or issue.attribute_name}",
                points=RISK_WEIGHTS["unsupported_claim"],
                severity="critical" if issue.severity == "high" else "high",
                explanation=issue.explanation,
                source_type="audit_issue",
                source_id=issue.id,
                attribute_name=issue.attribute_name,
                marketplace=mp,
                review_status=issue.review_status,
            )
        elif issue.issue_type == "exact_conflict":
            _add_factor(
                factor_key=f"issue:{issue.id}:exact_conflict",
                category="exact_conflict",
                title=f"Exact Conflict on {issue.attribute_name}",
                points=RISK_WEIGHTS["exact_conflict"],
                severity="high",
                explanation=issue.explanation,
                source_type="audit_issue",
                source_id=issue.id,
                attribute_name=issue.attribute_name,
                marketplace=mp,
                review_status=issue.review_status,
            )
        elif issue.issue_type == "missing_field":
            _add_factor(
                factor_key=f"issue:{issue.id}:missing_field",
                category="missing_field",
                title=f"Missing Field: {issue.attribute_name}",
                points=RISK_WEIGHTS["missing_field"],
                severity="medium",
                explanation=issue.explanation,
                source_type="audit_issue",
                source_id=issue.id,
                attribute_name=issue.attribute_name,
                marketplace=mp,
                review_status=issue.review_status,
            )
        elif issue.issue_type == "equivalent_term":
            _add_factor(
                factor_key=f"issue:{issue.id}:equivalent_term",
                category="equivalent_term",
                title=f"Terminology Variant: {issue.attribute_name}",
                points=RISK_WEIGHTS["equivalent_term"],
                severity="low",
                explanation=issue.explanation,
                source_type="audit_issue",
                source_id=issue.id,
                attribute_name=issue.attribute_name,
                marketplace=mp,
                review_status=issue.review_status,
            )

    # AgentFindings for this product (skipping duplicates already counted via audit_issue_id)
    findings = (
        db.query(AgentFinding)
        .filter(
            AgentFinding.product_id == product.id,
            AgentFinding.review_status == "pending",
            AgentFinding.finding_type != "risk_assessment_summary",
        )
        .order_by(AgentFinding.id.desc())
        .all()
    )
    last_monitoring_at: Optional[datetime] = None

    for f in findings:
        if f.agent_name == "catalog_monitoring_agent":
            if last_monitoring_at is None or f.created_at > last_monitoring_at:
                last_monitoring_at = f.created_at

        if f.audit_issue_id and f.audit_issue_id in seen_issue_ids:
            # Allow recurring_conflict and sla_overdue as distinct operational multipliers,
            # but skip duplicate exact_conflict/unsupported_claim already counted from AuditIssue.
            if f.finding_type not in {"recurring_conflict", "sla_overdue"}:
                continue

        if f.finding_type in VISUAL_MISMATCH_TYPES:
            sem_key = ("visual_mismatch", f.attribute_name)
            if sem_key in seen_semantic_keys:
                continue
            seen_semantic_keys.add(sem_key)
            unresolved_count += 1
            _add_factor(
                factor_key=f"finding:{f.id}:visual_mismatch",
                category="visual_mismatch",
                title=f"Visual Mismatch on {f.attribute_name}",
                points=RISK_WEIGHTS["visual_mismatch"],
                severity="high",
                explanation=f.explanation,
                source_type="agent_finding",
                source_id=f.id,
                attribute_name=f.attribute_name,
            )
        elif f.finding_type == "recurring_conflict":
            sem_key = ("recurring_conflict", f.attribute_name)
            if sem_key in seen_semantic_keys:
                continue
            seen_semantic_keys.add(sem_key)
            _add_factor(
                factor_key=f"finding:{f.id}:recurring_conflict",
                category="recurring_conflict",
                title=f"Recurring Conflict on {f.attribute_name}",
                points=RISK_WEIGHTS["recurring_conflict"],
                severity="critical",
                explanation=f.explanation,
                source_type="agent_finding",
                source_id=f.id,
                attribute_name=f.attribute_name,
            )
        elif f.finding_type == "sla_overdue":
            sem_key = ("sla_overdue", f.attribute_name)
            if sem_key in seen_semantic_keys:
                continue
            seen_semantic_keys.add(sem_key)
            _add_factor(
                factor_key=f"finding:{f.id}:sla_overdue",
                category="sla_overdue",
                title=f"Overdue Review SLA ({f.attribute_name})",
                points=RISK_WEIGHTS["sla_overdue"],
                severity="high",
                explanation=f.explanation,
                source_type="agent_finding",
                source_id=f.id,
                attribute_name=f.attribute_name,
            )
        elif f.finding_type == "high_risk_pending" and f.audit_issue_id is None:
            sem_key = ("high_risk_pending", f.attribute_name)
            if sem_key in seen_semantic_keys:
                continue
            seen_semantic_keys.add(sem_key)
            unresolved_count += 1
            _add_factor(
                factor_key=f"finding:{f.id}:high_risk_pending",
                category="exact_conflict",
                title=f"High-Risk Pending: {f.attribute_name}",
                points=18.0,
                severity="high",
                explanation=f.explanation,
                source_type="agent_finding",
                source_id=f.id,
                attribute_name=f.attribute_name,
            )

    raw_score = sum(f["points"] for f in factors)
    risk_score = min(100.0, round(raw_score, 1))
    risk_level = classify_risk_level(risk_score)

    suggested_actions: List[str] = []
    if not has_evidence:
        suggested_actions.append("Upload product images, care labels, or supplier specs.")
    if not product.master_confirmed:
        suggested_actions.append("Review and confirm Product Master attributes.")
    if any(f["category"] == "unsupported_claim" for f in factors):
        suggested_actions.append("Remove unsupported claims or upload verifiable compliance documentation.")
    if any(f["category"] in {"exact_conflict", "visual_mismatch", "recurring_conflict"} for f in factors):
        suggested_actions.append("Resolve conflicting attribute or visual mismatches in Audit / Agent Activity.")
    if not suggested_actions:
        suggested_actions.append("No immediate action required; continue periodic monitoring.")

    return {
        "product_id": product.id,
        "sku": product.sku,
        "name": product.name,
        "category": product.category,
        "master_confirmed": product.master_confirmed,
        "evidence_count": len(product.evidence_items),
        "risk_score": risk_score,
        "risk_level": risk_level,
        "data_sufficiency": "insufficient_data" if insufficient_data else "sufficient",
        "unresolved_issues_count": unresolved_count,
        "last_monitoring_at": last_monitoring_at.isoformat() if last_monitoring_at else None,
        "main_reasons": [f["title"] for f in sorted(factors, key=lambda x: -x["points"])[:3]],
        "factors": factors,
        "suggested_actions": suggested_actions,
        "disclaimer": "Internal prioritization indicator only; does not certify product authenticity or regulatory compliance.",
    }


def compute_catalog_risk_summary(db: Session, owner_id: Optional[int] = None) -> dict:
    prod_q = db.query(Product)
    if owner_id is not None:
        prod_q = prod_q.filter(Product.owner_id == owner_id)
    products = prod_q.all()
    total = len(products)
    assessments = [compute_product_risk(db, p) for p in products]

    dist = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    for a in assessments:
        dist[a["risk_level"]] += 1

    # Intelligence overview counts (from real DB records)
    findings_q = db.query(AgentFinding).filter(AgentFinding.review_status == "pending")
    issues_q = db.query(AuditIssue).filter(AuditIssue.review_status == "pending")
    if owner_id is not None:
        findings_q = findings_q.filter(AgentFinding.run.has(AgentRun.owner_id == owner_id))
        issues_q = issues_q.filter(AuditIssue.audit.has(ListingAudit.owner_id == owner_id))
    pending_findings = findings_q.all()
    pending_issues = issues_q.all()

    visual_inconsistencies = sum(1 for f in pending_findings if f.finding_type in VISUAL_MISMATCH_TYPES)
    unsupported_claims = sum(1 for i in pending_issues if i.issue_type == "unsupported_claim")
    catalog_drift = sum(1 for f in pending_findings if f.finding_type == "catalog_drift")
    recurring_conflicts = sum(1 for f in pending_findings if f.finding_type == "recurring_conflict")
    overdue_reviews = sum(1 for f in pending_findings if f.finding_type == "sla_overdue")
    missing_evidence = sum(1 for a in assessments if a["evidence_count"] == 0)

    if total == 0:
        health_score = 0.0
        health_factors = ["Catalog is empty; add products to calculate catalog health."]
    else:
        confirmed_ratio = sum(1 for a in assessments if a["master_confirmed"]) / total
        evidence_ratio = sum(1 for a in assessments if a["evidence_count"] > 0) / total
        avg_risk = sum(a["risk_score"] for a in assessments) / total

        unconfirmed_penalty = (1.0 - confirmed_ratio) * 25.0
        missing_ev_penalty = (1.0 - evidence_ratio) * 20.0
        risk_penalty = (avg_risk / 100.0) * 35.0
        ops_penalty = min(20.0, overdue_reviews * 4.0 + recurring_conflicts * 5.0)

        health_score = max(0.0, min(100.0, round(100.0 - unconfirmed_penalty - missing_ev_penalty - risk_penalty - ops_penalty, 1)))
        health_factors = [
            f"{round(confirmed_ratio * 100)}% of products have confirmed Product Master",
            f"{round(evidence_ratio * 100)}% of products have uploaded evidence",
            f"Average product risk score: {round(avg_risk, 1)}/100",
            f"{recurring_conflicts} recurring conflict(s) and {overdue_reviews} overdue review(s)",
        ]

    # Historical health score from prior persisted risk_assessment_summary finding (never fabricated)
    prev_q = db.query(AgentFinding).filter(AgentFinding.finding_type == "risk_assessment_summary")
    if owner_id is not None:
        prev_q = prev_q.filter(AgentFinding.run.has(AgentRun.owner_id == owner_id))
    prev_summary = prev_q.order_by(AgentFinding.id.desc()).first()
    prev_health = None
    if prev_summary and prev_summary.metadata_json:
        val = prev_summary.metadata_json.get("health_score")
        if isinstance(val, (int, float)):
            prev_health = float(val)

    return {
        "total_products": total,
        "health_score": health_score,
        "health_classification": classify_health_level(health_score, total),
        "previous_health_score": prev_health,
        "contributing_factors": health_factors,
        "risk_distribution": dist,
        "intelligence_overview": {
            "visual_inconsistencies": visual_inconsistencies,
            "unsupported_claims": unsupported_claims,
            "catalog_drift": catalog_drift,
            "recurring_conflicts": recurring_conflicts,
            "missing_evidence": missing_evidence,
            "overdue_reviews": overdue_reviews,
        },
        "weights": RISK_WEIGHTS,
    }


def run_catalog_risk_intelligence_agent(
    db: Session,
    product_id: Optional[int] = None,
    audit_id: Optional[int] = None,
    owner_id: Optional[int] = None,
) -> AgentStepResult:
    """
    Orchestrator step for workflow_type='catalog_risk_intelligence'.
    Computes deterministic risk summary from existing M1-M4 records and stores a traceable snapshot.
    """
    summary = compute_catalog_risk_summary(db, owner_id=owner_id)
    overall_risk = 0.0
    if product_id is not None:
        prod_q = db.query(Product).filter(Product.id == product_id)
        if owner_id is not None:
            prod_q = prod_q.filter(Product.owner_id == owner_id)
        prod = prod_q.first()
        if prod:
            assessment = compute_product_risk(db, prod)
            overall_risk = assessment["risk_score"]
    else:
        prod_q = db.query(Product)
        if owner_id is not None:
            prod_q = prod_q.filter(Product.owner_id == owner_id)
        products = prod_q.all()
        if products:
            overall_risk = max(compute_product_risk(db, p)["risk_score"] for p in products)

    draft = AgentFindingDraft(
        agent_name="catalog_risk_intelligence_agent",
        finding_type="risk_assessment_summary",
        attribute_name="catalog_health",
        current_value=f"{summary['health_score']}/100 ({summary['health_classification']})",
        recommended_correction=None,
        risk_score=overall_risk,
        confidence=1.0,
        explanation=(
            f"Catalog health is {summary['health_score']}/100 ({summary['health_classification']}) "
            f"across {summary['total_products']} product(s)."
        ),
        product_id=product_id,
        metadata_json={
            "health_score": summary["health_score"],
            "health_classification": summary["health_classification"],
            "risk_distribution": summary["risk_distribution"],
        },
    )
    return AgentStepResult(
        agent_name="catalog_risk_intelligence_agent",
        status="completed",
        findings=[draft],
    )
