# 운영 가이드

이 기기(홈 PC, WSL2)에서 상시 운영하는 술장의 설정·백업·배포·복구 절차다. 개발 환경은
[development.md](development.md), 현재 진행은 [plan.md](plan.md), 지난 배포 기록은
[history.md](history.md)와 `workthrough/`를 본다.

## 1. `.env` 변수 레퍼런스

`.env` 는 커밋되지 않는다(`.gitignore`). 처음 설정할 땐 `.env.example` 을 복사해서 채운다.

값을 두 종류로 나눠서 본다 — **부팅에 필요한 값**(앱/DB가 뜨기 전에 이미 정해져 있어야
하는 것)은 여기 둘 수밖에 없고, **사용자가 바꾸는 값**은 가능하면 로그인 후 "설정"
화면에서 관리한다(§1.1).

| 변수 | 의미 | 예시 | 필수 |
|---|---|---|---|
| `SOOLJANG_ENVIRONMENT` | `local`\|`test`\|`production`. **Docker Compose로 띄우는 `api` 컨테이너는 이 값을 안 읽는다** — `docker-compose.yml` 이 `production` 을 하드코딩한다. 이 값은 `uv run sooljang-api` 로 직접 실행할 때만 적용된다 | `local` | 아니오 (기본 `local`) |
| `SOOLJANG_DEBUG` | 디버그 로그 활성화 | `false` | 아니오 |
| `SOOLJANG_TIMEZONE` | 사용자가 기록하는 "오늘"의 기준 시간대(개봉·소진·증여 날짜를 비웠을 때). Compose `api`는 `${SOOLJANG_TIMEZONE:-Asia/Seoul}`을 넘긴다 | `Asia/Seoul` | 아니오 (기본 `Asia/Seoul`) |
| `SOOLJANG_DATABASE_URL` | `uv run sooljang-api`/`alembic`/`pytest` 를 **직접(도커 밖에서)** 실행할 때 쓰는 DB 접속 문자열. Docker Compose 로 띄운 `api` 컨테이너는 이 값도 안 읽는다 — `docker-compose.yml` 이 `POSTGRES_*` 값으로 직접 조립한다 | `postgresql+psycopg://sooljang@127.0.0.1:54329/sooljang_dev` (로컬 개발용 격리 DB, §2 참조) | 도커 밖에서 실행할 때만 |
| `SOOLJANG_DATABASE_POOL_SIZE` | DB 커넥션 풀 크기 | `5` | 아니오 |
| `SOOLJANG_DATABASE_ECHO` | SQL 쿼리 로깅 | `false` | 아니오 |
| `SOOLJANG_API_HOST` / `SOOLJANG_API_PORT` | `uv run sooljang-api` 로 직접 띄울 때 바인딩 주소. Docker Compose 는 항상 `8000` 고정(`docker-compose.yml`) | `127.0.0.1` / `8000` | 아니오 |
| `SOOLJANG_CORS_ORIGINS` | Vite 개발 서버(`npm run dev`, 기본 `:5173`)가 API 를 호출할 때만 필요. 운영은 `web` 컨테이너가 같은 오리진으로 프록시하므로 비워 둔다 | `http://localhost:5173` | 로컬 개발 시에만 |
| `SOOLJANG_SECRET_KEY` | AI/검색 API 키 등 **DB 에 저장되는 비밀값을 암호화하는 Fernet 마스터 키**. 이 값 자체를 잃어버리면 이미 저장된 비밀값을 전부 다시 입력해야 한다 | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` 로 생성 | **필수** — 없으면 앱이 기동을 거부한다 |
| `SOOLJANG_PREVIOUS_SECRET_KEYS` | `MultiFernet` 키 로테이션용 이전 마스터 키(쉼표 구분). `scripts/rotate-keys.py` 로 재암호화 완료 후 제거한다 | — | 아니오 |
| `SOOLJANG_LOG_JSON` | 구조화 JSON 로깅 활성화 (`request_id` 포함). 운영 기본값 `true` | `true` | 아니오 |
| `SOOLJANG_ALERT_WEBHOOK_URL` | 5xx 장애·백업 실패 알림을 보낼 Discord/Slack 호환 Webhook URL | — | 아니오 |
| `OPENAI_API_KEY` / `GEMINI_API_KEY` / `CLAUDE_API_KEY` / `CLAUDE_EXTRA_API_KEY` | 호스트 환경 변수로 주입하는 멀티 프로바이더 AI 키. DB 암호화 키가 있으면 DB 키가 우선하며, 평문은 API 응답·로그에 절대 노출되지 않는다 | — | 아니오 |
| `POSTGRES_USER` / `POSTGRES_DB` | Docker Compose `db` 서비스 초기화 값(운영 DB) | `sooljang` | 아니오 (기본값 있음) |
| `POSTGRES_PASSWORD` | 운영 DB 비밀번호 | — | **필수** — 비우면 `docker compose up` 이 기동을 거부한다 |
| `SOOLJANG_VERSION` | `docker compose pull`/`up` 이 사용할 이미지 태그. 릴리스마다 갱신한다(§4) | `2.2.1` | 아니오 (기본 `local`) |

**v2.0 운영 자동화 스크립트**:
- 야간에는 `scripts/backup-auto.sh`가 DB 덤프를 별도 서버에 복원하고 파일을 검증한다. 설치와 점검은 §3.3을 따른다.
- 마스터 키 로테이션: `SOOLJANG_PREVIOUS_SECRET_KEYS=<구키> SOOLJANG_SECRET_KEY=<신키> docker compose exec api python scripts/rotate-keys.py`.
- 기존 업로드 썸네일 일괄 생성: `docker compose exec api python scripts/backfill-thumbnails.py`.

**로그인 후 "설정" 화면에서 관리하는 값**(`.env` 에 넣지 않는다):
- LLM API 키(라벨 OCR용) — Task 17. 저장 즉시 `SOOLJANG_SECRET_KEY` 로 암호화돼 DB에
  저장되고, 화면에는 마스킹된 값만 다시 보인다(원문은 절대 재노출 안 됨 — write-only).
- 네이버 API HUB/기존 Developers, Brave, Exa 검색 키 — 통합 연결 화면. 등록·인증 확인·사용 활성화는 별도이며 키가 없어도 다른 선택한 연결의 탐색은 계속된다. Exa는 일반 fast 검색과 제한된 text만 사용하며 생성형 요약·highlights를 요청하지 않는다. 대표 이미지 찾기는 Exa 키가 있어야 하며 본문 없이 이미지 주소만 받는다(D290).
- 기존 외부 소스와 OCR/선택형 AI 설정은 이전 연결 ID 및 암호문을 보존한다. 빈 인증 입력은 유지, 명시적인 삭제만 자격증명을 제거한다. 새 탐색은 기존 AI 매칭 보조를 호출하지 않는다.
- 관심 저장은 구매·재고 합계를 늘리지 않는다. 검색 응답/원문은 장기 보관하지 않으며 가격 관측은 소스의 `price_history_allowed`가 켜진 경우만 저장한다. 자료 취득·표시·보관 조건을 확인한 뒤 설정한다.
- 표시 이름·비밀번호 — 계정 정보.

## 2. 로컬 개발 환경

운영과 분리된 격리 DB(54329)·별도 포트로 띄우는 방법은 [development.md](development.md) §1에 있다.
운영 Compose `db`는 실사용자 데이터라 개발·테스트에 쓰지 않는다.

## 3. 백업과 격리 복구

`scripts/backup.sh`는 `scripts/recovery.py`의 진입점이다. 새 백업은 DB 덤프와 uploads를
같은 디렉터리에 묶는다. 수동·야간 백업 모두 `SOOLJANG_DB_NAME`, `POSTGRES_DB`,
`sooljang` 순으로 DB 이름을 결정한다. 수동 백업은 `--database`로 명시할 수 있다.
**모든 쓰기를 중지한 뒤** 실행한다. 앱 정지 외에도 CLI·일괄 작업·
외부 DB 세션을 중지해야 한다. Compose 모드는 실행 중인 `api` 및 해당 DB의 다른 client
세션을 발견하면 거절한다. `--writes-stopped`는 다른 쓰기 경로도 중지했다는 운영자의 확인이다.
DB의 MVCC snapshot과 파일 복사는 별도이므로 한 OS 트랜잭션처럼 보장하지 않는다.

```bash
# 명시적인 배포/백업 창에서만 실행한다. 중지 전 health의 실제 앱 버전을 기록한다.
curl --fail http://127.0.0.1:8000/api/v1/health
# DB 컨테이너는 계속 실행한다.
/usr/bin/sg docker -c "docker compose stop api"
# uv가 .env를 읽어 자식 프로세스의 환경으로만 전달한다. source .env 또는 키 출력 금지.
SOOLJANG_DOCKER_SG=1 uv run --env-file .env bash scripts/backup.sh \
  --writes-stopped --skip-prune --app-version <실제_배포_버전>
