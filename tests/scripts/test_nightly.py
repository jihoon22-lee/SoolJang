"""검증·보존·실패 경보 경계. 실제 PG 왕복은 별도 격리 환경에서 수행한다."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from scripts import backup_status, nightly, recovery


class FakeDatabase(recovery.Database):
    def sql(self, statement: str) -> str:
        return "1024"

    def run(self, program: str, arguments: list[str], **kwargs: Any) -> bytes:
        if program == "pg_dump":
            assert "--single-transaction" not in arguments and "-Fc" in arguments
            kwargs["destination"].write(b"snapshot")
            return b""
        assert program == "pg_restore" and arguments == ["--list"]
        return b"TABLE DATA"


def test_nightly_validation_is_required_before_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = FakeDatabase("source", local=True)
    source = tmp_path / "uploads"
    source.mkdir()
    (source / "a").write_bytes(b"a")
    backups = tmp_path / "backups"
    monkeypatch.setattr(
        nightly,
        "restored_state",
        lambda *_: {
            "schema_revisions": ["new"],
            "row_counts": {"product": 1},
            "attachments": [{"path": "missing", "sha256": "bad", "bytes": 1}],
        },
    )
    with recovery.backup_lock(backups):
        with (
            pytest.raises(recovery.RecoveryError, match="다른 백업"),
            recovery.backup_lock(backups),
        ):
            pytest.fail("잠금 경합을 허용하면 안 됩니다")
        with pytest.raises(recovery.RecoveryError, match="첨부 참조"):
            nightly.snapshot(db, backups, uploads=source, app_version="2.0.2")
        assert not list(backups.glob("sooljang-*"))
        assert not list(backups.glob(".partial-*"))


def test_pruning_only_expired_verified_nightly_bundles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = FakeDatabase("source", local=True)
    source = tmp_path / "uploads"
    source.mkdir()
    backups = tmp_path / "backups"
    monkeypatch.setattr(
        nightly,
        "restored_state",
        lambda *_: {
            "schema_revisions": ["new"],
            "row_counts": {},
            "attachments": [],
        },
    )
    with recovery.backup_lock(backups):
        newest = nightly.snapshot(db, backups, uploads=source, app_version="2.0.2")
        paths = []
        for i, mode in enumerate(("nightly", "manual", "nightly")):
            path = backups / f"sooljang-20000101T010101000000Z-{i:08x}"
            paths.append(path)
            shutil.copytree(newest, path)
            manifest = path / "manifest.json"
            payload = json.loads(manifest.read_bytes())
            payload.update(mode=mode, completed_at="2000-01-01T01:01:00+00:00")
            manifest.write_text(json.dumps(payload))
            (path / "COMPLETE").write_text(recovery.digest(manifest))
        (paths[2] / "database.dump").write_bytes(b"corrupt")
        for name in (".partial-old", "other", "20260101-040000"):
            (backups / name).mkdir()
        (backups / "sooljang-20000101T010101000000Z-aaaaaaaa").symlink_to(source)
        nightly.prune(backups, db, 1, newest)
        assert not paths[0].exists()
        assert paths[1].exists() and paths[2].exists() and newest.exists()
        assert all(
            (backups / name).exists() for name in (".partial-old", "other", "20260101-040000")
        )
        assert source.exists()
        with pytest.raises(recovery.RecoveryError):
            nightly.prune(backups, db, 0, newest)


def test_offsite_completion_marker_is_sent_last(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def run(cmd: list[str], **kwargs: Any) -> None:
        calls.append(cmd)
        assert kwargs["check"]

    monkeypatch.setattr(subprocess, "run", run)
    nightly.replicate(Path("snapshot"), "test:backups")
    assert calls[0][-2:] == ["--exclude", "/COMPLETE"]
    assert calls[1][1:] == ["copyto", "snapshot/COMPLETE", "test:backups/snapshot/COMPLETE"]
    with pytest.raises(recovery.RecoveryError):
        nightly.replicate(Path("snapshot"), "--bad")


def test_failure_retains_previous_success_and_omits_error_details(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SOOLJANG_BACKUP_STATUS_DIR", str(tmp_path))
    monkeypatch.setenv("SOOLJANG_BACKUP_DIR", str(tmp_path / "auto"))
    monkeypatch.delenv("SOOLJANG_ALERT_WEBHOOK_URL", raising=False)
    backup_status.record("success")
    before = json.loads(backup_status.status_path().read_text())

    def fail(*args: Any) -> None:
        raise recovery.RecoveryError("synthetic-sensitive-value")

    monkeypatch.setattr(nightly, "snapshot", fail)
    assert nightly.main() == 42
    after = json.loads(backup_status.status_path().read_text())
    assert after["completed_at"] == before["completed_at"]
    assert after["result"] == "backup"
    assert "synthetic-sensitive-value" not in json.dumps(after) + capsys.readouterr().err


@pytest.mark.skipif(
    os.environ.get("SOOLJANG_RUN_RECOVERY_TESTS") != "1",
    reason="격리 PostgreSQL 도구가 필요한 opt-in 복원 시험",
)
def test_real_snapshot_of_running_database_restores_every_file(tmp_path: Path) -> None:
    import hashlib

    uploads = tmp_path / "uploads"
    uploads.mkdir()
    for name in ("original", "thumb", "medium"):
        (uploads / name).write_bytes(name.encode())
    checksum = hashlib.sha256(b"original").hexdigest()
    backup_dir = tmp_path / "auto"
    with nightly.verification_server(0, 0) as db, recovery.backup_lock(backup_dir):
        db.sql(
            "CREATE TABLE product(id integer); INSERT INTO product VALUES (1);"
            "CREATE TABLE alembic_version(version_num text);"
            "INSERT INTO alembic_version VALUES ('test');"
            "CREATE TABLE attachment(id integer, storage_path text, sha256 text, "
            "byte_size int, thumb_path text, medium_path text, deleted_at timestamptz);"
            f"INSERT INTO attachment VALUES (1,'original','{checksum}',8,'thumb','medium',NULL)"
        )
        path = nightly.snapshot(db, backup_dir, uploads=uploads, app_version="2.0.2")
        manifest = recovery.verify_bundle(path, db)
        assert manifest["state"]["row_counts"]["product"] == 1
        assert manifest["mode"] == "nightly"
        assert recovery.inventory(path / "uploads") == recovery.inventory(uploads)
        (uploads / "thumb").unlink()
        with pytest.raises(recovery.RecoveryError, match="파생"):
            nightly.snapshot(db, backup_dir, uploads=uploads, app_version="2.0.2")
        assert list(backup_dir.glob("sooljang-*")) == [path]
