"""인증된 계정에만 경로와 비밀값을 제외한 야간 백업 상태를 제공한다."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import AwareDatetime, BaseModel, ValidationError

from sooljang.api.deps import SettingsDep

router = APIRouter(prefix="/backup", tags=["backup"])


class BackupCheck(BaseModel):
    result: Literal["success", "startup", "backup", "verification", "replication", "retention"]
    attempted_at: AwareDatetime
    completed_at: AwareDatetime | None = None
    verified_at: AwareDatetime | None = None
    restored_at: AwareDatetime | None = None


class BackupStatusOut(BaseModel):
    status: Literal["unknown", "ok", "stale", "failed"]
    report: BackupCheck | None = None


@router.get("/status", summary="자동 백업과 격리 복원 상태")
def backup_status(response: Response, settings: SettingsDep) -> BackupStatusOut:
    response.headers["Cache-Control"] = "private, no-store"
    unknown = BackupStatusOut(status="unknown")
    if not settings.backup_status_dir:
        return unknown
    path = Path(settings.backup_status_dir) / "status.json"
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2048:
            return unknown
        report = BackupCheck.model_validate_json(path.read_bytes())
    except (OSError, ValidationError):
        return unknown
    if report.result != "success":
        return BackupStatusOut(status="failed", report=report)
    now = datetime.now(UTC)
    checks = (report.completed_at, report.verified_at, report.restored_at)
    if any(at is None or at > now + timedelta(minutes=5) for at in checks):
        return unknown
    stale = any(at and now - at > timedelta(hours=25) for at in checks)
    return BackupStatusOut(status="stale" if stale else "ok", report=report)
