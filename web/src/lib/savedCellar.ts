import type { InfiniteData, QueryClient } from "@tanstack/react-query";
import type { ProductItem, ProductPage } from "@/api/client";
import { matchesQuery } from "@/search";

/** 이미 받은 셀러 페이지 안에서만 검색한다. 같은 제품은 가장 최근 조회값을 사용한다. */
export function cachedProducts(qc: QueryClient) {
  const byId = new Map<string, ProductItem>();
  const lists = qc
    .getQueryCache()
    .findAll({ queryKey: ["products", "infinite"] })
    .filter((q) => q.state.status === "success" && !q.state.isInvalidated)
    .sort((a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt);
  for (const list of lists) {
    const data = list.state.data as InfiniteData<ProductPage>;
    for (const page of data.pages) {
      for (const item of page.items) if (!byId.has(item.id)) byId.set(item.id, item);
    }
  }
  return Array.from(byId.values());
}

export function searchSaved(items: ProductItem[], query: string) {
  const text = query.trim();
  if (!text) return items;
  const needle = text.toLowerCase();
  const rank = (item: ProductItem) => {
    if (item.name.toLowerCase() === needle) return 0;
    if (item.name.toLowerCase().startsWith(needle)) return 1;
    return 2;
  };
  return items
    .filter((item) =>
      [item.name, item.name_en, ...(item.search_aliases ?? [])].some(
        (name) => name && matchesQuery(name, text),
      ),
    )
    .sort((a, b) => rank(a) - rank(b));
}