SOOLJANG_DOCKER_SG=1 bash scripts/backup.sh --list
SOOLJANG_DOCKER_SG=1 uv run --env-file .env bash scripts/backup.sh --verify <백업_디렉터리>
# 앱을 다시 연 뒤 보존 개수를 넘은 옛 묶음을 정리한다.
SOOLJANG_DOCKER_SG=1 uv run --env-file .env bash scripts/backup.sh --prune
```

백업만 수행한 경우에는 검증 후 `docker compose start api`로 기존 API 컨테이너를 재개하고
health를 확인한다. 스크립트는 서비스를 자동 시작하지 않는다.

`--skip-prune`을 주면 쓰기를 멈춘 동안 새 묶음만 만들고 검사한다. 옛 묶음은 하나씩 다시 검사한
뒤에야 지울 수 있어 시간이 걸리므로 앱을 연 뒤 `--prune`으로 정리한다. 이 정리는 앱이 켜져 있어도
된다. `--skip-prune`을 주지 않으면 백업에 이어 바로 정리하고, 정리에 실패해도 만든 백업은 유효하므로
경고만 남긴다.

백업은 기본 `$HOME/sooljang-backups`에 `.partial-*`로 생성하고 검증 후
`sooljang-<UTC 시각>-<식별자>`로 게시한다. 완료 디렉터리는 다음을 포함한다.

- `database.dump`: PostgreSQL custom dump.
- `uploads/`: 첨부파일 원본. symlink/특수파일은 거절한다.
- `manifest.json`: 형식·앱·스키마 버전, 원본 DB 이름, 획득 시작/완료 시각, 쓰기 중지 경계,
  테이블 행 수·첨부 참조, 파일 크기/SHA-256, DB 디스크 크기 및 암호화된 키 확인 문장.
  `app_version`은 운영자가 중지 전 확인한 배포 버전이며 `backup_tool_version`과 구분한다.
- `COMPLETE`: manifest SHA-256. **목차/체크섬 통과는 실제 복원 성공이 아니다.**

디렉터리 권한은 0700, 파일은 0600이다. 기본 보존 개수는 14이며
`SOOLJANG_BACKUP_KEEP` 또는 `--keep`로 1 이상을 지정한다. 검증된 완료 묶음만 개수에
포함하고 이전 `.dump`, 다른 이름, symlink, 손상·부분 묶음은 자동 삭제하지 않는다.
§4.8이 보존하라고 한 전환 직전 묶음도 개수 밖으로 밀리면 지워진다. 정리하기 전에 `--list`로
확인하고 필요하면 `--keep`을 늘린다.
동시 백업은 파일 잠금으로 거절한다. 중단되면 성공 메시지를 출력하지 않으며 SIGKILL/전원
중단으로 남은 `.partial-*`는 완료 백업이 아니다. 자동 정리 대신 내용을 확인한 뒤 처리한다.
생성과 복원은 작업 공간의 여유 용량을, 복원은 DB 파일시스템의 용량도 사전 확인한다.
소스 크기 기반 추정과 여유분은 디스크 고갈을 완전히 예측하지 않으므로 실제 쓰기 오류 역시
비정상 종료하며, `pg_restore`는 `--exit-on-error --single-transaction`으로 실패 시 롤백한다.

### 3.1 키의 별도 복구 경로

`SOOLJANG_SECRET_KEY`는 일반 백업·export·manifest에 평문으로 넣지 않는다. 운영자는 기존
마스터 키를 접근이 제한된 암호화 비밀 보관소/암호화 복구 매체에 **별도로** 보관하고 복구
환경에만 주입한다. 이 스크립트는 키를 발급·변경하거나 비밀 보관소로 전송하지 않는다.
새 키로 대체하면 기존 DB 암호문을 복호화할 수 없다. 키가 없거나 다르면 작업을 중단하고,
복구 키 확인/사용자 재연결이 필요한 상태로 남긴다. 기존 암호문과 설정을 지우지 않는다.
복구 전 확인 문장과 복구 후 DB의 `*ciphertext` bytea 필드를 실제 복호화해 일치를 확인한다.
별도 비밀 보관소의 복구 가능성은 운영자가 확인해야 하며 백업 파일 존재만으로 충족되지 않는다.

### 3.2 빈 격리 대상에 실제 복원

활성 DB에 `--clean`으로 덮어쓰는 복원은 지원하지 않는다. 운영자가 **별도 빈 DB**를 준비하고
원본과 다른 DB 이름, 존재하지 않는 새 uploads 경로를 지정한다. 파일은 임시 위치에서
검증한 뒤 게시한다. DB와 파일 전환은 서로 다른 작업이다. DB 복원이 끝난 뒤 파일 게시나
대조가 실패할 수 있으며 그때도 성공으로 표시하지 않는다. 해당 격리 대상은 사용하지 않고
실패 원인을 확인한 뒤 새 빈 대상에 재시도한다. 운영 데이터/볼륨/컨테이너를 자동 전환하지 않는다.

```bash
# PGHOST/PGPORT/PGUSER/PGPASSFILE 및 SOOLJANG_SECRET_KEY는 격리 환경에만 주입한다.
# pg_dump/pg_restore/psql은 PATH 또는 SOOLJANG_PG_BIN에서 찾는다.
bash scripts/backup.sh --local --restore <백업_디렉터리> \
  --target-db <새_격리_DB> --uploads <존재하지_않는_새_경로>
