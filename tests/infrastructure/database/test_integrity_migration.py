"""0023의 충돌 진단과 0024·0025의 데이터 보존 장치를 실제 PostgreSQL에서 확인한다."""

import json
import uuid

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from scripts.check_product_identities import main as inspect_database
from sqlalchemy.engine import make_url

from tests.conftest import _database_url

pytestmark = pytest.mark.requires_db


def test_upgrade_reports_collisions_without_merging_and_downgrade_preserves_new_data(
    capsys: pytest.CaptureFixture[str],
) -> None:
    database = _database_url()
    assert (make_url(database).database or "").endswith("_test")
    config = Config()
    config.set_main_option("script_location", "src/sooljang/infrastructure/database/migrations")
    owner, first, second, invalid = (uuid.uuid4() for _ in range(4))
    with psycopg.connect(database.replace("+psycopg", ""), autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        command.upgrade(config, "0023_v2_0_2_indexes")
        conn.execute(
            "INSERT INTO app_user (id, email, display_name, password_hash, role, is_active) "
            "VALUES (%s, 'synthetic@example.org', 'test', 'hash', 'owner', true)",
            (owner,),
        )
        for pid, name, key in (
            (first, "ＡＢＣ　清酒", "old1"),
            (second, "abc 清酒", "old2"),
            (invalid, "!!!", "old3"),
        ):
            conn.execute(
                "INSERT INTO product (id, user_id, name, normalized_name, search_aliases) "
                "VALUES (%s, %s, %s, %s, '[]'::jsonb)",
                (pid, owner, name, key),
            )
        capsys.readouterr()
        assert inspect_database() == 1
        raw = capsys.readouterr().out
        assert "清酒" not in raw and str(owner) not in raw
        report = json.loads(raw)
        assert report["invalid_ids"] == [str(invalid)]
        assert report["conflict_groups"] == [sorted([str(first), str(second)])]
        with pytest.raises(RuntimeError, match="무효 1건, 충돌 1그룹"):
            command.upgrade(config, "head")
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0023_v2_0_2_indexes",
        )
        assert dict(conn.execute("SELECT id, normalized_name FROM product").fetchall()) == {
            first: "old1",
            second: "old2",
            invalid: "old3",
        }
        # 사용자 판단을 대신하는 자동 병합 없이 판본 정정·비활성화 후 재실행한다.
        conn.execute("UPDATE product SET vintage=2019 WHERE id=%s", (second,))
        conn.execute("UPDATE product SET deleted_at=now() WHERE id=%s", (invalid,))
        assert inspect_database() == 0
        command.upgrade(config, "head")
        assert dict(conn.execute("SELECT id, normalized_name FROM product").fetchall()) == {
            first: "abc 清酒",
            second: "abc 清酒",
            invalid: "old3",
        }
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute("UPDATE product SET vintage=NULL WHERE id=%s", (second,))
        conn.execute(
            "INSERT INTO recommendation_feedback (user_id, product_id, candidate_id, feedback) "
            "VALUES (%s,%s,%s,'helpful')",
            (owner, first, second),
        )
        with pytest.raises(RuntimeError, match="사용자 평가"):
            command.downgrade(config, "0023_v2_0_2_indexes")
        assert conn.execute("SELECT feedback FROM recommendation_feedback").fetchall() == [
            ("helpful",)
        ]
        conn.execute("DELETE FROM recommendation_feedback WHERE user_id=%s", (owner,))
        conn.execute(
            "INSERT INTO create_receipt (user_id, operation, key_hash, request_hash, entity_id) "
            "VALUES (%s,'product','one','two',%s)",
            (owner, first),
        )
        with pytest.raises(RuntimeError, match="저장 요청"):
            command.downgrade(config, "0023_v2_0_2_indexes")
        assert conn.execute("SELECT entity_id FROM create_receipt").fetchall() == [(first,)]
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0025_recommendation_feedback",
        )
