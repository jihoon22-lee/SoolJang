import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Camera,
  Edit3,
  GlassWater,
  Globe,
  Plus,
  Sparkles,
  Star,
  Trash2,
  TrendingUp,
} from "lucide-react";
import { type FormEvent, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  ApiError,
  api,
  attachmentUrl,
  type BottleItem,
  type ProductLookupResult,
  type TastingItem,
} from "@/api/client";
import { EditTastingModal } from "@/components/drawers/EditTastingModal";
import { ConfirmDialog, Drawer, Modal } from "@/components/ui/ModalDrawer";
import {
  Badge,
  BottleVisual,
  Button,
  Card,
  EmptyState,
  FieldLabel,
  Input,
  QueryErrorState,
  Rating10Picker,
  SelectField,
  Skeleton,
  Textarea,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import {
  convertedPaidPrice,
  FOREIGN_CURRENCIES,
  FOREIGN_PRICE_MESSAGES,
  foreignPriceProblem,
} from "@/domain/purchaseFx";
import {
  formatAbv,
  formatBottleStatus,
  formatCategoryPath,
  formatMoney,
  formatPercent,
  formatRating,
  formatVolume,
  safeHttpUrl,
  todayLocal,
} from "@/format";

function daysSinceIso(isoDate: string | null | undefined): number | null {
  if (!isoDate) return null;
  const parts = isoDate.split("-").map(Number);
  if (parts.length !== 3 || parts.some((n) => !Number.isFinite(n))) return null;
  const opened = new Date(parts[0] ?? 0, (parts[1] ?? 1) - 1, parts[2] ?? 1);
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const diff = Math.floor((today.getTime() - opened.getTime()) / (1000 * 60 * 60 * 24));
  return diff >= 0 ? diff : null;
}

export function ProductDetailPage({
  onPourBottle,
  onPourBarProduct,
}: {
  onPourBottle: (bottleId: string) => void;
  onPourBarProduct: (productId: string) => void;
}) {
  const { productId } = useParams();
  const [searchParams] = useSearchParams();
  const tabParam = searchParams.get("tab");
  const initialTab = tabParam === "tastings" || tabParam === "purchases" ? tabParam : "overview";
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();

  const [editOpen, setEditOpen] = useState(false);
  const [addPurchaseOpen, setAddPurchaseOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [aiInfo, setAiInfo] = useState<ProductLookupResult | null>(null);
  const [editingTasting, setEditingTasting] = useState<TastingItem | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<{
    kind: "attachment" | "tasting" | "purchase";
    id: string;
    title: string;
    description: string;
  } | null>(null);
  const [remainingDrafts, setRemainingDrafts] = useState<Record<string, number>>({});

  useEffect(() => {
    if (!productId) return;
    setAiInfo(null);
    setEditOpen(false);
    setAddPurchaseOpen(false);
    setDeleteOpen(false);
    setEditingTasting(null);
    setConfirmDelete(null);
    setRemainingDrafts({});
  }, [productId]);

  const productQuery = useQuery({
    queryKey: ["products", productId],
    queryFn: () => api.getProduct(productId ?? ""),
    enabled: Boolean(productId),
  });

  const bottlesQuery = useQuery({
    queryKey: ["bottles", "product", productId],
    queryFn: () => api.listBottles({ product_id: productId }),
    enabled: Boolean(productId),
  });

  const purchasesQuery = useQuery({
    queryKey: ["purchases", "product", productId],
    queryFn: () => api.listPurchases({ product_id: productId }),
    enabled: Boolean(productId),
  });

  const tastingsQuery = useQuery({
    queryKey: ["tastings", "product", productId],
    queryFn: () => api.listTastings({ product_id: productId, limit: 50 }),
    enabled: Boolean(productId),
  });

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
    queryFn: () => api.similarProducts(productId ?? "", 4),
    enabled: Boolean(productId),
  });

  const purchaseVolumeMap = useMemo(() => {
    const map = new Map<string, number>();
    for (const p of purchasesQuery.data ?? []) {
      if (p.volume_ml) map.set(p.id, p.volume_ml);
    }
    return map;
  }, [purchasesQuery.data]);

  const pricedPurchases = useMemo(
    () =>
      (purchasesQuery.data ?? [])
        .filter((p) => p.unit_paid_price !== null && p.unit_paid_price !== undefined)
        .slice()
        .reverse(),
    [purchasesQuery.data],
  );

  const invalidateAll = () => {
    qc.invalidateQueries({ queryKey: ["products"] });
    qc.invalidateQueries({ queryKey: ["bottles"] });
    qc.invalidateQueries({ queryKey: ["purchases"] });
    qc.invalidateQueries({ queryKey: ["tastings"] });
    qc.invalidateQueries({ queryKey: ["attachments"] });
    qc.invalidateQueries({ queryKey: ["stats"] });
  };

  const uploadPhotoMutation = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("kind", "label");
      fd.append("product_id", productId ?? "");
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
    mutationFn: (attachmentId: string) => api.setProductCover(productId ?? "", attachmentId),
    onSuccess: () => {
      invalidateAll();
      toast.success("대표 사진을 변경했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "대표 사진 변경 실패"),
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
      remainingMl,
    }: {
      bottle: BottleItem;
      action: "open" | "finish" | "reopen" | "gift" | "sell" | "move" | "remaining";
      locationId?: string | null;
      remainingMl?: number;
    }) => {
      if (action === "open") return api.openBottle(bottle.id, { opened_on: todayLocal() });
      if (action === "finish") return api.finishBottle(bottle.id, { finished_on: todayLocal() });
      if (action === "reopen") return api.reopenBottle(bottle.id);
      if (action === "gift") return api.giftBottle(bottle.id, { on: todayLocal() });
      if (action === "sell") return api.sellBottle(bottle.id, { on: todayLocal() });
      if (action === "remaining") {
        return api.setRemaining(bottle.id, { remaining_ml: remainingMl ?? 0, on: todayLocal() });
      }
      return api.moveBottleLocation(bottle.id, locationId ?? null);
    },
    onSuccess: () => {
      invalidateAll();
      toast.success("병 상태를 업데이트했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "상태 변경 실패"),
  });

  const deleteTastingMutation = useMutation({
    mutationFn: (id: string) => api.deleteTasting(id),
    onSuccess: () => {
      invalidateAll();
      setConfirmDelete(null);
      toast.success("시음 기록을 삭제했습니다 (30일간 휴지통에서 복구 가능)");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "시음 삭제 실패"),
  });

  const deletePurchaseMutation = useMutation({
    mutationFn: (id: string) => api.deletePurchase(id),
    onSuccess: () => {
      invalidateAll();
      setConfirmDelete(null);
      toast.success("구매 기록을 삭제했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "구매 삭제 실패"),
  });

  const deleteProductMutation = useMutation({
    mutationFn: () => api.deleteProduct(productId ?? ""),
    onSuccess: () => {
      invalidateAll();
      toast.success("제품을 삭제했습니다");
      navigate("/cellar");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "삭제 실패"),
  });

  const aiLookupMutation = useMutation({
    mutationFn: (query: string) => api.aiLookupProduct({ query, use_web_search: true }),
    onSuccess: (res) => setAiInfo(res),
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
        className="inline-flex items-center gap-1.5 text-xs text-[var(--ink-muted)] hover:text-[var(--ink)]"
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
          <label className="flex cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-[var(--border-strong)] bg-[var(--surface-raised)] py-2 text-xs font-medium hover:border-[var(--accent)]">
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
                  {product.personal_rating !== null
                    ? "내 총평"
                    : product.tasting_count > 0
                      ? `시음 ${product.tasting_count}회 평균`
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
                <p className="text-[11px] text-[var(--ink-muted)]">실평단가</p>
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
              onClick={() => {
                const openOrUnopened = bottlesQuery.data?.find(
                  (b) => b.status === "open" || b.status === "unopened",
                );
                if (openOrUnopened) onPourBottle(openOrUnopened.id);
                else onPourBarProduct(product.id);
              }}
            >
              <GlassWater className="h-4 w-4" />한 잔 기록
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setAddPurchaseOpen(true)}>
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
              onClick={() => aiLookupMutation.mutate(product.name)}
            >
              <Sparkles className="h-4 w-4 text-[var(--accent)]" />
              AI 시세·정보
            </Button>
            <Button variant="danger" size="sm" onClick={() => setDeleteOpen(true)}>
              <Trash2 className="h-4 w-4" />
              삭제
            </Button>
          </div>
        </div>
      </Card>

      {/* AI Lookup Card (if requested) */}
      {aiInfo && (
        <Card className="space-y-2 border-[var(--accent)]/40 bg-[var(--accent-soft)] p-4">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-base font-bold text-[var(--accent)]">
              AI 제품 · 시세 요약 ({aiInfo.provider})
            </h2>
            <button
              type="button"
              onClick={() => setAiInfo(null)}
              className="text-xs text-[var(--ink-muted)] hover:text-[var(--ink)]"
            >
              닫기
            </button>
          </div>
          <p className="text-sm leading-relaxed">{aiInfo.summary}</p>
          {(aiInfo.market_price_min_krw || aiInfo.market_price_max_krw) && (
            <p className="tabular-nums text-xs font-semibold">
              시세 참고: {formatMoney(aiInfo.market_price_min_krw, { short: true })} ~{" "}
              {formatMoney(aiInfo.market_price_max_krw, { short: true })}{" "}
              {aiInfo.market_price_note ? `(${aiInfo.market_price_note})` : ""}
            </p>
          )}
          {aiInfo.tasting_notes && (
            <p className="text-xs text-[var(--ink-muted)]">테이스팅: {aiInfo.tasting_notes}</p>
          )}
          {(aiInfo.sources?.length ?? 0) > 0 && (
            <div className="flex flex-wrap gap-2 pt-1">
              {(aiInfo.sources ?? []).map((src) => {
                const safeHref = safeHttpUrl(src.url);
                if (!safeHref) return null;
                return (
                  <a
                    key={src.url}
                    href={safeHref}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="rounded-lg bg-[var(--surface)] px-2 py-1 text-[11px] text-[var(--accent)] underline"
                  >
                    {src.domain}
                  </a>
                );
              })}
            </div>
          )}
        </Card>
      )}

      {/* 3-Tab Content (Radix Tabs) */}
      <Tabs.Root key={product.id} defaultValue={initialTab} className="space-y-4">
        <Tabs.List className="flex gap-1 border-b border-[var(--border)]">
          {[
            { value: "overview", label: `개요 · 병 (${bottlesQuery.data?.length ?? 0})` },
            { value: "tastings", label: `시음 기록 (${tastingsQuery.data?.items.length ?? 0})` },
            { value: "purchases", label: `구매 이력 (${purchasesQuery.data?.length ?? 0})` },
          ].map((tab) => (
            <Tabs.Trigger
              key={tab.value}
              value={tab.value}
              className="border-b-2 border-transparent px-4 py-2.5 text-sm font-medium text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)] data-[state=active]:border-[var(--accent)] data-[state=active]:text-[var(--accent)]"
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

          {/* Bottles */}
          <div className="space-y-2.5">
            <h2 className="font-display text-lg font-bold">보유 · 이력 병</h2>
            {(bottlesQuery.data?.length ?? 0) === 0 ? (
              <EmptyState
                title="등록된 병이 없습니다"
                description="구매 기록을 추가하면 병이 자동 생성됩니다."
              />
            ) : (
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {bottlesQuery.data?.map((bottle) => {
                  const maxVol =
                    purchaseVolumeMap.get(bottle.purchase_id) ??
                    product.skus?.[0]?.volume_ml ??
                    Math.max(bottle.remaining_ml ?? 700, 700);
                  const currentRem = remainingDrafts[bottle.id] ?? bottle.remaining_ml ?? maxVol;
                  const openDays = daysSinceIso(bottle.opened_on);
                  return (
                    <Card key={bottle.id} className="space-y-3 p-4">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-semibold">#{bottle.label_no} 병</span>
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
                            : bottle.opened_on
                              ? `개봉 ${bottle.opened_on}`
                              : "미개봉"}
                        </span>
                      </div>

                      {bottle.status === "open" && (
                        <div className="space-y-1.5 rounded-xl bg-[var(--surface-raised)]/60 p-2.5">
                          <div className="flex items-center justify-between text-[11px] text-[var(--ink-muted)]">
                            <span>잔량 조절 ({Math.round((currentRem / maxVol) * 100)}%)</span>
                            <span className="tabular-nums font-semibold text-[var(--ink)]">
                              {formatVolume(currentRem)} / {formatVolume(maxVol)}
                            </span>
                          </div>
                          <input
                            type="range"
                            aria-label={`병 ${bottle.label_no} 잔량 조절`}
                            min={0}
                            max={maxVol}
                            step={10}
                            value={Math.min(maxVol, Math.max(0, currentRem))}
                            onChange={(e) =>
                              setRemainingDrafts((prev) => ({
                                ...prev,
                                [bottle.id]: Number(e.target.value),
                              }))
                            }
                            onMouseUp={() =>
                              bottleActionMutation.mutate({
                                bottle,
                                action: "remaining",
                                remainingMl: currentRem,
                              })
                            }
                            onTouchEnd={() =>
                              bottleActionMutation.mutate({
                                bottle,
                                action: "remaining",
                                remainingMl: currentRem,
                              })
                            }
                            className="w-full accent-[var(--accent)]"
                          />
                          <div className="flex flex-wrap gap-1">
                            {[100, 75, 50, 25, 10].map((pct) => {
                              const ml = Math.round((maxVol * pct) / 100);
                              return (
                                <button
                                  key={pct}
                                  type="button"
                                  onClick={() => {
                                    setRemainingDrafts((prev) => ({ ...prev, [bottle.id]: ml }));
                                    bottleActionMutation.mutate({
                                      bottle,
                                      action: "remaining",
                                      remainingMl: ml,
                                    });
                                  }}
                                  className="tabular-nums rounded-md border border-[var(--border)] bg-[var(--surface)] px-2 py-0.5 text-[11px] text-[var(--ink-muted)] hover:border-[var(--accent)] hover:text-[var(--accent)]"
                                >
                                  {pct}%
                                </button>
                              );
                            })}
                          </div>
                        </div>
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
                          className="h-8 flex-1 text-xs"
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
          </div>

          {/* Photo Gallery */}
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
                            className="text-[var(--ink-muted)] hover:text-[var(--accent)]"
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
                          className="text-[var(--ink-muted)] hover:text-[var(--danger)]"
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
          {/* Similar Tasting Profile Products */}
          {(similarQuery.data?.length ?? 0) > 0 && (
            <div className="space-y-2.5">
              <h2 className="font-display text-lg font-bold">유사한 취향의 술</h2>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {similarQuery.data?.map((sim) => (
                  <Link
                    key={sim.product_id}
                    to={`/cellar/${sim.product_id}`}
                    className="surface-card flex items-center justify-between gap-3 rounded-2xl p-3.5 transition-colors hover:border-[var(--accent)]/60"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold">{sim.product_name}</p>
                      <div className="mt-1 flex flex-wrap items-center gap-1 text-[11px] text-[var(--ink-muted)]">
                        <Badge tone="accent">유사도 {Math.round(sim.score * 100)}%</Badge>
                        {sim.in_stock_count > 0 && (
                          <Badge tone="success">보유 {sim.in_stock_count}병</Badge>
                        )}
                        {(sim.shared_flavors ?? []).slice(0, 2).map((fl) => (
                          <span key={fl}>#{fl}</span>
                        ))}
                      </div>
                    </div>
                    <span className="tabular-nums shrink-0 text-xs font-bold text-[var(--accent)]">
                      {formatRating(sim.effective_rating)}
                    </span>
                  </Link>
                ))}
              </div>
            </div>
          )}
        </Tabs.Content>

        {/* Tab 2: Tastings */}
        <Tabs.Content value="tastings" className="space-y-3">
          {(tastingsQuery.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              title="이 술의 시음 기록이 아직 없습니다"
              action={
                <Button variant="primary" size="sm" onClick={() => onPourBarProduct(product.id)}>
                  첫 시음 기록하기
                </Button>
              }
            />
          ) : (
            tastingsQuery.data?.items.map((t) => (
              <Card key={t.id} className="space-y-2 p-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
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
                      className="rounded p-1.5 text-[var(--ink-muted)] hover:text-[var(--accent)]"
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
                          title: "이 시음 기록을 삭제할까요?",
                          description: "삭제된 기록은 설정 > 휴지통에서 30일간 복구할 수 있습니다.",
                        })
                      }
                      className="rounded p-1.5 text-[var(--ink-muted)] hover:text-[var(--danger)]"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>
                {t.note && <p className="text-sm leading-relaxed">{t.note}</p>}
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
          {/* Similar Tasting Profile Products */}
          {(similarQuery.data?.length ?? 0) > 0 && (
            <div className="space-y-2.5">
              <h2 className="font-display text-lg font-bold">유사한 취향의 술</h2>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {similarQuery.data?.map((sim) => (
                  <Link
                    key={sim.product_id}
                    to={`/cellar/${sim.product_id}`}
                    className="surface-card flex items-center justify-between gap-3 rounded-2xl p-3.5 transition-colors hover:border-[var(--accent)]/60"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold">{sim.product_name}</p>
                      <div className="mt-1 flex flex-wrap items-center gap-1 text-[11px] text-[var(--ink-muted)]">
                        <Badge tone="accent">유사도 {Math.round(sim.score * 100)}%</Badge>
                        {sim.in_stock_count > 0 && (
                          <Badge tone="success">보유 {sim.in_stock_count}병</Badge>
                        )}
                        {(sim.shared_flavors ?? []).slice(0, 2).map((fl) => (
                          <span key={fl}>#{fl}</span>
                        ))}
                      </div>
                    </div>
                    <span className="tabular-nums shrink-0 text-xs font-bold text-[var(--accent)]">
                      {formatRating(sim.effective_rating)}
                    </span>
                  </Link>
                ))}
              </div>
            </div>
          )}
        </Tabs.Content>

        {/* Tab 3: Purchases */}
        <Tabs.Content value="purchases" className="space-y-3">
          {pricedPurchases.length >= 2 && (
            <Card className="space-y-2.5 p-4">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--ink-muted)]">
                <TrendingUp className="h-3.5 w-3.5 text-[var(--accent)]" />
                병당 실구매가 추이 ({pricedPurchases.length}건)
              </div>
              <div className="space-y-1.5">
                {(() => {
                  const maxPrice = Math.max(
                    ...pricedPurchases.map((p) => Number(p.unit_paid_price ?? 0)),
                    1,
                  );
                  return pricedPurchases.map((p) => {
                    const price = Number(p.unit_paid_price ?? 0);
                    const pct = Math.max(8, Math.round((price / maxPrice) * 100));
                    return (
                      <div
                        key={p.id}
                        className="grid grid-cols-[84px_1fr_76px] items-center gap-2 text-xs"
                      >
                        <span className="tabular-nums text-[var(--ink-muted)]">
                          {p.purchased_on ?? "미기록"}
                        </span>
                        <div className="h-2.5 overflow-hidden rounded-full bg-[var(--surface-raised)]">
                          <div
                            className="h-full rounded-full bg-[var(--accent)]"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <span className="tabular-nums text-right font-semibold">
                          {formatMoney(price, { short: true })}
                        </span>
                      </div>
                    );
                  });
                })()}
              </div>
            </Card>
          )}
          {(purchasesQuery.data?.length ?? 0) === 0 ? (
            <EmptyState
              title="구매 이력이 없습니다"
              action={
                <Button variant="primary" size="sm" onClick={() => setAddPurchaseOpen(true)}>
                  구매 기록 추가
                </Button>
              }
            />
          ) : (
            purchasesQuery.data?.map((pu) => (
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
                <div className="flex items-center gap-4">
                  <div className="tabular-nums text-right text-xs">
                    <p className="font-bold text-[var(--ink)]">
                      실구매 {formatMoney(pu.unit_paid_price, { short: true })}
                    </p>
                    <p className="text-[var(--ink-muted)]">
                      정가 {formatMoney(pu.unit_list_price, { short: true })}
                    </p>
                  </div>
                  <button
                    type="button"
                    aria-label="구매 삭제"
                    onClick={() =>
                      setConfirmDelete({
                        kind: "purchase",
                        id: pu.id,
                        title: "이 구매 기록을 삭제할까요?",
                        description: "연결된 병 기록과 평단가 통계가 함께 업데이트됩니다.",
                      })
                    }
                    className="rounded p-1.5 text-[var(--ink-muted)] hover:text-[var(--danger)]"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </Card>
            ))
          )}
          {/* Similar Tasting Profile Products */}
          {(similarQuery.data?.length ?? 0) > 0 && (
            <div className="space-y-2.5">
              <h2 className="font-display text-lg font-bold">유사한 취향의 술</h2>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {similarQuery.data?.map((sim) => (
                  <Link
                    key={sim.product_id}
                    to={`/cellar/${sim.product_id}`}
                    className="surface-card flex items-center justify-between gap-3 rounded-2xl p-3.5 transition-colors hover:border-[var(--accent)]/60"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold">{sim.product_name}</p>
                      <div className="mt-1 flex flex-wrap items-center gap-1 text-[11px] text-[var(--ink-muted)]">
                        <Badge tone="accent">유사도 {Math.round(sim.score * 100)}%</Badge>
                        {sim.in_stock_count > 0 && (
                          <Badge tone="success">보유 {sim.in_stock_count}병</Badge>
                        )}
                        {(sim.shared_flavors ?? []).slice(0, 2).map((fl) => (
                          <span key={fl}>#{fl}</span>
                        ))}
                      </div>
                    </div>
                    <span className="tabular-nums shrink-0 text-xs font-bold text-[var(--accent)]">
                      {formatRating(sim.effective_rating)}
                    </span>
                  </Link>
                ))}
              </div>
            </div>
          )}
        </Tabs.Content>
      </Tabs.Root>

      {/* Edit Product Modal */}
      <EditProductModal
        key={`edit-${product.id}`}
        open={editOpen}
        onOpenChange={setEditOpen}
        product={product}
        onSaved={invalidateAll}
      />

      {/* Add Purchase Drawer */}
      <AddPurchaseDrawer
        key={`purchase-${product.id}`}
        open={addPurchaseOpen}
        onOpenChange={setAddPurchaseOpen}
        productId={product.id}
        skus={product.skus ?? []}
        onSaved={invalidateAll}
      />

      {/* Delete Confirm */}
      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title="이 제품을 삭제할까요?"
        description="제품과 연결된 규격·구매·병이 목록에서 숨겨집니다."
        loading={deleteProductMutation.isPending}
        onConfirm={() => deleteProductMutation.mutate()}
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
          else if (confirmDelete.kind === "tasting") deleteTastingMutation.mutate(confirmDelete.id);
          else deletePurchaseMutation.mutate(confirmDelete.id);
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

function EditProductModal({
  open,
  onOpenChange,
  product,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  product: NonNullable<Awaited<ReturnType<typeof api.getProduct>>>;
  onSaved: () => void;
}) {
  const toast = useToast();
  const [name, setName] = useState(product.name);
  const [nameEn, setNameEn] = useState(product.name_en ?? "");
  const [country, setCountry] = useState(product.country ?? "");
  const [abv, setAbv] = useState(product.abv ?? "");
  const [rating, setRating] = useState<number | null>(product.personal_rating ?? null);
  const [tags, setTags] = useState((product.tags ?? []).map((t) => t.name).join(", "));
  const [note, setNote] = useState(product.note ?? "");

  useEffect(() => {
    if (!open) return;
    setName(product.name);
    setNameEn(product.name_en ?? "");
    setCountry(product.country ?? "");
    setAbv(product.abv ?? "");
    setRating(product.personal_rating ?? null);
    setTags((product.tags ?? []).map((t) => t.name).join(", "));
    setNote(product.note ?? "");
  }, [open, product]);

  const mutation = useMutation({
    mutationFn: () =>
      api.updateProduct(product.id, {
        name: name.trim(),
        name_en: nameEn.trim() || null,
        country: country.trim() || null,
        abv: abv || null,
        personal_rating: rating,
        tag_names: tags
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
        note: note.trim() || null,
      }),
    onSuccess: () => {
      onSaved();
      toast.success("제품 정보를 수정했습니다");
      onOpenChange(false);
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "수정 실패"),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (mutation.isPending) return;
    mutation.mutate();
  };

  return (
    <Modal open={open} onOpenChange={onOpenChange} title="제품 정보 편집">
      <form onSubmit={handleSubmit} className="space-y-3.5">
        <div>
          <FieldLabel htmlFor="edit-name">제품명</FieldLabel>
          <Input id="edit-name" value={name} onChange={(e) => setName(e.target.value)} required />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="edit-name-en">영문명</FieldLabel>
            <Input id="edit-name-en" value={nameEn} onChange={(e) => setNameEn(e.target.value)} />
          </div>
          <div>
            <FieldLabel htmlFor="edit-country">국가</FieldLabel>
            <Input id="edit-country" value={country} onChange={(e) => setCountry(e.target.value)} />
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="edit-abv">도수 (%)</FieldLabel>
            <Input
              id="edit-abv"
              type="number"
              step="0.1"
              min={0}
              max={100}
              value={abv}
              onChange={(e) => setAbv(e.target.value)}
            />
          </div>
          <div>
            <FieldLabel htmlFor="edit-tags">태그 (쉼표 구분)</FieldLabel>
            <Input id="edit-tags" value={tags} onChange={(e) => setTags(e.target.value)} />
          </div>
        </div>
        <Rating10Picker value={rating} onChange={setRating} />
        <div>
          <FieldLabel htmlFor="edit-note">메모</FieldLabel>
          <Textarea
            id="edit-note"
            rows={3}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </div>
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            취소
          </Button>
          <Button type="submit" variant="primary" loading={mutation.isPending}>
            저장
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function AddPurchaseDrawer({
  open,
  onOpenChange,
  productId,
  skus,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  productId: string;
  skus: { id: string; volume_ml: number }[];
  onSaved: () => void;
}) {
  const toast = useToast();
  const [skuId, setSkuId] = useState(skus[0]?.id ?? "");
  const [newVolume, setNewVolume] = useState("700");
  const [vendorId, setVendorId] = useState("");
  const [purchasedOn, setPurchasedOn] = useState(todayLocal());
  const [quantity, setQuantity] = useState("1");
  const [unitPaidPrice, setUnitPaidPrice] = useState("");
  const [unitListPrice, setUnitListPrice] = useState("");
  const [useForeign, setUseForeign] = useState(false);
  const [currency, setCurrency] = useState("JPY");
  const [fxRate, setFxRate] = useState("");
  const [foreignUnitPrice, setForeignUnitPrice] = useState("");

  useEffect(() => {
    if (!open || !productId) return;
    setSkuId(skus[0]?.id ?? "");
    setPurchasedOn(todayLocal());
  }, [open, productId, skus]);

  const vendorsQuery = useQuery({
    queryKey: ["vendors"],
    queryFn: () => api.listVendors(),
    enabled: open,
  });

  const computedForeignKrw = useForeign ? convertedPaidPrice(foreignUnitPrice, fxRate) : null;
  const fxProblem = useForeign
    ? foreignPriceProblem({
        currency,
        fxRate: fxRate || null,
        foreignUnitPrice: foreignUnitPrice || null,
        unitPaidPrice: unitPaidPrice || computedForeignKrw || null,
      })
    : null;

  const mutation = useMutation({
    mutationFn: async () => {
      let targetSkuId = skuId;
      if (!targetSkuId) {
        const created = await api.addSku(productId, { volume_ml: Number(newVolume) || 700 });
        targetSkuId = created.id;
      }
      return api.createPurchase({
        sku_id: targetSkuId,
        vendor_id: vendorId || null,
        purchased_on: purchasedOn || null,
        quantity: Math.max(1, Number(quantity) || 1),
        unit_paid_price: useForeign
          ? unitPaidPrice || computedForeignKrw || null
          : unitPaidPrice || null,
        unit_list_price: unitListPrice || null,
        currency: useForeign ? currency : "KRW",
        fx_rate: useForeign && fxRate.trim() ? fxRate.trim() : null,
        foreign_unit_price: useForeign && foreignUnitPrice.trim() ? foreignUnitPrice.trim() : null,
        create_bottles: true,
      });
    },
    onSuccess: () => {
      onSaved();
      setUnitPaidPrice("");
      setUnitListPrice("");
      setUseForeign(false);
      setFxRate("");
      setForeignUnitPrice("");
      toast.success("구매 기록과 병을 추가했습니다");
      onOpenChange(false);
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "구매 추가 실패"),
  });

  return (
    <Drawer open={open} onOpenChange={onOpenChange} title="구매 기록 추가">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (mutation.isPending) return;
          if (fxProblem) {
            toast.error(FOREIGN_PRICE_MESSAGES[fxProblem]);
            return;
          }
          mutation.mutate();
        }}
        className="space-y-3.5"
      >
        {skus.length > 0 ? (
          <div>
            <FieldLabel htmlFor="pu-sku">용량 (SKU)</FieldLabel>
            <SelectField id="pu-sku" value={skuId} onChange={(e) => setSkuId(e.target.value)}>
              {skus.map((s) => (
                <option key={s.id} value={s.id}>
                  {formatVolume(s.volume_ml)}
                </option>
              ))}
              <option value="">새 용량 추가...</option>
            </SelectField>
          </div>
        ) : null}
        {!skuId && (
          <div>
            <FieldLabel htmlFor="pu-vol">새 용량 (ml)</FieldLabel>
            <Input
              id="pu-vol"
              type="number"
              value={newVolume}
              onChange={(e) => setNewVolume(e.target.value)}
              required
            />
          </div>
        )}
        <div>
          <FieldLabel htmlFor="pu-vendor">구매처</FieldLabel>
          <SelectField
            id="pu-vendor"
            value={vendorId}
            onChange={(e) => setVendorId(e.target.value)}
          >
            <option value="">구매처 미지정</option>
            {vendorsQuery.data?.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </SelectField>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="pu-date">구매일</FieldLabel>
            <Input
              id="pu-date"
              type="date"
              value={purchasedOn}
              onChange={(e) => setPurchasedOn(e.target.value)}
            />
          </div>
          <div>
            <FieldLabel htmlFor="pu-qty">병수</FieldLabel>
            <Input
              id="pu-qty"
              type="number"
              min={1}
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
          </div>
        </div>
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <button
              type="button"
              onClick={() => setUseForeign((prev) => !prev)}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--accent)] hover:underline"
            >
              <Globe className="h-3.5 w-3.5" />
              {useForeign ? "원화(KRW)로 입력" : "외화 구매 (JPY/USD/EUR/GBP)"}
            </button>
            {computedForeignKrw && (
              <span className="tabular-nums text-[11px] font-semibold text-[var(--accent)]">
                환산 {formatMoney(computedForeignKrw)}
              </span>
            )}
          </div>
          {useForeign && (
            <div className="grid grid-cols-3 gap-2 rounded-xl border border-[var(--accent)]/30 bg-[var(--accent-soft)]/50 p-2.5">
              <div>
                <FieldLabel htmlFor="pu-currency">통화</FieldLabel>
                <SelectField
                  id="pu-currency"
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value)}
                >
                  {FOREIGN_CURRENCIES.map((code) => (
                    <option key={code} value={code}>
                      {code}
                    </option>
                  ))}
                </SelectField>
              </div>
              <div>
                <FieldLabel htmlFor="pu-fx-price">외화 단가</FieldLabel>
                <Input
                  id="pu-fx-price"
                  type="number"
                  step="0.01"
                  min={0}
                  value={foreignUnitPrice}
                  onChange={(e) => setForeignUnitPrice(e.target.value)}
                  placeholder="12000"
                />
              </div>
              <div>
                <FieldLabel htmlFor="pu-fx-rate">환율 (원)</FieldLabel>
                <Input
                  id="pu-fx-rate"
                  type="number"
                  step="0.01"
                  min={0}
                  value={fxRate}
                  onChange={(e) => setFxRate(e.target.value)}
                  placeholder="9.2"
                />
              </div>
            </div>
          )}
          {fxProblem && (
            <p className="text-xs text-[var(--danger)]">{FOREIGN_PRICE_MESSAGES[fxProblem]}</p>
          )}
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel
              htmlFor="pu-paid"
              hint={useForeign && computedForeignKrw ? "비우면 환산가" : undefined}
            >
              병당 실구매가 (원)
            </FieldLabel>
            <Input
              id="pu-paid"
              type="number"
              min={0}
              value={unitPaidPrice}
              onChange={(e) => setUnitPaidPrice(e.target.value)}
              placeholder={computedForeignKrw ?? undefined}
            />
          </div>
          <div>
            <FieldLabel htmlFor="pu-list">병당 정가 (원)</FieldLabel>
            <Input
              id="pu-list"
              type="number"
              min={0}
              value={unitListPrice}
              onChange={(e) => setUnitListPrice(e.target.value)}
            />
          </div>
        </div>
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            취소
          </Button>
          <Button type="submit" variant="primary" loading={mutation.isPending}>
            구매 저장
          </Button>
        </div>
      </form>
    </Drawer>
  );
}
