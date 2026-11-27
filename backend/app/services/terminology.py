import re
from dataclasses import dataclass
from typing import Dict, List, Set


@dataclass
class ComparisonOutcome:
    status: str  # "exact_match" | "equivalent_term" | "exact_conflict"
    confidence: float
    reason: str


# Deterministic synonym groups for e-commerce catalog attributes
SYNONYM_GROUPS: Dict[str, List[Set[str]]] = {
    "color": [
        {"navy blue", "dark blue", "navy", "midnight blue"},
        {"black", "jet black", "onyx", "ebony"},
        {"white", "pure white", "snow white"},
        {"off white", "ivory", "cream", "ecru"},
        {"grey", "gray", "charcoal", "charcoal grey", "charcoal gray", "dark grey", "dark gray", "slate grey"},
        {"light blue", "sky blue", "powder blue", "baby blue"},
        {"red", "crimson", "scarlet", "maroon", "burgundy"},
        {"green", "forest green", "olive", "olive green", "army green"},
        {"brown", "tan", "camel", "chocolate brown", "espresso"},
        {"pink", "blush", "rose", "pastel pink"},
        {"yellow", "mustard", "amber", "gold"},
    ],
    "material": [
        {"cotton", "100% cotton", "pure cotton", "combed cotton"},
        {"organic cotton", "100% organic cotton", "gots organic cotton"},
        {"silk", "pure silk", "100% silk", "mulberry silk"},
        {"polyester", "100% polyester", "poly"},
        {"faux leather", "pu leather", "vegan leather", "synthetic leather"},
        {"genuine leather", "real leather", "full grain leather", "leather"},
        {"stainless steel", "304 stainless steel", "inox", "ss304"},
        {"linen", "100% linen", "pure linen"},
        {"wool", "100% wool", "merino wool", "pure wool"},
    ],
}


def normalize_text(value: str) -> str:
    cleaned = re.sub(r"[-_/]+", " ", value.strip().lower())
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def _normalize_dimension_string(value: str) -> str:
    text = normalize_text(value)
    text = re.sub(r"\s*x\s*", "x", text)
    text = re.sub(r"\s*(cm|mm|in|inch|inches)\b", r"\1", text)
    return text


def compare_attribute_values(
    attribute_name: str,
    master_value: str,
    marketplace_value: str,
) -> ComparisonOutcome:
    norm_master = normalize_text(master_value)
    norm_market = normalize_text(marketplace_value)

    if norm_master == norm_market:
        return ComparisonOutcome(
            status="exact_match",
            confidence=1.0,
            reason="Normalized values match exactly.",
        )

    if attribute_name == "dimensions":
        if _normalize_dimension_string(master_value) == _normalize_dimension_string(marketplace_value):
            return ComparisonOutcome(
                status="equivalent_term",
                confidence=0.95,
                reason=f"Dimensions '{marketplace_value}' and '{master_value}' are formatting variants of the same measurement.",
            )

    groups = SYNONYM_GROUPS.get(attribute_name, [])
    for group in groups:
        if norm_master in group and norm_market in group:
            return ComparisonOutcome(
                status="equivalent_term",
                confidence=0.88,
                reason=(
                    f"'{marketplace_value}' and confirmed Product Master '{master_value}' "
                    f"belong to the same canonical {attribute_name} terminology group and are likely equivalent."
                ),
            )

    return ComparisonOutcome(
        status="exact_conflict",
        confidence=0.98,
        reason=(
            f"Marketplace {attribute_name} '{marketplace_value}' conflicts with "
            f"confirmed Product Master '{master_value}'."
        ),
    )
