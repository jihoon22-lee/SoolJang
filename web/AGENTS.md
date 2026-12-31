# 웹 지침 (v2.0)

공통 규칙은 루트 [AGENTS.md](../AGENTS.md), 검증 명령은
[development.md](../docs/development.md)를 따른다.

- Vite + React + TypeScript, Tailwind CSS v4, Radix UI 프리미티브, React Router v7,
  TanStack Query(+ 오프라인 읽기 영속 캐시), Lucide 아이콘 스택을 사용한다.
  막대 그래프는 `components/Columns.tsx`로 그리고 색은 `--data` 하나만 쓴다(D296).
  사진이 든 한 줄 목록은 `components/RowList.tsx`, 접는 줄과 "더 보기"는
  `components/ui/Fold.tsx`를 쓴다.
- 한글을 낱말 가운데에서 끊지 않는 규칙은 `styles/index.css`의 `body` 한 곳에 있다(D299). 긴
  이름이 옆 칸을 밀어낼 수 있는 표와 목록의 칸에만 `wrap-anywhere`를 더한다. 단추 옆에 이름을 둘 때는
  이름을 감싼 칸에 `min-w-0`을 준다. 술 이름은 끝자리로만 구별되기도 하므로 `line-clamp`나
  `truncate`로 자르지 않는다. `md`부터는 옆 메뉴가 240px을 차지하므로 여러 칸으로 나눌 때는
  `@container`나 `lg` 이상을 쓴다.
- **서버 단일 진실 원천**을 따른다. 양방향 로컬 DB 동기화(Dexie/outbox)를 두지 않으며,
  오프라인에서는 캐시된 읽기 화면을 제공하고 작성 중 폼 입력은 간단한 로컬 임시저장으로 보호한다.
- **Cellar Dark / Tasting Paper Light** 듀얼 테마 토큰(`web/src/styles/theme.css`)과
  주종별 시그니처 컬러 악센트를 사용한다. 모바일 터치(44px), 키보드 초점, 레이블, 한글 IME 입력을
  보존하고 시각 변화는 실브라우저(다크/라이트, 모바일/데스크톱)에서 확인한다.
- API 타입은 OpenAPI 스키마(`web/src/api/schema.d.ts`)와 동기화하며, 파생 지표·집계는
  서버 응답을 신뢰한다(프론트에서 서버 집계를 중복 재구현하지 않는다).
- 외부 검색·AI 요약 결과는 출처·기준 시각·오류 상태를 명확히 표시하고 외부 HTML이나 URL을
  검증 없이 렌더링하지 않는다.
- Vitest/jsdom 단위 테스트(커버리지 80% 이상)와 실브라우저 검증을 구분해 기록한다.
