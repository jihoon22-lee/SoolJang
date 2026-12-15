"""제품·규격 라우터 (v2.0)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Query, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from sooljang.api.deps import SessionDep, UserDep
from sooljang.api.errors import ConflictError, NotFoundError, ValidationFailedError
from sooljang.api.pagination import Cursor, SortOrder, apply_cursor, normalize_limit
from sooljang.api.schemas.product import (
    FilteredPricesOut,
    ProductBulkUpdate,
    ProductCoverUpdate,
    ProductCreate,
    ProductMetricsOut,
    ProductOut,
    ProductPage,
    ProductUpdate,
    SimilarProductOut,
    SkuCreate,
    SkuOut,
    SkuUpdate,
    TagBrief,
)
from sooljang.application.barcodes import InvalidBarcodeError, normalize_optional
from sooljang.application.products import (
    ProductFilters,
    SortKey,
    _rating,
    build_product_query,
    category_path_map,
    ensure_category_exists,
    ensure_producer_exists,
    filtered_prices_from_row,
    load_product,
    metrics_from_row,
    normalized_name_of,
    producer_name_map,
    resolve_producer_id,
    resolve_tag_ids,
    resolve_variety_ids,
    sku_summaries_for_products,
    soft_delete_product,
    sort_column_for,
)
from sooljang.application.skus import (
    create_sku,
    delete_unused_sku,
    load_live_sku_for_write,
    validate_sku_volume_change,
)
from sooljang.application.write_locks import lock_user_writes
from sooljang.infrastructure.database.metrics_sql import (
    product_tasting_rating_query,
    single_product_metrics_query,
)
from sooljang.infrastructure.database.models import (
    Attachment,
    Product,
    ProductTag,
    ProductVariety,
    Sku,
)

router = APIRouter(prefix="/products", tags=["products"])
skus_router = APIRouter(prefix="/skus", tags=["products"])


def _to_out(
    product: Product,
    *,
    metrics: dict[str, Any],
    category_paths: dict[uuid.UUID, list[str]],
    producer_names: dict[uuid.UUID, str],
    sku_summaries: list[dict[str, Any]],
    effective_rating: Decimal | None = None,
    avg_tasting_rating: Decimal | None = None,
    tasting_count: int = 0,
    filtered_prices: dict[str, Any] | None = None,
    filtered_stock_count: int | None = None,
) -> ProductOut:
    return ProductOut(
        id=product.id,
        name=product.name,
        name_en=product.name_en,
        search_aliases=product.search_aliases,
        category_id=product.category_id,
        category_path=category_paths.get(product.category_id, []) if product.category_id else [],
        producer_id=product.producer_id,
        producer_name=producer_names.get(product.producer_id) if product.producer_id else None,
        cover_attachment_id=product.cover_attachment_id,
        country=product.country,
        region=product.region,
        abv=product.abv,
        vintage=product.vintage,
        age_years=product.age_years,
        personal_rating=product.personal_rating,
        effective_rating=effective_rating,
        avg_tasting_rating=avg_tasting_rating,
        tasting_count=tasting_count,
        note=product.note,
        varieties=[link.variety.name for link in product.varieties if link.deleted_at is None],
        tags=[
            TagBrief.model_validate(link.tag)
            for link in product.product_tags
            if link.deleted_at is None and link.tag.deleted_at is None
        ],
        skus=[SkuOut.model_validate(sku) for sku in product.skus if sku.deleted_at is None],
        sku_summaries=sku_summaries,
        filtered_prices=FilteredPricesOut(**filtered_prices)
        if filtered_prices is not None
        else None,
        filtered_stock_count=filtered_stock_count,
        metrics=ProductMetricsOut(**metrics),
        created_at=product.created_at,
        updated_at=product.updated_at,
    )


@router.get("", response_model=ProductPage, summary="제품 목록 조회")
async def list_products(
    session: SessionDep,
    user_id: UserDep,
    q: Annotated[str | None, Query(max_length=300)] = None,
    category_id: Annotated[uuid.UUID | None, Query()] = None,
    include_descendants: Annotated[bool, Query()] = True,
    country: Annotated[str | None, Query()] = None,
    abv_min: Annotated[Decimal | None, Query(ge=0, le=100)] = None,
    abv_max: Annotated[Decimal | None, Query(ge=0, le=100)] = None,
    vintage_min: Annotated[int | None, Query(ge=1800, le=2200)] = None,
    vintage_max: Annotated[int | None, Query(ge=1800, le=2200)] = None,
    rating_min: Annotated[Decimal | None, Query(ge=0, le=10)] = None,
    in_stock: Annotated[bool | None, Query()] = None,
    vendor_id: Annotated[uuid.UUID | None, Query()] = None,
    volume_ml: Annotated[int | None, Query(gt=0, le=100_000)] = None,
    variety: Annotated[str | None, Query()] = None,
    tag_id: Annotated[uuid.UUID | None, Query()] = None,
    storage_location_id: Annotated[uuid.UUID | None, Query()] = None,
    price_per_100ml_min: Annotated[Decimal | None, Query(ge=0)] = None,
    price_per_100ml_max: Annotated[Decimal | None, Query(ge=0)] = None,
    purchased_on_min: Annotated[date | None, Query()] = None,
    purchased_on_max: Annotated[date | None, Query()] = None,
    sort: Annotated[SortKey, Query()] = "name",
    order: Annotated[SortOrder, Query()] = "asc",
    limit: Annotated[int | None, Query(ge=1, le=200)] = None,
    cursor: Annotated[str | None, Query()] = None,
) -> ProductPage:
    page_size = normalize_limit(limit)
    filters = ProductFilters(
        q=q,
        category_id=category_id,
        include_descendants=include_descendants,
        country=country,
        abv_min=abv_min,
        abv_max=abv_max,
        vintage_min=vintage_min,
        vintage_max=vintage_max,
        rating_min=rating_min,
        in_stock=in_stock,
        vendor_id=vendor_id,
        volume_ml=volume_ml,
        variety=variety,
        tag_id=tag_id,
        storage_location_id=storage_location_id,
        price_per_100ml_min=price_per_100ml_min,
        price_per_100ml_max=price_per_100ml_max,
        purchased_on_min=purchased_on_min,
        purchased_on_max=purchased_on_max,
    )

    statement, metrics, price_metrics, effective_rating_expr = await build_product_query(
        session, user_id=user_id, filters=filters
    )
    sort_metrics = (
        price_metrics
        if sort in {"avg_list_price", "avg_paid_price", "price_per_100ml", "paid_total"}
        else metrics
    )
    sort_col = sort_column_for(sort, sort_metrics, effective_rating_expr)
    statement = statement.add_columns(sort_col.label("cursor_sort_value"))
    statement = apply_cursor(
        statement,
        sort_column=sort_col,
        id_column=Product.id,
        cursor=Cursor.decode(cursor) if cursor else None,
        order=order,
    ).limit(page_size + 1)

    rows = (await session.execute(statement)).all()
    category_paths = await category_path_map(session, user_id)
    producer_names = await producer_name_map(session, user_id)

    has_more = len(rows) > page_size
    visible = rows[:page_size]
    effective_map = {row[0].id: _rating(row.effective_rating) for row in visible}
    summaries = await sku_summaries_for_products(
        session,
        user_id=user_id,
        products=[row[0] for row in visible],
        effective_ratings=effective_map,
    )

    items = [
        _to_out(
            row[0],
            metrics=metrics_from_row(row, effective_rating=effective_map[row[0].id]),
            category_paths=category_paths,
            producer_names=producer_names,
            sku_summaries=summaries.get(row[0].id, []),
            effective_rating=effective_map[row[0].id],
            avg_tasting_rating=_rating(row.avg_tasting_rating),
            tasting_count=int(row.tasting_count or 0),
            filtered_prices=filtered_prices_from_row(row)
            if filters.purchase_scope.active
            else None,
            filtered_stock_count=int(row.filtered_stock_count or 0)
            if filters.purchase_scope.active
            else None,
        )
        for row in visible
    ]
    next_cursor = (
        Cursor(sort_value=visible[-1].cursor_sort_value, id=visible[-1][0].id).encode()
        if has_more
        else None
    )
    return ProductPage(items=items, next_cursor=next_cursor)


async def _single_product_out(
    session: SessionDep, *, user_id: uuid.UUID, product: Product
) -> ProductOut:
    row = (await session.execute(single_product_metrics_query(user_id, product.id))).one_or_none()
    t_sub = product_tasting_rating_query(user_id).subquery("t_single")
    t_row = (
        await session.execute(select(t_sub).where(t_sub.c.product_id == product.id))
    ).one_or_none()
    avg_t = _rating(t_row.avg_tasting_rating) if t_row else None
    t_cnt = int(t_row.tasting_count or 0) if t_row else 0
    eff = _rating(product.personal_rating) if product.personal_rating is not None else avg_t

    category_paths = await category_path_map(session, user_id)
    producer_names = await producer_name_map(session, user_id)
    summaries = await sku_summaries_for_products(
        session,
        user_id=user_id,
        products=[product],
        effective_ratings={product.id: eff},
    )
    return _to_out(
        product,
        metrics=metrics_from_row(row, effective_rating=eff),
        category_paths=category_paths,
        producer_names=producer_names,
        sku_summaries=summaries.get(product.id, []),
        effective_rating=eff,
        avg_tasting_rating=avg_t,
        tasting_count=t_cnt,
    )


@router.get("/{product_id}", response_model=ProductOut, summary="제품 상세 조회")
async def get_product(product_id: uuid.UUID, session: SessionDep, user_id: UserDep) -> ProductOut:
    product = await load_product(session, user_id=user_id, product_id=product_id)
    return await _single_product_out(session, user_id=user_id, product=product)


@router.post(
    "", response_model=ProductOut, status_code=status.HTTP_201_CREATED, summary="제품 등록"
)
async def create_product(
    payload: ProductCreate, session: SessionDep, user_id: UserDep
) -> ProductOut:
    await lock_user_writes(session, user_id)
    await ensure_category_exists(session, user_id=user_id, category_id=payload.category_id)
    producer_id = payload.producer_id
    if producer_id is not None:
        await ensure_producer_exists(session, user_id=user_id, producer_id=producer_id)
    elif payload.producer_name and payload.producer_name.strip():
        producer_id = await resolve_producer_id(
            session, user_id=user_id, name=payload.producer_name
        )

    norm = normalized_name_of(payload.name)
    duplicate = await session.scalar(
        select(Product.id).where(
            Product.user_id == user_id,
            Product.normalized_name == norm,
            Product.vintage == payload.vintage,
            Product.abv == payload.abv,
            Product.deleted_at.is_(None),
        )
    )
    if duplicate is not None:
        raise ConflictError("같은 이름·빈티지·도수의 제품이 이미 있습니다")

    product = Product(
        user_id=user_id,
        name=payload.name.strip(),
        name_en=payload.name_en.strip() if payload.name_en else None,
        search_aliases=payload.search_aliases,
        normalized_name=norm,
        category_id=payload.category_id,
        producer_id=producer_id,
        country=payload.country,
        region=payload.region,
        abv=payload.abv,
        vintage=payload.vintage,
        age_years=payload.age_years,
        personal_rating=payload.personal_rating,
        note=payload.note,
    )
    session.add(product)
    await session.flush()

    if payload.variety_names:
        for idx, vid in enumerate(
            await resolve_variety_ids(session, user_id=user_id, names=payload.variety_names)
        ):
            session.add(
                ProductVariety(
                    user_id=user_id, product_id=product.id, variety_id=vid, sort_order=idx
                )
            )
    if payload.tag_names:
        for tid in await resolve_tag_ids(session, user_id=user_id, names=payload.tag_names):
            session.add(ProductTag(user_id=user_id, product_id=product.id, tag_id=tid))

    for sku_in in payload.skus:
        try:
            barcode, barcode_type = normalize_optional(sku_in.barcode)
        except InvalidBarcodeError as error:
            raise ValidationFailedError(str(error)) from error
        session.add(
            Sku(
                user_id=user_id,
                product_id=product.id,
                volume_ml=sku_in.volume_ml,
                barcode=barcode,
                barcode_type=barcode_type,
                package_note=sku_in.package_note,
            )
        )

    pid = product.id
    await session.commit()
    session.expire(product)
    reloaded = await load_product(session, user_id=user_id, product_id=pid)
    return await _single_product_out(session, user_id=user_id, product=reloaded)


@router.get("/{product_id}/metrics", response_model=ProductMetricsOut, summary="제품 파생 지표")
async def get_product_metrics(
    product_id: uuid.UUID, session: SessionDep, user_id: UserDep
) -> ProductMetricsOut:
    product = await load_product(session, user_id=user_id, product_id=product_id)
    out = await _single_product_out(session, user_id=user_id, product=product)
    return out.metrics


@router.patch("/{product_id}", response_model=ProductOut, summary="제품 수정")
async def update_product(
    product_id: uuid.UUID, payload: ProductUpdate, session: SessionDep, user_id: UserDep
) -> ProductOut:
    await lock_user_writes(session, user_id)
    product = await load_product(session, user_id=user_id, product_id=product_id, for_update=True)
    data = payload.model_dump(exclude_unset=True)

    if "category_id" in data:
        await ensure_category_exists(session, user_id=user_id, category_id=data["category_id"])
    if "producer_id" in data:
        await ensure_producer_exists(session, user_id=user_id, producer_id=data["producer_id"])
    if "producer_name" in data:
        pname = data.pop("producer_name")
        if pname and pname.strip():
            data["producer_id"] = await resolve_producer_id(session, user_id=user_id, name=pname)
        elif "producer_id" not in data:
            data["producer_id"] = None

    variety_names = data.pop("variety_names", None)
    tag_names = data.pop("tag_names", None)

    for key, value in data.items():
        if key == "name" and value is not None:
            product.name = value.strip()
            product.normalized_name = normalized_name_of(product.name)
        elif key == "name_en":
            product.name_en = value.strip() if value else None
        else:
            setattr(product, key, value)

    if variety_names is not None:
        product.varieties.clear()
        await session.flush()
        for idx, vid in enumerate(
            await resolve_variety_ids(session, user_id=user_id, names=variety_names)
        ):
            session.add(
                ProductVariety(
                    user_id=user_id, product_id=product.id, variety_id=vid, sort_order=idx
                )
            )

    if tag_names is not None:
        product.product_tags.clear()
        await session.flush()
        for tid in await resolve_tag_ids(session, user_id=user_id, names=tag_names):
            session.add(ProductTag(user_id=user_id, product_id=product.id, tag_id=tid))

    pid = product.id
    await session.commit()
    session.expire(product)
    reloaded = await load_product(session, user_id=user_id, product_id=pid)
    return await _single_product_out(session, user_id=user_id, product=reloaded)


@router.patch("/{product_id}/cover", response_model=ProductOut, summary="제품 대표 사진 설정")
async def set_product_cover(
    product_id: uuid.UUID, payload: ProductCoverUpdate, session: SessionDep, user_id: UserDep
) -> ProductOut:
    product = await load_product(session, user_id=user_id, product_id=product_id, for_update=True)
    if payload.attachment_id is not None:
        att = await session.scalar(
            select(Attachment).where(
                Attachment.id == payload.attachment_id,
                Attachment.user_id == user_id,
                Attachment.product_id == product_id,
                Attachment.deleted_at.is_(None),
            )
        )
        if att is None:
            raise NotFoundError("이 제품에 속한 첨부 이미지를 찾을 수 없습니다")
    product.cover_attachment_id = payload.attachment_id
    await session.commit()
    reloaded = await load_product(session, user_id=user_id, product_id=product_id)
    return await _single_product_out(session, user_id=user_id, product=reloaded)


@router.post("/bulk-update", status_code=status.HTTP_200_OK, summary="제품 일괄 주종·태그 변경")
async def bulk_update_products(
    payload: ProductBulkUpdate, session: SessionDep, user_id: UserDep
) -> dict[str, int]:
    await lock_user_writes(session, user_id)
    if payload.category_id is not None:
        await ensure_category_exists(session, user_id=user_id, category_id=payload.category_id)
    tag_ids = (
        await resolve_tag_ids(session, user_id=user_id, names=payload.add_tag_names)
        if payload.add_tag_names
        else []
    )
    products = list(
        await session.scalars(
            select(Product)
            .where(
                Product.user_id == user_id,
                Product.id.in_(payload.product_ids),
                Product.deleted_at.is_(None),
            )
            .options(selectinload(Product.product_tags))
        )
    )
    for product in products:
        if payload.category_id is not None:
            product.category_id = payload.category_id
        existing_tags = {link.tag_id for link in product.product_tags if link.deleted_at is None}
        for tid in tag_ids:
            if tid not in existing_tags:
                session.add(ProductTag(user_id=user_id, product_id=product.id, tag_id=tid))
    await session.commit()
    return {"updated": len(products)}


@router.get(
    "/{product_id}/similar",
    response_model=list[SimilarProductOut],
    summary="유사한 취향의 술 추천 (향미·5축 감각 기반)",
)
async def get_similar_products(
    product_id: uuid.UUID,
    session: SessionDep,
    user_id: UserDep,
    limit: Annotated[int, Query(ge=1, le=12)] = 5,
) -> list[SimilarProductOut]:
    from collections import defaultdict

    from sooljang.domain.similarity import ProductTasteVector, rank_similar_products
    from sooljang.infrastructure.database.metrics_sql import product_stats_rows_query
    from sooljang.infrastructure.database.models import TastingSession

    await load_product(session, user_id=user_id, product_id=product_id)
    live_products = (
        await session.execute(
            select(
                Product.id,
                Product.name,
                Product.category_id,
                Product.personal_rating,
            ).where(
                Product.user_id == user_id,
                Product.deleted_at.is_(None),
            )
        )
    ).all()
    stat_rows = (await session.execute(product_stats_rows_query(user_id))).all()
    in_stock_map = {row.product_id: int(row.in_stock or 0) for row in stat_rows}
    t_rows = (
        await session.execute(
            select(
                TastingSession.product_id,
                TastingSession.flavor_tags,
                TastingSession.sensory_profile,
                TastingSession.rating,
            ).where(
                TastingSession.user_id == user_id,
                TastingSession.deleted_at.is_(None),
            )
        )
    ).all()

    tags_by_prod: dict[uuid.UUID, set[str]] = defaultdict(set)
    sensory_sums: dict[uuid.UUID, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    rating_sums: dict[uuid.UUID, list[float]] = defaultdict(list)
    for pid, tags, sensory, t_rating in t_rows:
        for t in tags or []:
            if isinstance(t, str) and t.strip():
                tags_by_prod[pid].add(t.strip())
        if isinstance(sensory, dict):
            for axis, val in sensory.items():
                if isinstance(val, int | float) and 1 <= val <= 5:
                    sensory_sums[pid][axis].append(float(val))
        if t_rating is not None:
            rating_sums[pid].append(float(t_rating))

    vectors: list[ProductTasteVector] = []
    target_vec: ProductTasteVector | None = None
    for pid, pname, cat_id, p_rating in live_products:
        avg_sensory = {
            axis: sum(vals) / len(vals) for axis, vals in sensory_sums.get(pid, {}).items() if vals
        }
        t_ratings = rating_sums.get(pid, [])
        eff_rating = (
            float(p_rating)
            if p_rating is not None
            else (round(sum(t_ratings) / len(t_ratings), 1) if t_ratings else None)
        )
        vec = ProductTasteVector(
            product_id=pid,
            product_name=pname,
            category_id=cat_id,
            sensory=avg_sensory,
            flavor_tags=frozenset(tags_by_prod.get(pid, set())),
            in_stock_count=in_stock_map.get(pid, 0),
            effective_rating=eff_rating,
        )
        if pid == product_id:
            target_vec = vec
        vectors.append(vec)

    if target_vec is None:
        return []
    matches = rank_similar_products(target_vec, vectors, limit=limit)
    return [
        SimilarProductOut(
            product_id=m.product_id,
            product_name=m.product_name,
            score=m.score,
            shared_flavors=list(m.shared_flavors),
            in_stock_count=m.in_stock_count,
            effective_rating=(
                Decimal(str(m.effective_rating)) if m.effective_rating is not None else None
            ),
        )
        for m in matches
    ]


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT, summary="제품 삭제")
async def delete_product(product_id: uuid.UUID, session: SessionDep, user_id: UserDep) -> None:
    await lock_user_writes(session, user_id)
    product = await load_product(session, user_id=user_id, product_id=product_id, for_update=True)
    await soft_delete_product(session, product)
    await session.commit()


# --- 규격(SKU) ---------------------------------------------------------------


@router.post(
    "/{product_id}/skus",
    response_model=SkuOut,
    status_code=status.HTTP_201_CREATED,
    summary="규격 추가",
)
async def add_sku(
    product_id: uuid.UUID, payload: SkuCreate, session: SessionDep, user_id: UserDep
) -> SkuOut:
    await lock_user_writes(session, user_id)
    try:
        sku = await create_sku(
            session,
            user_id=user_id,
            product_id=product_id,
            volume_ml=payload.volume_ml,
            barcode=payload.barcode,
            package_note=payload.package_note,
            restore_empty=True,
        )
    except InvalidBarcodeError as error:
        raise ValidationFailedError(str(error)) from error
    await session.commit()
    return SkuOut.model_validate(sku)


@skus_router.patch("/{sku_id}", response_model=SkuOut, summary="규격 수정")
async def update_sku(
    sku_id: uuid.UUID, payload: SkuUpdate, session: SessionDep, user_id: UserDep
) -> SkuOut:
    await lock_user_writes(session, user_id)
    sku = await load_live_sku_for_write(session, user_id=user_id, sku_id=sku_id)
    data = payload.model_dump(exclude_unset=True)
    if "volume_ml" in data and data["volume_ml"] is not None:
        await validate_sku_volume_change(session, sku, data["volume_ml"])
        sku.volume_ml = data["volume_ml"]
    if "barcode" in data:
        try:
            barcode, barcode_type = normalize_optional(data["barcode"])
        except InvalidBarcodeError as error:
            raise ValidationFailedError(str(error)) from error
        if barcode is not None:
            dup = await session.scalar(
                select(Sku.id).where(
                    Sku.user_id == user_id,
                    Sku.barcode == barcode,
                    Sku.id != sku.id,
                    Sku.deleted_at.is_(None),
                )
            )
            if dup is not None:
                raise ValidationFailedError(f"이미 다른 규격에 등록된 바코드입니다: {barcode}")
        sku.barcode = barcode
        sku.barcode_type = barcode_type
    if "package_note" in data:
        sku.package_note = data["package_note"]
    await session.commit()
    return SkuOut.model_validate(sku)


@skus_router.delete("/{sku_id}", status_code=status.HTTP_204_NO_CONTENT, summary="미사용 규격 삭제")
async def remove_sku(sku_id: uuid.UUID, session: SessionDep, user_id: UserDep) -> None:
    await lock_user_writes(session, user_id)
    # 이미 삭제된 규격(살아있는 제품 소속)을 다시 지워도 멱등하게 204 를 반환한다.
    existing_deleted = await session.scalar(
        select(Sku)
        .join(Product, Product.id == Sku.product_id)
        .where(
            Sku.id == sku_id,
            Sku.user_id == user_id,
            Sku.deleted_at.is_not(None),
            Product.deleted_at.is_(None),
        )
    )
    if existing_deleted is not None:
        return
    sku = await load_live_sku_for_write(session, user_id=user_id, sku_id=sku_id)
    await delete_unused_sku(session, sku)
    await session.commit()
