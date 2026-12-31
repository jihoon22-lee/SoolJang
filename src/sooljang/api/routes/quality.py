"""컬렉션의 누락·중복·첨부·잔량 상태를 수정할 레코드 단위로 보고한다."""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import Select, func, or_, select
from starlette.concurrency import run_in_threadpool

from sooljang.api.deps import SessionDep, SettingsDep, UserDep
from sooljang.application.attachments import live_attachment_conditions
from sooljang.domain.search import normalize_search_text
from sooljang.infrastructure.database.models import (
    Attachment,
    Bottle,
    BottleStatus,
    Product,
    Purchase,
    Sku,
    TastingSession,
    Vendor,
)
from sooljang.infrastructure.legacy.normalize import normalize_name_for_matching
from sooljang.infrastructure.storage import (
    StoredImageUnavailableError,
    read_stored_bytes,
    read_stored_image,
)

router = APIRouter(prefix="/quality", tags=["quality"])


class QualityItemOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID | None = None
    purchase_id: uuid.UUID | None = None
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
    missing_cover: list[QualityItemOut] = Field(default_factory=list)
    duplicate_vendors: list[DuplicateVendorGroupOut]
    duplicate_products: list[QualityItemOut] = Field(default_factory=list)
    invalid_remaining: list[QualityItemOut] = Field(default_factory=list)
    missing_attachments: list[QualityItemOut] = Field(default_factory=list)
    totals: dict[str, int] = Field(default_factory=dict)
    inspected_files: bool = False


async def _page(
    session: SessionDep, stmt: Select[Any], limit: int, offset: int
) -> tuple[list[Any], int]:
    rows = (
        await session.execute(
            stmt.add_columns(func.count().over().label("total")).limit(limit).offset(offset)
        )
    ).all()
    if rows:
        return list(rows), int(rows[0].total)
    if offset:
        total = await session.scalar(
            select(func.count()).select_from(stmt.order_by(None).subquery())
        )
        return [], int(total or 0)
    return [], 0


def _broken_images(rows: list[Any], upload_dir: str) -> list[QualityItemOut]:
    invalid = []
    for row in rows:
        try:
            read_stored_image(
                upload_dir,
                row.storage_path,
                content_type=row.content_type,
                byte_size=row.byte_size,
                sha256=row.sha256,
                max_bytes=15 * 1024 * 1024,
            )
            for path in (row.thumb_path, row.medium_path):
                if path:
                    read_stored_bytes(upload_dir, path, max_bytes=15 * 1024 * 1024)
        except StoredImageUnavailableError:
            invalid.append(
                QualityItemOut(
                    id=row.id,
                    product_id=row.product_id,
                    purchase_id=row.purchase_id,
                    label=f"{row.name} · {row.kind.value} 파일 확인 필요",
                    reason="attachment",
                )
            )
    return invalid


async def _inspect(
    session: SessionDep, user_id: uuid.UUID, upload_dir: str
) -> tuple[list[QualityItemOut], list[QualityItemOut]]:
    # 용량 차이는 규격이다. 빈티지·도수가 다른 판본을 한 후보로 섞지 않는다.
    groups: dict[tuple[Any, ...], list[tuple[uuid.UUID, str]]] = defaultdict(list)
    for pid, name, vintage, abv in await session.execute(
        select(Product.id, Product.name, Product.vintage, Product.abv)
        .where(Product.user_id == user_id, Product.deleted_at.is_(None))
        .order_by(Product.name, Product.id)
    ):
        key = normalize_search_text(name).replace(" ", "")
        if key:
            groups[(key, vintage, abv)].append((pid, name))
    candidates = [
        QualityItemOut(
            id=pid, product_id=pid, reason="duplicate", label=f"{name} · {len(group)}개 후보"
        )
        for group in groups.values()
        if len(group) > 1
        for pid, name in group
    ]
    rows = (
        await session.execute(
            select(
                Attachment.id,
                Attachment.kind,
                Attachment.storage_path,
                Attachment.content_type,
                Attachment.byte_size,
                Attachment.sha256,
                Attachment.thumb_path,
                Attachment.medium_path,
                Attachment.purchase_id,
                Product.id.label("product_id"),
                Product.name,
            )
            .select_from(Attachment)
            .outerjoin(Bottle, Bottle.id == Attachment.bottle_id)
            .outerjoin(
                Purchase, Purchase.id == func.coalesce(Attachment.purchase_id, Bottle.purchase_id)
            )
            .outerjoin(Sku, Sku.id == Purchase.sku_id)
            .outerjoin(TastingSession, TastingSession.id == Attachment.tasting_session_id)
            .join(
                Product,
                Product.id
                == func.coalesce(Attachment.product_id, TastingSession.product_id, Sku.product_id),
            )
            .where(
                *live_attachment_conditions(user_id),
                Product.user_id == user_id,
                Product.deleted_at.is_(None),
            )
            .order_by(Attachment.id)
        )
    ).all()
    return candidates, await run_in_threadpool(_broken_images, list(rows), upload_dir)