```

`--local`은 DB 서버의 `data_directory`를 이 호스트에서 검사할 수 있는 로컬 PostgreSQL용이다.
원격 DB를 가리켜 파일시스템 확인이 불가능하면 복원을 중단한다. Compose 모드는 DB 컨테이너
안에서 디스크 공간을 확인한다.

복원 뒤 manifest의 전체 행 수·스키마·첨부 참조·파일 내용과 암호문 복호화를 대조한다.
FK 설치/검증도 `pg_restore` 트랜잭션에 포함된다. 그 다음 **격리 API**를 복원 DB와 uploads에
연결한다. 격리 API는 `SOOLJANG_PRICE_WATCH_WORKER_ENABLED=false`로 가격 감시 worker를
끄고 운영 복제본에서 외부 조회·알림이 발생하지 않게 한다. 로그인·제품/구매/병/시음 합계·
대표 첨부 열람을 검증한 후 전환 여부를 결정한다.
신규 사용자 데이터가 생긴 뒤 이전 백업으로 돌아가면 그 이후 변경이 사라진다. 최신 데이터
백업 및 데이터 병합/이전 계획 없이 구 스키마로 downgrade하거나 이전 이미지로 되돌리지 않는다.

### 3.3 가동 중 야간 백업과 점검

야간 경로는 `scripts/nightly.py`가 담당한다. `pg_dump -Fc`로 DB 스냅샷을 만들고 uploads를
복사한다. 호스트의 독립 PostgreSQL을 임시 디렉터리와 전용 Unix 소켓으로만 띄워 실제 덤프를
`pg_restore --single-transaction`으로 복원한다. 스키마, 암호문 복호화, 활성 원본의 크기와
SHA-256, 썸네일·미디엄 존재를 확인한다. 검사 도중 참조 파일이 사라지면 게시하지 않는다.
DB와 파일을 한 트랜잭션에서 읽지 않으므로 배포 직전에는 §3의 쓰기 중지 백업을 별도로 만든다.
완료 형식과 `--verify`·`--restore`는 수동 백업과 같다.

설치 전 호스트에 실패 기록용 시스템 Python 3.11 이상, 잠긴 의존성을 갖춘 `.venv`, Docker 접근 권한, PostgreSQL 17 실행 파일과
pg_trgm, 임시 DB를 복원할 디스크 공간이 필요하다. `SOOLJANG_PG_BIN` 또는
`$HOME/.local/share/sooljang/pgenv/bin`을 사용한다. `SOOLJANG_BACKUP_DIR` 기본값은
`$HOME/sooljang-backups/auto`다. 자동 백업 전용 디렉터리를 지정한다. 보존 기간은
`SOOLJANG_BACKUP_KEEP_DAYS`(기본 14일)다. 새 백업 검증 뒤 만료된 정상 야간 묶음만
삭제한다. 수동 묶음, 이전 tar, 실패한 부분 폴더, 검증 실패 파일은 보존한다.
`SOOLJANG_RCLONE_REMOTE`가 설정된 경우 원격 완료 표시를 마지막에 복제한다.

운영자가 서비스 변경을 승인한 뒤 해당 저장소를 소유하는 일반 계정으로 설치한다.
시스템 유닛의 홈 디렉터리 치환은 관리자 홈을 가리킬 수 있으므로 아래 도구로 절대 경로와
실행 계정을 채운다. 템플릿을 그대로 복사하지 않는다.

```bash
units="$(mktemp -d)/units"
bash scripts/prepare-backup-units.sh "$units"
install -d -m 0755 "${SOOLJANG_BACKUP_STATUS_DIR:-$HOME/.local/state/sooljang/backup}"
sudo install -Dm0644 "$units/backup_status.py" /usr/local/lib/sooljang/backup_status.py
sudo install -m0644 "$units"/sooljang-backup*.service "$units/sooljang-backup.timer" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl restart sooljang-backup.timer
sudo systemctl start sooljang-backup.service
systemctl show sooljang-backup.service -p WorkingDirectory -p User -p Result -p ExecMainStatus
systemctl list-timers sooljang-backup.timer
```

기존 타이머는 한국 시각 04:00부터 최대 10분 분산 실행한다. 04:30까지 성공한 일자를
`journalctl -u sooljang-backup.service --since '7 days ago'`와 완료 묶음으로 대조한다.
7일 연속 성공 및 월 1회 격리 API 로그인·통계·대표 첨부 확인을 별도로 기록한다.
`OnFailure`는 작업 폴더 진입 실패도 별도 프로세스로 기록한다. HTTPS Webhook은
`SOOLJANG_ALERT_WEBHOOK_URL` 설정 시에만 시도한다. 상태 파일의 기본 위치는
`$HOME/.local/state/sooljang/backup/status.json`이다. 호스트의 전용 상태 폴더만 API에
읽기 전용으로 마운트한다. 운영 이미지를 승인된 절차로 교체한 후 설정 화면에서
25시간 경과, 실패, 검증 이력 누락을 구분한다. 이 화면에는 백업 데이터·경로·키가 없다.

개발용 실제 복원 검증은 `SOOLJANG_RUN_RECOVERY_TESTS=1 uv run --frozen pytest --no-cov
tests/scripts/test_nightly.py`로 실행한다. 별도 임시 서버에 합성 데이터를 넣고 덤프·복구,
파생 이미지 누락 시 게시 차단을 확인한다. 운영 백업과 Windows 재시작은 검사하지 않는다.

## 4. 프로덕션에 새 버전 배포하기

### 4.1 코드 반영

`main` 브랜치는 GitHub ruleset 으로 보호돼 있다 — **본인 포함 아무도 직접 push 할 수
없다.** 항상 브랜치 → PR → CI 통과 → 머지를 거친다.

```bash
git checkout -b fix/뭔가-고친-것
# 수정, 커밋
git push -u origin fix/뭔가-고친-것
gh pr create --base main ...
gh pr checks <번호>          # 전부 green 인지 확인
gh pr merge <번호> --merge --delete-branch
```

### 4.2 버전 올리기

아래 5개 파일의 버전 문자열을 맞춘다(PATCH: 버그 수정/UX 폴리시, MINOR: 새 기능):

- `pyproject.toml` (`version = "..."`)
- `src/sooljang/__init__.py` (`__version__ = "..."`)
- `web/package.json` (`"version": "..."`)
- `web/package-lock.json` — **루트 패키지 항목 2곳만**(3번째 줄, 9번째 줄). 의존성
  패키지 중에도 우연히 같은 버전 문자열(예: `1.1.4`)을 가진 게 있을 수 있어, 전체
  치환이 아니라 정확히 그 두 줄만 바꾼다
- `uv.lock` — 직접 손대지 말고 `uv lock` 을 실행해 재생성한다(체크섬이 맞아야 한다)

앱 버전이 바뀌면 `bash scripts/generate-api-types.sh`로 `web/src/api/schema.d.ts`의 생존 응답
기본 버전도 갱신한다. 로컬과 PR에서 `bash scripts/check_version_consistency.sh`로 Python·웹의
프로젝트 버전과 두 lockfile의 루트 버전을 대조한다. 릴리스에서는 태그의 버전도 검사한다.

이것도 브랜치 → PR → CI → 머지.

### 4.3 백업 → 태그 push

```bash
# §3의 쓰기 중지·전체 백업과 격리 복구 결과를 확인한 뒤 태그를 게시한다.

