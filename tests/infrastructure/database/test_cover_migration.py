"""0026 은 내 사진을 대표에서 내리되 지우지 않고, 되돌리면 같은 사진을 다시 가리킨다."""

import uuid

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

from tests.conftest import _database_url

pytestmark = pytest.mark.requires_db

BEFORE = "0025_recommendation_feedback"
AFTER = "0026_web_covers"


def _insert_photo(
    conn: psycopg.Connection, owner: uuid.UUID, product: uuid.UUID, *, kind: str = "label"
) -> uuid.UUID:
    photo = uuid.uuid4()
    conn.execute(
        "INSERT INTO attachment (id, user_id, kind, storage_path, content_type, byte_size, "
        "sha256, product_id) VALUES (%s, %s, %s, 'a/b.webp', 'image/webp', 10, %s, %s)",
        (photo, owner, kind, uuid.uuid4().hex * 2, product),
    )
    return photo


def test_own_cover_photo_moves_to_the_gallery_and_comes_back_on_downgrade() -> None:
    database = _database_url()
    assert (make_url(database).database or "").endswith("_test")
    config = Config()
    config.set_main_option("script_location", "src/sooljang/infrastructure/database/migrations")
    owner, pinned, plain = (uuid.uuid4() for _ in range(3))
    with psycopg.connect(database.replace("+psycopg", ""), autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        command.upgrade(config, BEFORE)
        conn.execute(
            "INSERT INTO app_user (id, email, display_name, password_hash, role, is_active) "
            "VALUES (%s, 'synthetic@example.org', 'test', 'hash', 'owner', true)",
            (owner,),
        )
        for product in (pinned, plain):
            conn.execute(
                "INSERT INTO product (id, user_id, name, normalized_name, search_aliases) "
                "VALUES (%s, %s, %s, %s, '[]'::jsonb)",
                (product, owner, f"술 {product}", str(product)),
            )
        _insert_photo(conn, owner, pinned)
        # 나중에 올린 사진을 사용자가 직접 대표로 골라 둔 상황.
        chosen = _insert_photo(conn, owner, pinned, kind="bottle")
        _insert_photo(conn, owner, plain)
        conn.execute("UPDATE product SET cover_attachment_id=%s WHERE id=%s", (chosen, pinned))
        versions = "SELECT id, updated_at FROM product ORDER BY id"
        photos = "SELECT id, kind, sha256, updated_at FROM attachment ORDER BY id"
        covers = "SELECT id, cover_attachment_id FROM product"
        before = conn.execute(versions).fetchall(), conn.execute(photos).fetchall()

        command.upgrade(config, AFTER)
        assert dict(conn.execute(covers).fetchall()) == {pinned: None, plain: None}
        assert (conn.execute(versions).fetchall(), conn.execute(photos).fetchall()) == before

        command.downgrade(config, BEFORE)
        assert dict(conn.execute(covers).fetchall()) == {pinned: chosen, plain: None}
        assert (conn.execute(versions).fetchall(), conn.execute(photos).fetchall()) == before

        command.upgrade(config, "head")
        conn.execute(
            "INSERT INTO attachment (id, user_id, kind, storage_path, content_type, byte_size, "
            "sha256, product_id, source) VALUES (%s, %s, 'cover', 'c/d.webp', 'image/webp', 10, "
            '%s, %s, \'{"image_url": "https://a.example/1", "page_url": "https://a.example"}\')',
            (uuid.uuid4(), owner, uuid.uuid4().hex * 2, plain),
        )
        with pytest.raises(RuntimeError, match="인터넷에서 구한 대표 이미지"):
            command.downgrade(config, BEFORE)
        assert conn.execute("SELECT count(*) FROM attachment WHERE kind='cover'").fetchone() == (1,)
