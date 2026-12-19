import * as Tabs from "@radix-ui/react-tabs";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Camera, Edit3, GlassWater, Plus, Sparkles, Star, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  ApiError,
  api,
  attachmentUrl,
  type BottleItem,
  type HistoryKind,
  type ProductLookupResult,
  type PurchaseItem,
  type TastingItem,
} from "@/api/client";
import { EditTastingModal } from "@/components/drawers/EditTastingModal";
import { HistoryModal } from "@/components/drawers/HistoryModal";
import { EditProductModal, SkuModal } from "@/components/drawers/ProductEditors";
import { PurchaseDrawer } from "@/components/drawers/PurchaseDrawer";
import { MarketEvidence, productLookupQuery } from "@/components/MarketEvidence";
import { PurchaseBasisCard, usePurchaseBasis } from "@/components/PurchaseBasisCard";
import { ConfirmDialog } from "@/components/ui/ModalDrawer";
import {
  Badge,
  BottleVisual,
  Button,
  Card,
  EmptyState,
  QueryErrorState,
  SelectField,
  Skeleton,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import {
  formatAbv,
  formatBottleStatus,
  formatCategoryPath,
  formatMoney,
  formatPercent,
  formatRating,
  formatVolume,
  todayLocal,
} from "@/format";
import { useOffline } from "@/lib/connectivity";
import { cachedProducts } from "@/lib/savedCellar";
import { PriceTrend, ReceiptModal } from "./PurchaseHistory";
import { RecommendationCard } from "./RecommendationCard";
import { RemainingControl } from "./RemainingControl";

function daysSinceIso(isoDate: string | null | undefined): number | null {
  if (!isoDate) return null;
  const diff = (Date.parse(todayLocal()) - Date.parse(isoDate)) / 86400000;
  return Number.isInteger(diff) && diff >= 0 ? diff : null;
}

interface DetailProps {
  onPourBottle: (bottleId: string) => void;
  onPourBarProduct: (productId: string) => void;
}

export function ProductDetailPage(props: DetailProps) {
  const { productId } = useParams();
  const [params] = useSearchParams();
  return (
    <Detail key={`${productId}?${params.toString()}`} {...props} productId={productId ?? ""} />
  );
}

function Detail({
  onPourBottle,
  onPourBarProduct,
  productId,
}: DetailProps & { productId: string }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get("tab");
  const initialTab = tabParam === "tastings" || tabParam === "purchases" ? tabParam : "overview";
  const navigate = useNavigate();
  const offline = useOffline();
  const qc = useQueryClient();
  const toast = useToast();
  const [editOpen, setEditOpen] = useState(searchParams.get("edit") === "category");
  const [skuId, setSkuId] = useState<string | null>(
    searchParams.get("edit") === "sku" ? (searchParams.get("sku_id") ?? "") : null,
  );
  const [purchaseId, setPurchaseId] = useState<string | null>(searchParams.get("purchase_id"));
  const [receipt, setReceipt] = useState<PurchaseItem | null>(null);
  function closeEditor() {
    setEditOpen(false);
    setSkuId(null);
    setPurchaseId(null);
    if (searchParams.has("edit") || searchParams.has("purchase_id")) {
      const next = new URLSearchParams(searchParams);
      next.delete("edit");
      next.delete("purchase_id");
      next.delete("sku_id");
      setSearchParams(next, { replace: true });
    }
  }
  const [history, setHistory] = useState<{ kind: HistoryKind; id: string } | null>(null);
  const [deleteVersion, setDeleteVersion] = useState<string | null>(null);
  const [priceSkuId, setPriceSkuId] = useState("");
  const [lookup, setLookup] = useState<{
    query: string;
    sku: string;
    volume: number | null;
    result: ProductLookupResult;
  } | null>(null);
  const [editingTasting, setEditingTasting] = useState<TastingItem | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<{
    kind: "attachment" | "tasting" | "purchase";
    id: string;
    title: string;
    description: string;
    version?: string;
  } | null>(null);
  const productQuery = useQuery({
    queryKey: ["products", productId],
    queryFn: () => api.getProduct(productId),
    enabled: Boolean(productId),
  });

  const priceSku =
    productQuery.data?.skus?.find((s) => s.id === priceSkuId) ?? productQuery.data?.skus?.[0];
  const basis = usePurchaseBasis(priceSku ? productId : undefined);
  const lookupQuery = productQuery.data
    ? productLookupQuery(
        productQuery.data.name,
        productQuery.data.vintage,
        productQuery.data.age_years,
      )
    : "";
  const aiInfo =
    lookup?.query === lookupQuery &&
    lookup.sku === (priceSku?.id ?? "") &&
    lookup.volume === (priceSku?.volume_ml ?? null)
      ? lookup.result
      : null;
  const bottlesQuery = useInfiniteQuery({
    queryKey: ["bottles", "product-pages", productId],
    queryFn: ({ pageParam }) =>
      api.listBottles({ product_id: productId, limit: 100, offset: pageParam }),
    initialPageParam: 0,
    getNextPageParam: (rows, _pages, last) =>
      rows.length === 100 ? last + rows.length : undefined,
    enabled: Boolean(productId),
  });
  const purchasesQuery = useInfiniteQuery({
    queryKey: ["purchases", "product-pages", productId],
    queryFn: ({ pageParam }) =>
      api.listPurchases({ product_id: productId, limit: 100, offset: pageParam }),
    initialPageParam: 0,
    getNextPageParam: (rows, _pages, last) =>
      rows.length === 100 ? last + rows.length : undefined,
    enabled: Boolean(productId),
  });
  const tastingsQuery = useInfiniteQuery({
    queryKey: ["tastings", "product-pages", productId],
    queryFn: ({ pageParam }) =>
      api.listTastings({ product_id: productId, limit: 50, cursor: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.next_cursor ?? undefined,
    enabled: Boolean(productId),
  });
  const pageBottles = bottlesQuery.data?.pages.flat() ?? [];
  const bottleId = searchParams.get("bottle_id");
  const selectedBottle = pageBottles.find((b) => b.id === bottleId);
  const linkedBottle = useQuery({
    queryKey: ["bottles", "single", bottleId],
    queryFn: () => api.getBottle(bottleId ?? ""),
    enabled: Boolean(bottleId) && !selectedBottle && !bottlesQuery.isPending,
  });
  const targetBottle =
    selectedBottle ??
    (productQuery.data?.skus?.some((s) => s.id === linkedBottle.data?.sku_id)
      ? linkedBottle.data
      : undefined);
  const bottles = targetBottle
    ? [targetBottle, ...pageBottles.filter((b) => b.id !== targetBottle.id)]
    : pageBottles;
  const focusBottle = productQuery.isSuccess ? targetBottle?.id : undefined;
  useEffect(() => {
    if (focusBottle) {
      const slider = document.getElementById(`bottle-remaining-${focusBottle}`);
      (slider ?? document.getElementById("selected-bottle"))?.focus();
    }
  }, [focusBottle]);
  const purchases = purchasesQuery.data?.pages.flat() ?? [];
  const tastings = tastingsQuery.data?.pages.flatMap((p) => p.items) ?? [];
  const selectedPurchase = purchases.find((p) => p.id === purchaseId);
  const linkedPurchase = useQuery({
    queryKey: ["purchases", "single", purchaseId],
    queryFn: () => api.getPurchase(purchaseId ?? ""),
    enabled: Boolean(purchaseId) && !selectedPurchase && !purchasesQuery.isPending,
  });
  const editingPurchase = selectedPurchase ?? linkedPurchase.data;
  const attachmentsQuery = useQuery({
    queryKey: ["attachments", "product", productId],
    queryFn: () => api.listAttachments({ product_id: productId }),
    enabled: Boolean(productId),
  });

  const locationsQuery = useQuery({
    queryKey: ["storage-locations"],
    queryFn: () => api.listStorageLocations(),
  });

  const similarQuery = useQuery({
    queryKey: ["products", productId, "similar"],
    queryFn: () => api.similarProducts(productId, 4),
    enabled: Boolean(productId),
  });

  const refreshBottles = () =>
    Promise.all(
      ["bottles", "products", "stats", "storage-locations", "quality", "history"].map((key) =>
        qc.invalidateQueries({ queryKey: [key] }),
      ),
    );
  const invalidateAll = () => {
    for (const key of [
      "products",
      "bottles",
      "purchases",
      "tastings",
      "attachments",
      "stats",
      "storage-locations",
      "quality",
      "categories",
      "tags",
      "vendors",
      "history",
    ]) {
      void qc.invalidateQueries({ queryKey: [key] });
    }
  };
  function recordError(err: unknown, fallback: string) {
    if (err instanceof ApiError && err.status === 409) {
      setConfirmDelete(null);
      setDeleteVersion(null);
      invalidateAll();
    }
    toast.error(err instanceof ApiError ? err.detail : fallback);
  }
  const uploadPhotoMutation = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("kind", "label");
      fd.append("product_id", productId);
      fd.append("set_as_cover", "true");
      return api.uploadAttachment(fd);
    },
    onSuccess: () => {
      invalidateAll();
      toast.success("사진을 업로드하고 대표 사진으로 설정했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "사진 업로드 실패"),
  });

  const setCoverMutation = useMutation({
    mutationFn: (attachmentId: string) =>
      api.setProductCover(productId, attachmentId, productQuery.data?.updated_at),
    onSuccess: () => {
      invalidateAll();
      toast.success("대표 사진을 변경했습니다");
    },
    onError: (err) => recordError(err, "대표 사진 변경 실패"),
  });

  const deleteAttachmentMutation = useMutation({
    mutationFn: (id: string) => api.deleteAttachment(id),
    onSuccess: () => {
      invalidateAll();
      setConfirmDelete(null);
      toast.success("사진을 삭제했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "사진 삭제 실패"),
  });

  const bottleActionMutation = useMutation({
    mutationFn: async ({
      bottle,
      action,
      locationId,
    }: {
      bottle: BottleItem;
      action: "open" | "finish" | "reopen" | "gift" | "sell" | "move";
      locationId?: string | null;
    }) => {
      const if_unmodified_since = bottle.updated_at;
      if (action === "open")
        return api.openBottle(bottle.id, { opened_on: todayLocal(), if_unmodified_since });
      if (action === "finish")
        return api.finishBottle(bottle.id, { finished_on: todayLocal(), if_unmodified_since });
      if (action === "reopen") return api.reopenBottle(bottle.id, if_unmodified_since);
      if (action === "gift")
        return api.giftBottle(bottle.id, { on: todayLocal(), if_unmodified_since });
      if (action === "sell")
        return api.sellBottle(bottle.id, { on: todayLocal(), if_unmodified_since });
      return api.moveBottleLocation(bottle.id, locationId ?? null, if_unmodified_since);
    },
    onSuccess: () => {
      invalidateAll();
      toast.success("병 상태를 업데이트했습니다");
    },
    onError: (err) => recordError(err, "상태 변경 실패"),
  });

  const deleteTastingMutation = useMutation({
    mutationFn: ({ id, version }: { id: string; version?: string }) =>
      version ? api.deleteTasting(id, version) : api.deleteTasting(id),
    onSuccess: () => {
      invalidateAll();
      setConfirmDelete(null);
      toast.success("시음 기록을 삭제했습니다 (30일간 휴지통에서 복구 가능)");
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 409) {
        setConfirmDelete(null);
        void qc.invalidateQueries({ queryKey: ["tastings"] });
      }
      toast.error(err instanceof ApiError ? err.detail : "시음 삭제 실패");
    },
  });

  const deletePurchaseMutation = useMutation({
    mutationFn: ({ id, version }: { id: string; version?: string }) =>
      api.deletePurchase(id, version),
    onSuccess: () => {
      invalidateAll();
      setConfirmDelete(null);
      toast.success("구매 기록을 삭제했습니다");
    },
    onError: (err) => recordError(err, "구매 삭제 실패"),
  });

  const deleteProductMutation = useMutation({
    mutationFn: (version: string) => api.deleteProduct(productId, version),
    onSuccess: () => {
      invalidateAll();
      toast.success("제품을 삭제했습니다");
      navigate("/cellar");
    },
    onError: (err) => recordError(err, "삭제 실패"),
  });

  const findAvailable = useMutation({
    mutationFn: () => api.listBottles({ product_id: productId, in_stock: true, limit: 1 }),
    onError: (err) =>
      toast.error(err instanceof ApiError ? err.detail : "시음 가능한 병을 확인하지 못했습니다."),
  });
  function startTasting() {
    const available =
      bottles.find((b) => b.status === "open") ?? bottles.find((b) => b.status === "unopened");
    if (available) return onPourBottle(available.id);
    if (!bottlesQuery.hasNextPage && bottlesQuery.isSuccess) return onPourBarProduct(productId);
    // 일부 페이지만 받았거나 목록 조회가 실패했다면 보유 병 여부를 별도로 확인한다.
    findAvailable.mutate(undefined, {
      onSuccess: ([first]) => (first ? onPourBottle(first.id) : onPourBarProduct(productId)),
    });
  }

  const aiLookupMutation = useMutation({
    mutationFn: ({ query, volume }: { query: string; sku: string; volume: number | null }) =>
      api.aiLookupProduct({ query, volume_ml: volume, use_web_search: true }),
    onSuccess: (result, input) => setLookup({ ...input, result }),
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "AI 조회 실패"),
  });

  if (productQuery.isError) {
    if (productQuery.error instanceof ApiError && productQuery.error.status === 404) {
      return (
        <EmptyState
          title="제품을 찾을 수 없습니다"
          action={
            <Link to="/cellar">
              <Button variant="secondary">셀러로 돌아가기</Button>
            </Link>
          }
        />
      );
    }
    return (
      <QueryErrorState
        title="제품 정보를 불러오지 못했습니다"
        error={productQuery.error}
        onRetry={() => void productQuery.refetch()}
      />
    );
  }

  if (productQuery.isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-56" />
        <Skeleton className="h-80" />
      </div>
    );
  }

  const product = productQuery.data;
  function openCorrection() {
    if (!history) return;
    if (history.kind === "purchases") setPurchaseId(history.id);
    else if (history.kind === "tastings")
      setEditingTasting(tastings.find((t) => t.id === history.id) ?? null);
    else
      requestAnimationFrame(() =>
        document.getElementById(`bottle-remaining-${history.id}`)?.focus(),
      );
  }
  if (!product && offline) {
    const summary = cachedProducts(qc).find((item) => item.id === productId);
    return (
      <div className="space-y-4">
        <Link
          to="/cellar"
          className="inline-flex min-h-11 items-center gap-1.5 text-xs font-medium"
        >
          <ArrowLeft className="h-4 w-4" />내 셀러로 돌아가기
        </Link>
        {summary && (
          <Card className="space-y-2">
            <h1 className="font-display text-2xl font-bold">{summary.name}</h1>
            <p>
              {formatCategoryPath(summary.category_path)} · {formatAbv(summary.abv)}
            </p>
            <p>
              보유 {summary.metrics?.in_stock_count ?? 0}병 · 실평단가{" "}
              {formatMoney(summary.metrics?.avg_paid_price)}
            </p>
            {summary.note && <p className="whitespace-pre-wrap break-words">{summary.note}</p>}
          </Card>
        )}
        <p className="text-sm text-[var(--ink-muted)]">
          상세 이력이 이 기기에 저장되지 않았습니다. 연결 후 확인할 수 있습니다.
        </p>
      </div>
    );
  }
  if (!product) {
    return (
      <EmptyState
        title="제품을 찾을 수 없습니다"
        action={
          <Link to="/cellar">
            <Button variant="secondary">셀러로 돌아가기</Button>
          </Link>
        }
      />
    );
  }

  return (
    <div className="space-y-6">
      <Link
        to="/cellar"
        className="inline-flex min-h-11 items-center gap-1.5 text-xs text-[var(--ink-muted)] hover:text-[var(--ink)]"
      >
        <ArrowLeft className="h-3.5 w-3.5" />내 셀러로 돌아가기
      </Link>

      {/* Photo Hero + Core Specs + Primary Actions */}
      <Card className="grid grid-cols-1 gap-5 p-5 sm:grid-cols-[220px_1fr]">
        <div className="space-y-2">
          <BottleVisual
            attachmentId={product.cover_attachment_id}
            categoryPath={product.category_path}
            alt={product.name}
            size="lg"
          />
          <label className="flex min-h-11 cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-[var(--border-strong)] bg-[var(--surface-raised)] py-2 text-xs font-medium hover:border-[var(--accent)]">
            <Camera className="h-3.5 w-3.5 text-[var(--accent)]" />
            {uploadPhotoMutation.isPending ? "업로드 중..." : "사진 추가"}
            <input
              type="file"
              accept="image/*"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) uploadPhotoMutation.mutate(file);
              }}
            />
          </label>
        </div>

        <div className="flex flex-col justify-between gap-4">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="accent">{formatCategoryPath(product.category_path)}</Badge>
              {product.country && <Badge>{product.country}</Badge>}
              {product.abv && <Badge>{formatAbv(product.abv)}</Badge>}
              {product.vintage && <Badge>{product.vintage} 빈티지</Badge>}
              {product.age_years && <Badge>{Number(product.age_years)}년 숙성</Badge>}
            </div>

            <h1 className="font-display text-2xl font-bold sm:text-3xl">{product.name}</h1>
            {product.name_en && (
              <p className="text-sm text-[var(--ink-muted)]">{product.name_en}</p>
            )}
            {product.producer_name && (
              <p className="text-xs text-[var(--ink-muted)]">생산자: {product.producer_name}</p>
            )}

            <div className="grid grid-cols-2 gap-2.5 pt-2 sm:grid-cols-4">
              <div className="rounded-xl bg-[var(--surface-raised)] p-3">
                <p className="text-[11px] text-[var(--ink-muted)]">대표 평점</p>
                <p className="tabular-nums text-base font-bold text-[var(--accent)]">
                  {formatRating(product.effective_rating)}
                </p>
                <p className="text-[10px] text-[var(--ink-muted)]">
                  {product.personal_rating != null
                    ? "내 총평"
                    : product.avg_tasting_rating != null
                      ? "시음 평점 평균"
                      : "미평가"}
                </p>
              </div>
              <div className="rounded-xl bg-[var(--surface-raised)] p-3">
                <p className="text-[11px] text-[var(--ink-muted)]">보유 / 총 구매</p>
                <p className="tabular-nums text-base font-bold">
                  {product.metrics?.in_stock_count ?? 0} / {product.metrics?.purchased_count ?? 0}병
                </p>
                <p className="text-[10px] text-[var(--ink-muted)]">
                  개봉 {product.metrics?.opened_count ?? 0} · 소진{" "}
                  {product.metrics?.consumed_count ?? 0}
                </p>
              </div>
              <div className="rounded-xl bg-[var(--surface-raised)] p-3">
                <p className="text-[11px] text-[var(--ink-muted)]">
                  실평단가{(product.skus?.length ?? 0) > 1 ? " · 전체 규격" : ""}
                </p>
                <p className="tabular-nums text-base font-bold">
                  {formatMoney(product.metrics?.avg_paid_price, { short: true })}
                </p>
                <p className="text-[10px] text-[var(--ink-muted)]">
                  할인율 {formatPercent(product.metrics?.discount_rate)}
                </p>
              </div>
              <div className="rounded-xl bg-[var(--surface-raised)] p-3">
                <p className="text-[11px] text-[var(--ink-muted)]">100ml당 (실구매)</p>
                <p className="tabular-nums text-base font-bold">
                  {formatMoney(product.metrics?.price_per_100ml, { short: true })}
                </p>
                <p className="text-[10px] text-[var(--ink-muted)]">
                  정가 {formatMoney(product.metrics?.price_per_100ml_list, { short: true })}
                </p>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <Button
              variant="primary"
              size="sm"
              loading={findAvailable.isPending || bottlesQuery.isLoading}
              onClick={startTasting}
            >
              <GlassWater className="h-4 w-4" />한 잔 기록
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setPurchaseId("")}>
              <Plus className="h-4 w-4" />
              구매 추가
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setEditOpen(true)}>
              <Edit3 className="h-4 w-4" />
              정보 편집
            </Button>
            <Button
              variant="secondary"
              size="sm"
              loading={aiLookupMutation.isPending}
              onClick={() =>
                aiLookupMutation.mutate({
                  query: lookupQuery,
                  sku: priceSku?.id ?? "",
                  volume: priceSku?.volume_ml ?? null,
                })
              }
            >
              <Sparkles className="h-4 w-4 text-[var(--accent)]" />
              AI 시세·정보
            </Button>
            <Button variant="danger" size="sm" onClick={() => setDeleteVersion(product.updated_at)}>
              <Trash2 className="h-4 w-4" />
              삭제
            </Button>
          </div>
        </div>
      </Card>

      {priceSku && (
        <div className="space-y-2">
          {(product.skus?.length ?? 0) > 1 && (
            <label
              htmlFor="price-sku"
              className="flex flex-wrap items-center gap-2 text-xs font-medium"
            >
              비교 규격
              <SelectField
                id="price-sku"
                className="w-36"
                value={priceSku.id}
                onChange={(e) => {
                  setPriceSkuId(e.target.value);
                  setLookup(null);
                }}
              >
                {product.skus?.map((s) => (
                  <option key={s.id} value={s.id}>
                    {formatVolume(s.volume_ml)}
                  </option>
                ))}
              </SelectField>
            </label>
          )}
          <PurchaseBasisCard query={basis} skuId={priceSku.id} volume={priceSku.volume_ml} />
        </div>
      )}

      {/* AI Lookup Card (if requested) */}
      {aiInfo && (
        <Card className="space-y-2 border-[var(--accent)]/40 bg-[var(--accent-soft)] p-4">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-base font-bold text-[var(--accent)]">
              AI 제품 · 시세 요약 ({aiInfo.provider})
            </h2>
            <button
              type="button"
              onClick={() => setLookup(null)}
              className="min-h-11 min-w-11 text-xs text-[var(--ink-muted)] hover:text-[var(--ink)]"
            >
              닫기
            </button>
          </div>
          <MarketEvidence info={aiInfo} volumeMl={priceSku?.volume_ml} />
          {aiInfo.tasting_notes && (
            <p className="text-xs text-[var(--ink-muted)]">테이스팅 {aiInfo.tasting_notes}</p>
          )}
        </Card>
      )}

      {/* 3-Tab Content (Radix Tabs) */}
      <Tabs.Root key={product.id} defaultValue={initialTab} className="space-y-4">
        <Tabs.List className="flex flex-wrap gap-1 border-b border-[var(--border)]">
          {[
            {
              value: "overview",
              label: `개요 · 병 (${bottles.length}${bottlesQuery.hasNextPage ? "+" : ""})`,
            },
            {
              value: "tastings",
              label: `시음 기록 (${tastings.length}${tastingsQuery.hasNextPage ? "+" : ""})`,
            },
            {
              value: "purchases",
              label: `구매 이력 (${purchases.length}${purchasesQuery.hasNextPage ? "+" : ""})`,
            },
          ].map((tab) => (
            <Tabs.Trigger
              key={tab.value}
              value={tab.value}
              className="min-h-11 border-b-2 border-transparent px-2 py-2.5 text-xs sm:text-sm font-medium text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)] data-[state=active]:border-[var(--accent)] data-[state=active]:text-[var(--accent)]"
            >
              {tab.label}
            </Tabs.Trigger>
          ))}
        </Tabs.List>

        {/* Tab 1: Overview, Bottles & Photo Gallery */}
        <Tabs.Content value="overview" className="space-y-5">
          {product.note && (
            <Card className="p-4">
              <p className="mb-1 text-xs font-medium text-[var(--ink-muted)]">제품 메모</p>
              <p className="whitespace-pre-wrap text-sm leading-relaxed">{product.note}</p>
            </Card>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold">규격</span>
            {product.skus?.map((s) => (
              <Button key={s.id} size="sm" onClick={() => setSkuId(s.id)}>
                {formatVolume(s.volume_ml)} 수정
              </Button>
            ))}
            <Button size="sm" variant="ghost" onClick={() => setSkuId("")}>
              규격 추가
            </Button>
          </div>

          {/* Bottles */}
          <div className="space-y-2.5">
            <h2 className="font-display text-lg font-bold">보유 · 이력 병</h2>
            {bottleId &&
              !targetBottle &&
              !bottlesQuery.isPending &&
              (linkedBottle.isError ? (
                <QueryErrorState
                  title="선택한 병을 불러오지 못했습니다"
                  error={linkedBottle.error}
                  onRetry={() => void linkedBottle.refetch()}
                />
              ) : (
                linkedBottle.data && <p role="alert">이 제품에서 해당 병을 찾지 못했습니다.</p>
              ))}
            {bottlesQuery.isError && (
              <QueryErrorState
                title="병 목록을 불러오지 못했습니다"
                error={bottlesQuery.error}
                onRetry={() => void bottlesQuery.refetch()}
              />
            )}
            {bottlesQuery.isPending ? (
              <Skeleton className="h-24" />
            ) : !bottlesQuery.isError && bottles.length === 0 ? (
              <EmptyState
                title="등록된 병이 없습니다"
                description="구매 기록을 추가하면 병이 자동 생성됩니다."
              />
            ) : (
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {bottles.map((bottle) => {
                  const openDays = daysSinceIso(bottle.opened_on);
                  return (
                    <Card key={bottle.id} className="space-y-3 p-4">
                      {bottle.id === bottleId && (
                        <p
                          id="selected-bottle"
                          tabIndex={-1}
                          className="text-sm font-semibold text-[var(--accent)]"
                        >
                          품질 점검에서 선택한 병
                        </p>
                      )}
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-semibold">
                            #{bottle.label_no} 병 · {formatVolume(bottle.volume_ml)}
                          </span>
                          <Badge
                            tone={
                              bottle.status === "open"
                                ? "accent"
                                : bottle.status === "unopened"
                                  ? "success"
                                  : "default"
                            }
                          >
                            {formatBottleStatus(bottle.status)}
                          </Badge>
                          {bottle.status === "open" && openDays !== null && (
                            <Badge tone={openDays >= 90 ? "warn" : "default"}>
                              개봉 D+{openDays}일
                            </Badge>
                          )}
                        </div>
                        <span className="tabular-nums text-xs text-[var(--ink-muted)]">
                          {bottle.remaining_ml !== null && bottle.remaining_ml !== undefined
                            ? `잔량 ${formatVolume(bottle.remaining_ml)}`
                            : bottle.status === "open"
                              ? "잔량 미기록"
                              : formatBottleStatus(bottle.status)}
                        </span>
                      </div>

                      {bottle.status === "open" && (
                        <RemainingControl
                          key={`${bottle.id}-${bottle.updated_at}-${bottle.remaining_ml}`}
                          bottle={bottle}
                          refresh={refreshBottles}
                        />
                      )}
                      <div className="flex items-center gap-2">
                        <span className="text-xs text-[var(--ink-muted)]">보관 위치</span>
                        <SelectField
                          aria-label={`병 ${bottle.label_no} 보관 위치`}
                          value={bottle.storage_location_id ?? ""}
                          onChange={(e) =>
                            bottleActionMutation.mutate({
                              bottle,
                              action: "move",
                              locationId: e.target.value || null,
                            })
                          }
                          className="min-h-11 min-w-0 flex-1 text-xs"
                        >
                          <option value="">위치 미지정</option>
                          {locationsQuery.data?.map((loc) => (
                            <option key={loc.id} value={loc.id}>
                              {loc.name}
                            </option>
                          ))}
                        </SelectField>
                      </div>

                      <div className="flex flex-wrap gap-1.5 pt-1">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setHistory({ kind: "bottles", id: bottle.id })}
                        >
                          병 이력
                        </Button>
                        {bottle.status === "unopened" && (
                          <Button
                            size="sm"
                            variant="primary"
                            onClick={() => bottleActionMutation.mutate({ bottle, action: "open" })}
                          >
                            개봉하기
                          </Button>
                        )}
                        {(bottle.status === "open" || bottle.status === "unopened") && (
                          <>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => onPourBottle(bottle.id)}
                            >
                              한 잔
                            </Button>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() =>
                                bottleActionMutation.mutate({ bottle, action: "finish" })
                              }
                            >
                              다 마심
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() =>
                                bottleActionMutation.mutate({ bottle, action: "gift" })
                              }
                            >
                              증여
                            </Button>
                          </>
                        )}
                        {bottle.status !== "open" && bottle.status !== "unopened" && (
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() =>
                              bottleActionMutation.mutate({ bottle, action: "reopen" })
                            }
                          >
                            개봉으로 되돌리기
                          </Button>
                        )}
                      </div>
                    </Card>
                  );
                })}
              </div>
            )}
            {bottlesQuery.hasNextPage && (
              <Button
                loading={bottlesQuery.isFetchingNextPage}
                onClick={() => void bottlesQuery.fetchNextPage()}
              >
                병 더 보기
              </Button>
            )}
          </div>

          {/* Photo Gallery */}
          {attachmentsQuery.isError && (
            <QueryErrorState
              title="사진을 불러오지 못했습니다"
              error={attachmentsQuery.error}
              onRetry={() => void attachmentsQuery.refetch()}
            />
          )}
          {(attachmentsQuery.data?.length ?? 0) > 0 && (
            <div className="space-y-2.5">
              <h2 className="font-display text-lg font-bold">사진 갤러리</h2>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {attachmentsQuery.data?.map((att) => {
                  const isCover = product.cover_attachment_id === att.id;
                  return (
                    <div
                      key={att.id}
                      className="overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--surface)]"
                    >
                      <img
                        src={attachmentUrl(att.id, "thumb") ?? ""}
                        alt={att.caption || product.name}
                        className="aspect-square w-full object-cover"
                      />
                      <div className="flex items-center justify-between p-2 text-xs">
                        {isCover ? (
                          <Badge tone="accent">
                            <Star className="h-3 w-3" /> 대표
                          </Badge>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setCoverMutation.mutate(att.id)}
                            className="min-h-11 text-[var(--ink-muted)] hover:text-[var(--accent)]"
                          >
                            대표로 지정
                          </button>
                        )}
                        <button
                          type="button"
                          aria-label="사진 삭제"
                          onClick={() =>
                            setConfirmDelete({
                              kind: "attachment",
                              id: att.id,
                              title: "이 사진을 삭제할까요?",
                              description: "삭제한 사진은 복구할 수 없습니다.",
                            })
                          }
                          className="inline-flex min-h-11 min-w-11 items-center justify-center text-[var(--ink-muted)] hover:text-[var(--danger)]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </Tabs.Content>

        {/* Tab 2: Tastings */}
        <Tabs.Content value="tastings" className="space-y-3">
          {tastingsQuery.isError && (
            <QueryErrorState
              title="시음 기록을 불러오지 못했습니다"
              error={tastingsQuery.error}
              onRetry={() => void tastingsQuery.refetch()}
            />
          )}
          {tastingsQuery.isPending ? (
            <Skeleton className="h-24" />
          ) : !tastingsQuery.isError && tastings.length === 0 ? (
            <EmptyState
              title="이 술의 시음 기록이 아직 없습니다"
              action={
                <Button
                  variant="primary"
                  size="sm"
                  loading={findAvailable.isPending || bottlesQuery.isLoading}
                  onClick={startTasting}
                >
                  첫 시음 기록하기
                </Button>
              }
            />
          ) : (
            tastings.map((t) => (
              <Card key={t.id} className="space-y-2 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="tabular-nums text-sm font-semibold">{t.tasted_on}</span>
                    {t.poured_ml && <Badge>{t.poured_ml}ml</Badge>}
                    {t.place && <Badge>{t.place}</Badge>}
                    {!t.bottle_id && <Badge tone="accent">비보유 한 잔</Badge>}
                  </div>
                  <div className="flex items-center gap-1">
                    <span className="tabular-nums mr-1 text-sm font-bold text-[var(--accent)]">
                      {formatRating(t.rating)}
                    </span>
                    <button
                      type="button"
                      aria-label="시음 수정"
                      onClick={() => setEditingTasting(t)}
                      className="inline-flex min-h-11 min-w-11 items-center justify-center rounded p-1.5 text-[var(--ink-muted)] hover:text-[var(--accent)]"
                    >
                      <Edit3 className="h-4 w-4" />
                    </button>
                    <button
                      type="button"
                      aria-label="시음 삭제"
                      onClick={() =>
                        setConfirmDelete({
                          kind: "tasting",
                          id: t.id,
                          version: t.updated_at,
                          title: "이 시음 기록을 삭제할까요?",
                          description: "삭제된 기록은 설정 > 휴지통에서 30일간 복구할 수 있습니다.",
                        })
                      }
                      className="inline-flex min-h-11 min-w-11 items-center justify-center rounded p-1.5 text-[var(--ink-muted)] hover:text-[var(--danger)]"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>
                {t.note && <p className="text-sm leading-relaxed">{t.note}</p>}
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setHistory({ kind: "tastings", id: t.id })}
                >
                  시음 이력
                </Button>
                {(t.nose || t.palate || t.finish) && (
                  <p className="text-xs text-[var(--ink-muted)]">
                    {t.nose ? `향: ${t.nose} ` : ""}
                    {t.palate ? `· 맛: ${t.palate} ` : ""}
                    {t.finish ? `· 여운: ${t.finish}` : ""}
                  </p>
                )}
                {(t.flavor_tags?.length ?? 0) > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {(t.flavor_tags ?? []).map((tag) => (
                      <Badge key={tag} tone="accent">
                        #{tag}
                      </Badge>
                    ))}
                  </div>
                )}
              </Card>
            ))
          )}
          {tastingsQuery.hasNextPage && (
            <Button
              loading={tastingsQuery.isFetchingNextPage}
              onClick={() => void tastingsQuery.fetchNextPage()}
            >
              시음 더 보기
            </Button>
          )}
        </Tabs.Content>

        {/* Tab 3: Purchases */}
        <Tabs.Content value="purchases" className="space-y-3">
          <PriceTrend purchases={purchases} partial={purchasesQuery.hasNextPage} />
          {purchasesQuery.isError && (
            <QueryErrorState
              title="구매 이력을 불러오지 못했습니다"
              error={purchasesQuery.error}
              onRetry={() => void purchasesQuery.refetch()}
            />
          )}
          {purchasesQuery.isPending ? (
            <Skeleton className="h-24" />
          ) : !purchasesQuery.isError && purchases.length === 0 ? (
            <EmptyState
              title="구매 이력이 없습니다"
              action={
                <Button variant="primary" size="sm" onClick={() => setPurchaseId("")}>
                  구매 기록 추가
                </Button>
              }
            />
          ) : (
            purchases.map((pu) => (
              <Card key={pu.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
                <div className="space-y-0.5">
                  <p className="text-sm font-semibold">
                    {pu.vendor_name || "구매처 미지정"} · {formatVolume(pu.volume_ml)} ×{" "}
                    {pu.quantity}병
                  </p>
                  <p className="text-xs text-[var(--ink-muted)]">
                    {pu.purchased_on || "구매일 미기록"}
                    {pu.discount_note ? ` · ${pu.discount_note}` : ""}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <div className="tabular-nums text-right text-xs">
                    <p className="font-bold text-[var(--ink)]">
                      실구매 {formatMoney(pu.unit_paid_price, { short: true })}
                    </p>
                    {pu.currency !== "KRW" && pu.foreign_unit_price != null && (
                      <p>
                        {pu.foreign_unit_price} {pu.currency} × {pu.fx_rate ?? "—"}
                      </p>
                    )}
                    <p className="text-[var(--ink-muted)]">
                      정가 {formatMoney(pu.unit_list_price, { short: true })}
                    </p>
                  </div>
                  <Button size="sm" onClick={() => setPurchaseId(pu.id)}>
                    구매 수정
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setHistory({ kind: "purchases", id: pu.id })}
                  >
                    변경 이력
                  </Button>
                  <Button size="sm" onClick={() => setReceipt(pu)}>
                    영수증
                  </Button>
                  <button
                    type="button"
                    aria-label="구매 삭제"
                    onClick={() =>
                      setConfirmDelete({
                        kind: "purchase",
                        id: pu.id,
                        version: pu.updated_at,
                        title: "이 구매 기록을 삭제할까요?",
                        description: "연결된 병 기록과 평단가 통계가 함께 업데이트됩니다.",
                      })
                    }
                    className="inline-flex min-h-11 min-w-11 items-center justify-center rounded p-1.5 text-[var(--ink-muted)] hover:text-[var(--danger)]"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </Card>
            ))
          )}
          {purchasesQuery.hasNextPage && (
            <Button
              loading={purchasesQuery.isFetchingNextPage}
              onClick={() => void purchasesQuery.fetchNextPage()}
            >
              구매 더 보기
            </Button>
          )}
        </Tabs.Content>
      </Tabs.Root>

      {/* Similar Tasting Profile Products */}
      {(similarQuery.data?.length ?? 0) > 0 && (
        <div className="space-y-2.5">
          <h2 className="font-display text-lg font-bold">유사한 취향의 술</h2>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {similarQuery.data?.map((sim) => (
              <RecommendationCard key={sim.product_id} productId={product.id} similar={sim} />
            ))}
          </div>
        </div>
      )}
      {similarQuery.isError && (
        <QueryErrorState
          title="유사한 취향의 술을 불러오지 못했습니다"
          error={similarQuery.error}
          onRetry={() => void similarQuery.refetch()}
        />
      )}

      {editOpen && (
        <EditProductModal product={product} onClose={closeEditor} onSaved={invalidateAll} />
      )}
      {skuId !== null &&
        (skuId && !product.skus?.some((s) => s.id === skuId) ? (
          <p role="alert">이 제품에 해당 규격이 없습니다.</p>
        ) : (
          <SkuModal
            product={product}
            sku={product.skus?.find((s) => s.id === skuId)}
            onClose={closeEditor}
            onSaved={invalidateAll}
          />
        ))}
      {purchaseId === "" && (
        <PurchaseDrawer product={product} onClose={closeEditor} onSaved={invalidateAll} />
      )}
      {purchaseId &&
        (editingPurchase && product.skus?.some((s) => s.id === editingPurchase.sku_id) ? (
          <PurchaseDrawer
            key={purchaseId}
            product={product}
            purchase={editingPurchase}
            onClose={closeEditor}
            onSaved={invalidateAll}
          />
        ) : linkedPurchase.isError &&
          (!(linkedPurchase.error instanceof ApiError) || linkedPurchase.error.status !== 404) ? (
          <QueryErrorState
            title="선택한 구매를 불러오지 못했습니다"
            error={linkedPurchase.error}
            onRetry={() => void linkedPurchase.refetch()}
          />
        ) : linkedPurchase.isError || editingPurchase ? (
          <p role="alert">이 제품에서 해당 구매 기록을 찾지 못했습니다.</p>
        ) : null)}
      {history && (
        <HistoryModal
          kind={history.kind}
          id={history.id}
          onClose={() => setHistory(null)}
          onCorrect={
            history.kind !== "bottles" ||
            bottles.some((b) => b.id === history.id && b.status === "open")
              ? openCorrection
              : undefined
          }
        />
      )}
      {receipt && <ReceiptModal purchase={receipt} onClose={() => setReceipt(null)} />}
      {/* Delete Confirm */}
      <ConfirmDialog
        open={deleteVersion !== null}
        onOpenChange={(o) => !o && setDeleteVersion(null)}
        title="이 제품을 삭제할까요?"
        description="제품과 연결된 규격·구매·병이 목록에서 숨겨집니다."
        loading={deleteProductMutation.isPending}
        onConfirm={() => deleteVersion && deleteProductMutation.mutate(deleteVersion)}
      />

      <ConfirmDialog
        open={Boolean(confirmDelete)}
        onOpenChange={(o) => !o && setConfirmDelete(null)}
        title={confirmDelete?.title ?? "삭제할까요?"}
        description={confirmDelete?.description ?? ""}
        loading={
          deleteAttachmentMutation.isPending ||
          deleteTastingMutation.isPending ||
          deletePurchaseMutation.isPending
        }
        onConfirm={() => {
          if (!confirmDelete) return;
          if (confirmDelete.kind === "attachment")
            deleteAttachmentMutation.mutate(confirmDelete.id);
          else if (confirmDelete.kind === "tasting") deleteTastingMutation.mutate(confirmDelete);
          else deletePurchaseMutation.mutate(confirmDelete);
        }}
      />

      <EditTastingModal
        tasting={editingTasting}
        onClose={() => setEditingTasting(null)}
        onSaved={invalidateAll}
      />
    </div>
  );
}
