import io
from typing import Dict, List, Optional, Tuple
import pandas as pd
from sqlalchemy.orm import Session
from app.models import ActivityLog, AuditIssue, Evidence, ListingAudit, Product, ProductAttribute
from app.services.claim_detector import detect_unsupported_claims
from app.services.csv_templates import get_template, parse_and_validate_csv
from app.services.gemini_service import generate_seller_explanation
from app.services.storage import read_audit_csv_bytes
from app.services.terminology import compare_attribute_values

AUDITED_ATTRIBUTES = ["name", "brand", "category", "color", "material", "dimensions"]


def _build_master_map(
    product: Product,
    attributes: List[ProductAttribute],
) -> Tuple[Dict[str, Tuple[str, str]], str]:
    """
    Returns:
      - dict mapping canonical attribute_name -> (value, supporting_evidence_summary)
      - general evidence summary string for the product
    """
    evidence_by_id: Dict[int, Evidence] = {ev.id: ev for ev in product.evidence_items}
    master_map: Dict[str, Tuple[str, str]] = {}

    # Seed from Product core fields
    core_fields = {
        "name": product.name,
        "brand": product.brand,
        "category": product.category,
        "color": product.color,
        "material": product.material,
        "dimensions": product.dimensions,
    }
    for attr_name, val in core_fields.items():
        if val and str(val).strip():
            status_label = "Confirmed Product Master" if product.master_confirmed else "Product Record (Unconfirmed)"
            master_map[attr_name] = (str(val).strip(), status_label)

    # Override/enrich with confirmed ProductAttribute rows (linked to evidence)
    for attr in attributes:
        if not attr.value or not attr.value.strip():
            continue
        if attr.is_confirmed or attr.attribute_name not in master_map:
            ev = evidence_by_id.get(attr.evidence_id) if attr.evidence_id else None
            if ev:
                ev_desc = f"{ev.original_filename} ({ev.evidence_type})"
            elif attr.is_confirmed:
                ev_desc = f"Confirmed by seller ({attr.source})"
            else:
                ev_desc = f"Unconfirmed ({attr.source})"
            master_map[attr.attribute_name] = (attr.value.strip(), ev_desc)

    all_ev_summary = (
        ", ".join(f"{ev.original_filename} ({ev.evidence_type})" for ev in product.evidence_items)
        if product.evidence_items
        else "No uploaded evidence"
    )
    return master_map, all_ev_summary


