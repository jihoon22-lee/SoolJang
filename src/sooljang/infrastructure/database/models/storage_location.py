"""보관 위치 단일 모델.

v1 에서 이원화돼 있던 `bottle.storage_location`(문자열)과 `bottle_placement`(별도 테이블)를
`storage_location` + `bottle.storage_location_id` 단일 관계로 통합한다.
"""

from __future__ import annotations

from sqlalchemy import Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from sooljang.infrastructure.database.base import Base, EntityMixin


class StorageLocation(Base, EntityMixin):
    """술병을 보관하는 물리적 위치(선반·셀러·냉장고·바 캐비닛 등)."""

    __tablename__ = "storage_location"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False, default="shelf")
    note: Mapped[str | None] = mapped_column(Text, default=None)

    __table_args__ = (
        Index(
            "uq_storage_location_user_id_name",
            "user_id",
            "name",
            unique=True,
            postgresql_where="deleted_at IS NULL",
        ),
    )

    def __repr__(self) -> str:
        return f"<StorageLocation {self.name!r} kind={self.kind!r}>"
