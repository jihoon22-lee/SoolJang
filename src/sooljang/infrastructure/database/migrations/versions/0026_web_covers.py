"""대표 이미지는 인터넷에서 구한 이미지만 쓰고 출처를 함께 보관한다."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0026_web_covers"
down_revision = "0025_recommendation_feedback"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("attachment", sa.Column("source", JSONB(none_as_null=True), nullable=True))
    # 대표였던 내 사진은 갤러리에 남긴다. 되돌릴 때 같은 사진을 다시 고르도록 표시해 둔다.
    # 화면에서 고친 것이 아니므로 updated_at 은 바꾸지 않는다.
    op.execute(
        "UPDATE attachment SET source = jsonb_build_object('former_cover', true) "
        "FROM product WHERE product.cover_attachment_id = attachment.id"
    )
    op.execute(
        "UPDATE product SET cover_attachment_id = NULL WHERE cover_attachment_id IS NOT NULL"
    )
    op.create_check_constraint(
        op.f("ck_attachment_cover_has_source"),
        "attachment",
        "kind <> 'cover' OR (product_id IS NOT NULL"
        " AND source ->> 'image_url' IS NOT NULL AND source ->> 'page_url' IS NOT NULL)",
    )
    op.create_index(
        "uq_attachment_live_cover",
        "attachment",
        ["product_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'cover' AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("LOCK TABLE attachment, product IN ACCESS EXCLUSIVE MODE"))
    if connection.scalar(sa.text("SELECT EXISTS(SELECT FROM attachment WHERE kind = 'cover')")):
        raise RuntimeError(
            "인터넷에서 구한 대표 이미지가 있어 이전 스키마로 내릴 수 없습니다. "
            "이전 앱은 이 종류의 첨부를 읽지 못합니다"
        )
    op.execute(
        "UPDATE product SET cover_attachment_id = attachment.id FROM attachment "
        "WHERE attachment.product_id = product.id AND attachment.deleted_at IS NULL "
        "AND attachment.source ->> 'former_cover' = 'true'"
    )
    op.drop_index("uq_attachment_live_cover", table_name="attachment")
    op.drop_constraint(op.f("ck_attachment_cover_has_source"), "attachment", type_="check")
    op.drop_column("attachment", "source")