SOOLJANG_ALLOW_TAG_PUSH=1 git tag v1.x.x
SOOLJANG_ALLOW_TAG_PUSH=1 git push origin v1.x.x
```

태그를 push 하면 `.github/workflows/release.yml` 이 자동으로 돈다: 전체 테스트 →
컨테이너 이미지 빌드 → GHCR 게시 → GitHub 릴리스 생성. 몇 분 걸린다.

```bash
gh run list --repo jihoon22-lee/SoolJang --workflow=release.yml --limit 1
gh run watch <run id> --repo jihoon22-lee/SoolJang --exit-status
```

### 4.4 이미지 준비와 쓰기 중지

릴리스 CI와 마일스톤 수용이 끝난 정확한 버전 태그/이미지 digest를 사용한다. 현재 컨테이너
ID·이미지 digest·앱/스키마 버전을 비밀 없이 기록하고 이전 이미지는 유지한다. 교체 전
실행 중인 API와 배포 프로세스에 필요한 설정이 일치하는지 값 출력 없이 확인한다.
비대화형 셸에서는 일부 제공자 키가 누락될 수 있다. 기존 컨테이너에만 있는 항목은 승인된
비밀 공급 경로를 확인하거나 배포 프로세스 메모리에서만 전달한다. 키를 인자나 임시 파일에
쓰지 않는다. `docker compose config`의 전체 출력과 환경 덤프를 로그에 남기지 않는다.

아래 예시의 `2.2.1`은 배포할 태그의 버전으로 바꾼다.
준비 중에는 `SOOLJANG_VERSION`을 해당 명령의 환경에만 지정해 **api/web만** pull한다.
현재 실행 중인 버전은 유지하고, DB 이전과 데이터 대조가 통과한 뒤 `.env`의 버전 한 줄만
교체한다. 기존 권한 0600을 유지한다. GHCR 인증 실패일 때만 Docker 자격증명을 갱신한다.

```bash
# GHCR 인증이 실제 실패했을 때만 실행한다.
# gh auth token | docker login ghcr.io -u jihoon22-lee --password-stdin
SOOLJANG_VERSION=2.2.1 /usr/bin/sg docker -c "docker compose pull api web"
```

v2.0.2에서 v2.0.3으로 올릴 때는 먼저 §3.3의 상태 폴더를 서비스 계정 소유·0755로 준비한다. 새 API 이미지의
`SOOLJANG_VERSION=2.0.3 docker compose run --rm --no-deps -T api python -m scripts.check_product_identities`를
실행해 대상 DB를 읽기 전용으로 확인한다. 무효 또는 충돌이 있으면 사용자 기록을 자동 병합하지
않고 이전을 멈춘다. 시스템 백업과 수동 백업은 잠금 경로가 다르므로 동시에 실행하지 않는다.
전환 창에는 `docker compose stop web api`로 웹 진입도 닫고 §3의 쓰기 중지 백업을 만든다. 복구 키·완료 묶음·
격리 복구 가능성을 확인할 수 없으면 migration과 이미지 전환을 진행하지 않는다.
배포 창이 길면 태그 게시 전 백업에만 의존하지 않고 실제 전환 직전 새 백업을 만든다.

### 4.5 migration → 서비스 전환

```bash
# 새 이미지의 migration만 일회성 실행. 기존 API는 정지 상태이며 DB는 교체하지 않는다.
SOOLJANG_VERSION=2.2.1 /usr/bin/sg docker -c "docker compose run --rm --no-deps --pull never api alembic upgrade head"
```

이전이 성공하고 기존 테이블·첨부·스키마 대조까지 통과한 뒤 `.env`의 버전을 교체한다.
미리 검증한 이미지만 사용해 API를 시작한다.

```bash
/usr/bin/sg docker -c "docker compose up -d --no-deps --no-build --pull never --wait --wait-timeout 120 api"
curl --fail http://127.0.0.1:8000/api/v1/health/ready
```

응답의 버전과 지원·실제 리비전이 모두 목표와 일치한 경우에만 웹을 시작한다.

```bash
/usr/bin/sg docker -c "docker compose up -d --no-deps --no-build --pull never --wait --wait-timeout 120 web"
```

웹 nginx는 Docker DNS로 API 주소를 다시 조회한다. 웹을 열기 전에 로컬 API 준비 상태와
이전 전후 데이터 일치를 확인한다. v2.0.3은 0023에서 0024(제품 키·구매 첨부·출처·등록 이력)와
0025(추천 피드백)를 적용한다. 운영 DB 컨테이너와 두 볼륨을 유지하고 API와 웹만 전환한다.
0025에 v2.0.2 이미지를 연결하면 준비 검사가 실패한다. 이전 앱 복구에는 0023과 일치하는
DB와 uploads가 모두 필요하다. 신규 이력과 피드백이 있으면 downgrade가 차단된다.

v2.1.0은 0026(대표 이미지의 종류와 구한 곳)을 적용한다. 첨부에 `source` 열 하나와 제약·색인을
더하고, 대표로 쓰던 내 사진은 대표 지정만 풀어 갤러리에 남긴다. 이전 전후로 달라지는 표는
`alembic_version`과 `attachment`(새 열), `product`(`cover_attachment_id`)뿐이다. 새로 필요한
설정은 없고, 제품 키 사전 검사도 필요 없다. 0026에 v2.0.3 이미지를 연결하면 준비 검사가
실패한다. 이전 앱으로 돌아가려면 0025와 일치하는 DB와 uploads가 함께 있어야 한다. 인터넷에서
구한 대표 이미지가 하나라도 있으면(지운 것 포함) downgrade가 거절된다. v2.0.3 이미지와 전환
직전 백업을 정리하지 않는다. 0025 백업으로 돌아가면 전환 뒤에 적은 기록은 사라진다.

v2.1.1은 스키마 0026을 그대로 쓰므로 v2.1.0에서 올릴 때 migration과 데이터 이전이 없다. 바뀐 것은
모르는 개봉일을 채우지 않는 API 규칙(D303)과 버전 문자열뿐이다. 전환에 실패하면 현재 DB와
uploads를 유지한 채 보존한 v2.1.0 api/web 이미지(`sha256:1e114a1c…`·`sha256:e91a58f6…`)로 돌아갈 수
있고, 그 이미지는 정리하지 않는다. 돌아가면 연 날을 모르는 병에 시음일을 개봉일로 적는 옛 규칙도
돌아오므로 서비스 복구에 한정한다.

v2.2.0도 스키마 0026을 그대로 쓰므로 v2.1.1에서 올릴 때 migration과 데이터 이전이 없다. 바뀐 것은 열린
병의 순서(D304), 개봉일을 적고 고치는 API와 화면(D305), 버전 문자열이다. 전환에 실패하면 현재 DB와
uploads를 유지한 채 보존한 v2.1.1 api/web 이미지(`sha256:77c236f7…`·`sha256:c3a8394c…`)로 돌아갈 수
있고, 그 이미지는 정리하지 않는다. v2.2.0에서 적은 개봉일은 v2.1.1도 그대로 읽는다. 돌아간 뒤에도 열려
있던 v2.2.0 화면에서는 개봉일 저장만 실패한다. 화면 파일이 바뀌므로 쓰던 앱에 새 버전 안내가 뜬다.

v2.2.1도 스키마 0026을 그대로 쓰므로 v2.2.0에서 올릴 때 migration과 데이터 이전이 없다. 바뀐 것은 같은
사이트에 사진을 하나씩 요청하는 규칙(D307), 입력칸의 예시 글자 세 곳, 버전 문자열이다. 전환에 실패하면
현재 DB와 uploads를 유지한 채 보존한 v2.2.0 api/web 이미지(`sha256:c4a34c21…`·`sha256:ef9d6b94…`)로
돌아갈 수 있고, 그 이미지는 정리하지 않는다. 두 버전은 저장하는 내용과 형식이 같아서 어느 쪽에서 적은
기록이든 그대로 읽는다. 화면 파일이 바뀌므로 쓰던 앱에 새 버전 안내가 뜬다.

배포 후 기존 PWA에 갱신 알림이 없다면 작성 중인 내용을 저장하고 해당 사이트의 모든 탭과
설치 앱을 닫았다가 다시 연다. 브라우저 저장소를 일괄 삭제하면 초안도 사라진다.

`uvicorn` 시작은 migration을 자동 수행하지 않는다. v1.10.0에서 `0020_bottle_revision`을
`0021_quality_aliases`로 이전하며 기존 제품의 검색 별칭과 관심의 참고 URL을 빈 배열로
추가했다. v1.10.1도 동일한 schema 0021을 사용하므로 v1.10.0에서 올릴 때 데이터 이전은 없다.
기존 기록·첨부·고정·암호문은 보존한다. 0021 적용 후 1.9.0 이미지만 다시 시작하면
준비 상태 검사를 통과하지 못한다. migration 실패 시 다음 명령으로
넘어가지 않는다. PostgreSQL 트랜잭션 밖에서 실행되는 변경이 있으면 해당 migration의
별도 복구 절차가 필요하다. 이전 앱은 **그 앱에 포함된 schema head와 DB가 정확히 같은
경우에만** 재개한다. 현재는 구·미래·복수 불일치 리비전의 호환성을 가정하지 않는다.
새 데이터가 생기기 전 검증 실패도 DB+uploads를 격리 복원해 확인한 뒤 명시적으로 전환한다.
`docker compose down -v`, 운영 DB 테스트 초기화, 자동 downgrade는 복구 절차가 아니다.

v1.11.0도 schema 0021을 그대로 쓰므로 v1.10.1에서 올릴 때 migration·데이터 이전이 없다. 전환
실패는 이전 v1.10.1 api/web 이미지로 복귀할 수 있다. 단, v1.10.1에는 응답 뒤 commit, 시음이 붙은
구매 삭제처럼 v1.11.0이 고친 결함이 있으므로 복귀는 서비스 복구이며 결함 해결이 아니다. v1.11.0
api는 이전 nginx 뒤에서도 동작하지만(운영 쿠키는 항상 Secure, 클라이언트 주소는 `X-Real-IP`),
보안 헤더·CSP와 실제 접속 주소 전달은 새 web 이미지에만 있으므로 api 다음 web을 바로 전환한다.
현재 DB·uploads를 유지하고 자동 downgrade나 덤프 덮어쓰기를 하지 않는다.

v1.11.1도 schema 0021을 유지하며 v1.11.0에서 올릴 때 migration·데이터 이전이 없다.
전환 실패 시 같은 schema를 확인하고 현재 DB·uploads를 유지한 채 이전 v1.11.0 api/web 이미지로
복귀할 수 있다. v1.11.0에는 F1~F5에서 수정한 결함이 남으므로 복귀는 서비스 복구에 한정한다.

v1.12.0도 schema 0021을 유지하며 v1.11.1에서 올릴 때 migration·데이터 이전이 없다. 바뀐 것은 웹
화면과 API의 버전 문자열·dnspython이다. 전환 실패 시 현재 DB·uploads를 유지한 채 보존한 v1.11.1
api/web 이미지(`sha256:43fd4a8d…`·`sha256:f015672f…`)로 복귀할 수 있고, 그 이미지는 정리하지 않는다.
1.11.1 웹은 1.12.0 웹이 남긴 브라우저 초안·outbox·보기 상태를 그대로 읽는다(형식 변경 없음).

v1.13.0도 schema 0021을 유지하며 v1.12.0에서 올릴 때 migration·데이터 이전이 없다. 바뀐 것은 구매 PATCH·
동기화 구매 생성/수정의 외화 검증(D276)과 웹(저장 안전·화면 후속·외화 구매 수정)이다. 전환 실패 시 현재
DB·uploads를 유지한 채 보존한 v1.12.0 api/web 이미지(`sha256:410edf9e…`·`sha256:43652bf3…`)로 복귀할 수
있고, 그 이미지는 정리하지 않는다. 1.12.0 웹은 1.13.0 웹이 남긴 초안·outbox·보기 상태를 그대로 읽는다
(형식 변경 없음). 새로 생긴 요청 사본 `sooljang-request-copy-v1:*`와 보기 상태의 `period`는 읽지 않고 남는다.
복귀하면 외화 PATCH 검증이 없어져 어긋난 외화 수정이 다시 저장될 수 있으므로 서비스 복구에 한정한다.

### 4.6 생존·준비 상태와 실제 기능 검증

```bash
curl --fail http://127.0.0.1:8000/api/v1/health/live
curl --fail http://127.0.0.1:8000/api/v1/health/ready
/usr/bin/sg docker -c "docker compose ps"
```

`/health/live`는 DB에 접근하지 않고 프로세스 생존만 보고한다. `/health/ready`와 기존
`/health`는 DB 연결 및 **실제 전체 Alembic revision == 설치된 패키지의 head**일 때만
200/`schema_ready=true`를 반환한다. version 테이블 누락·구/미래 리비전·실패한 migration은
503이며 데이터나 키를 초기화하지 않는다. Docker의 기존 `/health` 검사도 이 계약을 따른다.

응답의 앱 버전·supported/actual revision을 목표 릴리스와 대조한다. 이어 실제 로그인,
제품·구매·병·시음 조회와 합계, 첨부·외부 설정 상태, 웹 입력/동기화의 담당 WP 시나리오를
검증한 후 쓰기를 재개한다. health 200만으로 마일스톤 수용·배포 완료를 선언하지 않는다.
옛 백업은 쓰기를 재개한 뒤 §3의 `--prune`으로 정리한다.
관측한 SHA·이미지·스키마·기능 결과와 미실행 항목을 해당 workthrough에 기록한다.

### 4.7 Windows 로그온 뒤 WSL 자동 복구

이 홈 PC의 자동 복구 원본은 `E:\recovery`(`/mnt/e/recovery`)에 있고, Windows 작업
스케줄러가 로그온 시 WSL을 시작한 뒤 systemd recovery unit을 실행한다. SoolJang 단계는
다음 명령으로 기존 컨테이너를 시작하고 health만 기다린다.

```bash
docker compose up -d --no-recreate --wait --wait-timeout 120
```

이 경로는 **배포가 아니다**. `--no-recreate` 때문에 Compose·image·`.env`가 달라져도
기존 컨테이너를 자동으로 교체하지 않는다. 누락된 컨테이너 생성과 중지된 컨테이너 시작은
가능하지만, 새 릴리스 반영은 반드시 §4.3~4.6의 백업·pull·migration·검증 절차로 한다.

복구 상태는 다음처럼 확인한다.

```bash
systemctl status devbox-wsl-service-recovery.service
tail -40 /var/log/devbox-wsl-service-recovery.log
docker compose ps
```

### 4.8 현재 배포 기준

2027-01-01 17:10 KST 운영 기준은 v2.2.1(`9a558e5`), 스키마 `0026_web_covers`이다.
[배포 기록](../workthrough/2027-01-01-backup-pause-site-spacing.md#배포)에 이미지 digest와 복원·검증 범위를
남겼다. 문제가 생기면 현재 DB와 uploads를 그대로 두고 v2.2.0 이미지로 돌아간다(§4.5). v2.0.3으로
돌아갈 때만 0025 백업이 필요하므로, v2.0.3 이미지와 0025 백업을 함께 보존한다. 전환 후 기록을 보존할
방법 없이 이전 백업으로 덮어쓰지 않는다.

### 4.9 대표 이미지 묶음 가져오기

묶음은 `manifest.json`과 배경을 다듬은 이미지 파일이다. 실제 술 이름과 상품 사진이 들어 있으므로
저장소에 넣지 않는다. 0026이 적용된 버전에서 백업을 마친 뒤 실행한다. 제품의 이름이나 빈티지가
묶음과 다르거나 사용자가 직접 고른 대표가 있으면 그 제품은 건너뛴다. 중간에 멈추면 같은 명령을
다시 실행한다. 출력은 건수와 제품 ID뿐이고, 50종마다 처리한 수를 알린다. 운영에서 이미지 수백 장의
미리보기는 64초, 적용은 82초가 걸렸다. 같은 기기의 다른 작업으로 부하가 높던 연습에서는 각각 5분
16초와 2분 11초였고 API 메모리는 270MB를 넘지 않았다. 앱을 멈추지 않고 실행할 수 있다.

```bash
BUNDLE=<묶음 폴더>
/usr/bin/sg docker -c "docker compose cp $BUNDLE api:/tmp/covers"
/usr/bin/sg docker -c "docker compose exec api python scripts/import_covers.py /tmp/covers"          # 미리보기
/usr/bin/sg docker -c "docker compose exec api python scripts/import_covers.py /tmp/covers --apply"  # 적용
/usr/bin/sg docker -c "docker compose exec --user root api rm -rf /tmp/covers"
```

적용 뒤 제품 몇 종의 상세에서 대표 이미지와 출처를 확인한다. 한 종만 되돌리려면 크게 보기에서
대표 이미지를 지운다. 내 사진과 다른 기록은 바뀌지 않는다.

## 5. 접속(Tailscale HTTPS)

홈 PC는 여러 서비스를 함께 공개한다. 술장은 `https://main.tail30f401.ts.net:8080`이다(무포트 443은
다른 서비스). 상태는 `tailscale serve status`와 `curl -fsS https://main.tail30f401.ts.net:8080/api/v1/health`로
확인한다. 카메라·서비스 워커는 secure context가 필요해 HTTPS로만 동작한다.