def run_listing_audit(
    db: Session,
    template_key: str,
    original_filename: str,
    stored_csv_filename: str,
    csv_bytes: bytes,
    owner_id: Optional[int] = None,
) -> ListingAudit:
    tpl = get_template(template_key)
    df = parse_and_validate_csv(csv_bytes, template_key)

    audit = ListingAudit(
        owner_id=owner_id,
        marketplace_template=tpl.key,
        original_filename=original_filename,
        stored_csv_path=stored_csv_filename,
        total_rows=len(df),
        matched_products=0,
        issues_found=0,
        missing_fields_count=0,
        conflicts_count=0,
        equivalent_terms_count=0,
        unsupported_claims_count=0,
        status="completed",
    )
    db.add(audit)
    db.flush()

    prod_q = db.query(Product)
    if owner_id is not None:
        prod_q = prod_q.filter(Product.owner_id == owner_id)
    products_by_sku: Dict[str, Product] = {
        p.sku.strip().lower(): p for p in prod_q.all()
    }

    issues_to_create: List[AuditIssue] = []
    matched_count = 0

    for idx, row in df.iterrows():
        row_index = int(idx)
        sku = str(row.get(tpl.sku_column, "")).strip()
        if not sku:
            issues_to_create.append(
                AuditIssue(
                    audit_id=audit.id,
                    product_id=None,
                    row_index=row_index,
                    sku="(missing SKU)",
                    marketplace_name=tpl.display_name,
                    attribute_name=tpl.sku_column,
                    marketplace_value="",
                    master_value=None,
                    supporting_evidence="N/A",
                    issue_type="missing_field",
                    severity="high",
                    recommended_correction="Provide a valid SKU matching your Product Master.",
                    explanation="Row is missing a SKU identifier and cannot be matched to any Product Master record.",
                    confidence=1.0,
                    review_status="pending",
                )
            )
            audit.missing_fields_count += 1
            continue

        product = products_by_sku.get(sku.lower())
        if not product:
            issues_to_create.append(
                AuditIssue(
                    audit_id=audit.id,
                    product_id=None,
                    row_index=row_index,
                    sku=sku,
                    marketplace_name=tpl.display_name,
                    attribute_name="sku",
                    marketplace_value=sku,
                    master_value=None,
                    supporting_evidence="No matching product in catalog",
                    issue_type="unmatched_sku",
                    severity="medium",
                    recommended_correction=f"Create a Product Master record for SKU '{sku}' or correct the SKU in the feed.",
                    explanation=f"SKU '{sku}' in the marketplace CSV does not exist in CatalogGuard AI's Product Master.",
                    confidence=1.0,
                    review_status="pending",
                )
            )
            continue

        matched_count += 1
        master_map, all_ev_summary = _build_master_map(product, product.attributes)

        # 1. Compare attributes deterministically
        for attr_name in AUDITED_ATTRIBUTES:
            csv_col = tpl.attribute_column_map[attr_name]
            market_val = str(row.get(csv_col, "")).strip()
            master_entry = master_map.get(attr_name)

            if not market_val:
                if master_entry:
                    master_val, ev_desc = master_entry
                    issues_to_create.append(
                        AuditIssue(
                            audit_id=audit.id,
                            product_id=product.id,
                            row_index=row_index,
                            sku=sku,
                            marketplace_name=tpl.display_name,
                            attribute_name=attr_name,
                            marketplace_value="",
                            master_value=master_val,
                            supporting_evidence=ev_desc,
                            issue_type="missing_field",
                            severity="high",
                            recommended_correction=master_val,
                            explanation=generate_seller_explanation(
                                attr_name, "missing_field", "", master_val, ""
                            ),
                            confidence=1.0,
                            review_status="pending",
                        )
                    )
                    audit.missing_fields_count += 1
                continue

            if not master_entry:
                continue

            master_val, ev_desc = master_entry
            outcome = compare_attribute_values(attr_name, master_val, market_val)
            if outcome.status == "exact_match":
                continue

            severity = "low" if outcome.status == "equivalent_term" else "high"
            issues_to_create.append(
                AuditIssue(
                    audit_id=audit.id,
                    product_id=product.id,
                    row_index=row_index,
                    sku=sku,
                    marketplace_name=tpl.display_name,
                    attribute_name=attr_name,
                    marketplace_value=market_val,
                    master_value=master_val,
                    supporting_evidence=ev_desc,
                    issue_type=outcome.status,
                    severity=severity,
                    recommended_correction=master_val,
                    explanation=generate_seller_explanation(
                        attr_name, outcome.status, market_val, master_val, outcome.reason
                    ),
                    confidence=outcome.confidence,
                    review_status="pending",
                )
            )
            if outcome.status == "equivalent_term":
                audit.equivalent_terms_count += 1
            else:
                audit.conflicts_count += 1

        # 2. Unsupported claim detection across title, description, material, and claims
        title_val = str(row.get(tpl.attribute_column_map["name"], "")).strip()
        desc_val = str(row.get(tpl.attribute_column_map["description"], "")).strip()
        mat_val = str(row.get(tpl.attribute_column_map["material"], "")).strip()
        claims_val = str(row.get(tpl.attribute_column_map["claims"], "")).strip()
        combined_text = " ".join(part for part in [title_val, desc_val, mat_val, claims_val] if part)

        claim_findings = detect_unsupported_claims(
            listing_text=combined_text,
            product=product,
            evidence_items=product.evidence_items,
            confirmed_attributes=[a for a in product.attributes if a.is_confirmed],
        )
        for finding in claim_findings:
            issues_to_create.append(
                AuditIssue(
                    audit_id=audit.id,
                    product_id=product.id,
                    row_index=row_index,
                    sku=sku,
                    marketplace_name=tpl.display_name,
                    attribute_name="claims",
                    marketplace_value=finding["matched_text"],
                    master_value="Evidence required",
                    supporting_evidence=finding["supporting_evidence"] or all_ev_summary,
                    issue_type="unsupported_claim",
                    severity=finding.get("severity", "high"),
                    recommended_correction=finding["recommended_correction"],
                    explanation=finding["explanation"],
                    confidence=0.95,
                    review_status="pending",
                )
            )
            audit.unsupported_claims_count += 1

    audit.matched_products = matched_count
    audit.issues_found = len(issues_to_create)

    for issue in issues_to_create:
        db.add(issue)

    db.add(
        ActivityLog(
            owner_id=owner_id,
            entity_type="audit",
            entity_id=audit.id,
            action="audit_completed",
            summary=(
                f"Audited '{original_filename}' ({tpl.display_name}): "
                f"{audit.total_rows} rows, {audit.issues_found} issues detected."
            ),
        )
    )
    db.commit()
    db.refresh(audit)
    return audit


def export_corrected_csv(db: Session, audit: ListingAudit) -> Tuple[bytes, str]:
    tpl = get_template(audit.marketplace_template)
    csv_bytes = read_audit_csv_bytes(audit.stored_csv_path, db=db, owner_id=audit.owner_id)
    df = parse_and_validate_csv(csv_bytes, audit.marketplace_template)

    approved_issues = (
        db.query(AuditIssue)
        .filter(
            AuditIssue.audit_id == audit.id,
            AuditIssue.review_status == "approved",
        )
        .all()
    )

    applied_count = 0
    for issue in approved_issues:
        if issue.attribute_name not in tpl.attribute_column_map:
            continue
        col_name = tpl.attribute_column_map[issue.attribute_name]
        if 0 <= issue.row_index < len(df) and issue.recommended_correction is not None:
            # For unsupported claims, only clear/update the claims column if seller approved
            df.at[issue.row_index, col_name] = issue.recommended_correction
            applied_count += 1

    # Validate exported DataFrame still conforms to template columns
    missing_cols = [col for col in tpl.required_columns if col not in df.columns]
    if missing_cols:
        raise ValueError(f"Export validation failed; missing columns: {missing_cols}")

    # Sanitize potential CSV formula-injection prefixes (=, +, -, @, \t, \r) in exported cells
    for col in df.columns:
        df[col] = df[col].apply(
            lambda v: f"'{v}" if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v
        )

    output = io.StringIO()
    df.to_csv(output, index=False)
    exported_bytes = output.getvalue().encode("utf-8")

    safe_stem = audit.original_filename.rsplit(".", 1)[0]
    export_filename = f"{safe_stem}_corrected.csv"

    db.add(
        ActivityLog(
            owner_id=audit.owner_id,
            entity_type="export",
            entity_id=audit.id,
            action="csv_exported",
            summary=f"Exported '{export_filename}' with {applied_count} approved correction(s).",
        )
    )
    db.commit()

    return exported_bytes, export_filename
