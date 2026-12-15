"""v2.0.2 핫 경로 복합 인덱스 추가 및 첨부 부분 유니크 인덱스 보정.

Revision ID: 0023_v2_0_2_indexes
Revises: 0022_v2_renewal
Create Date: 2026-12-15
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0023_v2_0_2_indexes"
down_revision = "0022_v2_renewal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 기존 uq_attachment_user_sha256_kind_owner 는 소유자 FK 2개가 항상 NULL 이라 PostgreSQL 에서
    # 무력했다. NULLS NOT DISTINCT + deleted_at IS NULL 부분 유니크 인덱스로 대체한다.
    op.drop_constraint("uq_attachment_user_sha256_kind_owner", "attachment", type_="unique")
    op.create_index(
        "uq_attachment_user_sha256_kind_owner",
        "attachment",
        ["user_id", "sha256", "kind", "product_id", "bottle_id", "tasting_session_id"],
        unique=True,
        postgresql_nulls_not_distinct=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_attachment_user_id_sha256",
        "attachment",
        ["user_id", "sha256"],
    )
    op.create_index(
        "ix_purchase_user_id_deleted_at_sku_id",
        "purchase",
        ["user_id", "deleted_at", "sku_id"],
    )
    op.create_index(
        "ix_tasting_session_user_id_deleted_at_product_id",
        "tasting_session",
        ["user_id", "deleted_at", "product_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_tasting_session_user_id_deleted_at_product_id", table_name="tasting_session")
    op.drop_index("ix_purchase_user_id_deleted_at_sku_id", table_name="purchase")
    op.drop_index("ix_attachment_user_id_sha256", table_name="attachment")
    op.drop_index("uq_attachment_user_sha256_kind_owner", table_name="attachment")
    op.create_unique_constraint(
        "uq_attachment_user_sha256_kind_owner",
        "attachment",
        ["user_id", "sha256", "kind", "product_id", "bottle_id", "tasting_session_id"],
    )
