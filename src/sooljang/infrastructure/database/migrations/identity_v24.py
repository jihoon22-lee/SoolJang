"""0024에서 사용할 Unicode 식별 규칙을 고정하고 변경 전 충돌을 찾는다."""

import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa


def normalized_v24(name: str) -> str:
    folded = unicodedata.normalize("NFKC", name).casefold()
    if not any(ch.isalnum() for ch in folded):
        return ""
    separated = "".join(
        ch if ch.isalnum() or unicodedata.category(ch).startswith("M") else " " for ch in folded
    )
    return " ".join(separated.split())


@dataclass
class IdentityReport:
    updates: list[dict[str, Any]] = field(default_factory=list)
    invalid: list[uuid.UUID] = field(default_factory=list)
    conflicts: list[list[uuid.UUID]] = field(default_factory=list)


def inspect_identities(connection: sa.Connection) -> IdentityReport:
    rows = connection.execute(
        sa.text(
            "SELECT id, user_id, name, normalized_name, vintage, abv, deleted_at "
            "FROM product ORDER BY id"
        )
    )
    report = IdentityReport()
    groups: dict[tuple[Any, ...], list[uuid.UUID]] = {}
    for row in rows:
        key = normalized_v24(row.name)
        if not key or len(key) > 300:
            if row.deleted_at is None:
                report.invalid.append(row.id)
            continue
        if key != row.normalized_name:
            report.updates.append({"name_key": key, "product_id": row.id})
        if row.deleted_at is None:
            groups.setdefault((row.user_id, key, row.vintage, row.abv), []).append(row.id)
    report.conflicts = [ids for ids in groups.values() if len(ids) > 1]
    return report
