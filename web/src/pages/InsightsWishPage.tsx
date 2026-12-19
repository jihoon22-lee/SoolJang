import * as Tabs from "@radix-ui/react-tabs";
import { useQuery } from "@tanstack/react-query";
import { Repeat2, Table2 } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import {
  Bar,
  BarChart,
  Cell,
  Pie,
  PieChart,
  PolarAngleAxis,
  PolarGrid,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "@/api/client";
import { Badge, Card, QueryErrorState, SelectField, Skeleton } from "@/components/ui/primitives";
import { formatMoney, formatRating, todayLocal } from "@/format";
import { WishlistSection } from "./WishlistSection";

const CHART_COLORS = ["#D99438", "#C45367", "#5DA0B5", "#5BA87F", "#8E90B8", "#D4AA34"];
const TOOLTIP_STYLE = {
  backgroundColor: "var(--surface-raised)",
  borderColor: "var(--border-strong)",
  borderRadius: "12px",
  color: "var(--ink)",
  fontSize: "12px",
};

export function InsightsWishPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = searchParams.get("tab") === "wishlist" ? "wishlist" : "insights";
  const [period, setPeriod] = useState<"all" | "year" | "6m">("all");
  const now = new Date();
  const dateFrom =
    period === "year"
      ? `${now.getFullYear()}-01-01`
      : period === "6m"
        ? todayLocal(new Date(now.getFullYear(), now.getMonth() - 5, 1))
        : undefined;

  const dateTo = dateFrom ? todayLocal(now) : undefined;
  const range = dateFrom ? { date_from: dateFrom, date_to: dateTo } : undefined;
  const enabled = tab === "insights";
  const insightsQuery = useQuery({
    enabled,
    queryKey: ["stats", "insights", range ?? "all"],
    queryFn: () => api.statsInsights(range),
  });

  const byCategoryQuery = useQuery({
    enabled,
    queryKey: ["stats", "by-category", range ?? "all"],
    queryFn: () => api.statsByCategory(false, range),
  });

  const rankingsQuery = useQuery({
    enabled,
    queryKey: ["stats", "rankings"],
    queryFn: () => api.statsRankings(5),
  });

  const flavorsQuery = useQuery({
    enabled,
    queryKey: ["stats", "flavors"],
    queryFn: () => api.statsFlavors(),
  });

  const rebuyQuery = useQuery({
    enabled,
    queryKey: ["stats", "rebuy-candidates"],
    queryFn: () => api.statsRebuyCandidates(6),
  });

  const [pivotRow, setPivotRow] = useState<"category" | "vendor" | "country" | "vintage_decade">(
    "category",
  );
  const [pivotMetric, setPivotMetric] = useState<
    "paid_total" | "bottle_count" | "avg_price_per_100ml" | "avg_rating"
  >("paid_total");

  const pivotQuery = useQuery({
    enabled,
    queryKey: ["stats", "pivot", pivotRow, pivotMetric, range ?? "all"],
    queryFn: () =>
      api.statsPivot({
        row_dimension: pivotRow,
        metric: pivotMetric,
        purchased_on_min: dateFrom ?? null,
        purchased_on_max: dateTo ?? null,
      }),
  });

  const insights = insightsQuery.data;
  const monthlyData = (insights?.monthly_series ?? []).map((p) => ({
    month: p.month.slice(2),
    지출만원: p.paid_total == null ? null : Number(p.paid_total) / 10000,
    시음횟수: p.tasting_count,
  }));

  const categoryPieData = (byCategoryQuery.data ?? [])
    .filter((c) => Number(c.total_spend ?? 0) > 0)
    .map((c) => ({
      name: c.name,
      value: Number(c.total_spend),
      key: c.category_id ?? c.name,
    }));

  const sensoryRadarData = (flavorsQuery.data?.sensory_averages ?? []).map((s) => ({
    axis: s.label,
    score: s.average == null ? null : Number(s.average),
  }));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold">인사이트 & 위시리스트</h1>
        <p className="text-xs text-[var(--ink-muted)]">
          지출·음용 패턴, 내 취향 향미 프로필, 사고 싶은 술 목록을 관리합니다
        </p>
      </div>

      <Tabs.Root
        value={tab}
        onValueChange={(value) => {
          const next = new URLSearchParams(searchParams);
          if (value === "wishlist") next.set("tab", value);
          else next.delete("tab");
          setSearchParams(next, { replace: true });
        }}
        className="space-y-5"
      >
        <Tabs.List className="flex gap-1 border-b border-[var(--border)]">
          <Tabs.Trigger
            value="insights"
            className="min-h-11 border-b-2 border-transparent px-4 py-2.5 text-sm font-medium text-[var(--ink-muted)] data-[state=active]:border-[var(--accent)] data-[state=active]:text-[var(--accent)]"
          >
            인사이트 · 취향
          </Tabs.Trigger>
          <Tabs.Trigger
            value="wishlist"
            className="min-h-11 border-b-2 border-transparent px-4 py-2.5 text-sm font-medium text-[var(--ink-muted)] data-[state=active]:border-[var(--accent)] data-[state=active]:text-[var(--accent)]"
          >
            위시리스트
          </Tabs.Trigger>
        </Tabs.List>

        <Tabs.Content value="insights" className="space-y-6">
          {/* Period Filter */}
          <div className="flex gap-1.5">
            {[
              { id: "all", label: "전체 기간" },
              { id: "year", label: "올해" },
              { id: "6m", label: "최근 6개월" },
            ].map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setPeriod(p.id as "all" | "year" | "6m")}
                aria-pressed={period === p.id}
                className={`min-h-11 rounded-full px-3 py-1 text-xs font-medium ${
                  period === p.id
                    ? "bg-[var(--accent)] text-[var(--accent-ink)]"
                    : "bg-[var(--surface-raised)] text-[var(--ink-muted)] hover:text-[var(--ink)]"
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>

          <p className="text-xs text-[var(--ink-muted)]">
            {dateFrom
              ? `${dateFrom} ~ ${dateTo} · 구매일·시음일 기준`
              : "전체 기간 · 월별 차트는 날짜를 기록한 항목만 표시합니다."}
          </p>

          {/* Period KPIs */}
          {insightsQuery.isError ? (
            <QueryErrorState
              title="인사이트 데이터를 불러오지 못했습니다"
              error={insightsQuery.error}
              onRetry={() => void insightsQuery.refetch()}
            />
          ) : insightsQuery.isLoading ? (
            <Skeleton className="h-24" />
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Card className="p-4">
                <p className="text-xs text-[var(--ink-muted)]">기간 실지출</p>
                <p className="tabular-nums mt-1 text-xl font-bold text-[var(--accent)]">
                  {formatMoney(insights?.spend_total, { short: true })}
                </p>
                <p className="text-[11px] text-[var(--ink-muted)]">
                  {insights?.bottles_bought ?? 0}병 구매
                </p>
              </Card>
              <Card className="p-4">
                <p className="text-xs text-[var(--ink-muted)]">기간 시음</p>
                <p className="tabular-nums mt-1 text-xl font-bold">
                  {insights?.tastings_count ?? 0}회
                </p>
                <p className="text-[11px] text-[var(--ink-muted)]">
                  총 {(insights?.poured_ml_total ?? 0).toLocaleString("ko-KR")}ml
                </p>
              </Card>
              <Card className="p-4">
                <p className="text-xs text-[var(--ink-muted)]">평균 시음 평점</p>
                <p className="tabular-nums mt-1 text-xl font-bold">
                  {formatRating(insights?.avg_tasting_rating)}
                </p>
              </Card>
              <Card className="p-4">
                <p className="text-xs text-[var(--ink-muted)]">정리 필요 항목 · 전체</p>
                <p className="tabular-nums mt-1 text-xl font-bold">
                  {(insights?.missing_price_purchases_count ?? 0) +
                    (insights?.unrated_in_stock_count ?? 0)}
                  건
                </p>
                <p className="text-[11px] text-[var(--ink-muted)]">
                  전체 가격 미기록 {insights?.missing_price_purchases_count ?? 0} · 현재 보유 미평가{" "}
                  {insights?.unrated_in_stock_count ?? 0}
                </p>
              </Card>
            </div>
          )}

          {/* Charts Row 1: Monthly Spend & Category Donut */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card className="p-4">
              <h2 className="font-display mb-3 text-base font-bold">
                월별 지출 (만원) · 시음 추이
              </h2>
              {insightsQuery.isError ? (
                <p className="text-sm">월별 기록을 불러오지 못했습니다.</p>
              ) : insightsQuery.isPending ? (
                <Skeleton className="h-52" />
              ) : monthlyData.length === 0 ? (
                <p className="py-12 text-center text-xs text-[var(--ink-muted)]">
                  구매일·시음일이 있는 기록이 쌓이면 차트가 표시됩니다.
                </p>
              ) : (
                <div className="h-60 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={monthlyData}>
                      <XAxis dataKey="month" tick={{ fontSize: 11, fill: "var(--ink-muted)" }} />
                      <YAxis
                        yAxisId="spend"
                        orientation="left"
                        tick={{ fontSize: 11, fill: "#D99438" }}
                      />
                      <YAxis
                        yAxisId="tastings"
                        orientation="right"
                        allowDecimals={false}
                        tick={{ fontSize: 11, fill: "#5DA0B5" }}
                      />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Bar
                        yAxisId="spend"
                        dataKey="지출만원"
                        fill="#D99438"
                        radius={[6, 6, 0, 0]}
                      />
                      <Bar
                        yAxisId="tastings"
                        dataKey="시음횟수"
                        fill="#5DA0B5"
                        radius={[6, 6, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>

            <Card className="p-4">
              <h2 className="font-display mb-3 text-base font-bold">주종별 실지출 비중</h2>
              {byCategoryQuery.isError ? (
                <QueryErrorState
                  title="주종별 지출을 불러오지 못했습니다"
                  error={byCategoryQuery.error}
                  onRetry={() => void byCategoryQuery.refetch()}
                />
              ) : byCategoryQuery.isPending ? (
                <Skeleton className="h-52" />
              ) : categoryPieData.length === 0 ? (
                <p className="py-12 text-center text-xs text-[var(--ink-muted)]">
                  주종별 지출 데이터가 없습니다.
                </p>
              ) : (
                <div className="space-y-3">
                  <div className="h-52 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={categoryPieData}
                          dataKey="value"
                          nameKey="name"
                          innerRadius={48}
                          outerRadius={82}
                          paddingAngle={2}
                        >
                          {categoryPieData.map((entry, idx) => (
                            <Cell
                              key={entry.key}
                              fill={CHART_COLORS[idx % CHART_COLORS.length] ?? "#D99438"}
                            />
                          ))}
                        </Pie>
                        <Tooltip
                          contentStyle={TOOLTIP_STYLE}
                          formatter={(val) => formatMoney(Number(val), { short: true })}
                        />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="flex flex-wrap gap-2 text-xs">
                    {categoryPieData.map((entry, idx) => (
                      <span key={entry.key} className="inline-flex items-center gap-1.5">
                        <span
                          className="h-2.5 w-2.5 rounded-full"
                          style={{
                            backgroundColor: CHART_COLORS[idx % CHART_COLORS.length] ?? "#D99438",
                          }}
                        />
                        <span className="text-[var(--ink-muted)]">{entry.name}</span>
                        <span className="tabular-nums font-medium">
                          {formatMoney(entry.value, { short: true })}
                        </span>
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </Card>
          </div>

          {/* Custom Pivot Explorer */}
          <Card className="space-y-3 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-display flex items-center gap-1.5 text-base font-bold">
                <Table2 className="h-4 w-4 text-[var(--accent)]" />
                커스텀 피벗 탐색기
              </h2>
              <div className="flex flex-wrap gap-2">
                <SelectField
                  aria-label="피벗 분류 기준"
                  value={pivotRow}
                  onChange={(e) =>
                    setPivotRow(
                      e.target.value as "category" | "vendor" | "country" | "vintage_decade",
                    )
                  }
                  className="h-8 w-32 text-xs"
                >
                  <option value="category">주종별</option>
                  <option value="vendor">구매처별</option>
                  <option value="country">국가별</option>
                  <option value="vintage_decade">빈티지 연대별</option>
                </SelectField>
                <SelectField
                  aria-label="피벗 지표"
                  value={pivotMetric}
                  onChange={(e) =>
                    setPivotMetric(
                      e.target.value as
                        | "paid_total"
                        | "bottle_count"
                        | "avg_price_per_100ml"
                        | "avg_rating",
                    )
                  }
                  className="h-8 w-36 text-xs"
                >
                  <option value="paid_total">총 실지출</option>
                  <option value="bottle_count">구매 병수</option>
                  <option value="avg_price_per_100ml">평균 100ml당</option>
                  <option value="avg_rating">평균 평점</option>
                </SelectField>
              </div>
            </div>
            <p className="text-xs text-[var(--ink-muted)]">
              구매일 기준 · {dateFrom ? `${dateFrom} ~ ${dateTo}` : "전체 기간"}
            </p>
            {pivotQuery.isError ? (
              <QueryErrorState
                title="피벗을 불러오지 못했습니다"
                error={pivotQuery.error}
                onRetry={() => void pivotQuery.refetch()}
              />
            ) : pivotQuery.isPending ? (
              <Skeleton className="h-32" />
            ) : (pivotQuery.data?.length ?? 0) === 0 ? (
              <p className="py-4 text-center text-xs text-[var(--ink-muted)]">
                표시할 집계 데이터가 없습니다.
              </p>
            ) : (
              <div className="max-h-96 overflow-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[var(--border)] text-[var(--ink-muted)]">
                    <tr>
                      <th className="py-2 pr-3">구분</th>
                      <th className="px-3 py-2 text-right">병수</th>
                      <th className="py-2 pl-3 text-right">집계값</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]">
                    {pivotQuery.data.map((cell) => (
                      <tr key={`${cell.row_key ?? cell.row_label}-${cell.column_key ?? ""}`}>
                        <td className="py-2 pr-3 font-medium">{cell.row_label}</td>
                        <td className="tabular-nums px-3 py-2 text-right text-[var(--ink-muted)]">
                          {cell.bottle_count}병
                        </td>
                        <td className="tabular-nums py-2 pl-3 text-right font-semibold text-[var(--accent)]">
                          {cell.value === null
                            ? "—"
                            : pivotMetric === "bottle_count"
                              ? `${cell.value}병`
                              : pivotMetric === "avg_rating"
                                ? formatRating(cell.value)
                                : formatMoney(cell.value, { short: true })}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <h2 className="font-display text-lg font-bold">취향 · 전체 기간</h2>
          {flavorsQuery.isError ? (
            <QueryErrorState
              title="취향을 불러오지 못했습니다"
              error={flavorsQuery.error}
              onRetry={() => void flavorsQuery.refetch()}
            />
          ) : flavorsQuery.isPending ? (
            <Skeleton className="h-32" />
          ) : (
            <>
              {/* Charts Row 2: Flavor Profile & Sensory Radar */}
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <Card className="p-4">
                  <h2 className="font-display mb-3 text-base font-bold">내 취향 5축 감각 프로필</h2>
                  {sensoryRadarData.every((d) => d.score == null || d.score === 0) ? (
                    <p className="py-12 text-center text-xs text-[var(--ink-muted)]">
                      시음 기록에 5축 감각 점수를 남기면 취향 레이더가 완성됩니다.
                    </p>
                  ) : (
                    <div className="h-60 w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <RadarChart data={sensoryRadarData}>
                          <PolarGrid stroke="var(--border-strong)" />
                          <PolarAngleAxis
                            dataKey="axis"
                            tick={{ fontSize: 11, fill: "var(--ink-muted)" }}
                          />
                          <Radar
                            dataKey="score"
                            stroke="#D99438"
                            fill="#D99438"
                            fillOpacity={0.35}
                          />
                          <Tooltip contentStyle={TOOLTIP_STYLE} />
                        </RadarChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </Card>

                <Card className="p-4">
                  <h2 className="font-display mb-3 text-base font-bold">자주 느낀 향미 TOP</h2>
                  {(flavorsQuery.data?.top_flavors.length ?? 0) === 0 ? (
                    <p className="py-12 text-center text-xs text-[var(--ink-muted)]">
                      시음 기록에 향미 태그를 추가해 보세요.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {flavorsQuery.data?.top_flavors.slice(0, 8).map((f) => (
                        <div key={f.tag} className="flex items-center justify-between text-xs">
                          <Badge tone="accent">#{f.tag}</Badge>
                          <div className="tabular-nums flex items-center gap-3 text-[var(--ink-muted)]">
                            <span>{f.count}회</span>
                            {f.avg_rating != null && (
                              <span className="font-semibold text-[var(--ink)]">
                                평균 {f.avg_rating}점
                              </span>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </Card>
              </div>
            </>
          )}
          {/* Rebuy Candidates */}
          {rebuyQuery.isError && (
            <QueryErrorState
              title="재구매 후보를 불러오지 못했습니다"
              error={rebuyQuery.error}
              onRetry={() => void rebuyQuery.refetch()}
            />
          )}
          {(rebuyQuery.data?.length ?? 0) > 0 && (
            <Card className="space-y-3 p-4">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-display flex items-center gap-1.5 text-base font-bold">
                  <Repeat2 className="h-4 w-4 text-[var(--accent)]" />다 마신 인생술 · 재구매 추천
                  후보
                </h2>
                <span className="text-xs text-[var(--ink-muted)]">
                  전체 기간 평점 8점 이상 · 1병 이상 소진 · 현재 재고 0병
                </span>
              </div>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {rebuyQuery.data?.map((cand) => (
                  <Link
                    key={cand.product_id}
                    to={`/cellar/${cand.product_id}`}
                    className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)]/50 px-3 py-2.5 transition-colors hover:border-[var(--accent)]"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold">{cand.product_name}</p>
                      <p className="tabular-nums text-[11px] text-[var(--ink-muted)]">
                        소진 {cand.consumed_count}병 ·{" "}
                        {cand.avg_paid_price != null
                          ? `평단가 ${formatMoney(cand.avg_paid_price, { short: true })}`
                          : "가격 미기록"}
                      </p>
                    </div>
                    <Badge tone="accent">{formatRating(cand.effective_rating)}</Badge>
                  </Link>
                ))}
              </div>
            </Card>
          )}

          {/* Rankings */}
          <h2 className="font-display text-lg font-bold">순위 · 전체 기간</h2>
          {rankingsQuery.isError && (
            <QueryErrorState
              title="순위를 불러오지 못했습니다"
              error={rankingsQuery.error}
              onRetry={() => void rankingsQuery.refetch()}
            />
          )}
          {rankingsQuery.data && (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {[
                {
                  title: "최고 평점 TOP 5",
                  items: rankingsQuery.data.by_personal_rating,
                  fmt: (v: string) => formatRating(v),
                },
                {
                  title: "가성비 TOP 5 (실구매 기준)",
                  items: rankingsQuery.data.by_value_for_money,
                  fmt: (v: string) => `${Number(v).toFixed(2)}점/만원`,
                },
                {
                  title: "병당 실구매가 TOP 5",
                  items: rankingsQuery.data.by_bottle_price,
                  fmt: (v: string) => formatMoney(v, { short: true }),
                },
                {
                  title: "100ml당 실구매가 TOP 5",
                  items: rankingsQuery.data.by_price_per_100ml,
                  fmt: (v: string) => formatMoney(v, { short: true }),
                },
              ].map((block) => {
                const blockItems = block.items ?? [];
                return (
                  <Card key={block.title} className="p-4">
                    <h3 className="font-display mb-3 text-base font-bold">{block.title}</h3>
                    {blockItems.length === 0 ? (
                      <p className="text-xs text-[var(--ink-muted)]">데이터 없음</p>
                    ) : (
                      <ol className="space-y-2">
                        {blockItems.map((entry, idx) => (
                          <li
                            key={entry.product_id}
                            className="flex items-center justify-between gap-2 text-sm"
                          >
                            <Link
                              to={`/cellar/${entry.product_id}`}
                              className="truncate hover:text-[var(--accent)]"
                            >
                              <span className="tabular-nums mr-2 text-xs text-[var(--ink-muted)]">
                                {idx + 1}.
                              </span>
                              {entry.product_name}
                            </Link>
                            <span className="tabular-nums shrink-0 text-xs font-semibold text-[var(--accent)]">
                              {block.fmt(entry.value)}
                            </span>
                          </li>
                        ))}
                      </ol>
                    )}
                  </Card>
                );
              })}
            </div>
          )}
        </Tabs.Content>

        <Tabs.Content value="wishlist">
          <WishlistSection />
        </Tabs.Content>
      </Tabs.Root>
    </div>
  );
}
