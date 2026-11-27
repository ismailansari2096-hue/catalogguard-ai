import re
from dataclasses import dataclass
from typing import List, Sequence
from app.models import Evidence, Product, ProductAttribute


@dataclass
class ClaimRule:
    claim_key: str
    display_label: str
    patterns: List[str]
    required_evidence_types: List[str]
    evidence_keywords: List[str]
    guidance: str


CLAIM_RULES: List[ClaimRule] = [
    ClaimRule(
        claim_key="organic",
        display_label="Organic",
        patterns=[r"\borganic\b", r"\bgots\b"],
        required_evidence_types=["certificate", "supplier_spec", "label_tag"],
        evidence_keywords=["organic", "gots", "usda organic", "ocs"],
        guidance="Requires an organic certification (e.g., GOTS/USDA), supplier specification, or verified care/content label.",
    ),
    ClaimRule(
        claim_key="pure_silk",
        display_label="Pure Silk",
        patterns=[r"\bpure silk\b", r"\b100%\s*silk\b", r"\bmulberry silk\b"],
        required_evidence_types=["label_tag", "supplier_spec", "certificate"],
        evidence_keywords=["silk", "100% silk", "pure silk", "mulberry"],
        guidance="Requires a textile composition label, lab spec, or supplier invoice confirming 100% silk content.",
    ),
    ClaimRule(
        claim_key="waterproof",
        display_label="Waterproof",
        patterns=[r"\bwaterproof\b", r"\bwater-proof\b", r"\bip6[78]\b"],
        required_evidence_types=["supplier_spec", "certificate", "label_tag"],
        evidence_keywords=["waterproof", "ip67", "ip68", "water resistance", "hydrostatic"],
        guidance="Requires technical test specifications (e.g., IP rating or hydrostatic head test) or manufacturer datasheet.",
    ),
    ClaimRule(
        claim_key="certified",
        display_label="Certified",
        patterns=[r"\bcertified\b", r"\biso\s*\d*\b", r"\bfda\s*approved\b", r"\bce\s*certified\b", r"\bbis\s*certified\b"],
        required_evidence_types=["certificate", "supplier_spec"],
        evidence_keywords=["certified", "certificate", "iso", "ce", "bis", "fda", "astm"],
        guidance="Requires an uploaded compliance certificate or official test report backing the certification claim.",
    ),
    ClaimRule(
        claim_key="hypoallergenic",
        display_label="Hypoallergenic",
        patterns=[r"\bhypoallergenic\b", r"\bdermatologist\s*tested\b"],
        required_evidence_types=["certificate", "supplier_spec", "label_tag"],
        evidence_keywords=["hypoallergenic", "dermatologist", "nickel-free", "tested"],
        guidance="Requires dermatological test documentation or supplier compliance declaration.",
    ),
]


def detect_unsupported_claims(
    listing_text: str,
    product: Product | None,
    evidence_items: Sequence[Evidence],
    confirmed_attributes: Sequence[ProductAttribute],
) -> List[dict]:
    findings: List[dict] = []
    text_lower = (listing_text or "").lower()
    if not text_lower.strip():
        return findings

    # Build searchable corpus from verified product evidence & confirmed attributes
    evidence_corpus_parts: List[str] = []
    evidence_types_present = set()
    supporting_filenames: List[str] = []

    for ev in evidence_items:
        evidence_types_present.add(ev.evidence_type)
        supporting_filenames.append(f"{ev.original_filename} ({ev.evidence_type})")
        if ev.notes:
            evidence_corpus_parts.append(ev.notes.lower())
        if ev.ai_extracted_json:
            evidence_corpus_parts.append(str(ev.ai_extracted_json).lower())

    for attr in confirmed_attributes:
        if attr.is_confirmed:
            evidence_corpus_parts.append(f"{attr.attribute_name} {attr.value}".lower())

    if product and product.material:
        evidence_corpus_parts.append(product.material.lower())

    evidence_corpus = " ".join(evidence_corpus_parts)

    for rule in CLAIM_RULES:
        matched_text = None
        for pattern in rule.patterns:
            m = re.search(pattern, text_lower, flags=re.IGNORECASE)
            if m:
                matched_text = m.group(0)
                break

        if not matched_text:
            continue

        has_relevant_doc_type = any(t in evidence_types_present for t in rule.required_evidence_types)
        has_keyword_in_evidence = any(kw in evidence_corpus for kw in rule.evidence_keywords)

        if has_relevant_doc_type and has_keyword_in_evidence:
            # Evidence exists on file, but uploading a file does NOT establish authenticity or regulatory validity.
            findings.append(
                {
                    "claim_label": rule.display_label,
                    "matched_text": matched_text,
                    "severity": "medium",
                    "supporting_evidence": ", ".join(supporting_filenames) if supporting_filenames else "On file",
                    "explanation": (
                        f"Listing contains the regulated/marketing claim '{matched_text}'. "
                        f"Supporting document(s) were found on file ({', '.join(supporting_filenames)}), "
                        f"but CatalogGuard AI does not certify document authenticity or regulatory validity. "
                        f"Manual compliance review is required before publishing."
                    ),
                    "recommended_correction": None,
                }
            )
            continue

        reason_parts = [
            f"Listing contains the claim '{matched_text}', which requires verifiable supporting evidence."
        ]
        if not evidence_items:
            reason_parts.append("No evidence files are currently uploaded for this product.")
        elif not has_relevant_doc_type:
            reason_parts.append(
                f"Uploaded evidence ({', '.join(sorted(evidence_types_present))}) does not include a "
                f"{'/'.join(rule.required_evidence_types)}."
            )
        else:
            reason_parts.append(
                "Uploaded evidence does not explicitly confirm this claim in extracted attributes or notes."
            )
        reason_parts.append(f"{rule.guidance} Note: CatalogGuard AI flags claims for seller review and does not certify authenticity.")

        findings.append(
            {
                "claim_label": rule.display_label,
                "matched_text": matched_text,
                "severity": "high",
                "supporting_evidence": ", ".join(supporting_filenames) if supporting_filenames else "None on file",
                "explanation": " ".join(reason_parts),
                "recommended_correction": "",
            }
        )

    return findings
