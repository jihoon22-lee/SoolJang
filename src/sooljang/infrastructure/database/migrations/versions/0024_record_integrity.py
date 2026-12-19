"""제품 식별 키, 생성 요청 중복 방지, 원본 행과 구매 영수증 연결."""

import sqlalchemy as sa
from alembic import op

from sooljang.infrastructure.database.migrations.identity_v24 import inspect_identities

revision = "0024_record_integrity"
down_revision = "0023_v2_0_2_indexes"
branch_labels = None
depends_on = None

_OWNER = "ck_attachment_attachment_has_exactly_one_owner"
_OWNER_INDEX = "uq_attachment_user_sha256_kind_owner"
_OLD_OWNERS = ["product_id", "bottle_id", "tasting_session_id"]
_PRODUCT_COLUMNS = ["user_id", "normalized_name", "vintage", "abv"]


def _set_owners(owners: list[str]) -> None:
    op.drop_constraint(op.f(_OWNER), "attachment", type_="check")
    op.drop_index(_OWNER_INDEX, table_name="attachment")
    op.create_check_constraint(
        op.f(_OWNER), "attachment", "num_nonnulls(" + ", ".join(owners) + ") = 1"
    )
    op.create_index(
        _OWNER_INDEX,
        "attachment",
        ["user_id", "sha256", "kind", *owners],
        unique=True,
        postgresql_nulls_not_distinct=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def upgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("LOCK TABLE product IN SHARE ROW EXCLUSIVE MODE"))
    report = inspect_identities(connection)
    if report.invalid or report.conflicts:
        raise RuntimeError(
            f"제품 키 검토 (무효 {len(report.invalid)}건, 충돌 {len(report.conflicts)}그룹). "
            "python -m scripts.check_product_identities 로 확인하세요. 자동 병합하지 않습니다."
        )
    op.drop_index("uq_product_identity", table_name="product")
    if report.updates:
        connection.execute(
            sa.text("UPDATE product SET normalized_name = :name_key WHERE id = :product_id"),
            report.updates,
        )
    op.create_index(
        "uq_product_identity",
        "product",
        _PRODUCT_COLUMNS,
        unique=True,
        postgresql_nulls_not_distinct=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.add_column("purchase", sa.Column("import_source_id", sa.String(64), nullable=True))
    op.create_index(
        "ix_purchase_user_id_import_source_id",
        "purchase",
        ["user_id", "import_source_id"],
        postgresql_where=sa.text("import_source_id IS NOT NULL"),
    )
    op.add_column("attachment", sa.Column("purchase_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_attachment_purchase_id_purchase",
        "attachment",
        "purchase",
        ["purchase_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_attachment_purchase_id", "attachment", ["purchase_id"])
    _set_owners([*_OLD_OWNERS, "purchase_id"])
    op.create_table(
        "create_receipt",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("operation", sa.String(24), primary_key=True),
        sa.Column("key_hash", sa.String(64), primary_key=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(
        sa.text("LOCK TABLE attachment, purchase, create_receipt IN ACCESS EXCLUSIVE MODE")
    )
    if connection.scalar(
        sa.text(
            "SELECT EXISTS (SELECT FROM attachment WHERE purchase_id IS NOT NULL) "
            "OR EXISTS (SELECT FROM purchase WHERE import_source_id IS NOT NULL) "
            "OR EXISTS (SELECT FROM create_receipt)"
        )
    ):
        raise RuntimeError(
            "구매 영수증·가져오기 출처·저장 요청 이력이 있어 이전 스키마로 내릴 수 없습니다"
        )
    op.drop_table("create_receipt")
    _set_owners(_OLD_OWNERS)
    op.drop_index("ix_attachment_purchase_id", table_name="attachment")
    op.drop_column("attachment", "purchase_id")
    op.drop_index("ix_purchase_user_id_import_source_id", table_name="purchase")
    op.drop_column("purchase", "import_source_id")
    op.drop_index("uq_product_identity", table_name="product")
    op.create_index(
        "uq_product_identity",
        "product",
        _PRODUCT_COLUMNS,
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
