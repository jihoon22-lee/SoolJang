"""전체 컬렉션 JSON/CSV 내보내기 라우터 (데이터 락인 해소 · 엑셀 수식 인젝션 방어)."""

from __future__ import annotations

import csv
import io
import json
import uuid
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import lazyload

from sooljang.api.deps import SessionDep, UserDep
from sooljang.api.pagination import SortOrder
from sooljang.application.attachments import live_attachment_conditions
from sooljang.application.products import (
    ProductFilters,
    SortKey,
    _money,
    _rating,
    build_product_query,
    category_path_map,
    sort_column_for,
)
from sooljang.application.tastings import tasting_conditions
from sooljang.clock import local_today
from sooljang.infrastructure.database.models import (
    Attachment,
    Bottle,
    Category,
    Producer,
    Product,
    ProductTag,
    ProductVariety,
    Purchase,
    SavedView,
    Sku,
    StorageLocation,
    Tag,
    TastingSession,
    Variety,
    Vendor,
    WishlistItem,
)

router = APIRouter(prefix="/exports", tags=["exports"])

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_csv_cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_FORMULA_PREFIXES) or text.lstrip().startswith(_FORMULA_PREFIXES):
        return f"'{text}"
    return text


@router.get(
    "/cellar.csv", response_class=Response, summary="셀러 필터와 정렬을 적용한 전체 제품 CSV"
)
async def cellar_csv(
    session: SessionDep,
    user_id: UserDep,
    q: Annotated[str | None, Query(max_length=300)] = None,
    category_id: uuid.UUID | None = None,
    storage_location_id: uuid.UUID | None = None,
    tag_id: uuid.UUID | None = None,
    in_stock: bool | None = None,
    rating_min: Annotated[Decimal | None, Query(ge=0, le=10)] = None,
    sort: SortKey = "updated_at",
    order: SortOrder = "desc",
) -> Response:
    filters = ProductFilters(
        q=q,
        category_id=category_id,
        storage_location_id=storage_location_id,
        tag_id=tag_id,
        in_stock=in_stock,
        rating_min=rating_min,
    )
    stmt, metrics, prices, rating = await build_product_query(
        session, user_id=user_id, filters=filters
    )
    sort_col = sort_column_for(
        sort,
        prices
        if sort in {"avg_list_price", "avg_paid_price", "price_per_100ml", "paid_total"}
        else metrics,
        rating,
    )
    ordering = sort_col.asc() if order == "asc" else sort_col.desc()
    rows = await session.stream(
        stmt.with_only_columns(
            Product.name,
            Product.category_id,
            Product.country,
            Product.abv,
            rating,
            metrics.c.in_stock,
            metrics.c.avg_paid_price,
            metrics.c.price_per_100ml,
            maintain_column_froms=True,
        ).order_by(ordering.nulls_last(), Product.id.asc() if order == "asc" else Product.id.desc())
    )
    categories = await category_path_map(session, user_id)
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(
        ["이름", "주종", "국가", "도수", "대표평점", "보유병수", "실평단가", "100ml당가격"]
    )
    count = 0
    async for name, category, country, abv, effective, stock, avg, unit in rows:
        writer.writerow(
            [
                _safe_csv_cell(v)
                for v in (
                    name,
                    " > ".join(categories.get(category, [])),
                    country,
                    abv,
                    _rating(effective),
                    int(stock or 0),
                    _money(avg),
                    _money(unit),
                )
            ]
        )
        count += 1
    return Response(
        buf.getvalue().encode(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="sooljang-cellar.csv"',
            "X-Row-Count": str(count),
            "Cache-Control": "private, no-store",
        },
    )


def _fields(row: Any, names: str) -> dict[str, Any]:
    """명시한 업무 필드만 포함한다. DB 내부 저장 경로·인증 정보는 제외한다."""
    return {key: getattr(row, key) for key in ("id", "created_at", "updated_at", *names.split())}


