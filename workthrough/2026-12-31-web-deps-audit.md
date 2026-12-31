# 2026-12-31 의존성 감사 복구

새로 공개된 취약점 때문에 모든 PR의 품질 검사가 막혔다. main `0a1a918`과 같은 잠금 파일을 쓰는
PR #212에서 테스트·타입·빌드는 통과하고 감사 두 건만 실패했다(실행 52863727569).

## 바꾼 것

| 대상 | 전 → 후 | 이유 |
|---|---|---|
| js-yaml (openapi-typescript 간접) | 4.x → 4.3.3 | GHSA-2xrw-5p2q-h55j, high |
| jsdom | 26.1.0 → 31.3.0 | parse5 8.1.1 필요, GHSA-wp8c-jm64-5g84, high. 7.x에는 수정판이 없다 |
| `web/vitest.setup.ts` | `matchMedia`를 항상 고정 | jsdom 31은 `matchMedia`를 직접 제공하고 light로 답한다. 테스트는 기기 설정이 어두운 화면이라는 전제를 쓴다 |

셋 다 테스트와 타입 생성에만 쓰는 도구다. 화면 번들의 의존성은 바뀌지 않았다.

## 확인

- `npm audit --audit-level=high` 종료 코드 0. 전에는 high 4건.
- Vitest 17개 파일 390개 통과. 줄 93.78%, 문 92.05%, 함수 90.03%, 분기 87.16%.
- `tsc --noEmit`, `biome check`, `vite build` 통과.
- jsdom만 올렸을 때 테마 테스트 2건이 실패했고, 위 전제를 고정해 해소했다. 단언은 바꾸지 않았다.

## 남은 것

- **Pillow 13.0.0 CVE-2026-137940**: 수정판이 아직 나오지 않아 `pip-audit`는 계속 실패한다.
  취약점은 `ImageMath`의 정수 나눗셈·나머지 연산에 있고 `src`·`scripts`·`tests`와 pillow-heif에
  그 사용이 없음을 확인했다. 감사 예외를 넣을지, 수정판을 기다릴지는 사용자가 정한다.
- glob·minimatch(moderate): 빌드 도구인 vite-plugin-pwa → workbox-build 경로다. 제안된 해결책이
  하위 버전으로 되돌리는 것이라 적용하지 않았다(D277).
