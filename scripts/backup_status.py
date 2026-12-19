"""서비스 시작 실패 시에도 실행할 수 있는 표준 라이브러리 전용 상태 기록기."""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

FAILURES = {"startup", "backup", "replication", "retention", "verification"}


def status_path() -> Path:
    base = Path(
        os.environ.get("SOOLJANG_BACKUP_STATUS_DIR", Path.home() / ".local/state/sooljang/backup")
    )
    return base / "status.json"


def record(result: str) -> None:
    """비밀값, 파일 이름, 내부 경로, 오류 본문을 절대 기록하지 않는다."""
    if result != "success" and result not in FAILURES:
        raise ValueError("invalid backup result")
    path = status_path()
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    previous: dict[str, str] = {}
    if path.is_file() and not path.is_symlink() and path.stat().st_size < 2048:
        try:
            old = json.loads(path.read_bytes())
            for name in ("completed_at", "verified_at", "restored_at"):
                if isinstance(old, dict) and isinstance(old.get(name), str):
                    previous[name] = datetime.fromisoformat(old[name]).isoformat()
        except (ValueError, TypeError):
            previous.clear()
    now = datetime.now(UTC).isoformat()
    if result == "success":
        previous.update(completed_at=now, verified_at=now, restored_at=now)
    payload = {**previous, "attempted_at": now, "result": result}
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as file:
        json.dump(payload, file)
        file.flush()
        os.fsync(file.fileno())
    temp = Path(file.name)
    # 별도 read-only bind mount의 API 컨테이너와 이 공개 가능한 요약만 공유한다.
    temp.chmod(0o644)
    temp.replace(path)


def notify_failure(reason: str) -> None:
    reason = reason if reason in FAILURES else "startup"
    print(f"[backup-auto] failed ({reason})", file=sys.stderr)
    url = os.environ.get("SOOLJANG_ALERT_WEBHOOK_URL")
    if not url:
        return
    try:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError
        key = "content" if "discord" in parsed.hostname else "text"
        body = json.dumps({key: f"[술장] 야간 백업 실패 ({reason}). 서비스 상태를 확인하세요."})
        conn = http.client.HTTPSConnection(parsed.hostname, parsed.port, timeout=10)
        try:
            path = parsed.path + ("?" + parsed.query if parsed.query else "")
            conn.request("POST", path, body, {"Content-Type": "application/json"})
            if not 200 <= conn.getresponse().status < 300:
                raise ValueError
        finally:
            conn.close()
    except (ValueError, OSError, http.client.HTTPException):
        print("[backup-auto] webhook failed", file=sys.stderr)


if __name__ == "__main__":
    # systemd OnFailure는 WorkingDirectory와 가상 환경에 의존하지 않는다.
    # 실행 도중 발생한 오류는 본 스크립트를 호출하는 프로세스가 분류한다.
    if os.environ.get("MONITOR_EXIT_STATUS") != "42":
        try:
            record("startup")
        finally:
            notify_failure("startup")
