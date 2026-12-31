# 술장 (SoolJang) v2.0.3

개인 주류 컬렉션을 기록·관리·분석하는 PWA 웹 플랫폼. 위스키, 브랜디, 와인, 사케, 맥주,
전통주, 백주 등 주종에 상관없이 **제품 → 규격(SKU) → 구매 건 → 개별 병 → 시음 세션**
계층으로 기록하고, 파생 지표·취향 프로필·AI 어시스턴트를 한 곳에서 제공한다.

## 주요 기능

| 영역 | 내용 |
|---|---|
| 4+1 반응형 UX | **홈 · 내 셀러 · 시음 노트 · 인사이트 & 위시리스트** 4개 핵심 화면 + **`+` 빠른 기록 허브** + **`⌘K` 커맨드 팔레트**. Cellar Dark & Tasting Paper Light 듀얼 테마와 주종별 액센트 컬러 |
| 기록 · 갤러리 | 화면마다 기억하는 카드/목록 전환, 인터넷에서 구한 대표 이미지(출처 보관)와 내 사진 갤러리, WebP 썸네일/미디엄 자동 생성(EXIF 제거·HEIC 변환), 보관 위치 통합 관리, 태그 일괄 편집, 바·식당 비보유 한 잔 시음 기록 |
| 10점 평점 · 파생 지표 | 10점 정수 평점(`0..10`) 및 시음 평균 자동 반영(`effective_rating`), **실구매가 기준** `price_per_100ml`·가성비 지표, 미기록(`NULL`)과 선물/무료(`0원`) 엄격 분리, 해외 구매 외화·환율 정합성 검증 |
| 멀티 프로바이더 AI | **OpenAI · Google Gemini · Anthropic Claude · Claude Extra** 지원(환경 변수 자동 감지 + DB 암호화 저장). ① 라벨+영수증 원샷 Vision OCR, ② "오늘 뭐 마실까?" 셀러 소믈리에, ③ 경량 검색(Naver/Brave/Exa) + AI 제품·시세 요약, ④ 시음 향미 태그·5축 감각 자동 추천 |
| 바코드 · 위시리스트 | 카메라 바코드 스캔(로컬 매칭 + Open Food Facts)으로 매장에서 과거 구매가·재고 즉시 확인, 목표가·참고 링크 기반 위시리스트 및 원클릭 구매 전환 |
| 시음 다이어리 · 인사이트 | 월별 음주 히트맵 캘린더, 문장으로 읽는 내 취향(종류·맛·값의 근거 포함), 돈값을 한 술과 다시 살 만한 술, 지금 마시면 좋은 술, 쓴 돈과 남은 술, 기간별 지출·시음 추이, 평점·실구매가 순위 |
| 저장·복구 | 중복 등록 방지, 동시 수정 충돌 확인, 사진별 재시도, 구매 영수증과 시음 이력, 누락·중복·파일 진단, 셀러 CSV와 컬렉션 내보내기 |
| 오프라인 | 기기에서 직접 저장한 읽기 사본을 암호로 잠그며 최대 24시간 유지한다. 폼 초안은 별도 저장소에 두며 원본 사진을 사본에 포함하지 않는다. |
| 백업·운영 | 가동 중 야간 덤프를 격리 PostgreSQL에 복원해 암호문·첨부를 검증한다. 설정에서 최근 성공·실패 및 복원 검증 시각을 확인할 수 있다. |

## 기술 스택

- **백엔드** Python 3.14, FastAPI, SQLAlchemy 2.0, Alembic (`0025_recommendation_feedback`), Pydantic v2, Pillow / pillow-heif, OpenAI · Google GenAI · Anthropic SDK, `uv`
- **데이터베이스** PostgreSQL 17 (23개 핵심 ORM 테이블 + `pg_trgm` 초성/한영 검색)
- **프론트엔드** React 19, Vite 7, TypeScript, Tailwind CSS v4, Radix UI, React Router v7, TanStack Query v5, Lucide, `openapi-typescript`, Workbox PWA
- **인프라** Docker Compose, Nginx(동적 DNS resolver + CSP/보안 헤더), Tailscale HTTPS, GitHub Actions

## 문서

| 문서 | 용도 |
|---|---|
| [docs/plan.md](docs/plan.md) | 현재 위치·진행 중인 마일스톤·결정 로그 |
| [docs/development.md](docs/development.md) | 개발 환경·실행·검증 절차 |
| [docs/architecture.md](docs/architecture.md) | 시스템 구조, 데이터 모델, API, 배포 토폴로지 |
| [docs/operations.md](docs/operations.md) | 운영 가이드 — `.env`, 무중단 백업·복구, 키 로테이션, 배포 |
| [docs/legacy-schema.md](docs/legacy-schema.md) | 레거시 엑셀 CSV 분석과 임포트 규칙 |
| [docs/history.md](docs/history.md) | 릴리스 연표와 v1 결정 로그 보존 |
| [AGENTS.md](AGENTS.md) | 개발 관례, 커밋·브랜치 규칙, 품질 게이트 |
| [workthrough/](workthrough/) | 마일스톤·PR 묶음별 실제 검증 기록 |

## 개발 환경

```bash
make install        # 의존성 설치 + git 훅 활성화
make db-local-setup # 격리 PostgreSQL 17 설치·기동 (최초 1회)
make db-local-start # 이후 작업 재개
make migrate
make api            # 다른 터미널에서 make web
make check          # lint·typecheck·test·secret scan
```

**운영 배포가 있는 기기에서는 `docker compose up/down`을 개발에 쓰지 않는다.**
개발·테스트는 격리 PostgreSQL(`127.0.0.1:54329`)을 사용하며, 운영 절차는
[docs/operations.md](docs/operations.md)를 따른다.

## 라이선스

개인용 비공개 프로젝트. 별도 라이선스를 부여하지 않는다 (All rights reserved).
