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
    products = list(
        await session.scalars(
            select(Product).where(Product.user_id == user_id, Product.deleted_at.is_(None))
        )
    )
    skus = list(
        await session.scalars(select(Sku).where(Sku.user_id == user_id, Sku.deleted_at.is_(None)))
    )
    sku_by_id = {s.id: s for s in skus}
    prod_ids_with_sku = {s.product_id for s in skus}
    prod_by_id = {p.id: p for p in products}

    missing_category = [
        QualityItemOut(id=p.id, product_id=p.id, reason="category", label=p.name)
        for p in products
        if p.category_id is None
    ]
    missing_volume = [
        QualityItemOut(id=p.id, product_id=p.id, reason="volume", label=p.name)
        for p in products
        if p.id not in prod_ids_with_sku
    ]

    purchases = list(
        await session.scalars(
            select(Purchase).where(Purchase.user_id == user_id, Purchase.deleted_at.is_(None))
        )
    )
    missing_price: list[QualityItemOut] = []
    missing_vendor: list[QualityItemOut] = []
    for pur in purchases:
        sku = sku_by_id.get(pur.sku_id)
        prod = prod_by_id.get(sku.product_id) if sku else None
        if prod is None:
            continue
        label = f"{prod.name} ({pur.purchased_on or '날짜 미기록'} · {pur.quantity}병)"
        if pur.unit_paid_price is None:
            missing_price.append(
                QualityItemOut(id=pur.id, product_id=prod.id, reason="price", label=label)
            )
        if pur.vendor_id is None:
            missing_vendor.append(
                QualityItemOut(id=pur.id, product_id=prod.id, reason="vendor", label=label)
            )

    vendors = list(
        await session.scalars(
            select(Vendor).where(Vendor.user_id == user_id, Vendor.deleted_at.is_(None))
        )
    )
    by_norm: dict[str, list[Vendor]] = defaultdict(list)
    for v in vendors:
        by_norm[normalize_name_for_matching(v.name)].append(v)
    duplicate_vendors = [
        DuplicateVendorGroupOut(
            normalized_name=norm,
            vendors=[{"id": str(v.id), "name": v.name} for v in group],
        )
        for norm, group in by_norm.items()
        if len(group) >= 2
    ]

    return QualityReportOut(
        missing_category=missing_category[:100],
        missing_price=missing_price[:100],
        missing_vendor=missing_vendor[:100],
        missing_volume=missing_volume[:100],
        duplicate_vendors=duplicate_vendors,
    )
