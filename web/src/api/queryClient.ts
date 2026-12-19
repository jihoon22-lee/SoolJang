import { type Query, QueryClient } from "@tanstack/react-query";
import { ApiError } from "./client";

const CACHE_KEY = "sooljang.v2.query-cache";

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        gcTime: 1000 * 60 * 60 * 24, // 24h persistent offline read cache
        retry: (failureCount, error) => {
          if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
            return false;
          }
          return failureCount < 1;
        },
        refetchOnWindowFocus: false,
      },
      mutations: {
        // 연결 복귀 시 취소한 쓰기가 재생되지 않도록 요청 시점에 직접 검사한다.
        networkMode: "always",
        retry: false,
      },
    },
  });
}

/** 인증·민감 설정·휘발성 검색 쿼리는 localStorage 영속 캐시에서 제외한다. */
export function shouldPersistQuery(query: Query): boolean {
  if (query.state.status !== "success" || query.state.isInvalidated) return false;
  const head = query.queryKey[0];
  if (head === "auth" || head === "backup" || head === "history") return false;
  if (head === "ai") return false;
  if (head === "products" && query.queryKey[1] === "cmd") return false;
  if (head === "tastings" && query.queryKey[1] === "deleted") return false;
  return [
    "products",
    "bottles",
    "categories",
    "storage-locations",
    "tags",
    "tastings",
    "stats",
  ].includes(String(head));
}

export function clearLegacyCache(): void {
  try {
    localStorage.removeItem(CACHE_KEY);
  } catch {
    // ignore storage errors
  }
}

export function clearPersistedQueryCache() {
  clearLegacyCache();
  try {
    localStorage.removeItem("sooljang.v3.offline");
  } catch {
    /* private mode */
  }
}
