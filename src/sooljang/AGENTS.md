# 백엔드 지침 (v2.0)

이 지침은 `src/sooljang/`와 대응하는 `tests/` 작업에 적용한다. 공통 규칙은 루트
[AGENTS.md](../../AGENTS.md), 검증 명령은 [development.md](../../docs/development.md)에 있다.

- 순수 계산은 `domain/`, 유스케이스·트랜잭션은 `application/`, HTTP·DB·파일·미디어·AI는
  `infrastructure/`, 요청/응답과 의존성은 `api/`에 둔다. 기존 책임 경계를 유지한다.
- API 입력 검증과 별개로 참조 대상의 사용자 소유권을 확인한다. 공개 인증/health 경로는
  현재 계약과 테스트를 확인하고 변경하며 새 사용자 데이터 경로에는 인증을 적용한다.
- **v2.0 도메인 계약**:
  - 평점은 제품·시음 공통 **10점 만점 1점 단위 정수(`0~10`, `NULL`=미평가)**이며,
    제품 대표 평점은 수동 총평이 없으면 시음 평점 평균을 자동 반영한다.
  - 가격에서 `NULL`은 **가격 미기록**(평균·100ml당 가격 모수에서 제외), `0`은 선물·무료다.
  - 기본 `price_per_100ml`·가성비는 **실구매가(`unit_paid_price`) 기준**이며 정가 기준은 보조다.
  - 시음은 보유 병(`bottle_id`)뿐 아니라 바/외식 비보유 한 잔(`product_id`만 연결)도 지원한다.
- 스키마/키 이전은 기존 기록·암호문 보존을 포함한다. `MultiFernet` 키 회전과 무손실 마이그레이션을
  유지하고, `alembic upgrade/downgrade` 왕복과 `alembic check`(드리프트 0)를 통과시킨다.
- 외부 HTTP·AI 호출(OpenAI/Gemini/Claude/검색 API)은 어댑터 경계 안에 격리하고 timeout·응답 크기·
  SSRF를 검증한다. 평문 API 키는 절대 응답·로그·에러에 남기지 않는다. 기본 CI는 외부 API를 목킹한다.
- 업로드 이미지는 매직 바이트 검증 후 EXIF(GPS)를 제거하고 WebP 썸네일/미디엄을 생성한다.
- 필수 설정 추가 시 pytest fixture뿐 아니라 CI의 독립 Alembic 명령 환경도 갱신한다.
  테스트 DB URL을 명시하고 운영 환경의 `.env` 값이나 DB를 테스트에 재사용하지 않는다.
