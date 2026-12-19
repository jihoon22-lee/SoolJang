import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckSquare,
  Download,
  LayoutGrid,
  List,
  MapPin,
  Plus,
  ScanBarcode,
  Search,
  SlidersHorizontal,
  Wine,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { ApiError, api, type ProductItem } from "@/api/client";
import type { ShellQuickActions } from "@/components/AppShell";
import {
  Badge,
  BottleVisual,
  Button,
  Card,
  EmptyState,
  Input,
  QueryErrorState,
  SelectField,
  Skeleton,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatAbv, formatCategoryPath, formatMoney, formatRating } from "@/format";
import { useOffline } from "@/lib/connectivity";
import { cachedProducts, searchSaved } from "@/lib/savedCellar";

export function CellarPage({ quickActions }: { quickActions: ShellQuickActions }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const qc = useQueryClient();
  const toast = useToast();
  const offline = useOffline();

  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");
  const [showFilters, setShowFilters] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkCategoryId, setBulkCategoryId] = useState("");
  const [bulkTags, setBulkTags] = useState("");

  const q = searchParams.get("q") ?? "";
  const [searchInput, setSearchInput] = useState(q);
  const categoryId = searchParams.get("category_id") ?? "";
  const storageLocationId = searchParams.get("storage_location_id") ?? "";
  const tagId = searchParams.get("tag_id") ?? "";
  const inStockParam = searchParams.get("in_stock") ?? "";
  const ratingMin = searchParams.get("rating_min") ?? "";
  const sort = searchParams.get("sort") ?? "updated_at";
  const order = searchParams.get("order") ?? "desc";

  useEffect(() => {
    setSearchInput(q);
  }, [q]);

  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(searchParams);
    if (!value) next.delete(key);
    else next.set(key, value);
    setSearchParams(next, { replace: true });
  };

  useEffect(() => {
    if (offline || searchInput === q) return;
    const timer = window.setTimeout(() => {
      const next = new URLSearchParams(searchParams);
      if (!searchInput.trim()) next.delete("q");
      else next.set("q", searchInput);
      setSearchParams(next, { replace: true });
    }, 95);
    return () => window.clearTimeout(timer);
  }, [offline, searchInput, q, searchParams, setSearchParams]);

  const queryParams = useMemo(() => {
    const p: Record<string, unknown> = { limit: 60, sort, order };
    if (q.trim()) p.q = q.trim();
    if (categoryId) p.category_id = categoryId;
    if (storageLocationId) p.storage_location_id = storageLocationId;
    if (tagId) p.tag_id = tagId;
    if (inStockParam === "true") p.in_stock = true;
    else if (inStockParam === "false") p.in_stock = false;
    if (ratingMin) p.rating_min = ratingMin;
    return p;
  }, [q, categoryId, storageLocationId, tagId, inStockParam, ratingMin, sort, order]);

  const productsQuery = useInfiniteQuery({
    queryKey: ["products", "infinite", queryParams],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      api.listProducts(pageParam ? { ...queryParams, cursor: pageParam } : queryParams),
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });

  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: () => api.listCategories(),
  });

  const locationsQuery = useQuery({
    queryKey: ["storage-locations"],
    queryFn: () => api.listStorageLocations(),
  });

  const tagsQuery = useQuery({
    queryKey: ["tags"],
    queryFn: () => api.listTags(),
  });

  const bulkMutation = useMutation({
    mutationFn: () =>
      api.bulkUpdateProducts({
        product_ids: selectedIds,
        category_id: bulkCategoryId || null,
        add_tag_names: bulkTags
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
      }),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["products"] });
      qc.invalidateQueries({ queryKey: ["tags"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      setSelectedIds([]);
      setBulkCategoryId("");
      setBulkTags("");
      toast.success(`${res.updated}개 제품을 일괄 수정했습니다`);
    },
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.detail : "일괄 수정 실패");
    },
  });

  const items = useMemo(
    () => productsQuery.data?.pages.flatMap((page) => page.items) ?? [],
    [productsQuery.data],
  );

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const exportCsv = useMutation({
    mutationFn: async () => {
      const { limit: _limit, ...filters } = queryParams;
      return api.exportCellar(filters);
    },
    onSuccess: ({ blob, rows }) => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "sooljang-cellar.csv";
      a.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast.success(`필터에 맞는 전체 ${rows}종을 CSV로 내보냈습니다`);
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.detail : "셀러 전체 내보내기 실패"),
  });

  if (offline) {
    const saved = cachedProducts(qc);
    const found = searchSaved(saved, searchInput);
    return (
      <div className="space-y-4">
        <h1 className="font-display text-2xl font-bold">내 셀러</h1>
        <p className="text-sm text-[var(--ink-muted)]">
          이 기기에 저장된 {saved.length}종 중 {found.length}종 표시 · 필터와 전체 내보내기는
          온라인에서 사용할 수 있습니다.
        </p>
        <Input
          aria-label="저장한 제품 검색"
          type="search"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder="저장한 제품명, 별칭, 초성 검색"
        />
        {found.length > 0 ? (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {found.map((item) => (
              <ProductGridCard key={item.id} product={item} />
            ))}
          </div>
        ) : (
          <EmptyState
            title={
              saved.length
                ? "저장한 목록에서 일치하는 제품이 없습니다"
                : "이 기기에 저장한 제품이 없습니다"
            }
            description="연결이 복구되면 전체 셀러에서 검색할 수 있습니다."
          />
        )}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold">내 셀러</h1>
          <p className="text-xs text-[var(--ink-muted)]">
            {items.length}종 표시{productsQuery.hasNextPage ? " · 더 불러올 수 있습니다" : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" onClick={quickActions.openBarcodeScan}>
            <ScanBarcode className="h-4 w-4" />
            매장 스캔
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => exportCsv.mutate()}
            loading={exportCsv.isPending}
            disabled={items.length === 0 || searchInput.trim() !== q.trim()}
          >
            <Download className="h-4 w-4" />
            전체 CSV
          </Button>
          <Button variant="primary" size="sm" onClick={quickActions.openQuickIntake}>
            <Plus className="h-4 w-4" />술 등록
          </Button>
        </div>
      </div>

      {/* Search + View Toggle + Sort Bar */}
      <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[var(--ink-muted)]" />
          <Input
            type="search"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="이름, 영문명, 초성(ㄱㄹㅇㄹㅋ) 검색..."
            className="pl-9"
          />
        </div>
        <div className="flex items-center gap-2">
          <SelectField
            aria-label="정렬 기준"
            value={`${sort}:${order}`}
            onChange={(e) => {
              const [s, o] = e.target.value.split(":");
              const next = new URLSearchParams(searchParams);
              next.set("sort", s || "updated_at");
              next.set("order", o || "desc");
              setSearchParams(next, { replace: true });
            }}
            className="w-44"
          >
            <option value="updated_at:desc">최근 수정순</option>
            <option value="personal_rating:desc">평점 높은순</option>
            <option value="avg_paid_price:desc">실구매가 높은순</option>
            <option value="avg_paid_price:asc">실구매가 낮은순</option>
            <option value="price_per_100ml:asc">100ml당 저렴한순</option>
            <option value="in_stock_count:desc">보유 병수 많은순</option>
            <option value="name:asc">이름 가나다순</option>
          </SelectField>
          <Button
            variant={showFilters ? "primary" : "secondary"}
            size="md"
            onClick={() => setShowFilters((v) => !v)}
          >
            <SlidersHorizontal className="h-4 w-4" />
            필터
          </Button>
          <div className="flex rounded-xl border border-[var(--border-strong)] bg-[var(--surface)] p-0.5">
            <button
              type="button"
              onClick={() => setViewMode("grid")}
              aria-label="갤러리 카드 보기"
              className={`rounded-lg p-2 ${
                viewMode === "grid"
                  ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "text-[var(--ink-muted)]"
              }`}
            >
              <LayoutGrid className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => setViewMode("table")}
              aria-label="테이블 보기"
              className={`rounded-lg p-2 ${
                viewMode === "table"
                  ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "text-[var(--ink-muted)]"
              }`}
            >
              <List className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>

      {/* Cabinet / Storage Location Quick Chips */}
      {(locationsQuery.data?.length ?? 0) > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--ink-muted)]">
            <MapPin className="h-3.5 w-3.5" />
            보관장
          </span>
          <button
            type="button"
            onClick={() => setParam("storage_location_id", "")}
            className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
              !storageLocationId
                ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                : "border-[var(--border)] bg-[var(--surface)] text-[var(--ink-muted)] hover:text-[var(--ink)]"
            }`}
          >
            전체
          </button>
          {locationsQuery.data?.map((loc) => (
            <button
              key={loc.id}
              type="button"
              onClick={() =>
                setParam("storage_location_id", storageLocationId === loc.id ? "" : loc.id)
              }
              className={`tabular-nums rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
                storageLocationId === loc.id
                  ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "border-[var(--border)] bg-[var(--surface)] text-[var(--ink-muted)] hover:text-[var(--ink)]"
              }`}
            >
              {loc.name} · {loc.in_stock_count}병
            </button>
          ))}
        </div>
      )}

      {/* Expandable Filter Panel */}
      {showFilters && (
        <Card className="grid grid-cols-2 gap-3 p-4 sm:grid-cols-5">
          <div>
            <label htmlFor="flt-cat" className="mb-1 block text-xs text-[var(--ink-muted)]">
              주종
            </label>
            <SelectField
              id="flt-cat"
              value={categoryId}
              onChange={(e) => setParam("category_id", e.target.value)}
            >
              <option value="">전체 주종</option>
              {categoriesQuery.data?.items.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.path.join(" › ")}
                </option>
              ))}
            </SelectField>
          </div>
          <div>
            <label htmlFor="flt-loc" className="mb-1 block text-xs text-[var(--ink-muted)]">
              보관 위치
            </label>
            <SelectField
              id="flt-loc"
              value={storageLocationId}
              onChange={(e) => setParam("storage_location_id", e.target.value)}
            >
              <option value="">전체 위치</option>
              {locationsQuery.data?.map((loc) => (
                <option key={loc.id} value={loc.id}>
                  {loc.name} ({loc.in_stock_count})
                </option>
              ))}
            </SelectField>
          </div>
          <div>
            <label htmlFor="flt-tag" className="mb-1 block text-xs text-[var(--ink-muted)]">
              태그
            </label>
            <SelectField
              id="flt-tag"
              value={tagId}
              onChange={(e) => setParam("tag_id", e.target.value)}
            >
              <option value="">전체 태그</option>
              {tagsQuery.data?.map((t) => (
                <option key={t.id} value={t.id}>
                  #{t.name}
                </option>
              ))}
            </SelectField>
          </div>
          <div>
            <label htmlFor="flt-stock" className="mb-1 block text-xs text-[var(--ink-muted)]">
              보유 여부
            </label>
            <SelectField
              id="flt-stock"
              value={inStockParam}
              onChange={(e) => setParam("in_stock", e.target.value)}
            >
              <option value="">전체</option>
              <option value="true">보유 중만</option>
              <option value="false">소진/미보유만</option>
            </SelectField>
          </div>
          <div>
            <label htmlFor="flt-rating" className="mb-1 block text-xs text-[var(--ink-muted)]">
              최소 평점 (10점)
            </label>
            <SelectField
              id="flt-rating"
              value={ratingMin}
              onChange={(e) => setParam("rating_min", e.target.value)}
            >
              <option value="">제한 없음</option>
              {[9, 8, 7, 6, 5].map((r) => (
                <option key={r} value={String(r)}>
                  {r}점 이상
                </option>
              ))}
            </SelectField>
          </div>
        </Card>
      )}

      {/* Bulk Action Bar */}
      {selectedIds.length > 0 && (
        <Card className="flex flex-wrap items-center gap-3 border-[var(--accent)]/50 bg-[var(--accent-soft)] p-3">
          <span className="flex items-center gap-1.5 text-xs font-semibold text-[var(--accent)]">
            <CheckSquare className="h-4 w-4" />
            {selectedIds.length}개 선택됨
          </span>
          <SelectField
            aria-label="일괄 주종 변경"
            value={bulkCategoryId}
            onChange={(e) => setBulkCategoryId(e.target.value)}
            className="h-8 w-40 text-xs"
          >
            <option value="">주종 유지</option>
            {categoriesQuery.data?.items.map((c) => (
              <option key={c.id} value={c.id}>
                {c.path.join(" › ")}
              </option>
            ))}
          </SelectField>
          <Input
            value={bulkTags}
            onChange={(e) => setBulkTags(e.target.value)}
            placeholder="추가할 태그 (쉼표)"
            className="h-8 w-44 text-xs"
          />
          <Button
            size="sm"
            variant="primary"
            loading={bulkMutation.isPending}
            onClick={() => bulkMutation.mutate()}
          >
            일괄 적용
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setSelectedIds([])}>
            선택 해제
          </Button>
        </Card>
      )}

      {/* Product List / Grid */}
      {productsQuery.isError ? (
        <QueryErrorState
          title="셀러 목록을 불러오지 못했습니다"
          error={productsQuery.error}
          onRetry={() => void productsQuery.refetch()}
        />
      ) : productsQuery.isLoading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2, 3, 4, 5].map((k) => (
            <Skeleton key={k} className="h-64" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <EmptyState
          icon={<Wine className="h-8 w-8" />}
          title="조건에 맞는 술이 없습니다"
          description="검색어나 필터를 완화하거나 새 술을 등록해 보세요."
          action={
            <Button variant="primary" size="sm" onClick={quickActions.openQuickIntake}>
              새 술 등록하기
            </Button>
          }
        />
      ) : viewMode === "grid" ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((product) => (
            <ProductGridCard
              key={product.id}
              product={product}
              selected={selectedIds.includes(product.id)}
              onToggleSelect={() => toggleSelect(product.id)}
            />
          ))}
        </div>
      ) : (
        <div className="surface-card overflow-x-auto rounded-2xl">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-[var(--border)] text-xs text-[var(--ink-muted)]">
              <tr>
                <th className="w-9 px-3 py-3" />
                <th className="px-3 py-3">제품명</th>
                <th className="px-3 py-3">주종</th>
                <th className="px-3 py-3 text-right">도수</th>
                <th className="px-3 py-3 text-right">보유</th>
                <th className="px-3 py-3 text-right">실평단가</th>
                <th className="px-3 py-3 text-right">100ml당</th>
                <th className="px-3 py-3 text-right">평점</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {items.map((p) => (
                <tr key={p.id} className="hover:bg-[var(--surface-raised)]/50">
                  <td className="px-3 py-2.5">
                    <input
                      type="checkbox"
                      aria-label={`${p.name} 선택`}
                      checked={selectedIds.includes(p.id)}
                      onChange={() => toggleSelect(p.id)}
                      className="accent-[var(--accent)]"
                    />
                  </td>
                  <td className="px-3 py-2.5 font-medium">
                    <Link to={`/cellar/${p.id}`} className="hover:text-[var(--accent)]">
                      {p.name}
                    </Link>
                  </td>
                  <td className="px-3 py-2.5 text-xs text-[var(--ink-muted)]">
                    {formatCategoryPath(p.category_path)}
                  </td>
                  <td className="tabular-nums px-3 py-2.5 text-right text-xs">
                    {formatAbv(p.abv)}
                  </td>
                  <td className="tabular-nums px-3 py-2.5 text-right text-xs">
                    {p.metrics?.in_stock_count ?? 0}병
                  </td>
                  <td className="tabular-nums px-3 py-2.5 text-right text-xs">
                    {formatMoney(p.metrics?.avg_paid_price, { short: true })}
                  </td>
                  <td className="tabular-nums px-3 py-2.5 text-right text-xs">
                    {formatMoney(p.metrics?.price_per_100ml, { short: true })}
                  </td>
                  <td className="tabular-nums px-3 py-2.5 text-right text-xs font-semibold text-[var(--accent)]">
                    {formatRating(p.effective_rating)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {productsQuery.hasNextPage && (
        <div className="flex justify-center pt-2">
          <Button
            variant="secondary"
            loading={productsQuery.isFetchingNextPage}
            onClick={() => void productsQuery.fetchNextPage()}
          >
            더 보기
          </Button>
        </div>
      )}
    </div>
  );
}

function ProductGridCard({
  product,
  selected,
  onToggleSelect,
}: {
  product: ProductItem;
  selected?: boolean;
  onToggleSelect?: () => void;
}) {
  return (
    <Card className="group relative flex flex-col gap-3 p-3.5 transition-colors hover:border-[var(--accent)]/60">
      <div className="relative">
        <Link to={`/cellar/${product.id}`} aria-label={`${product.name} 상세`} className="block">
          <BottleVisual
            attachmentId={product.cover_attachment_id}
            categoryPath={product.category_path}
            alt={product.name}
          />
        </Link>
        {onToggleSelect && (
          <input
            type="checkbox"
            aria-label={`${product.name} 선택`}
            checked={selected}
            onChange={onToggleSelect}
            className="absolute top-2.5 left-2.5 h-4 w-4 rounded accent-[var(--accent)]"
          />
        )}
        {product.effective_rating && (
          <span className="tabular-nums absolute top-2.5 right-2.5 rounded-full bg-black/70 px-2.5 py-0.5 text-xs font-bold text-[#f2ece1] backdrop-blur-sm">
            ★ {product.effective_rating}
          </span>
        )}
      </div>

      <div className="flex-1 space-y-1">
        <Link
          to={`/cellar/${product.id}`}
          className="font-display line-clamp-1 text-base font-bold hover:text-[var(--accent)]"
        >
          {product.name}
        </Link>
        <p className="line-clamp-1 text-xs text-[var(--ink-muted)]">
          {formatCategoryPath(product.category_path)}
          {product.abv ? ` · ${formatAbv(product.abv)}` : ""}
          {product.vintage ? ` · ${product.vintage}` : ""}
        </p>
        {(product.tags?.length ?? 0) > 0 && (
          <div className="flex flex-wrap gap-1 pt-0.5">
            {(product.tags ?? []).slice(0, 3).map((tag) => (
              <Badge key={tag.id} tone="default">
                #{tag.name}
              </Badge>
            ))}
          </div>
        )}
      </div>

      <div className="flex items-center justify-between border-t border-[var(--border)] pt-2.5 text-xs">
        <div className="tabular-nums">
          <span className="text-[var(--ink-muted)]">실평단가 </span>
          <strong className="text-[var(--ink)]">
            {formatMoney(product.metrics?.avg_paid_price, { short: true })}
          </strong>
        </div>
        <Badge tone={(product.metrics?.in_stock_count ?? 0) > 0 ? "success" : "default"}>
          {(product.metrics?.in_stock_count ?? 0) > 0
            ? `보유 ${product.metrics?.in_stock_count ?? 0}병`
            : "소진"}
        </Badge>
      </div>
    </Card>
  );
}
