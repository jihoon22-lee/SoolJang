"""자유 태그 CRUD 라우터."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from sooljang.api.deps import SessionDep, UserDep
from sooljang.api.errors import ConflictError, NotFoundError
from sooljang.clock import utc_now
from sooljang.infrastructure.database.models import ProductTag, Tag

router = APIRouter(prefix="/tags", tags=["tags"])


class TagCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    color: str | None = Field(default=None, max_length=32)


class TagUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    color: str | None = Field(default=None, max_length=32)


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: str | None = None
    product_count: int = 0


@router.get("", response_model=list[TagOut], summary="태그 목록")
async def list_tags(session: SessionDep, user_id: UserDep) -> list[TagOut]:
    counts = {
        tid: cnt
        for tid, cnt in await session.execute(
            select(ProductTag.tag_id, func.count())
            .where(ProductTag.user_id == user_id, ProductTag.deleted_at.is_(None))
            .group_by(ProductTag.tag_id)
        )
    }
    rows = await session.scalars(
        select(Tag).where(Tag.user_id == user_id, Tag.deleted_at.is_(None)).order_by(Tag.name)
    )
    return [
        TagOut(id=t.id, name=t.name, color=t.color, product_count=int(counts.get(t.id, 0)))
        for t in rows
    ]


@router.post("", response_model=TagOut, status_code=status.HTTP_201_CREATED, summary="태그 생성")
async def create_tag(payload: TagCreate, session: SessionDep, user_id: UserDep) -> TagOut:
    name = payload.name.strip().lstrip("#").strip()
    exists = await session.scalar(
        select(Tag.id).where(
            Tag.user_id == user_id,
            func.lower(Tag.name) == name.lower(),
            Tag.deleted_at.is_(None),
        )
    )
    if exists is not None:
        raise ConflictError(f"이미 존재하는 태그입니다: {name}")
    tag = Tag(user_id=user_id, name=name, color=payload.color)
    session.add(tag)
    await session.commit()
    return TagOut(id=tag.id, name=tag.name, color=tag.color, product_count=0)


@router.patch("/{tag_id}", response_model=TagOut, summary="태그 수정")
async def update_tag(
    tag_id: uuid.UUID, payload: TagUpdate, session: SessionDep, user_id: UserDep
) -> TagOut:
    tag = await session.scalar(
        select(Tag).where(Tag.id == tag_id, Tag.user_id == user_id, Tag.deleted_at.is_(None))
    )
    if tag is None:
        raise NotFoundError("태그를 찾을 수 없습니다")
    if payload.name is not None:
        tag.name = payload.name.strip().lstrip("#").strip()
    if payload.color is not None:
        tag.color = payload.color
    await session.commit()
    return TagOut(id=tag.id, name=tag.name, color=tag.color)


@router.delete("/{tag_id}", status_code=status.HTTP_204_NO_CONTENT, summary="태그 삭제")
async def delete_tag(tag_id: uuid.UUID, session: SessionDep, user_id: UserDep) -> None:
    tag = await session.scalar(
        select(Tag).where(Tag.id == tag_id, Tag.user_id == user_id, Tag.deleted_at.is_(None))
    )
    if tag is None:
        raise NotFoundError("태그를 찾을 수 없습니다")
    now = utc_now()
    tag.deleted_at = now
    links = await session.scalars(
        select(ProductTag).where(ProductTag.tag_id == tag_id, ProductTag.deleted_at.is_(None))
    )
    for link in links:
        link.deleted_at = now
    await session.commit()
