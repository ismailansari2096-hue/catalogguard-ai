import io
from dataclasses import dataclass
from typing import Dict, List
import pandas as pd
from fastapi import HTTPException, status


@dataclass(frozen=True)
class MarketplaceTemplate:
    key: str
    display_name: str
    description: str
    sku_column: str
    required_columns: List[str]
    # Maps canonical attribute name -> CSV column name
    attribute_column_map: Dict[str, str]


MARKETPLACE_TEMPLATES: Dict[str, MarketplaceTemplate] = {
    "marketplace_a": MarketplaceTemplate(
        key="marketplace_a",
        display_name="Marketplace A (Amazon-Style Seller Feed)",
        description="Standard seller catalog feed with seller_sku, item_name, brand_name, color_name, material_type, item_dimensions, product_description, claims.",
        sku_column="seller_sku",
        required_columns=[
            "seller_sku",
            "item_name",
            "brand_name",
            "category",
            "color_name",
            "material_type",
            "item_dimensions",
            "product_description",
            "claims",
        ],
        attribute_column_map={
            "name": "item_name",
            "brand": "brand_name",
            "category": "category",
            "color": "color_name",
            "material": "material_type",
            "dimensions": "item_dimensions",
            "description": "product_description",
            "claims": "claims",
        },
    ),
    "marketplace_b": MarketplaceTemplate(
        key="marketplace_b",
        display_name="Marketplace B (Flipkart / D2C Catalog Feed)",
        description="D2C marketplace feed with sku_id, product_title, brand, vertical, primary_color, fabric_or_material, dimensions_cm, listing_description, certifications_and_claims.",
        sku_column="sku_id",
        required_columns=[
            "sku_id",
            "product_title",
            "brand",
            "vertical",
            "primary_color",
            "fabric_or_material",
            "dimensions_cm",
            "listing_description",
            "certifications_and_claims",
        ],
        attribute_column_map={
            "name": "product_title",
            "brand": "brand",
            "category": "vertical",
            "color": "primary_color",
            "material": "fabric_or_material",
            "dimensions": "dimensions_cm",
            "description": "listing_description",
            "claims": "certifications_and_claims",
        },
    ),
}


def get_template(template_key: str) -> MarketplaceTemplate:
    tpl = MARKETPLACE_TEMPLATES.get(template_key)
    if not tpl:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported marketplace template '{template_key}'. Supported: {', '.join(MARKETPLACE_TEMPLATES.keys())}",
        )
    return tpl


def parse_and_validate_csv(csv_bytes: bytes, template_key: str) -> pd.DataFrame:
    tpl = get_template(template_key)
    try:
        df = pd.read_csv(io.BytesIO(csv_bytes), dtype=str, keep_default_na=False)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to parse CSV file: {exc}",
        ) from exc

    df.columns = [str(col).strip() for col in df.columns]
    missing_cols = [col for col in tpl.required_columns if col not in df.columns]
    if missing_cols:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"CSV does not match template '{tpl.display_name}'. "
                f"Missing required columns: {', '.join(missing_cols)}"
            ),
        )

    if len(df) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file contains headers but no product rows.",
        )

    return df
