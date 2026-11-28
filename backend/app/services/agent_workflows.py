from dataclasses import dataclass
from typing import List, Optional
from sqlalchemy.orm import Session
from app.models import AuditIssue, Evidence, ListingAudit, Product, ProductAttribute
from app.services.claim_detector import detect_unsupported_claims
from app.services.gemini_service import extract_evidence_attributes
from app.services.storage import read_evidence_bytes


@dataclass
class AgentFindingDraft:
    agent_name: str
    finding_type: str
    attribute_name: str
    current_value: Optional[str]
    recommended_correction: Optional[str]
    risk_score: float
    confidence: Optional[float]
    explanation: str
    product_id: Optional[int] = None
    audit_issue_id: Optional[int] = None
    evidence_id: Optional[int] = None
    metadata_json: Optional[dict] = None


@dataclass
class AgentStepResult:
    agent_name: str
    status: str  # "completed" | "failed" | "skipped"
    findings: List[AgentFindingDraft]
    error_message: Optional[str] = None


def _target_products(db: Session, product_id: Optional[int], audit_id: Optional[int]) -> List[Product]:
    if product_id is not None:
        p = db.query(Product).filter(Product.id == product_id).first()
        return [p] if p else []
    if audit_id is not None:
        pids = {
            row[0]
            for row in db.query(AuditIssue.product_id)
            .filter(AuditIssue.audit_id == audit_id, AuditIssue.product_id.isnot(None))
            .all()
        }
        if pids:
            return db.query(Product).filter(Product.id.in_(pids)).all()
    return []


def run_evidence_intelligence_agent(
    db: Session,
    product_id: Optional[int],
    audit_id: Optional[int],
) -> AgentStepResult:
    """
    Optional AI step: extracts structured attributes from pending/unextracted evidence.
    Always keeps extracted attributes unconfirmed and never overwrites confirmed ProductAttributes.
    """
    products = _target_products(db, product_id, audit_id)
    if not products:
        return AgentStepResult(
            agent_name="evidence_intelligence_agent",
            status="skipped",
            findings=[],
            error_message=None,
        )

    findings: List[AgentFindingDraft] = []
    errors: List[str] = []

    for product in products:
        for ev in product.evidence_items:
            if ev.ai_extraction_status == "completed" and ev.ai_extracted_json:
                # Emit findings from previously extracted attributes if unconfirmed
                for item in ev.ai_extracted_json.get("extracted_attributes", []):
                    attr_name = str(item.get("attribute_name", "")).strip().lower()
                    attr_val = str(item.get("value", "")).strip()
                    conf = item.get("confidence")
                    if not attr_name or not attr_val:
                        continue
                    findings.append(
                        AgentFindingDraft(
                            agent_name="evidence_intelligence_agent",
                            finding_type="extracted_attribute",
                            attribute_name=attr_name,
                            current_value=getattr(product, attr_name, None) if hasattr(product, attr_name) else None,
                            recommended_correction=attr_val,
                            risk_score=20.0 if (conf or 0) >= 0.85 else 45.0,
                            confidence=conf,
                            explanation=(
                                f"Extracted '{attr_name}={attr_val}' from evidence '{ev.original_filename}'. "
                                "Requires seller confirmation before updating Product Master."
                            ),
                            product_id=product.id,
                            evidence_id=ev.id,
                        )
                    )
                continue

            raw_bytes = read_evidence_bytes(ev.stored_filename, db=db, owner_id=product.owner_id)
            extraction = extract_evidence_attributes(
                evidence_id=ev.id,
                file_bytes=raw_bytes,
                original_filename=ev.original_filename,
                mime_type=ev.mime_type,
                evidence_type=ev.evidence_type,
                product_name=product.name,
            )
            ev.ai_extraction_status = extraction.status
            ev.ai_error = extraction.error
            ev.ai_extracted_json = extraction.result.model_dump() if extraction.result else None

            if extraction.status != "completed" or not extraction.result:
                errors.append(extraction.error or f"Extraction {extraction.status} for {ev.original_filename}")
                continue

            for item in extraction.result.extracted_attributes:
                attr_name = item.attribute_name.strip().lower()
                attr_val = item.value.strip()
                if not attr_name or not attr_val:
                    continue

                # Never overwrite an already confirmed ProductAttribute
                confirmed_existing = (
                    db.query(ProductAttribute)
                    .filter(
                        ProductAttribute.product_id == product.id,
                        ProductAttribute.attribute_name == attr_name,
                        ProductAttribute.is_confirmed.is_(True),
                    )
                    .first()
                )
                if not confirmed_existing:
                    unconfirmed = (
                        db.query(ProductAttribute)
                        .filter(
                            ProductAttribute.product_id == product.id,
                            ProductAttribute.attribute_name == attr_name,
                            ProductAttribute.is_confirmed.is_(False),
                        )
                        .first()
                    )
                    if unconfirmed:
                        unconfirmed.value = attr_val
                        unconfirmed.source = "ai_extracted"
                        unconfirmed.confidence = item.confidence
                        unconfirmed.evidence_id = ev.id
                    else:
                        db.add(
                            ProductAttribute(
                                product_id=product.id,
                                attribute_name=attr_name,
                                value=attr_val,
                                source="ai_extracted",
                                confidence=item.confidence,
                                evidence_id=ev.id,
                                is_confirmed=False,
                            )
                        )

                findings.append(
                    AgentFindingDraft(
                        agent_name="evidence_intelligence_agent",
                        finding_type="extracted_attribute",
                        attribute_name=attr_name,
                        current_value=getattr(product, attr_name, None) if hasattr(product, attr_name) else None,
                        recommended_correction=attr_val,
                        risk_score=20.0 if item.confidence >= 0.85 else 45.0,
                        confidence=item.confidence,
                        explanation=(
                            f"AI extracted '{attr_name}={attr_val}' from '{ev.original_filename}'. "
                            "Remains unconfirmed until seller approval."
                        ),
                        product_id=product.id,
                        evidence_id=ev.id,
                    )
                )

    if errors and not findings:
        return AgentStepResult(
            agent_name="evidence_intelligence_agent",
            status="failed",
            findings=[],
            error_message="; ".join(errors)[:500],
        )

    return AgentStepResult(
        agent_name="evidence_intelligence_agent",
        status="completed",
        findings=findings,
        error_message="; ".join(errors)[:500] if errors else None,
    )