## 6. 자주 겪는 문제

| 증상 | 원인/대응 |
|---|---|
| `permission denied ... docker.sock` | 이 셸에 `docker` 그룹이 반영 안 됨 — 새 셸을 열거나 `/usr/bin/sg docker -c "..."` 로 감싼다(절대 경로 필수, §2 참조) |
| `docker pull ghcr.io/...` 가 `denied` | `gh auth refresh` 로 스코프를 늘려도 Docker 쪽엔 자동 반영 안 됨 — `gh auth token \| docker login ghcr.io -u <계정> --password-stdin` 으로 재로그인 |
| 배포 후 특정 기능만 500 에러 | 새 마이그레이션이 자동 적용 안 됐을 가능성 — §4.5·4.6 확인 |
| 로컬에서 `make api`/`make web` 실행이 이상함 | `.env` 의 `SOOLJANG_DATABASE_URL`/`SOOLJANG_API_PORT` 가 운영 값(도커 `db`/`8000`)을 가리키고 있지 않은지 확인 — §2 의 격리된 값으로 덮어써서 실행한다 |
| 헤더의 계정 이름이 이상하게 보임 | 버그 아님 — 그 자리는 환경 표시가 아니라 **현재 로그인된 계정의 표시 이름**이다(`app.tsx`). "설정 → 프로필"에서 바꾼다 |

