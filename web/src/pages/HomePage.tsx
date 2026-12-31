import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ArrowRight, Camera, Clock, GlassWater, ScanBarcode, Sparkles, Wine } from "lucide-react";
import { Link } from "react-router";
import { api, type DrinkableBottleItem } from "@/api/client";
import type { ShellQuickActions } from "@/components/AppShell";
import type { PourBottle } from "@/components/drawers/tastingForm";
import { RowItem, RowList, RowSkeleton } from "@/components/RowList";
import {
  Badge,
  BottleVisual,
  Button,
  Card,
  EmptyState,
  QueryErrorState,
  Skeleton,
} from "@/components/ui/primitives";
import { ViewToggle } from "@/components/ViewToggle";
import { formatCategoryPath, formatMoney, formatRating, formatVolume } from "@/format";
import { useViewMode } from "@/lib/viewMode";

export function HomePage({
  quickActions,
  onPourBottle,
}: {
  quickActions: ShellQuickActions;
  onPourBottle: PourBottle;
}) {
  const [viewMode, setViewMode] = useViewMode("home");
  const pour = (bottle: DrinkableBottleItem) =>
    onPourBottle(bottle.id, { productId: bottle.product_id });
  const summaryQuery = useQuery({
    queryKey: ["stats", "summary"],
    queryFn: () => api.statsSummary(),
  });

  const openBottlesQuery = useInfiniteQuery({
    queryKey: ["bottles", "drinkable", "open", "pages"],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      api.listDrinkableBottles({ status: "open", limit: 12, after_id: pageParam }),
    getNextPageParam: (page) => (page.length === 12 ? page.at(-1)?.id : undefined),
  });
  const opened = openBottlesQuery.data?.pages.flat() ?? [];

  const drinkSoonQuery = useQuery({
    queryKey: ["bottles", "drink-soon"],
    queryFn: () => api.listDrinkSoonBottles(6),
  });

  const recentTastingsQuery = useQuery({
    queryKey: ["tastings", "recent"],
    queryFn: () => api.listTastings({ limit: 6 }),
  });

  const summary = summaryQuery.data;
  const urgentBottles = (drinkSoonQuery.data ?? []).filter(
    (b) => b.shelf_life_advice && b.shelf_life_advice.level !== "fresh",
  );

  return (
    <div className="space-y-7">
      {/* Hero Greeting + 4 Quick Actions */}
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-medium tracking-wider text-[var(--accent)] uppercase">
            Personal Cellar
          </p>
          <h1 className="font-display mt-1 text-2xl font-bold sm:text-3xl">
            오늘 어떤 한 잔으로 시작할까요?
          </h1>
        </div>
        <div className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
          <Button variant="primary" size="sm" onClick={quickActions.openQuickPour}>
            <GlassWater className="h-4 w-4" />한 잔 기록
          </Button>
          <Button variant="secondary" size="sm" onClick={quickActions.openQuickIntake}>
            <Camera className="h-4 w-4" />산 술 등록
          </Button>
          <Button variant="secondary" size="sm" onClick={quickActions.openBarcodeScan}>
            <ScanBarcode className="h-4 w-4" />
            매장 스캔
          </Button>
          <Button variant="secondary" size="sm" onClick={quickActions.openSommelier}>
            <Sparkles className="h-4 w-4 text-[var(--accent)]" />
            AI 소믈리에
          </Button>
        </div>
      </section>

      {/* Cellar KPI Strip */}
      {summaryQuery.isError ? (
        <QueryErrorState
          title="술장 요약 통계를 불러오지 못했습니다"
          error={summaryQuery.error}
          onRetry={() => void summaryQuery.refetch()}
        />
      ) : (
        <section className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {summaryQuery.isLoading ? (
            [0, 1, 2, 3].map((k) => <Skeleton key={k} className="h-24" />)
          ) : (
            <>
              <Card className="p-4">
                <p className="text-xs text-[var(--ink-muted)]">현재 보유</p>
                <p className="tabular-nums mt-1.5 text-2xl font-bold">
                  {summary?.in_stock_count ?? 0}
                  <span className="ml-1 text-sm font-normal text-[var(--ink-muted)]">병</span>
                </p>
                <p className="mt-1 break-keep text-[11px] text-[var(--ink-muted)]">
                  미개봉 {summary?.unopened_count ?? 0} · 개봉 {summary?.opened_count ?? 0}
                </p>
              </Card>
              <Card className="p-4">
                <p className="text-xs text-[var(--ink-muted)]">보유 재고 원가</p>
                <p className="tabular-nums mt-1.5 text-2xl font-bold text-[var(--accent)]">
                  {formatMoney(summary?.inventory_value_at_cost, { short: true })}
                </p>
                <p className="mt-1 break-keep text-[11px] text-[var(--ink-muted)]">
                  누적 실지출 {formatMoney(summary?.paid_total, { short: true })}
                </p>
              </Card>
              <Card className="p-4">
                <p className="text-xs text-[var(--ink-muted)]">소진한 병</p>
                <p className="tabular-nums mt-1.5 text-2xl font-bold">
                  {summary?.consumed_count ?? 0}
                  <span className="ml-1 text-sm font-normal text-[var(--ink-muted)]">병</span>
                </p>
                <p className="mt-1 break-keep text-[11px] text-[var(--ink-muted)]">
                  총 구매 {summary?.purchased_count ?? 0}병 · 거래처 {summary?.vendor_count ?? 0}곳
                </p>
              </Card>
              <Card className="p-4">
                <p className="text-xs text-[var(--ink-muted)]">컬렉션 평균 평점</p>
                <p className="tabular-nums mt-1.5 text-2xl font-bold">
                  {formatRating(summary?.avg_personal_rating)}
                </p>
                <p className="mt-1 break-keep text-[11px] text-[var(--ink-muted)]">
                  100ml당 실구매가{" "}
                  <span className="whitespace-nowrap">
                    {formatMoney(summary?.avg_price_per_100ml, { short: true })}
                  </span>
                </p>
              </Card>
            </>
          )}
        </section>
      )}

      {/* Drink-Soon Priority Strip */}
      {urgentBottles.length > 0 && (
        <Card className="space-y-3 border-[var(--warn)]/40 bg-[var(--warn-soft)]/50 p-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-display flex items-center gap-1.5 text-base font-bold text-[var(--ink)]">
              <Clock className="h-4 w-4 text-[var(--warn)]" />
              지금 먼저 마시면 좋은 병 ({urgentBottles.length})
            </h2>
            <span className="text-[11px] text-[var(--ink-muted)]">
              개봉 경과 · 잔량 기준 우선 추천
            </span>
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {urgentBottles.slice(0, 3).map((bottle) => (
              <div
                key={bottle.id}
                className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 py-2.5"
              >
                <div className="min-w-0">
                  <Link
                    to={`/cellar/${bottle.product_id}`}
                    className="block truncate text-sm font-semibold hover:text-[var(--accent)]"
                  >
                    {bottle.product_name}
                  </Link>
                  <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-[var(--ink-muted)]">
                    <Badge
                      tone={bottle.shelf_life_advice?.level === "drink_soon" ? "danger" : "warn"}
                    >
                      {bottle.shelf_life_advice?.label}
                    </Badge>
                    <span className="tabular-nums">잔량 {formatVolume(bottle.remaining_ml)}</span>
                  </div>
                </div>
                <Button size="sm" variant="secondary" onClick={() => pour(bottle)}>
                  한 잔
                </Button>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Open Bottles Section */}
      <section className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="font-display text-lg font-bold">지금 열려 있는 병</h2>
          <div className="flex items-center gap-3">
            <Link
              to="/cellar?in_stock=true"
              aria-label="내 셀러 전체 보기"
              className="inline-flex items-center gap-1 text-xs font-medium whitespace-nowrap text-[var(--accent)] hover:underline"
            >
              내 셀러 <ArrowRight className="h-3.5 w-3.5" />
            </Link>
            <ViewToggle mode={viewMode} onChange={setViewMode} />
          </div>
        </div>

        {openBottlesQuery.isLoading ? (
          viewMode === "list" ? (
            <RowSkeleton rows={3} />
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {[0, 1, 2].map((k) => (
                <Skeleton key={k} className="h-56" />
              ))}
            </div>
          )
        ) : openBottlesQuery.isError && !opened.length ? (
          <QueryErrorState
            title="개봉한 병을 조회하지 못했습니다"
            error={openBottlesQuery.error}
            onRetry={() => void openBottlesQuery.refetch()}
          />
        ) : opened.length === 0 ? (
          <EmptyState
            icon={<Wine className="h-8 w-8" />}
            title="아직 개봉된 병이 없습니다"
            description="내 셀러에서 병을 개봉하거나, 새 술을 등록해 첫 잔을 기록해 보세요."
            action={
              <Button variant="primary" size="sm" onClick={quickActions.openQuickIntake}>
                첫 술 등록하기
              </Button>
            }
          />
        ) : viewMode === "list" ? (
          <RowList label="열려 있는 병 목록">
            {opened.map((bottle) => (
              <RowItem
                key={bottle.id}
                title={bottle.product_name}
                to={`/cellar/${bottle.product_id}`}
                visual={{
                  coverId: bottle.cover_attachment_id,
                  categoryPath: bottle.category_path,
                  fillRatio: fillRatioOf(bottle),
                }}
                meta={
                  <span className="flex flex-wrap items-center gap-x-1.5 gap-y-1">
                    <ShelfLifeBadge bottle={bottle} />
                    <span className="tabular-nums">
                      잔량 {formatVolume(bottle.remaining_ml)} / {formatVolume(bottle.volume_ml)}
                    </span>
                    {bottle.storage_location_name && <span>· {bottle.storage_location_name}</span>}
                  </span>
                }
                trailing={<PourButton onClick={() => pour(bottle)} />}
              />
            ))}
          </RowList>
        ) : (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {opened.map((bottle) => (
              <Card key={bottle.id} className="group flex flex-col gap-3 p-3.5">
                <Link to={`/cellar/${bottle.product_id}`} className="block">
                  <BottleVisual
                    coverId={bottle.cover_attachment_id}
                    categoryPath={bottle.category_path}
                    fillRatio={fillRatioOf(bottle)}
                    alt={bottle.product_name}
                  />
                </Link>
                <div className="flex-1 space-y-1">
                  <div className="flex items-start justify-between gap-2">
                    <Link
                      to={`/cellar/${bottle.product_id}`}
                      className="font-display line-clamp-1 text-base font-bold hover:text-[var(--accent)]"
                    >
                      {bottle.product_name}
                    </Link>
                    <ShelfLifeBadge bottle={bottle} />
                  </div>
                  <p className="text-xs text-[var(--ink-muted)]">
                    {formatCategoryPath(bottle.category_path)}
                    {bottle.storage_location_name ? ` · ${bottle.storage_location_name}` : ""}
                  </p>
                </div>
                <div className="flex items-center justify-between border-t border-[var(--border)] pt-2.5">
                  <div className="tabular-nums text-xs text-[var(--ink-muted)]">
                    잔량{" "}
                    <strong className="text-[var(--ink)]">
                      {formatVolume(bottle.remaining_ml)}
                    </strong>{" "}
                    / {formatVolume(bottle.volume_ml)}
                  </div>
                  <PourButton onClick={() => pour(bottle)} />
                </div>
              </Card>
            ))}
          </div>
        )}
        {openBottlesQuery.hasNextPage && (!summary || opened.length < summary.opened_count) && (
          <Button
            variant="secondary"
            onClick={() => void openBottlesQuery.fetchNextPage()}
            loading={openBottlesQuery.isFetchingNextPage}
          >
            개봉 병 더 보기
          </Button>
        )}
      </section>

      {/* Recent Tastings Feed */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="font-display text-lg font-bold">최근 시음 기록</h2>
          <Link
            to="/tastings"
            className="inline-flex items-center gap-1 text-xs font-medium text-[var(--accent)] hover:underline"
          >
            시음 노트 모두 보기 <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>

        {recentTastingsQuery.isLoading ? (
          viewMode === "list" ? (
            <RowSkeleton rows={3} />
          ) : (
            <Skeleton className="h-32" />
          )
        ) : (recentTastingsQuery.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon={<GlassWater className="h-7 w-7" />}
            title="아직 시음 기록이 없습니다"
            description="한 잔 마실 때마다 평점과 향미 태그를 남겨 내 취향 프로필을 만들어 보세요."
          />
        ) : viewMode === "list" ? (
          <RowList label="최근 시음 목록">
            {recentTastingsQuery.data?.items.map((t) => (
              <RowItem
                key={t.id}
                title={t.product_name}
                to={`/cellar/${t.product_id}`}
                visual={{
                  photoId: t.photo_attachment_id,
                  coverId: t.cover_attachment_id,
                  categoryPath: t.category_path,
                }}
                meta={
                  <span className="tabular-nums">
                    {t.tasted_on}
                    {t.poured_ml ? ` · ${t.poured_ml}ml` : ""}
                    {t.place ? ` · ${t.place}` : ""}
                  </span>
                }
                note={t.note}
                trailing={
                  <span className="tabular-nums text-xs font-bold text-[var(--accent)]">
                    {formatRating(t.rating)}
                  </span>
                }
              />
            ))}
          </RowList>
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {recentTastingsQuery.data?.items.map((t) => (
              <Link
                key={t.id}
                to={`/cellar/${t.product_id}`}
                className="surface-card flex items-start gap-3 rounded-2xl p-3.5 transition-colors hover:border-[var(--accent)]/60"
              >
                <BottleVisual
                  photoId={t.photo_attachment_id}
                  coverId={t.cover_attachment_id}
                  categoryPath={t.category_path}
                  alt={t.product_name}
                  size="sm"
                />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <p className="truncate text-sm font-semibold">{t.product_name}</p>
                    <span className="tabular-nums shrink-0 text-xs font-bold text-[var(--accent)]">
                      {formatRating(t.rating)}
                    </span>
                  </div>
                  <p className="mt-0.5 text-xs text-[var(--ink-muted)]">
                    {t.tasted_on}
                    {t.poured_ml ? ` · ${t.poured_ml}ml` : ""}
                    {t.place ? ` · ${t.place}` : ""}
                  </p>
                  {t.note && (
                    <p className="mt-1 line-clamp-2 text-xs text-[var(--ink)]">{t.note}</p>
                  )}
                  {(t.flavor_tags?.length ?? 0) > 0 && (
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {(t.flavor_tags ?? []).slice(0, 4).map((tag) => (
                        <Badge key={tag} tone="accent">
                          #{tag}
                        </Badge>
                      ))}
                    </div>
                  )}
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function fillRatioOf(bottle: DrinkableBottleItem): number | null {
  return bottle.remaining_ml != null && bottle.volume_ml > 0
    ? bottle.remaining_ml / bottle.volume_ml
    : null;
}

function ShelfLifeBadge({ bottle }: { bottle: DrinkableBottleItem }) {
  const advice = bottle.shelf_life_advice;
  if (!advice || advice.level === "fresh") return null;
  return <Badge tone={advice.level === "drink_soon" ? "danger" : "warn"}>{advice.label}</Badge>;
}

function PourButton({ onClick }: { onClick: () => void }) {
  return (
    <Button size="sm" variant="secondary" onClick={onClick}>
      <GlassWater className="h-3.5 w-3.5 text-[var(--accent)]" />한 잔
    </Button>
  );
}
