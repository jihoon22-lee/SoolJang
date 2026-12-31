import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ArrowRight, Camera, Clock, GlassWater, ScanBarcode, Sparkles, Wine } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api, type DrinkableBottleItem } from "@/api/client";
import type { ShellQuickActions } from "@/components/AppShell";
import type { PourBottle } from "@/components/drawers/tastingForm";
import { PourButton } from "@/components/PourButton";
import { RowItem, RowList, RowSkeleton } from "@/components/RowList";
import { MoreButton } from "@/components/ui/Fold";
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
import { formatCategoryPath, formatCount, formatMoney, formatRating, formatVolume } from "@/format";
import { cn } from "@/lib/cn";
import { useViewMode } from "@/lib/viewMode";

/** 먼저 마시면 좋은 병 가운데 펼치지 않아도 보이는 병 수. */
const URGENT_SHOWN = 3;

export function HomePage({
  quickActions,
  onPourBottle,
}: {
  quickActions: ShellQuickActions;
  onPourBottle: PourBottle;
}) {
  const [viewMode, setViewMode] = useViewMode("home");
  const [moreUrgent, setMoreUrgent] = useState(false);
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
    queryFn: () => api.listDrinkSoonBottles(50),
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
      <section className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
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
        <section className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {summaryQuery.isLoading ? (
            [0, 1, 2, 3].map((k) => <Skeleton key={k} className="h-24" />)
          ) : (
            <>
              <Kpi
                label="현재 보유"
                value={formatCount(summary?.in_stock_count)}
                unit={summary && "병"}
                note={`미개봉 ${formatCount(summary?.unopened_count)} · 개봉 ${formatCount(summary?.opened_count)}`}
              />
              <Kpi
                label="보유 재고 원가"
                value={formatMoney(summary?.inventory_value_at_cost, { short: true })}
                note={`누적 실지출 ${formatMoney(summary?.paid_total, { short: true })}`}
                highlight
              />
              <Kpi
                label="소진한 병"
                value={formatCount(summary?.consumed_count)}
                unit={summary && "병"}
                note={`총 구매 ${formatCount(summary?.purchased_count)}병 · 거래처 ${formatCount(summary?.vendor_count)}곳`}
              />
              <Kpi
                label="컬렉션 평균 평점"
                value={formatRating(summary?.avg_personal_rating)}
                note={`100ml당 실구매가 ${formatMoney(summary?.avg_price_per_100ml, { short: true })}`}
              />
            </>
          )}
        </section>
      )}

      {/* Drink-Soon Priority Strip */}
      {urgentBottles.length > 0 && (
        <section className="space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
            <h2 className="font-display text-lg font-bold">
              <Clock
                aria-hidden="true"
                className="mr-1.5 inline h-4 w-4 align-[-2px] text-[var(--warn)]"
              />
              지금 먼저 마시면 좋은 병
            </h2>
            <p className="text-xs text-[var(--ink-muted)]">개봉 경과 · 잔량 기준</p>
          </div>
          <RowList label="지금 먼저 마시면 좋은 병">
            {(moreUrgent ? urgentBottles : urgentBottles.slice(0, URGENT_SHOWN)).map((bottle) => (
              <OpenBottleRow key={bottle.id} bottle={bottle} onPour={() => pour(bottle)} />
            ))}
          </RowList>
          <MoreButton
            open={moreUrgent}
            rest={urgentBottles.length - URGENT_SHOWN}
            unit="병"
            onToggle={() => setMoreUrgent(!moreUrgent)}
          />
        </section>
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
              <OpenBottleRow key={bottle.id} bottle={bottle} onPour={() => pour(bottle)} />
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
                  <Link
                    to={`/cellar/${bottle.product_id}`}
                    className="font-display block text-base font-bold wrap-anywhere hover:text-[var(--accent)]"
                  >
                    {bottle.product_name}
                  </Link>
                  <p className="text-xs text-[var(--ink-muted)]">
                    {formatCategoryPath(bottle.category_path)}
                    {bottle.storage_location_name ? ` · ${bottle.storage_location_name}` : ""}
                  </p>
                  <ShelfLifeBadge bottle={bottle} />
                </div>
                <div className="flex items-center justify-between gap-2 border-t border-[var(--border)] pt-2.5">
                  <p className="tabular-nums text-xs text-[var(--ink-muted)]">
                    {remainingText(bottle)}
                  </p>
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
                    <p className="min-w-0 text-sm font-semibold wrap-anywhere">{t.product_name}</p>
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

/** 요약 숫자 하나. 큰 금액도 좁은 칸에서 끊기거나 넘치지 않게 칸 너비에 맞춰 줄인다. */
function Kpi({
  label,
  value,
  unit,
  note,
  highlight = false,
}: {
  label: string;
  value: string;
  unit?: string | undefined;
  note: string;
  highlight?: boolean;
}) {
  return (
    <Card className="@container p-4">
      <p className="text-xs text-[var(--ink-muted)]">{label}</p>
      <p
        className={cn(
          "tabular-nums mt-1.5 text-[clamp(0.875rem,14cqi,1.5rem)] leading-8 font-bold whitespace-nowrap",
          highlight && "text-[var(--accent)]",
        )}
      >
        {value}
        {unit && <span className="ml-1 text-sm font-normal text-[var(--ink-muted)]">{unit}</span>}
      </p>
      <p className="tabular-nums mt-1 text-[11px] text-[var(--ink-muted)]">{note}</p>
    </Card>
  );
}

function OpenBottleRow({ bottle, onPour }: { bottle: DrinkableBottleItem; onPour: () => void }) {
  return (
    <RowItem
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
          <span className="tabular-nums">{remainingText(bottle)}</span>
          {bottle.storage_location_name && <span>· {bottle.storage_location_name}</span>}
        </span>
      }
      trailing={<PourButton onClick={onPour} />}
    />
  );
}

function remainingText(bottle: DrinkableBottleItem): string {
  return bottle.remaining_ml == null
    ? "잔량 미기록"
    : `잔량 ${formatVolume(bottle.remaining_ml)} / ${formatVolume(bottle.volume_ml)}`;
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
