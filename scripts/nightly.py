"""가동 중인 서비스에서 읽은 DB 덤프를 별도 PostgreSQL에 복원하고 검증한 뒤 게시한다."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from scripts.recovery import Database, RecoveryError

from scripts import backup_status, recovery


def _pg_bin() -> Path:
    explicit = os.environ.get("SOOLJANG_PG_BIN")
    if explicit:
        return Path(explicit)
    local = Path.home() / ".local/share/sooljang/pgenv/bin"
    if (local / "initdb").is_file():
        return local
    initdb = shutil.which("initdb")
    if not initdb:
        raise RecoveryError("격리 복원용 PostgreSQL 실행 파일을 확인하세요")
    return Path(initdb).parent


@contextmanager
def verification_server(required: int, reserve: int) -> Iterator[Database]:
    """새 데이터 경로와 소켓만 사용한다. 운영 PGHOST, PGPORT, PGDATA는 상속하지 않는다."""
    binaries = _pg_bin().resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="sjverify-", dir="/tmp") as temp:
        data = Path(temp) / "data"
        recovery.require_space(Path(temp), required * 2, reserve)
        env = {
            "PATH": str(binaries) + os.pathsep + os.defpath,
            "LC_ALL": "C.UTF-8",
            "PGHOST": temp,
            "PGUSER": "verify",
            "PGPORT": "5432",
        }
        subprocess.run(
            [
                binaries / "initdb",
                "-D",
                data,
                "-U",
                "verify",
                "--auth-host=reject",
                "--auth-local=trust",
                "--no-sync",
                "--encoding=UTF8",
                "--locale=C.UTF-8",
            ],
            check=True,
            env=env,
            timeout=60,
            capture_output=True,
        )
        db = Database("postgres", local=True, client_env=env)
        with subprocess.Popen(
            [binaries / "postgres", "-D", data, "-k", temp, "-h", "", "-c", "shared_buffers=32MB"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as server:
            try:
                end = time.monotonic() + 30
                while server.poll() is None and time.monotonic() < end:
                    if (Path(temp) / ".s.PGSQL.5432").exists():
                        try:
                            location = db.sql("SHOW data_directory")
                        except RecoveryError:
                            pass  # 서버 준비 중
                        else:
                            if Path(location).resolve() != data:
                                raise RecoveryError("격리 서버 데이터 경로가 다릅니다")
                            db.require_empty()
                            yield db
                            return
                    time.sleep(0.05)
                raise RecoveryError("격리 복원 DB를 시작하지 못했습니다")
            finally:
                if server.poll() is None:
                    server.terminate()
                    try:
                        server.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        server.kill()
                        server.wait()


def restored_state(staging: Path, database_bytes: int, reserve: int) -> dict[str, Any]:
    with verification_server(database_bytes, reserve) as db:
        recovery.restore_dump(staging, db)
        state = db.state(recovery.key_from_environment())
        if (
            not state["schema_revisions"]
            or not {"product", "attachment"} <= state["row_counts"].keys()
        ):
            raise RecoveryError("술장 스키마를 확인할 수 없습니다")
        variants = json.loads(
            db.sql(
                "SELECT coalesce(json_agg(path), '[]'::json) FROM attachment "
                "CROSS JOIN LATERAL (VALUES (thumb_path), (medium_path)) AS v(path) "
                "WHERE deleted_at IS NULL AND path IS NOT NULL"
            )
        )
        files = recovery.inventory(staging / "uploads")
        recovery.validate_attachments(state, files)
        if any(name not in files for name in variants):
            raise RecoveryError("이미지 파생 파일이 누락되었습니다")
        return state


def deployed_version(db: Database) -> str:
    result = subprocess.run(
        db.compose(
            [
                "exec",
                "-T",
                "api",
                "python",
                "-c",
                "from sooljang import __version__; print(__version__)",
            ]
        ),
        capture_output=True,
        check=True,
        timeout=30,
    )
    return result.stdout.decode().strip()


def snapshot(
    db: Database,
    directory: Path,
    *,
    uploads: Path | None = None,
    app_version: str | None = None,
    reserve: int = recovery.RESERVE_BYTES,
) -> Path:
    """잠금 보유자가 호출한다. 수동 백업의 쓰기 중지 검사를 우회하지 않는다."""
    version = app_version or deployed_version(db)
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][\w.-]+)?", version):
        raise RecoveryError("운영 앱 버전을 확인할 수 없습니다")
    key = recovery.key_from_environment()
    started = datetime.now(UTC)
    size = int(db.sql("SELECT pg_database_size(current_database())"))
    recovery.require_space(directory, size, reserve)
    suffix = uuid.uuid4().hex[:8]
    final = directory / f"sooljang-{started:%Y%m%dT%H%M%S%fZ}-{suffix}"
    with tempfile.TemporaryDirectory(prefix=".partial-", dir=directory) as temp:
        staging = Path(temp)
        recovery.dump_database(db, staging)
        files = recovery.copy_uploads(db, directory, staging, uploads, size, reserve)
        state = restored_state(staging, size, reserve)
        if not db.local and deployed_version(db) != version:
            raise RecoveryError("백업 도중 운영 앱 버전이 변경되었습니다")
        return recovery.publish_bundle(
            db, final, staging, state, files, key, size, started.isoformat(), version, nightly=True
        )


def prune(directory: Path, db: Database, keep_days: int, latest: Path) -> None:
    """검증된 자동 묶음만 정리한다. 수동·미완성·손상·최근 성공분은 제외한다."""
    if keep_days < 1 or latest.parent != directory:
        raise RecoveryError("보존 설정을 확인하세요")
    if recovery.verify_bundle(latest, db).get("mode") != "nightly":
        raise RecoveryError("새 야간 백업을 검증할 수 없습니다")
    cutoff = datetime.now(UTC) - timedelta(days=keep_days)
    for path in directory.iterdir():
        if path == latest or path.is_symlink() or not recovery.BUNDLE_PATTERN.fullmatch(path.name):
            continue
        try:
            stamp = datetime.strptime(path.name.split("-")[1], "%Y%m%dT%H%M%S%fZ").replace(
                tzinfo=UTC
            )
            if stamp >= cutoff:
                continue
            manifest = recovery.verify_bundle(path, db)
            if manifest.get("mode") != "nightly":
                continue
            completed = datetime.fromisoformat(manifest["completed_at"])
            if completed.tzinfo is None or completed >= cutoff:
                continue
        except RecoveryError, KeyError, TypeError, ValueError:
            continue
        shutil.rmtree(path)


def replicate(path: Path, remote: str) -> None:
    if not remote or remote.startswith("-") or ":" not in remote:
        raise RecoveryError("오프사이트 저장소 설정을 확인하세요")
    destination = remote.rstrip("/") + "/" + path.name
    # 원격에서도 완료 표시를 마지막에 보낸다.
    for command in [
        ["copy", str(path), destination, "--transfers", "2", "--exclude", "/COMPLETE"],
        ["copyto", str(path / "COMPLETE"), destination + "/COMPLETE"],
    ]:
        subprocess.run(["rclone", *command], check=True, capture_output=True, timeout=1200)


def main() -> int:
    os.umask(0o077)
    reason = "backup"
    try:
        directory = Path(
            os.environ.get("SOOLJANG_BACKUP_DIR", Path.home() / "sooljang-backups/auto")
        )
        days = int(os.environ.get("SOOLJANG_BACKUP_KEEP_DAYS", "14"))
        if (
            not 1 <= days <= 36500
            or not directory.is_absolute()
            or directory in (Path("/"), Path.home())
        ):
            raise RecoveryError("백업 보관 설정을 확인하세요")
        db = Database(os.environ.get("SOOLJANG_DB_NAME", os.environ.get("POSTGRES_DB", "sooljang")))
        with recovery.backup_lock(directory):
            final = snapshot(db, directory)
            backup_status.record("success")
            if remote := os.environ.get("SOOLJANG_RCLONE_REMOTE"):
                reason = "replication"
                replicate(final, remote)
            reason = "retention"
            prune(directory, db, days, final)
        print("[backup-auto] DB 격리 복원·이미지 검증 및 백업 완료")
        return 0
    except RecoveryError, OSError, ValueError, subprocess.SubprocessError, OverflowError:
        try:
            backup_status.record(reason)
        finally:
            backup_status.notify_failure(reason)
        return 42


if __name__ == "__main__":
    sys.exit(main())
