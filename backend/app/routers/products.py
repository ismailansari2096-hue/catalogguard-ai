from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import ActivityLog, Product, ProductAttribute, User
from app.schemas import (
    ProductCreate,
    ProductDetailOut,
    ProductMasterConfirmRequest,
    ProductOut,
    ProductUpdate,
)
from app.services.auth import get_current_user

router = APIRouter(prefix="/api/products", tags=["products"])

CORE_PRODUCT_FIELDS = {"name", "brand", "category", "color", "material", "dimensions", "weight"}


def _to_product_out(product: Product) -> ProductOut:
    return ProductOut(
        id=product.id,
        sku=product.sku,
        name=product.name,
        category=product.category,
        description=product.description,
        brand=product.brand,
        color=product.color,
        material=product.material,
        dimensions=product.dimensions,
        weight=product.weight,
        extra_attributes=product.extra_attributes or {},
        master_confirmed=product.master_confirmed,
        master_confirmed_at=product.master_confirmed_at,
        created_at=product.created_at,
        updated_at=product.updated_at,
        evidence_count=len(product.evidence_items),
        confirmed_attributes_count=sum(1 for a in product.attributes if a.is_confirmed),
    )


@router.get("", response_model=List[ProductOut])
def list_products(
    search: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    confirmed_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Product).filter(Product.owner_id == current_user.id)
    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Product.name.ilike(term),
                Product.sku.ilike(term),
                Product.brand.ilike(term),
                Product.category.ilike(term),
            )
        )
    if category and category.strip():
        query = query.filter(Product.category == category.strip())
    if confirmed_only:
        query = query.filter(Product.master_confirmed.is_(True))

    products = query.order_by(Product.updated_at.desc(), Product.id.desc()).all()
    return [_to_product_out(p) for p in products]


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    existing = (
        db.query(Product)
        .filter(Product.owner_id == current_user.id, Product.sku == payload.sku.strip())
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A product with SKU '{payload.sku}' already exists.",
        )

    product = Product(
        owner_id=current_user.id,
        sku=payload.sku.strip(),
        name=payload.name.strip(),
        category=payload.category.strip(),
        description=payload.description.strip(),
        brand=payload.brand.strip() if payload.brand else None,
        color=payload.color.strip() if payload.color else None,
        material=payload.material.strip() if payload.material else None,
        dimensions=payload.dimensions.strip() if payload.dimensions else None,
        weight=payload.weight.strip() if payload.weight else None,
        extra_attributes=payload.extra_attributes or {},
    )
    db.add(product)
    db.flush()

    # Seed initial ProductAttribute records from provided core fields
    for field_name in ["brand", "color", "material", "dimensions", "weight"]:
        val = getattr(product, field_name)
        if val:
            db.add(
                ProductAttribute(
                    product_id=product.id,
                    attribute_name=field_name,
                    value=val,
                    source="manual",
                    is_confirmed=False,
                )
            )

    db.add(
        ActivityLog(
            owner_id=current_user.id,
            entity_type="product",
            entity_id=product.id,
            action="product_created",
            summary=f"Created product '{product.name}' (SKU: {product.sku}).",
        )
    )
    db.commit()
    db.refresh(product)
    return _to_product_out(product)


@router.get("/{product_id}", response_model=ProductDetailOut)
def get_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    product = (
        db.query(Product)
        .filter(Product.id == product_id, Product.owner_id == current_user.id)
        .first()
    )
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    base = _to_product_out(product)
    return ProductDetailOut(
        **base.model_dump(),
        evidence_items=sorted(product.evidence_items, key=lambda e: e.created_at, reverse=True),
        attributes=sorted(product.attributes, key=lambda a: (a.attribute_name, -a.id)),
    )


