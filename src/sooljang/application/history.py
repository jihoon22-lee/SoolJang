"""기록 변경 이력 남기기·읽기 (v2.0)."""

from __future__ import annotations

import datetime
import decimal
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.infrastructure.database.models import RecordEvent, StorageLocation, Vendor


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
            user_id=user_id,
            entity=entity,
            entity_id=entity_id,
            action=action,
            detail={key: _plain(value) for key, value in detail.items()},
        )
    )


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


async def entity_history(
    session: AsyncSession, *, user_id: uuid.UUID, entity: str, entity_id: uuid.UUID
) -> list[dict[str, Any]]:
    events = await session.scalars(
        select(RecordEvent)
        .where(
            RecordEvent.user_id == user_id,
            RecordEvent.entity == entity,
            RecordEvent.entity_id == entity_id,
        )
        .order_by(RecordEvent.created_at.desc())
    )
    rows = [
        {"at": event.created_at, "action": event.action, "detail": event.detail} for event in events
    ]
    return await _with_labels(session, user_id, rows)


async def bottle_history(
    session: AsyncSession, *, user_id: uuid.UUID, bottle_id: uuid.UUID
) -> list[dict[str, Any]]:
    return await entity_history(session, user_id=user_id, entity="bottle", entity_id=bottle_id)
