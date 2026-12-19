"""구매·병·시음 이벤트를 원본과 같은 트랜잭션에 쓴다."""

from __future__ import annotations

import datetime
import decimal
import uuid
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.api.errors import ConflictError
from sooljang.clock import utc_now
from sooljang.infrastructure.database.base import new_uuid
from sooljang.infrastructure.database.models import (
    Bottle,
    BottleStatus,
    Purchase,
    RecordEvent,
    StorageLocation,
    TastingSession,
    Vendor,
)

type TrackedRecord = Purchase | Bottle | TastingSession


def _plain(value: Any) -> Any:
    if isinstance(value, datetime.date | datetime.datetime):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, uuid.UUID):
        return str(value)
    if hasattr(value, "value") and isinstance(value.value, str):
        return value.value
    return value


def log_event(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    entity: str,
    entity_id: uuid.UUID,
    action: str,
    detail: dict[str, Any],
) -> None:
    session.add(
        RecordEvent(
            # PostgreSQL now()는 트랜잭션 시작 시각이라 잠금을 기다린 변경보다 앞설 수 있다.
            created_at=utc_now(),
            user_id=user_id,
            entity=entity,
            entity_id=entity_id,
            action=action,
            detail={key: _plain(value) for key, value in detail.items()},
        )
    )


def add_record(session: AsyncSession, record: TrackedRecord, *, source: str = "manual") -> None:
    """미리 ID를 정해 병 생성 이력도 본문과 함께 일괄 저장한다."""
    if record.id is None:
        record.id = new_uuid()
    session.add(record)
    if isinstance(record, Purchase):
        keys = ("quantity", "purchased_on", "vendor_id", "unit_paid_price", "currency")
    elif isinstance(record, Bottle):
        keys = ("label_no", "status", "remaining_ml")
    else:
        keys = ("tasted_on", "rating", "poured_ml")
    log_event(
        session,
        user_id=record.user_id,
        entity=record.__tablename__,
        entity_id=record.id,
        action="create",
        detail={"source": source, **{key: getattr(record, key) for key in keys}},
    )


def set_deletion(
    session: AsyncSession,
    record: TrackedRecord,
    when: datetime.datetime | None,
    *,
    source: str = "manual",
) -> None:
    log_event(
        session,
        user_id=record.user_id,
        entity=record.__tablename__,
        entity_id=record.id,
        action="delete" if when is not None else "restore",
        detail={"source": source, "deleted_at": [_plain(record.deleted_at), _plain(when)]},
    )
    record.deleted_at = when


_REFERENCES: dict[str, type[Vendor] | type[StorageLocation]] = {
    "vendor_id": Vendor,
    "storage_location_id": StorageLocation,
    "from_location_id": StorageLocation,
    "to_location_id": StorageLocation,
}


def _referenced_ids(detail: dict[str, Any], field: str) -> list[str]:
    value = detail.get(field)
    values = value if isinstance(value, list) else [value]
    return [item for item in values if isinstance(item, str)]


async def _with_labels(
    session: AsyncSession, user_id: uuid.UUID, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    wanted: dict[type[Vendor] | type[StorageLocation], set[uuid.UUID]] = {}
    for row in rows:
        for field, model in _REFERENCES.items():
            for raw in _referenced_ids(row["detail"], field):
                try:
                    wanted.setdefault(model, set()).add(uuid.UUID(raw))
                except ValueError:
                    continue
    names: dict[str, str] = {}
    for model, ids in wanted.items():
        result = await session.execute(
            select(model.id, model.name).where(model.user_id == user_id, model.id.in_(ids))
        )
        names.update({str(row_id): name for row_id, name in result.tuples()})
    for row in rows:
        row["labels"] = {
            raw: names[raw]
            for field in _REFERENCES
            for raw in _referenced_ids(row["detail"], field)
            if raw in names
        }
    return rows


def changes(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    return {
        key: [_plain(before.get(key)), _plain(value)]
        for key, value in after.items()
        if _plain(before.get(key)) != _plain(value)
    }


def _events(record: TrackedRecord) -> Select[tuple[RecordEvent]]:
    return (
        select(RecordEvent)
        .where(
            RecordEvent.user_id == record.user_id,
            RecordEvent.entity == record.__tablename__,
            RecordEvent.entity_id == record.id,
            RecordEvent.deleted_at.is_(None),
        )
        .order_by(RecordEvent.created_at.desc(), RecordEvent.id.desc())
    )


def can_restore_tasting(record: TastingSession, bottle: object | None) -> bool:
    """삭제 중 병의 상태나 개봉 기간이 바뀌었다면 사용자 확인 없이 연결하지 않는다."""
    if record.bottle_id is None:
        return True
    return (
        isinstance(bottle, Bottle)
        and bottle.status != BottleStatus.UNOPENED
        and (bottle.opened_on is None or bottle.opened_on <= record.tasted_on)
        and (bottle.finished_on is None or record.tasted_on <= bottle.finished_on)
    )


async def entity_history(
    session: AsyncSession, record: TrackedRecord, *, detailed: bool
) -> list[dict[str, Any]]:
    stmt = _events(record)
    if not detailed and not isinstance(record, TastingSession):
        stmt = stmt.where(RecordEvent.action.not_in(("create", "delete", "split", "merge")))
    rows: list[dict[str, Any]] = []
    for event in await session.scalars(stmt):
        row = {"at": event.created_at, "action": event.action, "detail": event.detail}
        if detailed:
            latest = not rows and isinstance(record, TastingSession)
            row.update(
                id=event.id,
                record_updated_at=record.updated_at,
                can_revert=latest and record.deleted_at is None and event.action == "update",
                can_restore=latest
                and record.deleted_at is not None
                and event.action == "delete"
                and can_restore_tasting(record, record.bottle),
            )
        rows.append(row)
    return await _with_labels(session, record.user_id, rows)


async def previous_tasting_fields(
    session: AsyncSession,
    record: TastingSession,
    event_id: uuid.UUID,
    *,
    editable_fields: set[str],
) -> dict[str, Any]:
    """응답에 보인 값만 믿지 않고 최신 이력과 실제 변경 후 값까지 대조한다."""
    event = await session.scalar(_events(record).limit(1))
    if event is None or event.id != event_id or event.action != "update" or not event.detail:
        raise ConflictError("가장 최근에 수정한 시음만 되돌릴 수 있습니다")
    previous = {}
    for key, values in event.detail.items():
        if (
            key not in editable_fields
            or not isinstance(values, list)
            or len(values) != 2
            or _plain(getattr(record, key)) != values[1]
        ):
            raise ConflictError("현재 기록과 변경 이력이 달라 되돌릴 수 없습니다")
        previous[key] = values[0]
    return previous
