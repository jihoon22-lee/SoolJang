"""데이터 품질 요약 라우터 (누락 항목 · 중복 구매처 후보)."""

from __future__ import annotations

import uuid
from collections import defaultdict

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from sooljang.api.deps import SessionDep, UserDep
from sooljang.infrastructure.database.models import Product, Purchase, Sku, Vendor
from sooljang.infrastructure.legacy.normalize import normalize_name_for_matching

router = APIRouter(prefix="/quality", tags=["quality"])


class QualityItemOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID | None = None
    reason: str
    label: str


class DuplicateVendorGroupOut(BaseModel):
    normalized_name: str
    vendors: list[dict[str, str]]


class QualityReportOut(BaseModel):
    missing_category: list[QualityItemOut]
    missing_price: list[QualityItemOut]
    missing_vendor: list[QualityItemOut]
    missing_volume: list[QualityItemOut]
    duplicate_vendors: list[DuplicateVendorGroupOut]


@router.get("", response_model=QualityReportOut, summary="데이터 품질 리포트")
async def get_quality_report(session: SessionDep, user_id: UserDep) -> QualityReportOut:
    # ORM 관계 selectin 하이드레이션을 피해 필요한 컬럼만 경량 프로젝션·LIMIT 100 으로 조회한다.
    missing_cat_rows = (
        await session.execute(
            select(Product.id, Product.name)
            .where(
                Product.user_id == user_id,
                Product.deleted_at.is_(None),
                Product.category_id.is_(None),
            )
            .order_by(Product.updated_at.desc())
            .limit(100)
        )
    ).all()
    missing_category = [
        QualityItemOut(id=pid, product_id=pid, reason="category", label=name)
        for pid, name in missing_cat_rows
    ]

    sku_exists = (
        select(Sku.id)
        .where(Sku.product_id == Product.id, Sku.user_id == user_id, Sku.deleted_at.is_(None))
        .exists()
    )
    missing_vol_rows = (
        await session.execute(
            select(Product.id, Product.name)
            .where(Product.user_id == user_id, Product.deleted_at.is_(None), ~sku_exists)
            .order_by(Product.updated_at.desc())
            .limit(100)
        )
    ).all()
    missing_volume = [
        QualityItemOut(id=pid, product_id=pid, reason="volume", label=name)
        for pid, name in missing_vol_rows
    ]

    missing_price_rows = (
        await session.execute(
            select(Purchase.id, Product.id, Product.name, Purchase.purchased_on, Purchase.quantity)
            .join(Sku, Sku.id == Purchase.sku_id)
            .join(Product, Product.id == Sku.product_id)
            .where(
                Purchase.user_id == user_id,
                Purchase.deleted_at.is_(None),
                Sku.deleted_at.is_(None),
                Product.deleted_at.is_(None),
                Purchase.unit_paid_price.is_(None),
            )
            .order_by(Purchase.updated_at.desc())
            .limit(100)
        )
    ).all()
    missing_price = [
        QualityItemOut(
            id=pur_id,
            product_id=prod_id,
            reason="price",
            label=f"{prod_name} ({purchased_on or '날짜 미기록'} · {qty}병)",
        )
        for pur_id, prod_id, prod_name, purchased_on, qty in missing_price_rows
    ]

    missing_vendor_rows = (
        await session.execute(
            select(Purchase.id, Product.id, Product.name, Purchase.purchased_on, Purchase.quantity)
            .join(Sku, Sku.id == Purchase.sku_id)
            .join(Product, Product.id == Sku.product_id)
            .where(
                Purchase.user_id == user_id,
                Purchase.deleted_at.is_(None),
                Sku.deleted_at.is_(None),
                Product.deleted_at.is_(None),
                Purchase.vendor_id.is_(None),
            )
            .order_by(Purchase.updated_at.desc())
            .limit(100)
        )
    ).all()
    missing_vendor = [
        QualityItemOut(
            id=pur_id,
            product_id=prod_id,
            reason="vendor",
            label=f"{prod_name} ({purchased_on or '날짜 미기록'} · {qty}병)",
        )
        for pur_id, prod_id, prod_name, purchased_on, qty in missing_vendor_rows
    ]

    vendor_rows = (
        await session.execute(
            select(Vendor.id, Vendor.name).where(
                Vendor.user_id == user_id, Vendor.deleted_at.is_(None)
            )
        )
    ).all()
    by_norm: dict[str, list[tuple[uuid.UUID, str]]] = defaultdict(list)
    for vid, vname in vendor_rows:
        by_norm[normalize_name_for_matching(vname)].append((vid, vname))
    duplicate_vendors = [
        DuplicateVendorGroupOut(
            normalized_name=norm,
            vendors=[{"id": str(vid), "name": vname} for vid, vname in group],
        )
        for norm, group in by_norm.items()
        if len(group) >= 2
    ]

    return QualityReportOut(
        missing_category=missing_category,
        missing_price=missing_price,
        missing_vendor=missing_vendor,
        missing_volume=missing_volume,
        duplicate_vendors=duplicate_vendors,
    )
