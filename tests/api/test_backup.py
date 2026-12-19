"""인증·최신성·상태 파일 유효성을 분리한다."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sooljang.config import get_settings


@pytest.mark.requires_db
def test_backup_status_is_private(anon_client: TestClient) -> None:
    assert anon_client.get("/api/v1/backup/status").status_code == 401


@pytest.mark.requires_db
def test_backup_status_is_not_green_without_recent_verification(
    api_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def check(expected: str) -> None:
        response = api_client.get("/api/v1/backup/status")
        assert response.status_code == 200
        assert "no-store" in response.headers["cache-control"]
        assert response.json()["status"] == expected
        assert "private-field" not in response.text

    monkeypatch.setattr(get_settings(), "backup_status_dir", None)
    check("unknown")
    monkeypatch.setattr(get_settings(), "backup_status_dir", str(tmp_path))
    check("unknown")
    path = tmp_path / "status.json"
    path.write_text("invalid")
    check("unknown")
    now = datetime.now(UTC).isoformat()
    raw = {"result": "success", "attempted_at": now, "path": "private-field"}
    path.write_text(json.dumps(raw))
    check("unknown")
    raw.update(completed_at=now, restored_at=now, verified_at=now)
    path.write_text(json.dumps(raw))
    check("ok")
    raw.update(restored_at=(datetime.now(UTC) - timedelta(hours=26)).isoformat())
    path.write_text(json.dumps(raw))
    check("stale")
    raw.update(result="startup")
    path.write_text(json.dumps(raw))
    check("failed")
    raw.update(result="private-field")
    path.write_text(json.dumps(raw))
    check("unknown")