def run_catalog_audit_agent(
    db: Session,
    product_id: Optional[int],
    audit_id: Optional[int],
) -> AgentStepResult:
    """
    Deterministic step: reuses AuditIssue rows produced by audit_engine without duplicating comparison logic.
    """
    query = db.query(AuditIssue).filter(AuditIssue.issue_type != "unsupported_claim")
    if audit_id is not None:
        query = query.filter(AuditIssue.audit_id == audit_id)
    elif product_id is not None:
        query = query.filter(AuditIssue.product_id == product_id)
    else:
        return AgentStepResult(agent_name="catalog_audit_agent", status="skipped", findings=[])

    issues = query.all()
    risk_by_type = {
        "exact_conflict": 90.0,
        "missing_field": 80.0,
        "unmatched_sku": 60.0,
        "equivalent_term": 35.0,
    }

    findings: List[AgentFindingDraft] = []
    for issue in issues:
        findings.append(
            AgentFindingDraft(
                agent_name="catalog_audit_agent",
                finding_type=issue.issue_type,
                attribute_name=issue.attribute_name,
                current_value=issue.marketplace_value,
                recommended_correction=issue.recommended_correction,
                risk_score=risk_by_type.get(issue.issue_type, 50.0),
                confidence=issue.confidence,
                explanation=f"{issue.explanation} (Evidence: {issue.supporting_evidence or 'N/A'})",
                product_id=issue.product_id,
                audit_issue_id=issue.id,
            )
        )

    return AgentStepResult(
        agent_name="catalog_audit_agent",
        status="completed",
        findings=findings,
    )


def run_claim_verification_agent(
    db: Session,
    product_id: Optional[int],
    audit_id: Optional[int],
) -> AgentStepResult:
    """
    Deterministic step: reuses claim_detector / unsupported_claim AuditIssues.
    Never certifies authenticity, organic status, or regulatory compliance.
    """
    findings: List[AgentFindingDraft] = []

    if audit_id is not None:
        claim_issues = (
            db.query(AuditIssue)
            .filter(
                AuditIssue.audit_id == audit_id,
                AuditIssue.issue_type == "unsupported_claim",
            )
            .all()
        )
        for issue in claim_issues:
            findings.append(
                AgentFindingDraft(
                    agent_name="claim_verification_agent",
                    finding_type="unsupported_claim",
                    attribute_name=issue.attribute_name,
                    current_value=issue.marketplace_value,
                    recommended_correction=issue.recommended_correction,
                    risk_score=95.0 if issue.severity == "high" else 65.0,
                    confidence=issue.confidence,
                    explanation=f"{issue.explanation} (Evidence: {issue.supporting_evidence or 'None on file'})",
                    product_id=issue.product_id,
                    audit_issue_id=issue.id,
                )
            )
    elif product_id is not None:
        product = db.query(Product).filter(Product.id == product_id).first()
        if product:
            combined = " ".join(
                p for p in [product.name, product.description, product.material or ""] if p
            )
            raw_claims = detect_unsupported_claims(
                listing_text=combined,
                product=product,
                evidence_items=product.evidence_items,
                confirmed_attributes=[a for a in product.attributes if a.is_confirmed],
            )
            for c in raw_claims:
                findings.append(
                    AgentFindingDraft(
                        agent_name="claim_verification_agent",
                        finding_type="unsupported_claim",
                        attribute_name="claims",
                        current_value=c["matched_text"],
                        recommended_correction=c["recommended_correction"],
                        risk_score=95.0 if c.get("severity") == "high" else 65.0,
                        confidence=0.95,
                        explanation=c["explanation"],
                        product_id=product.id,
                    )
                )

    return AgentStepResult(
        agent_name="claim_verification_agent",
        status="completed",
        findings=findings,
    )
