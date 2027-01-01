"""0021 → 0022 v2.0 무손실 데이터 마이그레이션 검증 테스트.

격리 테스트 DB 를 0021 로 맞춘 뒤 v1 데이터를 넣고 `alembic upgrade head` 를 실행해
모든 기록(평점 환산·선물 0원/일반 NULL 분리·시음 product_id·보관위치 통합·관심→위시리스트·
암호화 API 키 보존·대표 사진 백필)이 손실 없이 이관되는지 검증한다.
"""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import uuid
from decimal import Decimal

import psycopg
import pytest
from cryptography.fernet import Fernet

from sooljang.infrastructure.security.secrets import decrypt_secret, encrypt_secret

pytestmark = pytest.mark.requires_db


def _alembic(*args: str, db_url: str, secret_key: str) -> None:
    env = {
        **os.environ,
        "SOOLJANG_ENVIRONMENT": "test",
        "SOOLJANG_DATABASE_URL": db_url,
        "SOOLJANG_SECRET_KEY": secret_key,
    }
    subprocess.run(["uv", "run", "alembic", *args], check=True, env=env)


def test_v2_migration_preserves_and_transforms_all_v1_data() -> None:
    db_url = os.environ.get(
        "SOOLJANG_DATABASE_URL",
        "postgresql+psycopg://sooljang@127.0.0.1:54329/sooljang_test",
    )
    psycopg_url = db_url.replace("postgresql+psycopg://", "postgresql://")
    master_key = Fernet.generate_key().decode()

    with psycopg.connect(psycopg_url, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")

    _alembic("upgrade", "0021_quality_aliases", db_url=db_url, secret_key=master_key)

    user_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    prod_id = uuid.uuid4()
    sku_id = uuid.uuid4()
    gift_vendor_id = uuid.uuid4()
    mart_vendor_id = uuid.uuid4()
    gift_purchase_id = uuid.uuid4()
    mart_purchase_id = uuid.uuid4()
    bottle_placed_id = uuid.uuid4()
    bottle_legacy_loc_id = uuid.uuid4()
    loc_id = uuid.uuid4()
    tasting_id = uuid.uuid4()
    tasting_zero_id = uuid.uuid4()
    att_id = uuid.uuid4()
    interest_id = uuid.uuid4()
    source_id = uuid.uuid4()
    watch_id = uuid.uuid4()
    llm_id = uuid.uuid4()
    naver_conn_id = uuid.uuid4()

    openai_cipher = encrypt_secret(
        "synthetic-openai-key-1234",
        master_key=master_key,  # scan-secrets-allow
    )
    naver_id_cipher = encrypt_secret("naver-client-id-5678", master_key=master_key)
    naver_sec_cipher = encrypt_secret("naver-client-secret-9012", master_key=master_key)

    with psycopg.connect(psycopg_url, autocommit=True) as conn:
        conn.execute(
            """
            INSERT INTO app_user (id, email, display_name, password_hash, role, is_active)
            VALUES (%s, 'owner@example.com', 'Owner', 'hash', 'owner', true)
            """,
            (user_id,),
        )
        conn.execute(
            """
            INSERT INTO category (id, user_id, name, slug, sort_order, is_seeded)
            VALUES (%s, %s, '위스키', 'whisky', 0, true)
            """,
            (cat_id, user_id),
        )
        conn.execute(
            """
            INSERT INTO product (
                id, user_id, name, normalized_name, category_id, personal_rating, search_aliases
            )
            VALUES (%s, %s, '글렌견본 12', '글렌견본12', %s, 4.5, '["glen specimen"]'::jsonb)
            """,
            (prod_id, user_id, cat_id),
        )
        conn.execute(
            "INSERT INTO sku (id, user_id, product_id, volume_ml) VALUES (%s, %s, %s, 700)",
            (sku_id, user_id, prod_id),
        )
        conn.execute(
            "INSERT INTO vendor (id, user_id, name, kind) VALUES (%s, %s, '생일선물', 'gift')",
            (gift_vendor_id, user_id),
        )
        conn.execute(
            "INSERT INTO vendor (id, user_id, name, kind) VALUES (%s, %s, '이마트', 'mart')",
            (mart_vendor_id, user_id),
        )
        conn.execute(
            """
            INSERT INTO purchase (
                id, user_id, sku_id, vendor_id, quantity, unit_list_price, unit_paid_price, currency
            )
            VALUES
                (%s, %s, %s, %s, 1, NULL, NULL, 'KRW'),
                (%s, %s, %s, %s, 1, 90000, NULL, 'KRW')
            """,
            (
                gift_purchase_id,
                user_id,
                sku_id,
                gift_vendor_id,
                mart_purchase_id,
                user_id,
                sku_id,
                mart_vendor_id,
            ),
        )
        conn.execute(
            "INSERT INTO storage_location (id, user_id, name, kind) "
            "VALUES (%s, %s, '거실장', 'cabinet')",
            (loc_id, user_id),
        )
        conn.execute(
            """
            INSERT INTO bottle
                (id, user_id, purchase_id, label_no, status, storage_location, revision)
            VALUES
                (%s, %s, %s, 1, 'unopened', NULL, gen_random_uuid()),
                (%s, %s, %s, 1, 'open', '베란다 선반', gen_random_uuid())
            """,
            (
                bottle_placed_id,
                user_id,
                gift_purchase_id,
                bottle_legacy_loc_id,
                user_id,
                mart_purchase_id,
            ),
        )
        conn.execute(
            "INSERT INTO bottle_placement (id, user_id, bottle_id, location_id) "
            "VALUES (%s, %s, %s, %s)",
            (uuid.uuid4(), user_id, bottle_placed_id, loc_id),
        )
        conn.execute(
            """
            INSERT INTO tasting_session (id, user_id, bottle_id, sku_id, tasted_on, rating, note)
            VALUES
                (%s, %s, %s, %s, %s, 6.0, '최고'),
                (%s, %s, %s, %s, %s, 0.0, '별로')
            """,
            (
                tasting_id,
                user_id,
                bottle_legacy_loc_id,
                sku_id,
                datetime.date(2026, 10, 1),
                tasting_zero_id,
                user_id,
                bottle_legacy_loc_id,
                sku_id,
                datetime.date(2026, 10, 2),
            ),
        )
        conn.execute(
            """
            INSERT INTO attachment (
                id, user_id, kind, storage_path, content_type, byte_size, sha256, product_id
            )
            VALUES (%s, %s, 'label', 'u/img.jpg', 'image/jpeg', 1024, %s, %s)
            """,
            (att_id, user_id, "a" * 64, prod_id),
        )
        conn.execute(
            """
            INSERT INTO interest (id, user_id, name, identity, source_matches, reference_urls, note)
            VALUES (
                %s, %s, '스페이예시 18', %s::jsonb, '{}'::jsonb,
                '["https://example.com"]'::jsonb, '기념일용'
            )
            """,
            (interest_id, user_id, json.dumps({"age_years": 18, "volume_ml": 700})),
        )
        conn.execute(
            """
            INSERT INTO external_source (
                id, user_id, name, base_url, adapter_spec, priority, is_active,
                rate_limit_per_min, ttl_hours, spec_overridden, config_revision,
                request_limit_per_day, price_history_allowed
            )
            VALUES (%s, %s, 'test-src', 'https://example.com', '{}'::jsonb, 1, true, 6, 24,
                    false, 1, 100, true)
            """,
            (source_id, user_id),
        )
        conn.execute(
            """
            INSERT INTO price_watch (
                id, user_id, interest_id, source_id, condition_key, criteria,
                config_revision, is_active, schedule_enabled, push_enabled,
                interval_seconds, cooldown_seconds, last_outcome, last_satisfied
            )
            VALUES (%s, %s, %s, %s, 'default', '{"target_price": "450000"}'::jsonb,
                    1, true, false, false, 86400, 86400, 'unknown', false)
            """,
            (watch_id, user_id, interest_id, source_id),
        )
        conn.execute(
            """
            INSERT INTO llm_setting (
                id, user_id, provider, api_key_ciphertext, api_key_hint, model,
                rematch_enabled, rematch_monthly_cap
            )
            VALUES (%s, %s, 'openai', %s, '1234', 'gpt-4o', false, 200)
            """,
            (llm_id, user_id, openai_cipher),
        )
        conn.execute(
            """
            INSERT INTO provider_connection (
                id, user_id, provider_kind, name, is_active, config_revision,
                rate_limit_per_min, request_limit_per_day, required_fields,
                origin_kind, last_outcome
            )
            VALUES (%s, %s, 'naver_hub', 'Naver', true, 1, 6, 1000, '[]'::jsonb, 'manual', 'ok')
            """,
            (naver_conn_id, user_id),
        )
        conn.execute(
            """
            INSERT INTO provider_credential
                (id, user_id, connection_id, name, secret_ciphertext, hint)
            VALUES
                (%s, %s, %s, 'client_id', %s, '5678'),
                (%s, %s, %s, 'client_secret', %s, '9012')
            """,
            (
                uuid.uuid4(),
                user_id,
                naver_conn_id,
                naver_id_cipher,
                uuid.uuid4(),
                user_id,
                naver_conn_id,
                naver_sec_cipher,
            ),
        )

    # Run v2.0 migration
    _alembic("upgrade", "head", db_url=db_url, secret_key=master_key)

    with psycopg.connect(psycopg_url) as conn:
        # 1. Rating conversion (4.5/6 -> 8, 6.0 -> 10, 0.0 -> 0)
        row = conn.execute(
            "SELECT personal_rating, cover_attachment_id FROM product WHERE id = %s",
            (prod_id,),
        ).fetchone()
        assert row is not None
        assert row[0] == 8
        # 0022 가 대표로 채운 내 사진은 0026 에서 갤러리로 옮기고 표시를 남긴다.
        assert row[1] is None
        assert conn.execute(
            "SELECT id FROM attachment WHERE source ->> 'former_cover' = 'true'"
        ).fetchall() == [(att_id,)]

        t_rows = dict(
            conn.execute(
                "SELECT id, rating FROM tasting_session WHERE product_id = %s", (prod_id,)
            ).fetchall()
        )
        assert t_rows[tasting_id] == 10
        assert t_rows[tasting_zero_id] == 0

        # 2. Gift purchase NULL -> 0, Mart purchase NULL stays NULL
        p_rows = dict(conn.execute("SELECT id, unit_paid_price FROM purchase").fetchall())
        assert p_rows[gift_purchase_id] == Decimal("0.00")
        assert p_rows[mart_purchase_id] is None

        # 3. Storage locations unified
        b_locs = dict(
            conn.execute(
                """
                SELECT b.id, sl.name
                FROM bottle b
                LEFT JOIN storage_location sl ON sl.id = b.storage_location_id
                """
            ).fetchall()
        )
        assert b_locs[bottle_placed_id] == "거실장"
        assert b_locs[bottle_legacy_loc_id] == "베란다 선반"

        # 4. Interest + price_watch target price -> wishlist_item
        w = conn.execute(
            "SELECT name, age_years, volume_ml, target_price, reference_urls, note "
            "FROM wishlist_item WHERE id = %s",
            (interest_id,),
        ).fetchone()
        assert w is not None
        assert w[0] == "스페이예시 18"
        assert w[1] == Decimal("18.0")
        assert w[2] == 700
        assert w[3] == Decimal("450000.00")
        assert w[4] == ["https://example.com"]
        assert w[5] == "기념일용"

        # 5. Encrypted API keys preserved & decryptable
        ai_rows = {
            r[0]: r[1:]
            for r in conn.execute(
                "SELECT provider, encrypted_api_key, extra_encrypted_secret, model, is_default "
                "FROM ai_provider_setting WHERE user_id = %s",
                (user_id,),
            ).fetchall()
        }
        assert "openai" in ai_rows
        assert (
            decrypt_secret(bytes(ai_rows["openai"][0]), master_key=master_key)
            == "synthetic-openai-key-1234"
        )
        assert ai_rows["openai"][2] == "gpt-4o"
        assert ai_rows["openai"][3] is True

        assert "naver_hub" in ai_rows
        assert (
            decrypt_secret(bytes(ai_rows["naver_hub"][0]), master_key=master_key)
            == "naver-client-id-5678"
        )
        assert (
            decrypt_secret(bytes(ai_rows["naver_hub"][1]), master_key=master_key)
            == "naver-client-secret-9012"
        )
