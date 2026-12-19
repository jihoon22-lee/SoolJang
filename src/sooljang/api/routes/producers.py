"""생산자(증류소·와이너리·양조장) CRUD 및 병합 라우터."""

from __future__ import annotations

import uuid
from urllib.parse import urlsplit

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select

from sooljang.api.deps import SessionDep, UserDep
from sooljang.api.errors import ConflictError, NotFoundError, ValidationFailedError
from sooljang.application.parties import find_producer_for_write
from sooljang.application.write_locks import lock_user_writes
from sooljang.clock import utc_now
from sooljang.infrastructure.database.models import Producer, Product

router = APIRouter(prefix="/producers", tags=["producers"])


def _validate_website(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 2000:
        raise ValueError("URL은 2000자를 넘을 수 없습니다")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL은 http:// 또는 https:// 형식이어야 합니다")
    return cleaned


class ProducerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, max_length=80)
    region: str | None = Field(default=None, max_length=120)
    website: str | None = Field(default=None, max_length=2000)
    note: str | None = None

    @field_validator("website")
    @classmethod
    def _check_website(cls, value: str | None) -> str | None:
        return _validate_website(value)


class ProducerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, max_length=80)
    region: str | None = Field(default=None, max_length=120)
    website: str | None = Field(default=None, max_length=2000)
    note: str | None = None

    @field_validator("website")
    @classmethod
    def _check_website(cls, value: str | None) -> str | None:
        return _validate_website(value)


class ProducerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    name_en: str | None = None
    country: str | None = None
    region: str | None = None
    website: str | None = None
    note: str | None = None
    product_count: int = 0


class ProducerMerge(BaseModel):
    target_id: uuid.UUID


@router.get("", response_model=list[ProducerOut], summary="생산자 목록")
async def list_producers(session: SessionDep, user_id: UserDep) -> list[ProducerOut]:
    counts = {
        pid: cnt
        for pid, cnt in await session.execute(
            select(Product.producer_id, func.count())
            .where(
                Product.user_id == user_id,
                Product.deleted_at.is_(None),
                Product.producer_id.is_not(None),
            )
            .group_by(Product.producer_id)
        )
    }
    rows = await session.scalars(
        select(Producer)
        .where(Producer.user_id == user_id, Producer.deleted_at.is_(None))
        .order_by(Producer.name)
    )
    return [
        ProducerOut(
            id=p.id,
            name=p.name,
            name_en=p.name_en,
            country=p.country,
            region=p.region,
            website=p.website,
            note=p.note,
            product_count=int(counts.get(p.id, 0)),
        )
        for p in rows
    ]


@router.post(
    "", response_model=ProducerOut, status_code=status.HTTP_201_CREATED, summary="생산자 생성"
)
async def create_producer(
    payload: ProducerCreate, session: SessionDep, user_id: UserDep
) -> ProducerOut:
    name = payload.name.strip()
    if not name:
        raise ValidationFailedError("생산자 이름을 입력하세요")
    await lock_user_writes(session, user_id)
    producer = await find_producer_for_write(session, user_id, name)
    if producer is None:
        producer = Producer(user_id=user_id, name=name)
        session.add(producer)
    elif producer.deleted_at is None:
        raise ConflictError(f"이미 존재하는 생산자입니다: {name}")
    else:
        producer.deleted_at = None
        producer.name = name
    for key, value in payload.model_dump(exclude={"name"}, exclude_unset=True).items():
        setattr(producer, key, value)
    await session.commit()
    return ProducerOut.model_validate(producer)


@router.patch("/{producer_id}", response_model=ProducerOut, summary="생산자 수정")
async def update_producer(
    producer_id: uuid.UUID, payload: ProducerUpdate, session: SessionDep, user_id: UserDep
) -> ProducerOut:
    await lock_user_writes(session, user_id)
    producer = await session.scalar(
        select(Producer).where(
            Producer.id == producer_id, Producer.user_id == user_id, Producer.deleted_at.is_(None)
        )
    )
    if producer is None:
        raise NotFoundError("생산자를 찾을 수 없습니다")
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        if data["name"] is None:
            raise ValidationFailedError("생산자 이름을 입력하세요")
        cleaned = data["name"].strip()
        if not cleaned:
            raise ValidationFailedError("생산자 이름을 입력하세요")
        dup = await session.scalar(
            select(Producer.id).where(
                Producer.user_id == user_id,
                func.lower(Producer.name) == cleaned.lower(),
                Producer.id != producer.id,
                Producer.deleted_at.is_(None),
            )
        )
        if dup is not None:
            raise ConflictError(f"이미 존재하는 생산자입니다: {cleaned}")
        data["name"] = cleaned
    for k, v in data.items():
        setattr(producer, k, v)
    await session.commit()
    return ProducerOut.model_validate(producer)


@router.post("/{producer_id}/merge", summary="생산자 병합")
async def merge_producer(
    producer_id: uuid.UUID, payload: ProducerMerge, session: SessionDep, user_id: UserDep
) -> dict[str, int]:
    if payload.target_id == producer_id:
        raise ConflictError("자기 자신과 병합할 수 없습니다")
    await lock_user_writes(session, user_id)
    src = await session.scalar(
        select(Producer).where(
            Producer.id == producer_id, Producer.user_id == user_id, Producer.deleted_at.is_(None)
        )
    )
    dst = await session.scalar(
        select(Producer).where(
            Producer.id == payload.target_id,
            Producer.user_id == user_id,
            Producer.deleted_at.is_(None),
        )
    )
    if src is None or dst is None:
        raise NotFoundError("생산자를 찾을 수 없습니다")
    prods = list(
        await session.scalars(
            select(Product).where(
                Product.user_id == user_id,
                Product.producer_id == src.id,
                Product.deleted_at.is_(None),
            )
        )
    )
    for prod in prods:
        prod.producer_id = dst.id
    src.deleted_at = utc_now()
    await session.commit()
    return {"moved_products": len(prods)}


@router.delete("/{producer_id}", status_code=status.HTTP_204_NO_CONTENT, summary="생산자 삭제")
async def delete_producer(producer_id: uuid.UUID, session: SessionDep, user_id: UserDep) -> None:
    await lock_user_writes(session, user_id)
    producer = await session.scalar(
        select(Producer).where(
            Producer.id == producer_id, Producer.user_id == user_id, Producer.deleted_at.is_(None)
        )
    )
    if producer is None:
        raise NotFoundError("생산자를 찾을 수 없습니다")
    prods = await session.scalars(
        select(Product).where(
            Product.user_id == user_id,
            Product.producer_id == producer.id,
            Product.deleted_at.is_(None),
        )
    )
    for prod in prods:
        prod.producer_id = None
    producer.deleted_at = utc_now()
    await session.commit()
