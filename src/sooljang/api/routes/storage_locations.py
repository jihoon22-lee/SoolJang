"""보관 위치 단일 CRUD 라우터."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from sooljang.api.deps import SessionDep, UserDep
from sooljang.api.errors import ConflictError, NotFoundError, ValidationFailedError
from sooljang.application.history import log_event
from sooljang.application.write_locks import lock_user_writes
from sooljang.clock import utc_now
from sooljang.infrastructure.database.models import Bottle, BottleStatus, StorageLocation

router = APIRouter(prefix="/storage-locations", tags=["storage-locations"])


class StorageLocationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str = Field(default="shelf", max_length=24)
    note: str | None = None


class StorageLocationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    kind: str | None = Field(default=None, max_length=24)
    note: str | None = None


class StorageLocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    kind: str
    note: str | None = None
    in_stock_count: int = 0


@router.get("", response_model=list[StorageLocationOut], summary="보관 위치 목록")
async def list_locations(session: SessionDep, user_id: UserDep) -> list[StorageLocationOut]:
    counts = {
        loc_id: cnt
        for loc_id, cnt in await session.execute(
            select(Bottle.storage_location_id, func.count())
            .where(
                Bottle.user_id == user_id,
                Bottle.deleted_at.is_(None),
                Bottle.storage_location_id.is_not(None),
                Bottle.status.in_([BottleStatus.UNOPENED, BottleStatus.OPEN]),
            )
            .group_by(Bottle.storage_location_id)
        )
    }
    rows = await session.scalars(
        select(StorageLocation)
        .where(StorageLocation.user_id == user_id, StorageLocation.deleted_at.is_(None))
        .order_by(StorageLocation.name)
    )
    return [
        StorageLocationOut(
            id=loc.id,
            name=loc.name,
            kind=loc.kind,
            note=loc.note,
            in_stock_count=int(counts.get(loc.id, 0)),
        )
        for loc in rows
    ]


@router.post(
    "",
    response_model=StorageLocationOut,
    status_code=status.HTTP_201_CREATED,
    summary="보관 위치 생성",
)
async def create_location(
    payload: StorageLocationCreate, session: SessionDep, user_id: UserDep
) -> StorageLocationOut:
    name = payload.name.strip()
    if not name:
        raise ValidationFailedError("보관 위치 이름을 입력하세요")
    await lock_user_writes(session, user_id)
    exists = await session.scalar(
        select(StorageLocation.id).where(
            StorageLocation.user_id == user_id,
            StorageLocation.name == name,
            StorageLocation.deleted_at.is_(None),
        )
    )
    if exists is not None:
        raise ConflictError(f"이미 같은 이름의 보관 위치가 있습니다: {name}")
    loc = StorageLocation(user_id=user_id, name=name, kind=payload.kind, note=payload.note)
    session.add(loc)
    await session.commit()
    return StorageLocationOut(id=loc.id, name=loc.name, kind=loc.kind, note=loc.note)


@router.patch("/{location_id}", response_model=StorageLocationOut, summary="보관 위치 수정")
async def update_location(
    location_id: uuid.UUID,
    payload: StorageLocationUpdate,
    session: SessionDep,
    user_id: UserDep,
) -> StorageLocationOut:
    await lock_user_writes(session, user_id)
    loc = await session.scalar(
        select(StorageLocation).where(
            StorageLocation.id == location_id,
            StorageLocation.user_id == user_id,
            StorageLocation.deleted_at.is_(None),
        )
    )
    if loc is None:
        raise NotFoundError("보관 위치를 찾을 수 없습니다")
    data = payload.model_dump(exclude_unset=True)
    if any(not data[key] for key in ("name", "kind") if key in data):
        raise ValidationFailedError("이름과 종류는 비워 둘 수 없습니다")
    if "name" in data:
        cleaned = data["name"].strip()
        if not cleaned:
            raise ValidationFailedError("보관 위치 이름을 입력하세요")
        dup = await session.scalar(
            select(StorageLocation.id).where(
                StorageLocation.user_id == user_id,
                StorageLocation.name == cleaned,
                StorageLocation.id != loc.id,
                StorageLocation.deleted_at.is_(None),
            )
        )
        if dup is not None:
            raise ConflictError(f"이미 같은 이름의 보관 위치가 있습니다: {cleaned}")
        data["name"] = cleaned
    for k, v in data.items():
        setattr(loc, k, v)
    count = await session.scalar(
        select(func.count())
        .select_from(Bottle)
        .where(
            Bottle.user_id == user_id,
            Bottle.storage_location_id == loc.id,
            Bottle.deleted_at.is_(None),
            Bottle.status.in_([BottleStatus.UNOPENED, BottleStatus.OPEN]),
        )
    )
    await session.commit()
    return StorageLocationOut(
        id=loc.id, name=loc.name, kind=loc.kind, note=loc.note, in_stock_count=count or 0
    )


@router.delete("/{location_id}", status_code=status.HTTP_204_NO_CONTENT, summary="보관 위치 삭제")
async def delete_location(location_id: uuid.UUID, session: SessionDep, user_id: UserDep) -> None:
    await lock_user_writes(session, user_id)
    loc = await session.scalar(
        select(StorageLocation).where(
            StorageLocation.id == location_id,
            StorageLocation.user_id == user_id,
            StorageLocation.deleted_at.is_(None),
        )
    )
    if loc is None:
        raise NotFoundError("보관 위치를 찾을 수 없습니다")
    bottles = await session.scalars(
        select(Bottle).where(
            Bottle.storage_location_id == location_id,
            Bottle.user_id == user_id,
            Bottle.deleted_at.is_(None),
        )
    )
    for bottle in bottles:
        log_event(
            session,
            user_id=user_id,
            entity="bottle",
            entity_id=bottle.id,
            action="move",
            detail={"from_location_id": location_id, "to_location_id": None},
        )
        bottle.storage_location_id = None
    loc.deleted_at = utc_now()
    await session.commit()
