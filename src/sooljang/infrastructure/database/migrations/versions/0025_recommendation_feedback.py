"""제품 쌍별 추천 만족도 기록."""

import sqlalchemy as sa
from alembic import op

revision = "0025_recommendation_feedback"
down_revision = "0024_record_integrity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recommendation_feedback",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "product_id",
            sa.Uuid(),
            sa.ForeignKey("product.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "candidate_id",
            sa.Uuid(),
            sa.ForeignKey("product.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("feedback", sa.String(16), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("feedback IN ('helpful','irrelevant')", name="feedback_values"),
        sa.CheckConstraint("product_id <> candidate_id", name="distinct_products"),
    )


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("LOCK TABLE recommendation_feedback IN ACCESS EXCLUSIVE MODE"))
    if connection.scalar(sa.text("SELECT EXISTS(SELECT FROM recommendation_feedback)")):
        raise RuntimeError("사용자 평가가 존재하므로 추천 이력을 삭제하지 않습니다")
    op.drop_table("recommendation_feedback")