@router.put("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    product = (
        db.query(Product)
        .filter(Product.id == product_id, Product.owner_id == current_user.id)
        .first()
    )
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    update_data = payload.model_dump(exclude_unset=True)
    if "sku" in update_data and update_data["sku"]:
        new_sku = update_data["sku"].strip()
        dup = (
            db.query(Product)
            .filter(
                Product.owner_id == current_user.id,
                Product.sku == new_sku,
                Product.id != product_id,
            )
            .first()
        )
        if dup:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Another product already uses SKU '{new_sku}'.",
            )
        update_data["sku"] = new_sku

    for field, val in update_data.items():
        if isinstance(val, str):
            val = val.strip()
        setattr(product, field, val)

    db.add(
        ActivityLog(
            owner_id=current_user.id,
            entity_type="product",
            entity_id=product.id,
            action="product_updated",
            summary=f"Updated product '{product.name}' (SKU: {product.sku}).",
        )
    )
    db.commit()
    db.refresh(product)
    return _to_product_out(product)


@router.delete("/{product_id}")
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    product = (
        db.query(Product)
        .filter(Product.id == product_id, Product.owner_id == current_user.id)
        .first()
    )
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    name = product.name
    sku = product.sku
    db.delete(product)
    db.add(
        ActivityLog(
            owner_id=current_user.id,
            entity_type="product",
            entity_id=product_id,
            action="product_deleted",
            summary=f"Deleted product '{name}' (SKU: {sku}).",
        )
    )
    db.commit()
    return {"deleted": True, "id": product_id}


@router.post("/{product_id}/master/confirm", response_model=ProductDetailOut)
def confirm_product_master(
    product_id: int,
    payload: ProductMasterConfirmRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    product = (
        db.query(Product)
        .filter(Product.id == product_id, Product.owner_id == current_user.id)
        .first()
    )
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    now = datetime.now(timezone.utc)
    extra = dict(product.extra_attributes or {})

    for item in payload.attributes:
        attr_name = item.attribute_name.strip().lower()
        attr_val = item.value.strip()

        existing_attr = (
            db.query(ProductAttribute)
            .filter(
                ProductAttribute.product_id == product.id,
                ProductAttribute.attribute_name == attr_name,
            )
            .first()
        )
        if existing_attr:
            existing_attr.value = attr_val
            existing_attr.source = item.source
            existing_attr.confidence = item.confidence
            if item.evidence_id is not None:
                existing_attr.evidence_id = item.evidence_id
            existing_attr.is_confirmed = item.is_confirmed
            existing_attr.confirmed_at = now if item.is_confirmed else None
        else:
            db.add(
                ProductAttribute(
                    product_id=product.id,
                    attribute_name=attr_name,
                    value=attr_val,
                    source=item.source,
                    confidence=item.confidence,
                    evidence_id=item.evidence_id,
                    is_confirmed=item.is_confirmed,
                    confirmed_at=now if item.is_confirmed else None,
                )
            )

        if item.is_confirmed:
            if attr_name in CORE_PRODUCT_FIELDS:
                setattr(product, attr_name, attr_val)
            else:
                extra[attr_name] = attr_val

    product.extra_attributes = extra
    if payload.confirm_master:
        product.master_confirmed = True
        product.master_confirmed_at = now
        # Also mark any existing core attributes as confirmed if seller confirmed master
        for attr in product.attributes:
            if not attr.is_confirmed and attr.source == "manual":
                attr.is_confirmed = True
                attr.confirmed_at = now

    db.add(
        ActivityLog(
            owner_id=current_user.id,
            entity_type="master",
            entity_id=product.id,
            action="master_confirmed",
            summary=f"Confirmed Product Master for '{product.name}' (SKU: {product.sku}).",
        )
    )
    db.commit()
    db.refresh(product)

    base = _to_product_out(product)
    return ProductDetailOut(
        **base.model_dump(),
        evidence_items=sorted(product.evidence_items, key=lambda e: e.created_at, reverse=True),
        attributes=sorted(product.attributes, key=lambda a: (a.attribute_name, -a.id)),
    )
