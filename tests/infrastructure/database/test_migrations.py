"""마이그레이션 정합성 테스트.

CI 의 `migration-check` 잡이 같은 검증을 하지만, 로컬에서도 모델을 고칠 때 바로 잡히도록
테스트로 고정한다. 마이그레이션을 잊고 모델만 바꾸는 것이 가장 흔한 실수다.
"""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from sooljang.infrastructure.database import models as _models  # noqa: F401 - 메타데이터 등록
from sooljang.infrastructure.database.base import Base
from sooljang.infrastructure.database.session import get_engine

pytestmark = pytest.mark.requires_db

EXPECTED_TABLES = {
    "app_user",
    "app_session",
    "create_receipt",
    "recommendation_feedback",
    "category",
    "category_seed",
    "producer",
    "variety",
    "product",
    "product_variety",
    "tag",
    "product_tag",
    "sku",
    "vendor",
    "purchase",
    "storage_location",
    "bottle",
    "tasting_session",
    "attachment",
    "record_event",
    "wishlist_item",
    "ai_provider_setting",
    "saved_view",
}

CORE_USER_TABLES = {
    "category",
    "producer",
    "variety",
    "product",
    "product_variety",
    "sku",
    "vendor",
    "purchase",
    "bottle",
    "tasting_session",
    "attachment",
}


async def test_metadata_defines_all_expected_tables() -> None:
    assert set(Base.metadata.tables) >= EXPECTED_TABLES


async def test_schema_created_from_metadata_has_no_drift() -> None:
    """모델 정의와 실제 스키마가 일치해야 한다.

    `alembic check` 는 마이그레이션 기준으로 검사하고, 이 테스트는 metadata 기준으로
    검사한다. 둘 다 통과해야 마이그레이션과 모델이 함께 맞는 것이다.
    """
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.exec_driver_sql("DROP SCHEMA public CASCADE")
        await conn.exec_driver_sql("CREATE SCHEMA public")
        await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        await conn.run_sync(Base.metadata.create_all)

    async with engine.connect() as conn:
        diff = await conn.run_sync(
            lambda sync: compare_metadata(MigrationContext.configure(sync), Base.metadata)
        )

    assert diff == []


async def test_trigram_index_exists_on_product_name() -> None:
    """한글 부분 문자열 검색이 인덱스를 타야 한다."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.exec_driver_sql("DROP SCHEMA public CASCADE")
        await conn.exec_driver_sql("CREATE SCHEMA public")
        await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        await conn.run_sync(Base.metadata.create_all)

    async with engine.connect() as conn:
        indexes = await conn.run_sync(lambda sync: inspect(sync).get_indexes("product"))

    trigram = next((index for index in indexes if index["name"] == "ix_product_name_trgm"), None)
    assert trigram is not None
    assert trigram.get("dialect_options", {}).get("postgresql_using") == "gin"


async def test_core_tables_have_user_id_updated_at_index() -> None:
    """핵심 사용자 테이블에 `(user_id, updated_at)` 인덱스가 존재해야 한다."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.exec_driver_sql("DROP SCHEMA public CASCADE")
        await conn.exec_driver_sql("CREATE SCHEMA public")
        await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        await conn.run_sync(Base.metadata.create_all)

    async with engine.connect() as conn:
        for table in CORE_USER_TABLES:
            indexes = await conn.run_sync(lambda sync, t=table: inspect(sync).get_indexes(t))
            matching = [
                index
                for index in indexes
                if set(index["column_names"]) == {"user_id", "updated_at"}
            ]
            assert matching, f"{table} 에 (user_id, updated_at) 인덱스가 없습니다"


async def test_partial_unique_indexes_exclude_soft_deleted_rows() -> None:
    """soft delete 후 같은 이름을 다시 만들 수 있어야 한다."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.exec_driver_sql("DROP SCHEMA public CASCADE")
        await conn.exec_driver_sql("CREATE SCHEMA public")
        await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        await conn.run_sync(Base.metadata.create_all)

    async with engine.connect() as conn:
        category_indexes = await conn.run_sync(lambda sync: inspect(sync).get_indexes("category"))

    unique = next(
        index for index in category_indexes if index["name"] == "uq_category_user_id_parent_id_name"
    )
    assert unique["unique"] is True
    assert "deleted_at IS NULL" in str(unique.get("dialect_options", {}))
