#!/usr/bin/env bash
# 무중단 야간 자동 백업 스크립트.
#
# - `pg_dump -Fc --single-transaction` 으로 API 중단 없이 일관된 DB 스냅샷 생성
# - `uploads` 볼륨을 tar.gz 로 아카이브
# - 로컬 보관 일수(기본 14일) 로테이션
# - 선택형 `SOOLJANG_RCLONE_REMOTE` (예: gdrive:sooljang-backups 또는 r2:bucket/sooljang)
#   가 설정되어 있고 rclone 이 설치되어 있으면 오프사이트 동기화 수행
# - 실패 시 선택형 `SOOLJANG_ALERT_WEBHOOK_URL` 로 즉시 알림
set -euo pipefail

REPO_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_ROOT="${SOOLJANG_BACKUP_DIR:-$HOME/sooljang-backups/auto}"
KEEP_DAYS="${SOOLJANG_BACKUP_KEEP_DAYS:-14}"
RCLONE_REMOTE="${SOOLJANG_RCLONE_REMOTE:-}"
WEBHOOK_URL="${SOOLJANG_ALERT_WEBHOOK_URL:-}"
STAMP="$(date +%Y%m%d-%H%M%S)"
TARGET_DIR="${BACKUP_ROOT}/${STAMP}"

notify_failure() {
    local reason="$1"
    echo "[backup-auto] 실패: ${reason}" >&2
    if [[ -n "$WEBHOOK_URL" ]] && command -v curl >/dev/null 2>&1; then
        local body
        if [[ "$WEBHOOK_URL" == *"discord"* ]]; then
            body=$(printf '{"content":"**[술장] 자동 백업 실패**\\n시각: %s\\n사유: %s"}' "$STAMP" "$reason")
        else
            body=$(printf '{"text":"*[술장] 자동 백업 실패*\\n시각: %s\\n사유: %s"}' "$STAMP" "$reason")
        fi
        curl -fsS -m 10 -H "Content-Type: application/json" -d "$body" "$WEBHOOK_URL" >/dev/null || true
    fi
}

trap 'notify_failure "라인 ${LINENO} 에서 중단됨"' ERR

cd "$REPO_DIR"
mkdir -p "$TARGET_DIR"
chmod 700 "$BACKUP_ROOT" "$TARGET_DIR"

PG_USER="${POSTGRES_USER:-sooljang}"
PG_DB="${POSTGRES_DB:-sooljang}"

echo "[backup-auto] DB 무중단 덤프 시작 (${STAMP})"
docker compose exec -T db pg_dump -Fc --single-transaction -U "$PG_USER" -d "$PG_DB" \
    > "${TARGET_DIR}/db.dump"

# 덤프 파일 목록 확인(손상 조기 감지)
docker compose exec -T db pg_restore --list < "${TARGET_DIR}/db.dump" >/dev/null

echo "[backup-auto] 업로드 이미지 아카이브 시작"
docker compose exec -T api tar -czf - -C /app/uploads . > "${TARGET_DIR}/uploads.tar.gz"
tar -tzf "${TARGET_DIR}/uploads.tar.gz" >/dev/null

(cd "$TARGET_DIR" && sha256sum db.dump uploads.tar.gz > SHA256SUMS)

if [[ -n "$RCLONE_REMOTE" ]]; then
    if command -v rclone >/dev/null 2>&1; then
        echo "[backup-auto] 오프사이트 복제 시작 (${RCLONE_REMOTE})"
        rclone copy "$TARGET_DIR" "${RCLONE_REMOTE}/${STAMP}" --transfers 2
    else
        echo "[backup-auto] 경고: SOOLJANG_RCLONE_REMOTE 가 설정됐지만 rclone 이 없습니다" >&2
    fi
fi

# 보관 기간 경과 로컬 스냅샷 정리
find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -mtime +"$KEEP_DAYS" -exec rm -rf {} +

echo "[backup-auto] 완료: ${TARGET_DIR}"
