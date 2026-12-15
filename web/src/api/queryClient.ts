import { createSyncStoragePersister } from "@tanstack/query-sync-storage-persister";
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
        retry: false,
      },
    },
  });
}

export const queryPersister = createSyncStoragePersister({
  storage: typeof window !== "undefined" ? window.localStorage : undefined,
  key: CACHE_KEY,
  throttleTime: 1500,
});

/** 인증·민감 설정·휘발성 검색 쿼리는 localStorage 영속 캐시에서 제외한다. */
export function shouldPersistQuery(query: Query): boolean {
  if (query.state.status !== "success") return false;
  const head = query.queryKey[0];
  if (head === "auth") return false;
  if (head === "ai") return false;
  if (head === "products" && query.queryKey[1] === "cmd") return false;
  return true;
}

export function clearPersistedQueryCache(): void {
  try {
    localStorage.removeItem(CACHE_KEY);
  } catch {
    // ignore storage errors
  }
}