@router.get("/collection", summary="전체 컬렉션 내보내기 (JSON/CSV)")
async def export_collection(
    session: SessionDep,
    user_id: UserDep,
    fmt: Annotated[Literal["json", "csv"], Query(alias="format")] = "json",
) -> Response:
    """인증된 사용자의 전체 주류 컬렉션(제품·구매·병·시음·위시리스트)을 내보낸다."""
    cat_paths = await category_path_map(session, user_id)
    products = list(
        await session.scalars(
            select(Product)
            .options(lazyload("*"))
            .where(Product.user_id == user_id, Product.deleted_at.is_(None))
            .order_by(Product.name.asc())
        )
    )
    skus = list(
        await session.scalars(
            select(Sku)
            .options(lazyload("*"))
            .where(Sku.user_id == user_id, Sku.deleted_at.is_(None))
        )
    )
    vendor_rows = list(
        await session.scalars(
            select(Vendor).where(Vendor.user_id == user_id, Vendor.deleted_at.is_(None))
        )
    )
    vendors = {v.id: v.name for v in vendor_rows}
    purchases = list(
        await session.scalars(
            select(Purchase)
            .options(lazyload("*"))
            .where(Purchase.user_id == user_id, Purchase.deleted_at.is_(None))
            .order_by(Purchase.purchased_on.desc().nulls_last())
        )
    )
    stamp = local_today().isoformat()
    prod_map = {p.id: p for p in products}
    sku_map = {s.id: s for s in skus}

    if fmt == "csv":
        buf = io.StringIO()
        buf.write("\ufeff")  # UTF-8 BOM for Excel
        writer = csv.writer(buf)
        writer.writerow(
            [
                "제품명",
                "영문명",
                "주종",
                "국가",
                "도수(%)",
                "빈티지",
                "용량(ml)",
                "구매일",
                "구매처",
                "병수",
                "통화",
                "병당정가(KRW)",
                "병당실구매가(KRW)",
                "외화단가",
                "환율",
                "평점(10점)",
                "메모",
            ]
        )
        written_products: set[object] = set()
        for pur in purchases:
            sku = sku_map.get(pur.sku_id)
            prod = prod_map.get(sku.product_id) if sku else None
            if prod is None or sku is None:
                continue
            written_products.add(prod.id)
            cat_str = " > ".join(cat_paths.get(prod.category_id, [])) if prod.category_id else ""
            writer.writerow(
                [
                    _safe_csv_cell(prod.name),
                    _safe_csv_cell(prod.name_en),
                    _safe_csv_cell(cat_str),
                    _safe_csv_cell(prod.country),
                    _safe_csv_cell(prod.abv),
                    _safe_csv_cell(prod.vintage),
                    _safe_csv_cell(sku.volume_ml),
                    _safe_csv_cell(pur.purchased_on.isoformat() if pur.purchased_on else ""),
                    _safe_csv_cell(vendors.get(pur.vendor_id, "") if pur.vendor_id else ""),
                    _safe_csv_cell(pur.quantity),
                    _safe_csv_cell(pur.currency),
                    _safe_csv_cell(pur.unit_list_price),
                    _safe_csv_cell(pur.unit_paid_price),
                    _safe_csv_cell(pur.foreign_unit_price),
                    _safe_csv_cell(pur.fx_rate),
                    _safe_csv_cell(prod.personal_rating),
                    _safe_csv_cell(prod.note),
                ]
            )
        for prod in products:
            if prod.id in written_products:
                continue
            cat_str = " > ".join(cat_paths.get(prod.category_id, [])) if prod.category_id else ""
            writer.writerow(
                [
                    _safe_csv_cell(prod.name),
                    _safe_csv_cell(prod.name_en),
                    _safe_csv_cell(cat_str),
                    _safe_csv_cell(prod.country),
                    _safe_csv_cell(prod.abv),
                    _safe_csv_cell(prod.vintage),
                    "",
                    "",
                    "",
                    0,
                    "KRW",
                    "",
                    "",
                    "",
                    "",
                    _safe_csv_cell(prod.personal_rating),
                    _safe_csv_cell(prod.note),
                ]
            )
        return Response(
            content=buf.getvalue().encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="sooljang-collection-{stamp}.csv"',
                "Cache-Control": "no-store",
            },
        )

    async def active(model: Any, fields: str, *conditions: Any) -> list[dict[str, Any]]:
        stmt = (
            select(model)
            .options(lazyload("*"))
            .where(model.user_id == user_id, model.deleted_at.is_(None), *conditions)
            .order_by(model.id)
        )
        return [_fields(row, fields) for row in await session.scalars(stmt)]

    valid_skus = [item for item in skus if item.product_id in prod_map]
    sku_ids = {item.id for item in valid_skus}
    valid_purchases = [item for item in purchases if item.sku_id in sku_ids]
    purchase_ids = {item.id for item in valid_purchases}
    bottles = await active(
        Bottle,
        "purchase_id label_no status opened_on finished_on remaining_ml storage_location_id note",
    )
    tags = await active(Tag, "name color")
    tag_ids = {row["id"] for row in tags}
    varieties = await active(Variety, "name note")
    variety_ids = {row["id"] for row in varieties}
    links = await active(ProductTag, "product_id tag_id")
    parts = await active(ProductVariety, "product_id variety_id sort_order")
    payload = {
        "exported_on": stamp,
        "schema_version": "2.2.0",
        "scope": "active_collection",
        "products": [
            {
                **_fields(
                    p,
                    "name name_en search_aliases category_id producer_id cover_attachment_id "
                    "country region abv vintage age_years personal_rating note import_note",
                ),
                "category_path": cat_paths.get(p.category_id, []) if p.category_id else [],
            }
            for p in products
        ],
        "skus": [
            _fields(s, "product_id volume_ml barcode barcode_type package_note") for s in valid_skus
        ],
        "purchases": [
            {
                **_fields(
                    pur,
                    "sku_id vendor_id purchased_on quantity currency unit_list_price "
                    "unit_paid_price foreign_unit_price fx_rate discount_note import_note "
                    "import_source_id",
                ),
                "vendor_name": vendors.get(pur.vendor_id) if pur.vendor_id else None,
            }
            for pur in valid_purchases
        ],
        "bottles": [b for b in bottles if b["purchase_id"] in purchase_ids],
        "tastings": await active(
            TastingSession,
            "product_id bottle_id sku_id tasted_on poured_ml rating nose palate finish note "
            "flavor_tags sensory_profile photo_attachment_id place companions",
            *tasting_conditions(user_id),
        ),
        "wishlist": await active(
            WishlistItem,
            "name name_en category_name abv vintage age_years volume_ml target_price currency "
            "reference_urls note archived_at converted_product_id converted_purchase_id",
        ),
        "categories": await active(Category, "parent_id name slug sort_order is_seeded note"),
        "storage_locations": await active(StorageLocation, "name kind note"),
        "vendors": [_fields(v, "name kind url note") for v in vendor_rows],
        "producers": await active(Producer, "name name_en country region website note"),
        "varieties": varieties,
        "tags": tags,
        "product_tags": [
            row for row in links if row["product_id"] in prod_map and row["tag_id"] in tag_ids
        ],
        "product_varieties": [
            row
            for row in parts
            if row["product_id"] in prod_map and row["variety_id"] in variety_ids
        ],
        "saved_views": await active(SavedView, "name definition"),
        "attachments": await active(
            Attachment,
            "kind product_id bottle_id purchase_id tasting_session_id caption original_filename "
            "content_type byte_size width height sha256 source",
            *live_attachment_conditions(user_id),
        ),
    }
    return Response(
        content=json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="sooljang-collection-{stamp}.json"',
            "Cache-Control": "no-store",
        },
    )