@router.get("", response_model=QualityReportOut, summary="데이터 품질 리포트")
async def get_quality_report(
    session: SessionDep,
    user_id: UserDep,
    settings: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    deep: bool = False,
) -> QualityReportOut:
    """각 유형의 실제 전체 건수와 해당 구간의 항목을 반환한다. 파일 검사는 명시적으로 요청한다."""
    totals: dict[str, int] = {}
    items: dict[str, list[QualityItemOut]] = {}
    products = (
        select(Product.id, Product.name)
        .where(Product.user_id == user_id, Product.deleted_at.is_(None))
        .order_by(Product.updated_at.desc(), Product.id)
    )
    no_sku = (
        ~select(Sku.id)
        .where(Sku.product_id == Product.id, Sku.user_id == user_id, Sku.deleted_at.is_(None))
        .exists()
    )
    for reason, condition in (
        ("category", Product.category_id.is_(None)),
        ("volume", no_sku),
        ("cover", Product.cover_attachment_id.is_(None)),
    ):
        key = "missing_" + reason
        rows, totals[key] = await _page(session, products.where(condition), limit, offset)
        items[key] = [
            QualityItemOut(id=r.id, product_id=r.id, reason=reason, label=r.name) for r in rows
        ]

    purchases = (
        select(
            Purchase.id,
            Product.id.label("product_id"),
            Product.name,
            Purchase.purchased_on,
            Purchase.quantity,
        )
        .join(Sku, Sku.id == Purchase.sku_id)
        .join(Product, Product.id == Sku.product_id)
        .where(
            Purchase.user_id == user_id,
            Purchase.deleted_at.is_(None),
            Sku.user_id == user_id,
            Sku.deleted_at.is_(None),
            Product.user_id == user_id,
            Product.deleted_at.is_(None),
        )
        .order_by(Purchase.updated_at.desc(), Purchase.id)
    )
    for reason, condition in (
        ("price", Purchase.unit_paid_price.is_(None)),
        ("vendor", Purchase.vendor_id.is_(None)),
    ):
        key = "missing_" + reason
        rows, totals[key] = await _page(session, purchases.where(condition), limit, offset)
        items[key] = [
            QualityItemOut(
                id=r.id,
                product_id=r.product_id,
                purchase_id=r.id,
                reason=reason,
                label=f"{r.name} ({r.purchased_on or '날짜 미기록'} · {r.quantity}병)",
            )
            for r in rows
        ]

    inconsistent = (
        purchases.add_columns(Bottle.id.label("bottle_id"), Bottle.label_no)
        .join(Bottle, Bottle.purchase_id == Purchase.id)
        .where(
            Bottle.user_id == user_id,
            Bottle.deleted_at.is_(None),
            or_(
                Bottle.remaining_ml > Sku.volume_ml,
                (Bottle.status == BottleStatus.FINISHED) & (Bottle.remaining_ml > 0),
                (Bottle.status == BottleStatus.UNOPENED) & (Bottle.remaining_ml != Sku.volume_ml),
                (Bottle.status == BottleStatus.OPEN) & (Bottle.remaining_ml == 0),
            ),
        )
        .order_by(Bottle.id)
    )
    rows, totals["invalid_remaining"] = await _page(session, inconsistent, limit, offset)
    items["invalid_remaining"] = [
        QualityItemOut(
            id=r.bottle_id,
            product_id=r.product_id,
            reason="remaining",
            label=f"{r.name} · {r.label_no}번 병",
        )
        for r in rows
    ]

    by_norm: dict[str, list[tuple[uuid.UUID, str]]] = defaultdict(list)
    for vid, name in await session.execute(
        select(Vendor.id, Vendor.name)
        .where(Vendor.user_id == user_id, Vendor.deleted_at.is_(None))
        .order_by(Vendor.name, Vendor.id)
    ):
        if normalized := normalize_name_for_matching(name):
            by_norm[normalized].append((vid, name))
    duplicate_vendors = [
        DuplicateVendorGroupOut(
            normalized_name=key, vendors=[{"id": str(vid), "name": name} for vid, name in group]
        )
        for key, group in by_norm.items()
        if len(group) > 1
    ]
    totals["duplicate_vendors"] = len(duplicate_vendors)
    if deep:
        candidates, missing = await _inspect(session, user_id, settings.upload_dir)
        for key, values in (("duplicate_products", candidates), ("missing_attachments", missing)):
            totals[key] = len(values)
            items[key] = values[offset : offset + limit]
    return QualityReportOut(
        missing_category=items["missing_category"],
        missing_price=items["missing_price"],
        missing_vendor=items["missing_vendor"],
        missing_volume=items["missing_volume"],
        missing_cover=items["missing_cover"],
        invalid_remaining=items["invalid_remaining"],
        duplicate_vendors=duplicate_vendors[offset : offset + limit],
        duplicate_products=items.get("duplicate_products", []),
        missing_attachments=items.get("missing_attachments", []),
        inspected_files=deep,
        totals=totals,
    )
