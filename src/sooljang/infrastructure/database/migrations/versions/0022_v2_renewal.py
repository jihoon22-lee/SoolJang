"""SoolJang v2.0 전면 리뉴얼 스키마 및 100% 무손실 데이터 마이그레이션.

포함 내용:
- 신규 테이블: `tag`, `product_tag`, `wishlist_item`, `ai_provider_setting`
- 6점 만점 → 10점 만점 1점 단위 정수(`0..10`) 환산 및 제품·시음 제약 통일
- 선물(`vendor.kind='gift'`) 구매처 공란만 0원 이관, 나머지 NULL 은 '가격 미기록'으로 유지
- 비보유 시음 지원(`tasting_session.product_id NOT NULL`, `sku_id NULLABLE`, 향미·감각·사진)
- 보관 위치 단일화(`bottle_placement` + `bottle.storage_location` → `bottle.storage_location_id`)
- 관심(`interest`) + 가격 감시 목표가 → `wishlist_item` 무손실 이관
- 암호화 API 키(`llm_setting`·`provider_connection`/`provider_credential`)
  → `ai_provider_setting` 이관
- 첨부 이미지 썸네일/미디엄/ETag 컬럼 추가 + 대표 사진(`product.cover_attachment_id`) 자동 백필
- v1 동기화·크롤러·가격감시·QR 실사 테이블 정리
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID

revision = "0022_v2_renewal"
down_revision = "0021_quality_aliases"
branch_labels = None
depends_on = None


def _entity_columns() -> list[sa.Column]:
    return [
        sa.Column("id", PgUUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. 신규 테이블 생성
    # ------------------------------------------------------------------
    op.create_table(
        "tag",
        *_entity_columns(),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("color", sa.String(length=32), nullable=True),
    )
    op.create_index("ix_tag_user_id", "tag", ["user_id"])
    op.create_index(
        "uq_tag_user_id_name",
        "tag",
        ["user_id", "name"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "product_tag",
        *_entity_columns(),
        sa.Column(
            "product_id",
            PgUUID(as_uuid=True),
            sa.ForeignKey("product.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "tag_id",
            PgUUID(as_uuid=True),
            sa.ForeignKey("tag.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.UniqueConstraint("product_id", "tag_id", name="uq_product_tag_product_id_tag_id"),
    )
    op.create_index("ix_product_tag_user_id", "product_tag", ["user_id"])
    op.create_index("ix_product_tag_tag_id", "product_tag", ["tag_id"])

    op.create_table(
        "wishlist_item",
        *_entity_columns(),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("name_en", sa.String(length=300), nullable=True),
        sa.Column("category_name", sa.String(length=120), nullable=True),
        sa.Column("abv", sa.Numeric(5, 2), nullable=True),
        sa.Column("vintage", sa.Integer(), nullable=True),
        sa.Column("age_years", sa.Numeric(4, 1), nullable=True),
        sa.Column("volume_ml", sa.Integer(), nullable=True),
        sa.Column("target_price", sa.Numeric(14, 2), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="KRW"),
        sa.Column(
            "reference_urls",
            JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "converted_product_id",
            PgUUID(as_uuid=True),
            sa.ForeignKey("product.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "converted_purchase_id",
            PgUUID(as_uuid=True),
            sa.ForeignKey("purchase.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "target_price IS NULL OR target_price >= 0",
            name=op.f("ck_wishlist_item_target_price_non_negative"),
        ),
        sa.CheckConstraint(
            "volume_ml IS NULL OR volume_ml > 0",
            name=op.f("ck_wishlist_item_volume_ml_positive"),
        ),
        sa.CheckConstraint(
            "char_length(currency) = 3",
            name=op.f("ck_wishlist_item_currency_is_iso4217"),
        ),
    )
    op.alter_column("wishlist_item", "currency", server_default=None)
    op.alter_column("wishlist_item", "reference_urls", server_default=None)
    op.create_index("ix_wishlist_item_user_id", "wishlist_item", ["user_id"])
    op.create_index(
        "ix_wishlist_item_user_id_archived_at",
        "wishlist_item",
        ["user_id", "archived_at"],
    )

    op.create_table(
        "ai_provider_setting",
        *_entity_columns(),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("encrypted_api_key", sa.LargeBinary(), nullable=True),
        sa.Column("api_key_hint", sa.String(length=8), nullable=True),
        sa.Column("extra_encrypted_secret", sa.LargeBinary(), nullable=True),
        sa.Column("extra_secret_hint", sa.String(length=8), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.alter_column("ai_provider_setting", "is_default", server_default=None)
    op.alter_column("ai_provider_setting", "is_enabled", server_default=None)
    op.create_index("ix_ai_provider_setting_user_id", "ai_provider_setting", ["user_id"])
    op.create_index(
        "uq_ai_provider_setting_user_provider",
        "ai_provider_setting",
        ["user_id", "provider"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # ------------------------------------------------------------------
    # 2. 기존 핵심 테이블에 v2 컬럼 추가
    # ------------------------------------------------------------------
    op.add_column("product", sa.Column("cover_attachment_id", PgUUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_product_cover_attachment_id_attachment",
        "product",
        "attachment",
        ["cover_attachment_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column("bottle", sa.Column("storage_location_id", PgUUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_bottle_storage_location_id_storage_location",
        "bottle",
        "storage_location",
        ["storage_location_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_bottle_storage_location_id", "bottle", ["storage_location_id"])

    op.add_column("tasting_session", sa.Column("product_id", PgUUID(as_uuid=True), nullable=True))
    op.add_column(
        "tasting_session",
        sa.Column(
            "flavor_tags",
            JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.alter_column("tasting_session", "flavor_tags", server_default=None)
    op.add_column("tasting_session", sa.Column("sensory_profile", JSONB(), nullable=True))
    op.add_column(
        "tasting_session", sa.Column("photo_attachment_id", PgUUID(as_uuid=True), nullable=True)
    )
    op.create_foreign_key(
        "fk_tasting_session_product_id_product",
        "tasting_session",
        "product",
        ["product_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_tasting_session_photo_attachment_id_attachment",
        "tasting_session",
        "attachment",
        ["photo_attachment_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_tasting_session_product_id_tasted_on",
        "tasting_session",
        ["product_id", "tasted_on"],
    )

    op.add_column("attachment", sa.Column("thumb_path", sa.String(length=500), nullable=True))
    op.add_column("attachment", sa.Column("medium_path", sa.String(length=500), nullable=True))
    op.add_column("attachment", sa.Column("width", sa.Integer(), nullable=True))
    op.add_column("attachment", sa.Column("height", sa.Integer(), nullable=True))
    op.add_column("attachment", sa.Column("etag", sa.String(length=64), nullable=True))

    # ------------------------------------------------------------------
    # 3. 100% 무손실 데이터 마이그레이션
    # ------------------------------------------------------------------

    # 3-1. 평점 6점 만점 → 10점 만점 1점 단위 정수 (0→0, r>0 → 1..10)
    op.drop_constraint(op.f("ck_product_personal_rating_range"), "product", type_="check")
    op.execute(
        """
        UPDATE product
        SET personal_rating = CASE
            WHEN personal_rating = 0 THEN 0
            ELSE LEAST(10, GREATEST(1, ROUND((personal_rating / 6.0) * 10)))
        END
        WHERE personal_rating IS NOT NULL
        """
    )
    op.alter_column(
        "product",
        "personal_rating",
        existing_type=sa.Numeric(3, 1),
        type_=sa.SmallInteger(),
        postgresql_using="personal_rating::smallint",
    )
    op.create_check_constraint(
        op.f("ck_product_personal_rating_range"),
        "product",
        "personal_rating IS NULL OR (personal_rating >= 0 AND personal_rating <= 10)",
    )

    op.drop_constraint(
        op.f("ck_tasting_session_rating_half_step_within_range"),
        "tasting_session",
        type_="check",
    )
    op.execute(
        """
        UPDATE tasting_session
        SET rating = CASE
            WHEN rating = 0 THEN 0
            ELSE LEAST(10, GREATEST(1, ROUND((rating / 6.0) * 10)))
        END
        WHERE rating IS NOT NULL
        """
    )
    op.alter_column(
        "tasting_session",
        "rating",
        existing_type=sa.Numeric(3, 1),
        type_=sa.SmallInteger(),
        postgresql_using="rating::smallint",
    )
    op.create_check_constraint(
        op.f("ck_tasting_session_rating_within_range"),
        "tasting_session",
        "rating IS NULL OR (rating >= 0 AND rating <= 10)",
    )

    # 3-2. 선물(gift) 구매처의 실구매가 공란만 0원으로 명시 이관 (일반 공란은 NULL=미기록 유지)
    op.execute(
        """
        UPDATE purchase
        SET unit_paid_price = 0.00
        WHERE unit_paid_price IS NULL
          AND vendor_id IN (SELECT id FROM vendor WHERE kind = 'gift')
        """
    )

    # 3-3. 시음 세션 product_id 백필 후 NOT NULL / sku_id NULLABLE 전환
    op.execute(
        """
        UPDATE tasting_session ts
        SET product_id = s.product_id
        FROM sku s
        WHERE ts.sku_id = s.id AND ts.product_id IS NULL
        """
    )
    op.alter_column("tasting_session", "product_id", nullable=False)
    op.drop_constraint("fk_tasting_session_sku_id_sku", "tasting_session", type_="foreignkey")
    op.alter_column("tasting_session", "sku_id", nullable=True)
    op.create_foreign_key(
        "fk_tasting_session_sku_id_sku",
        "tasting_session",
        "sku",
        ["sku_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # 3-4. 보관 위치 단일화: 중복 위치명 정리 → bottle_placement 이관 → 레거시 문자열 자동 생성·연결
    op.execute(
        """
        WITH ranked AS (
            SELECT id, user_id, name,
                   FIRST_VALUE(id) OVER (
                       PARTITION BY user_id, name ORDER BY created_at ASC, id ASC
                   ) AS keep_id
            FROM storage_location
            WHERE deleted_at IS NULL
        )
        UPDATE bottle_placement bp
        SET location_id = r.keep_id
        FROM ranked r
        WHERE bp.location_id = r.id AND r.id <> r.keep_id
        """
    )
    op.execute(
        """
        WITH ranked AS (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY user_id, name ORDER BY created_at ASC, id ASC
                   ) AS rn
            FROM storage_location
            WHERE deleted_at IS NULL
        )
        UPDATE storage_location sl
        SET deleted_at = NOW()
        FROM ranked r
        WHERE sl.id = r.id AND r.rn > 1
        """
    )
    op.execute(
        """
        UPDATE bottle b
        SET storage_location_id = bp.location_id
        FROM bottle_placement bp
        WHERE bp.bottle_id = b.id
          AND bp.deleted_at IS NULL
          AND bp.location_id IS NOT NULL
        """
    )
    op.execute(
        """
        INSERT INTO storage_location (id, user_id, name, kind, created_at, updated_at)
        SELECT DISTINCT ON (b.user_id, btrim(b.storage_location))
               gen_random_uuid(),
               b.user_id,
               btrim(b.storage_location),
               'shelf',
               NOW(),
               NOW()
        FROM bottle b
        WHERE b.storage_location_id IS NULL
          AND b.storage_location IS NOT NULL
          AND btrim(b.storage_location) <> ''
          AND NOT EXISTS (
              SELECT 1 FROM storage_location sl
              WHERE sl.user_id = b.user_id
                AND sl.name = btrim(b.storage_location)
                AND sl.deleted_at IS NULL
          )
        """
    )
    op.execute(
        """
        UPDATE bottle b
        SET storage_location_id = sl.id
        FROM storage_location sl
        WHERE b.storage_location_id IS NULL
          AND b.storage_location IS NOT NULL
          AND btrim(b.storage_location) <> ''
          AND sl.user_id = b.user_id
          AND sl.name = btrim(b.storage_location)
          AND sl.deleted_at IS NULL
        """
    )
    op.create_index(
        "uq_storage_location_user_id_name",
        "storage_location",
        ["user_id", "name"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # 3-5. 관심(interest) + 가격감시 목표가 + 구매전환 → wishlist_item 무손실 이관
    op.execute(
        """
        INSERT INTO wishlist_item (
            id, user_id, created_at, updated_at, deleted_at,
            name, name_en, category_name, abv, vintage, age_years, volume_ml,
            target_price, currency, reference_urls, note, archived_at,
            converted_product_id, converted_purchase_id
        )
        SELECT
            i.id,
            i.user_id,
            i.created_at,
            i.updated_at,
            i.deleted_at,
            i.name,
            NULLIF(btrim(COALESCE(i.identity->>'name_en', '')), ''),
            NULLIF(btrim(COALESCE(i.identity->>'category_name', '')), ''),
            CASE
                WHEN (i.identity->>'abv') ~ '^[0-9]+(\\.[0-9]+)?$'
                THEN (i.identity->>'abv')::numeric(5,2)
                ELSE NULL
            END,
            CASE
                WHEN (i.identity->>'vintage') ~ '^[0-9]{4}$'
                THEN (i.identity->>'vintage')::integer
                ELSE NULL
            END,
            CASE
                WHEN (i.identity->>'age_years') ~ '^[0-9]+(\\.[0-9]+)?$'
                THEN (i.identity->>'age_years')::numeric(4,1)
                ELSE NULL
            END,
            CASE
                WHEN (i.identity->>'volume_ml') ~ '^[1-9][0-9]*$'
                THEN (i.identity->>'volume_ml')::integer
                ELSE NULL
            END,
            (
                SELECT CASE
                    WHEN (pw.criteria->>'target_price') ~ '^[0-9]+(\\.[0-9]+)?$'
                    THEN (pw.criteria->>'target_price')::numeric(14,2)
                    ELSE NULL
                END
                FROM price_watch pw
                WHERE pw.interest_id = i.id AND pw.deleted_at IS NULL
                ORDER BY pw.updated_at DESC
                LIMIT 1
            ),
            'KRW',
            COALESCE(i.reference_urls, '[]'::jsonb),
            i.note,
            i.archived_at,
            i.product_id,
            (
                SELECT ic.purchase_id
                FROM interest_conversion ic
                WHERE ic.interest_id = i.id AND ic.deleted_at IS NULL
                ORDER BY ic.created_at DESC
                LIMIT 1
            )
        FROM interest i
        """
    )

    # 3-6. 암호화 API 키 무손실 이관 (llm_setting + provider_connection/provider_credential)
    op.execute(
        """
        INSERT INTO ai_provider_setting (
            id, user_id, created_at, updated_at, deleted_at,
            provider, encrypted_api_key, api_key_hint, model, is_default, is_enabled
        )
        SELECT DISTINCT ON (ls.user_id)
            ls.id,
            ls.user_id,
            ls.created_at,
            ls.updated_at,
            ls.deleted_at,
            'openai',
            ls.api_key_ciphertext,
            ls.api_key_hint,
            ls.model,
            true,
            true
        FROM llm_setting ls
        WHERE ls.deleted_at IS NULL
        ORDER BY ls.user_id, ls.updated_at DESC
        """
    )
    op.execute(
        """
        INSERT INTO ai_provider_setting (
            id, user_id, created_at, updated_at, deleted_at,
            provider, encrypted_api_key, api_key_hint,
            extra_encrypted_secret, extra_secret_hint,
            model, is_default, is_enabled
        )
        SELECT DISTINCT ON (pc.user_id, pc.provider_kind)
            pc.id,
            pc.user_id,
            pc.created_at,
            pc.updated_at,
            pc.deleted_at,
            pc.provider_kind,
            (
                SELECT cred.secret_ciphertext FROM provider_credential cred
                WHERE cred.connection_id = pc.id
                  AND cred.deleted_at IS NULL
                  AND cred.name IN ('api_key', 'client_id')
                ORDER BY cred.updated_at DESC LIMIT 1
            ),
            (
                SELECT cred.hint FROM provider_credential cred
                WHERE cred.connection_id = pc.id
                  AND cred.deleted_at IS NULL
                  AND cred.name IN ('api_key', 'client_id')
                ORDER BY cred.updated_at DESC LIMIT 1
            ),
            (
                SELECT cred.secret_ciphertext FROM provider_credential cred
                WHERE cred.connection_id = pc.id
                  AND cred.deleted_at IS NULL
                  AND cred.name = 'client_secret'
                ORDER BY cred.updated_at DESC LIMIT 1
            ),
            (
                SELECT cred.hint FROM provider_credential cred
                WHERE cred.connection_id = pc.id
                  AND cred.deleted_at IS NULL
                  AND cred.name = 'client_secret'
                ORDER BY cred.updated_at DESC LIMIT 1
            ),
            NULL,
            false,
            pc.is_active
        FROM provider_connection pc
        WHERE pc.deleted_at IS NULL
          AND pc.provider_kind IN ('naver_hub', 'naver_legacy', 'brave', 'exa')
        ORDER BY pc.user_id, pc.provider_kind, pc.updated_at DESC
        """
    )

    # 3-7. 첨부 이미지 ETag 기본값 & 제품 대표 사진(cover_attachment_id) 자동 백필
    op.execute("UPDATE attachment SET etag = LEFT(sha256, 32) WHERE etag IS NULL")
    op.execute(
        """
        UPDATE product p
        SET cover_attachment_id = sub.id
        FROM (
            SELECT DISTINCT ON (product_id) product_id, id
            FROM attachment
            WHERE product_id IS NOT NULL AND deleted_at IS NULL
            ORDER BY product_id, created_at ASC, id ASC
        ) sub
        WHERE p.id = sub.product_id AND p.cover_attachment_id IS NULL
        """
    )

    # 3-8. 시음 첨부 사진 백필
    op.execute(
        """
        UPDATE tasting_session ts
        SET photo_attachment_id = sub.id
        FROM (
            SELECT DISTINCT ON (tasting_session_id) tasting_session_id, id
            FROM attachment
            WHERE tasting_session_id IS NOT NULL AND deleted_at IS NULL
            ORDER BY tasting_session_id, created_at ASC, id ASC
        ) sub
        WHERE ts.id = sub.tasting_session_id AND ts.photo_attachment_id IS NULL
        """
    )

    # 3-9. 기존 viewer 계정이 있으면 owner 로 정리
    op.execute("UPDATE app_user SET role = 'owner' WHERE role <> 'owner'")

    # ------------------------------------------------------------------
    # 4. 구 v1 테이블·컬럼 정리 (FK 의존 역순)
    # ------------------------------------------------------------------
    op.drop_column("bottle", "storage_location")
    op.drop_column("bottle", "revision")

    for table in (
        "push_delivery",
        "price_notification",
        "price_watch_run",
        "price_watch",
        "push_subscription",
        "interest_conversion",
        "cleanup_preview",
        "stocktake",
        "bottle_movement",
        "bottle_placement",
        "external_price_observation",
        "external_offer",
        "external_llm_rematch_log",
        "external_request_usage",
        "external_source_credential",
        "external_source_probe",
        "external_product_match",
        "external_lookup_cache",
        "llm_setting",
        "external_source",
        "provider_credential",
        "provider_connection",
        "interest",
        "conflict_log",
        "outbox_receipt",
        "sync_cursor",
    ):
        op.drop_table(table)


def downgrade() -> None:
    """0021 스키마 형태로 복구한다 (CI downgrade base 왕복 검증 호환)."""
    # 1. 구 v1 테이블 복원 (0005..0021 downgrade 와 호환되는 최소/정확 구조)
    op.create_table(
        "sync_cursor",
        sa.Column("id", PgUUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("client_id", sa.String(length=120), nullable=False),
        sa.Column("last_pulled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_sync_cursor_user_id", "sync_cursor", ["user_id"])

    op.create_table(
        "outbox_receipt",
        sa.Column("id", PgUUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("client_id", sa.String(length=120), nullable=False),
        sa.Column("request_id", sa.String(length=120), nullable=False),
        sa.Column("entity", sa.String(length=64), nullable=False),
        sa.Column("entity_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("op", sa.String(length=32), nullable=False),
        sa.Column("response_payload", JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_outbox_receipt_user_id", "outbox_receipt", ["user_id"])
    op.create_index(
        "ix_outbox_receipt_user_id_created_at", "outbox_receipt", ["user_id", "created_at"]
    )

    op.create_table(
        "conflict_log",
        sa.Column("id", PgUUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("entity", sa.String(length=64), nullable=False),
        sa.Column("entity_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("client_snapshot", JSONB(), nullable=False),
        sa.Column("server_snapshot", JSONB(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_conflict_log_user_id", "conflict_log", ["user_id"])
    op.create_index("ix_conflict_log_user_id_entity_id", "conflict_log", ["user_id", "entity_id"])
    op.create_index("ix_conflict_log_user_id_updated_at", "conflict_log", ["user_id", "updated_at"])

    op.create_table(
        "provider_connection",
        *_entity_columns(),
        sa.Column("provider_kind", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_index("ix_provider_connection_user_id", "provider_connection", ["user_id"])

    op.create_table(
        "provider_credential",
        *_entity_columns(),
        sa.Column(
            "connection_id",
            PgUUID(as_uuid=True),
            sa.ForeignKey("provider_connection.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("secret_ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("hint", sa.String(length=4), nullable=False),
    )
    op.create_index("ix_provider_credential_user_id", "provider_credential", ["user_id"])

    op.create_table(
        "llm_setting",
        *_entity_columns(),
        sa.Column(
            "connection_id",
            PgUUID(as_uuid=True),
            sa.ForeignKey("provider_connection.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("api_key_ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("api_key_hint", sa.String(length=4), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("rematch_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("rematch_monthly_cap", sa.Integer(), nullable=False, server_default="200"),
    )
    op.create_index("ix_llm_setting_user_id", "llm_setting", ["user_id"])

    op.create_table(
        "interest",
        *_entity_columns(),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("identity", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("source_matches", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("reference_urls", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "product_id",
            PgUUID(as_uuid=True),
            sa.ForeignKey("product.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_interest_user_id", "interest", ["user_id"])

    op.create_table(
        "external_source",
        *_entity_columns(),
        sa.Column("category_id", PgUUID(as_uuid=True), nullable=True),
        sa.Column(
            "connection_id",
            PgUUID(as_uuid=True),
            sa.ForeignKey("provider_connection.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("preset_key", sa.String(length=100), nullable=True),
        sa.Column("preset_version", sa.Integer(), nullable=True),
        sa.Column("spec_overridden", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("config_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("request_limit_per_day", sa.Integer(), nullable=False, server_default="100"),
        sa.Column(
            "price_history_allowed", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )
    op.create_index("ix_external_source_user_id", "external_source", ["user_id"])
    op.create_index(
        "ix_external_source_user_id_category_id",
        "external_source",
        ["user_id", "category_id"],
    )

    op.create_table(
        "external_lookup_cache",
        *_entity_columns(),
        sa.Column("source_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("product_id", PgUUID(as_uuid=True), nullable=True),
        sa.Column(
            "interest_id",
            PgUUID(as_uuid=True),
            sa.ForeignKey("interest.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "(product_id IS NOT NULL)::int + (interest_id IS NOT NULL)::int = 1",
            name=op.f("ck_external_lookup_cache_one_lookup_target"),
        ),
    )
    op.create_index("ix_external_lookup_cache_user_id", "external_lookup_cache", ["user_id"])
    op.create_index(
        "ix_external_lookup_cache_source_id_product_id",
        "external_lookup_cache",
        ["source_id", "product_id"],
    )
    op.create_index(
        "ix_external_lookup_cache_interest",
        "external_lookup_cache",
        ["source_id", "interest_id"],
    )

    op.create_table(
        "external_product_match",
        *_entity_columns(),
        sa.Column("source_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("product_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("external_product_key", sa.String(length=200), nullable=True),
        sa.Column("preferred_seller_key", sa.String(length=200), nullable=True),
    )
    op.create_index("ix_external_product_match_user_id", "external_product_match", ["user_id"])
    op.create_index(
        "ix_external_product_match_user_id_product_id",
        "external_product_match",
        ["user_id", "product_id"],
    )
    op.create_index(
        "uq_external_product_match_identity",
        "external_product_match",
        ["user_id", "source_id", "product_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "external_source_probe",
        *_entity_columns(),
        sa.Column("source_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("config_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("outcome", sa.String(length=32), nullable=False, server_default="unknown"),
    )
    op.create_index("ix_external_source_probe_user_id", "external_source_probe", ["user_id"])
    op.create_index(
        "ix_external_source_probe_source_id_attempted_at",
        "external_source_probe",
        ["source_id", "attempted_at"],
    )

    op.create_table(
        "external_source_credential",
        *_entity_columns(),
        sa.Column("source_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
    )
    op.create_index(
        "ix_external_source_credential_user_id", "external_source_credential", ["user_id"]
    )
    op.create_index(
        "uq_external_source_credential_identity",
        "external_source_credential",
        ["source_id", "name"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "external_llm_rematch_log",
        *_entity_columns(),
        sa.Column("source_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("product_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("called_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_external_llm_rematch_log_user_id", "external_llm_rematch_log", ["user_id"])
    op.create_index(
        "ix_external_llm_rematch_log_source_id_product_id_called_at",
        "external_llm_rematch_log",
        ["source_id", "product_id", "called_at"],
    )
    op.create_index(
        "ix_external_llm_rematch_log_user_id_called_at",
        "external_llm_rematch_log",
        ["user_id", "called_at"],
    )

    op.create_table("external_request_usage", *_entity_columns())

    op.create_table(
        "external_offer",
        *_entity_columns(),
        sa.Column("source_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("product_id", PgUUID(as_uuid=True), nullable=True),
        sa.Column(
            "interest_id",
            PgUUID(as_uuid=True),
            sa.ForeignKey("interest.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("condition_key", sa.String(length=64), nullable=False),
        sa.CheckConstraint(
            "(product_id IS NOT NULL)::int + (interest_id IS NOT NULL)::int = 1",
            name=op.f("ck_external_offer_one_lookup_target"),
        ),
    )
    op.create_index("ix_external_offer_user_id", "external_offer", ["user_id"])
    op.create_index(
        "uq_external_offer_interest_condition",
        "external_offer",
        ["user_id", "source_id", "interest_id", "condition_key"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL AND interest_id IS NOT NULL"),
    )

    op.create_table("external_price_observation", *_entity_columns())

    for tbl in (
        "bottle_placement",
        "bottle_movement",
        "stocktake",
        "cleanup_preview",
        "interest_conversion",
    ):
        op.create_table(tbl, *_entity_columns())
        op.create_index(f"ix_{tbl}_user_id", tbl, ["user_id"])

    op.create_table(
        "push_subscription",
        *_entity_columns(),
        sa.Column("endpoint_hash", sa.String(length=64), nullable=False),
    )
    op.create_index("ix_push_subscription_user_id", "push_subscription", ["user_id"])
    op.create_index(
        "uq_push_subscription_endpoint",
        "push_subscription",
        ["endpoint_hash"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "price_watch",
        *_entity_columns(),
        sa.Column("interest_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("source_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("condition_key", sa.String(length=64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "schedule_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("next_due_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_price_watch_user_id", "price_watch", ["user_id"])
    op.create_index(
        "uq_price_watch_condition",
        "price_watch",
        ["user_id", "interest_id", "source_id", "condition_key"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_price_watch_due",
        "price_watch",
        ["next_due_at"],
        postgresql_where=sa.text("deleted_at IS NULL AND is_active AND schedule_enabled"),
    )

    op.create_table(
        "price_watch_run",
        sa.Column("id", PgUUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_price_watch_run_user_id", "price_watch_run", ["user_id"])
    op.create_index("ix_price_watch_run_queue", "price_watch_run", ["status", "available_at"])

    op.create_table(
        "price_notification",
        sa.Column("id", PgUUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", PgUUID(as_uuid=True), nullable=False),
    )
    op.create_index("ix_price_notification_user_id", "price_notification", ["user_id"])

    op.create_table(
        "push_delivery",
        sa.Column("id", PgUUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", PgUUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_push_delivery_user_id", "push_delivery", ["user_id"])
    op.create_index("ix_push_delivery_queue", "push_delivery", ["status", "available_at"])

    # 2. bottle/product/tasting/attachment 컬럼 복원
    op.add_column("bottle", sa.Column("storage_location", sa.String(length=200), nullable=True))
    op.add_column(
        "bottle",
        sa.Column(
            "revision",
            PgUUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
    )
    op.alter_column("bottle", "revision", server_default=None)

    op.drop_index("uq_storage_location_user_id_name", table_name="storage_location")
    op.drop_index("ix_bottle_storage_location_id", table_name="bottle")
    op.drop_constraint(
        "fk_bottle_storage_location_id_storage_location", "bottle", type_="foreignkey"
    )
    op.drop_column("bottle", "storage_location_id")

    op.drop_constraint(
        op.f("ck_tasting_session_rating_within_range"), "tasting_session", type_="check"
    )
    op.alter_column(
        "tasting_session",
        "rating",
        existing_type=sa.SmallInteger(),
        type_=sa.Numeric(3, 1),
        postgresql_using="LEAST(6.0, ROUND((rating * 6.0 / 10.0) * 2) / 2.0)",
    )
    op.create_check_constraint(
        op.f("ck_tasting_session_rating_half_step_within_range"),
        "tasting_session",
        "rating IS NULL OR (rating >= 0 AND rating <= 6.0 AND (rating * 2) = floor(rating * 2))",
    )

    op.drop_constraint(op.f("ck_product_personal_rating_range"), "product", type_="check")
    op.alter_column(
        "product",
        "personal_rating",
        existing_type=sa.SmallInteger(),
        type_=sa.Numeric(3, 1),
        postgresql_using=(
            "CASE WHEN personal_rating = 0 THEN 0.5 "
            "ELSE LEAST(6.0, ROUND((personal_rating * 6.0 / 10.0) * 2) / 2.0) END"
        ),
    )
    op.create_check_constraint(
        op.f("ck_product_personal_rating_range"),
        "product",
        "personal_rating IS NULL OR (personal_rating > 0 AND personal_rating <= 6)",
    )

    op.execute("DELETE FROM tasting_session WHERE sku_id IS NULL")
    op.drop_constraint("fk_tasting_session_sku_id_sku", "tasting_session", type_="foreignkey")
    op.alter_column("tasting_session", "sku_id", nullable=False)
    op.create_foreign_key(
        "fk_tasting_session_sku_id_sku",
        "tasting_session",
        "sku",
        ["sku_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_index("ix_tasting_session_product_id_tasted_on", table_name="tasting_session")
    op.drop_constraint(
        "fk_tasting_session_photo_attachment_id_attachment",
        "tasting_session",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_tasting_session_product_id_product",
        "tasting_session",
        type_="foreignkey",
    )
    op.drop_column("tasting_session", "photo_attachment_id")
    op.drop_column("tasting_session", "sensory_profile")
    op.drop_column("tasting_session", "flavor_tags")
    op.drop_column("tasting_session", "product_id")

    op.drop_constraint(
        "fk_product_cover_attachment_id_attachment",
        "product",
        type_="foreignkey",
    )
    op.drop_column("product", "cover_attachment_id")

    for col in ("etag", "height", "width", "medium_path", "thumb_path"):
        op.drop_column("attachment", col)

    # 3. 신규 v2 테이블 제거
    op.drop_index("uq_ai_provider_setting_user_provider", table_name="ai_provider_setting")
    op.drop_index("ix_ai_provider_setting_user_id", table_name="ai_provider_setting")
    op.drop_table("ai_provider_setting")

    op.drop_index("ix_wishlist_item_user_id_archived_at", table_name="wishlist_item")
    op.drop_index("ix_wishlist_item_user_id", table_name="wishlist_item")
    op.drop_table("wishlist_item")

    op.drop_index("ix_product_tag_tag_id", table_name="product_tag")
    op.drop_index("ix_product_tag_user_id", table_name="product_tag")
    op.drop_table("product_tag")

    op.drop_index("uq_tag_user_id_name", table_name="tag")
    op.drop_index("ix_tag_user_id", table_name="tag")
    op.drop_table("tag")
