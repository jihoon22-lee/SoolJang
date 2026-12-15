"""전체 컬렉션 JSON/CSV 내보내기 라우터 (데이터 락인 해소 · 엑셀 수식 인젝션 방어)."""

from __future__ import annotations

import csv
import io
import json
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response
from sqlalchemy import select

from sooljang.api.deps import SessionDep, UserDep
from sooljang.application.products import category_path_map
from sooljang.clock import local_today
from sooljang.infrastructure.database.models import (
    Bottle,
    Product,
    Purchase,
    Sku,
    TastingSession,
    Vendor,
    WishlistItem,
)

router = APIRouter(prefix="/exports", tags=["exports"])

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_csv_cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_FORMULA_PREFIXES):
        return f"'{text}"
    return text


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
            .where(Product.user_id == user_id, Product.deleted_at.is_(None))
            .order_by(Product.name.asc())
        )
    )
    skus = list(
        await session.scalars(select(Sku).where(Sku.user_id == user_id, Sku.deleted_at.is_(None)))
    )
    vendors = {
        v.id: v.name
        for v in await session.scalars(
            select(Vendor).where(Vendor.user_id == user_id, Vendor.deleted_at.is_(None))
        )
    }
    purchases = list(
        await session.scalars(
            select(Purchase)
            .where(Purchase.user_id == user_id, Purchase.deleted_at.is_(None))
            .order_by(Purchase.purchased_on.desc().nulls_last())
        )
    )
    bottles = list(
        await session.scalars(
            select(Bottle).where(Bottle.user_id == user_id, Bottle.deleted_at.is_(None))
        )
    )
    tastings = list(
        await session.scalars(
            select(TastingSession)
            .join(Product, Product.id == TastingSession.product_id)
            .where(
                TastingSession.user_id == user_id,
                TastingSession.deleted_at.is_(None),
                Product.deleted_at.is_(None),
            )
            .order_by(TastingSession.tasted_on.desc())
        )
    )
    wishlist = list(
        await session.scalars(
            select(WishlistItem)
            .where(WishlistItem.user_id == user_id, WishlistItem.deleted_at.is_(None))
            .order_by(WishlistItem.updated_at.desc())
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

    payload = {
        "exported_on": stamp,
        "schema_version": "2.0.2",
        "products": [
            {
                "id": str(p.id),
                "name": p.name,
                "name_en": p.name_en,
                "category_path": cat_paths.get(p.category_id, []) if p.category_id else [],
                "country": p.country,
                "region": p.region,
                "abv": str(p.abv) if p.abv is not None else None,
                "vintage": p.vintage,
                "age_years": str(p.age_years) if p.age_years is not None else None,
                "personal_rating": p.personal_rating,
                "note": p.note,
            }
            for p in products
        ],
        "skus": [
            {
                "id": str(s.id),
                "product_id": str(s.product_id),
                "volume_ml": s.volume_ml,
                "barcode": s.barcode,
            }
            for s in skus
            if s.product_id in prod_map
        ],
        "purchases": [
            {
                "id": str(pur.id),
                "sku_id": str(pur.sku_id),
                "vendor_name": vendors.get(pur.vendor_id) if pur.vendor_id else None,
                "purchased_on": pur.purchased_on.isoformat() if pur.purchased_on else None,
                "quantity": pur.quantity,
                "currency": pur.currency,
                "unit_list_price": (
                    str(pur.unit_list_price) if pur.unit_list_price is not None else None
                ),
                "unit_paid_price": (
                    str(pur.unit_paid_price) if pur.unit_paid_price is not None else None
                ),
                "foreign_unit_price": (
                    str(pur.foreign_unit_price) if pur.foreign_unit_price is not None else None
                ),
                "fx_rate": str(pur.fx_rate) if pur.fx_rate is not None else None,
            }
            for pur in purchases
            if pur.sku_id in sku_map and sku_map[pur.sku_id].product_id in prod_map
        ],
        "bottles": [
            {
                "id": str(b.id),
                "purchase_id": str(b.purchase_id),
                "label_no": b.label_no,
                "status": b.status.value,
                "opened_on": b.opened_on.isoformat() if b.opened_on else None,
                "finished_on": b.finished_on.isoformat() if b.finished_on else None,
                "remaining_ml": b.remaining_ml,
            }
            for b in bottles
        ],
        "tastings": [
            {
                "id": str(t.id),
                "product_id": str(t.product_id),
                "bottle_id": str(t.bottle_id) if t.bottle_id else None,
                "tasted_on": t.tasted_on.isoformat(),
                "poured_ml": t.poured_ml,
                "rating": t.rating,
                "nose": t.nose,
                "palate": t.palate,
                "finish": t.finish,
                "note": t.note,
                "flavor_tags": list(t.flavor_tags or []),
                "sensory_profile": t.sensory_profile,
                "place": t.place,
                "companions": t.companions,
            }
            for t in tastings
        ],
        "wishlist": [
            {
                "id": str(w.id),
                "name": w.name,
                "name_en": w.name_en,
                "target_price": str(w.target_price) if w.target_price is not None else None,
                "currency": w.currency,
                "note": w.note,
                "reference_urls": list(w.reference_urls or []),
            }
            for w in wishlist
        ],
    }
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="sooljang-collection-{stamp}.json"',
            "Cache-Control": "no-store",
        },
    )
