#!/usr/bin/env bash
# 사용자 권한으로 설치 파일을 만들고 검증한다. 서비스·운영 DB에는 접근하지 않는다.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
owner="$(id -un)"
home="$(getent passwd "$owner" | cut -d: -f6)"
if [[ $# != 1 || "$owner" == root || ! "$root" =~ ^/[a-zA-Z0-9_.-]+(/[a-zA-Z0-9_.-]+)*$ || ! "$home" =~ ^/[a-zA-Z0-9_./-]+$ || ! "$owner" =~ ^[a-zA-Z0-9_-]+$ ]]; then
    echo "일반 사용자로 실행하세요. 사용법: $0 <새 출력 디렉터리>" >&2
    exit 2
fi
out="$1"
mkdir -m 700 -- "$out"
for unit in sooljang-backup.service sooljang-backup-failed.service sooljang-backup.timer; do
    sed -e "s|@ROOT@|$root|g" -e "s|@HOME@|$home|g" -e "s|@USER@|$owner|g" \
        "$root/deploy/$unit" > "$out/$unit"
done
install -m 0644 "$root/scripts/backup_status.py" "$out/backup_status.py"
systemd-analyze verify "$out"/sooljang-backup*.service "$out/sooljang-backup.timer"
systemd-analyze calendar --iterations=2 '*-*-* 04:00:00 Asia/Seoul'