## 7. GitHub 저장소 설정

- 저장소는 **public** 이다(2026-08-09 전환 확인). 협업자는 소유자 계정 하나뿐이라 남이
  `main`에 push/머지할 방법이 원래도 없었지만, `main-protection` ruleset 으로 명시적으로
  강제한다 — PR 필수, 승인 개수 요건은 없음(솔로 메인테이너는 자기 PR을 스스로 승인할 수
  없어서), 대신 쓰기 권한(=소유자만) 으로 실질 통제한다. 본인도 예외 없이 우회 불가.
- Secret scanning + push protection, CodeQL(Default setup) 활성화됨.
- 변경하려면 `https://github.com/jihoon22-lee/SoolJang/settings` → `Rules`/`Code security`.

## 8. 개발 감시와 운영 복구 검증 범위

WSL ext4 저장소에서는 기본 파일 감시를 쓴다. Windows 마운트에서 이벤트 누락이 실제로
확인됐을 때만 `SOOLJANG_WATCH_POLLING=1 npm --prefix web run dev`로 해당 프로세스의 polling을 선택한다. 저장소 전체에 polling을 강제하지 않는다.
기존 Vite/Vitest 워커·Docker init 설정은 유지하고 중복 worker 확장을 하지 않는다.
WSL 자동 복구는 §4.7의 `--no-recreate`·health 대기이며 이미지 pull·migration을 넣지 않는다.
이 명령 구성 검토와 Windows 로그온/cold start 실기 확인은 별도 증거다. 실기 확인을 하지
않았으면 미실행으로 남기며 운영 컨테이너 ID·volume 보존까지 확인한 뒤 완료 처리한다.

## 9. 비밀 보관과 운영 연결 상태

실제 환경 파일은 Windows 계정별 DPAPI로 별도 암호화해 `E:\SoolJangPrivateRecovery`에 보관하고
복호화 대조를 확인했다(2026-09-07, v1.7.0 배포). 파일 ACL은 해당 사용자와 SYSTEM이며 일반 DB
백업에 평문 비밀을 넣지 않는다. 복호화에는 해당 Windows 계정의 DPAPI 프로필이 필요하므로,
Windows 사용자 프로필까지 잃는 경우를 대비해 기존 계정 복구 수단을 함께 보존한다.

외부 연결(Exa 등)은 앱에서 암호화 등록·검증·사용 상태를 확인한다. 초기 Exa 한도는 분 6회·UTC
하루 20회이며 설정에서 조정한다. 국내 가격 출처 확대(#142)와 실제 기기 푸시 수용(#143)은
승인 후속이며 자동 활성화하지 않는다. 자세한 동작은 [external-data.md](external-data.md).
