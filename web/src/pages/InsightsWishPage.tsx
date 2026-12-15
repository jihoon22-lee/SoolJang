import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ExternalLink,
  Heart,
  Plus,
  Repeat2,
  ShoppingBag,
  Sparkles,
  Table2,
  Trash2,
} from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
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
import { ApiError, api, type ProductLookupResult, type WishlistItem } from "@/api/client";
import { ConfirmDialog, Modal } from "@/components/ui/ModalDrawer";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  FieldLabel,
  Input,
  QueryErrorState,
  SelectField,
  Skeleton,
  Textarea,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatMoney, formatRating, safeHttpUrl, todayLocal } from "@/format";

const CHART_COLORS = ["#D99438", "#C45367", "#5DA0B5", "#5BA87F", "#8E90B8", "#D4AA34"];
const TOOLTIP_STYLE = {
  backgroundColor: "var(--surface-raised)",
  borderColor: "var(--border-strong)",
  borderRadius: "12px",
  color: "var(--ink)",
  fontSize: "12px",
};

export function InsightsWishPage() {
  const [searchParams] = useSearchParams();
  const initialTab = searchParams.get("tab") === "wishlist" ? "wishlist" : "insights";
  const [period, setPeriod] = useState<"all" | "year" | "6m">("all");
  const now = new Date();
  const dateFrom =
    period === "year"
      ? `${now.getFullYear()}-01-01`
      : period === "6m"
        ? todayLocal(new Date(now.getFullYear(), now.getMonth() - 5, 1))
        : undefined;

  const insightsQuery = useQuery({
    queryKey: ["stats", "insights", period, dateFrom ?? "all"],
    queryFn: () => api.statsInsights(dateFrom ? { date_from: dateFrom } : undefined),
  });

  const byCategoryQuery = useQuery({
    queryKey: ["stats", "by-category"],
    queryFn: () => api.statsByCategory(false),
  });

  const rankingsQuery = useQuery({
    queryKey: ["stats", "rankings"],
    queryFn: () => api.statsRankings(5),
  });

  const flavorsQuery = useQuery({
    queryKey: ["stats", "flavors"],
    queryFn: () => api.statsFlavors(),
  });

  const rebuyQuery = useQuery({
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
    queryKey: ["stats", "pivot", pivotRow, pivotMetric, dateFrom ?? "all"],
    queryFn: () =>
      api.statsPivot({
        row_dimension: pivotRow,
        metric: pivotMetric,
        purchased_on_min: dateFrom ?? null,
      }),
  });

  const insights = insightsQuery.data;
  const monthlyData = (insights?.monthly_series ?? []).map((p) => ({
    month: p.month.slice(2),
    지출만원: Math.round(Number(p.paid_total ?? 0) / 10000),
    시음횟수: p.tasting_count,
  }));

  const categoryPieData = (byCategoryQuery.data ?? [])
    .filter((c) => Number(c.total_spend ?? 0) > 0)
    .map((c) => ({
      name: c.name,
      value: Math.round(Number(c.total_spend ?? 0)),
    }));

  const sensoryRadarData = (flavorsQuery.data?.sensory_averages ?? []).map((s) => ({
    axis: s.label,
    score: Number(s.average ?? 0),
  }));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold">인사이트 & 위시리스트</h1>
        <p className="text-xs text-[var(--ink-muted)]">
          지출·음용 패턴, 내 취향 향미 프로필, 사고 싶은 술 목록을 관리합니다
        </p>
      </div>

      <Tabs.Root defaultValue={initialTab} className="space-y-5">
        <Tabs.List className="flex gap-1 border-b border-[var(--border)]">
          <Tabs.Trigger
            value="insights"
            className="border-b-2 border-transparent px-4 py-2.5 text-sm font-medium text-[var(--ink-muted)] data-[state=active]:border-[var(--accent)] data-[state=active]:text-[var(--accent)]"
          >
            인사이트 · 취향
          </Tabs.Trigger>
          <Tabs.Trigger
            value="wishlist"
            className="border-b-2 border-transparent px-4 py-2.5 text-sm font-medium text-[var(--ink-muted)] data-[state=active]:border-[var(--accent)] data-[state=active]:text-[var(--accent)]"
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
                className={`rounded-full px-3 py-1 text-xs font-medium ${
                  period === p.id
                    ? "bg-[var(--accent)] text-[var(--accent-ink)]"
                    : "bg-[var(--surface-raised)] text-[var(--ink-muted)] hover:text-[var(--ink)]"
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>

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
                <p className="text-xs text-[var(--ink-muted)]">정리 필요 항목</p>
                <p className="tabular-nums mt-1 text-xl font-bold">
                  {(insights?.missing_price_purchases_count ?? 0) +
                    (insights?.unrated_in_stock_count ?? 0)}
                  건
                </p>
                <p className="text-[11px] text-[var(--ink-muted)]">
                  가격미기록 {insights?.missing_price_purchases_count ?? 0} · 미평가{" "}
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
              {monthlyData.length === 0 ? (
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
              {categoryPieData.length === 0 ? (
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
                              key={entry.name}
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
                    {categoryPieData.slice(0, 6).map((entry, idx) => (
                      <span key={entry.name} className="inline-flex items-center gap-1.5">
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

          {/* Charts Row 2: Flavor Profile & Sensory Radar */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card className="p-4">
              <h2 className="font-display mb-3 text-base font-bold">내 취향 5축 감각 프로필</h2>
              {sensoryRadarData.every((d) => d.score === 0) ? (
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
                      <Radar dataKey="score" stroke="#D99438" fill="#D99438" fillOpacity={0.35} />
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
                        {f.avg_rating && (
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

          {/* Rebuy Candidates */}
          {(rebuyQuery.data?.length ?? 0) > 0 && (
            <Card className="space-y-3 p-4">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-display flex items-center gap-1.5 text-base font-bold">
                  <Repeat2 className="h-4 w-4 text-[var(--accent)]" />다 마신 인생술 · 재구매 추천
                  후보
                </h2>
                <span className="text-xs text-[var(--ink-muted)]">
                  평점 8점 이상 · 현재 재고 0병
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
                        {cand.avg_paid_price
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
            {(pivotQuery.data?.length ?? 0) === 0 ? (
              <p className="py-4 text-center text-xs text-[var(--ink-muted)]">
                표시할 집계 데이터가 없습니다.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[var(--border)] text-[var(--ink-muted)]">
                    <tr>
                      <th className="py-2 pr-3">구분</th>
                      <th className="px-3 py-2 text-right">병수</th>
                      <th className="py-2 pl-3 text-right">집계값</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]">
                    {(pivotQuery.data ?? []).slice(0, 10).map((cell) => (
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

          {/* Rankings */}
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

function WishlistSection() {
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();

  const [name, setName] = useState("");
  const [targetPrice, setTargetPrice] = useState("");
  const [referenceUrl, setReferenceUrl] = useState("");
  const [note, setNote] = useState("");
  const [converting, setConverting] = useState<WishlistItem | null>(null);
  const [deletingWishId, setDeletingWishId] = useState<string | null>(null);
  const [aiPreview, setAiPreview] = useState<{ itemId: string; data: ProductLookupResult } | null>(
    null,
  );

  const wishQuery = useQuery({
    queryKey: ["wishlist"],
    queryFn: () => api.listWishlist({ include_archived: false }),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api.createWishlist({
        name: name.trim(),
        target_price: targetPrice || null,
        currency: "KRW",
        reference_urls: referenceUrl.trim() ? [referenceUrl.trim()] : [],
        note: note.trim() || null,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wishlist"] });
      setName("");
      setTargetPrice("");
      setReferenceUrl("");
      setNote("");
      toast.success("위시리스트에 추가했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "추가 실패"),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteWishlist(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wishlist"] });
      setDeletingWishId(null);
      toast.success("위시리스트에서 삭제했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "삭제 실패"),
  });

  const aiLookupMutation = useMutation({
    mutationFn: async (item: WishlistItem) => ({
      itemId: item.id,
      data: await api.aiLookupProduct({ query: item.name, use_web_search: true }),
    }),
    onSuccess: (res) => setAiPreview(res),
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "AI 시세 조회 실패"),
  });

  const handleAdd = (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    createMutation.mutate();
  };

  return (
    <div className="space-y-5">
      <Card className="p-4">
        <h2 className="font-display mb-3 text-base font-bold">사고 싶은 술 추가</h2>
        <form onSubmit={handleAdd} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <FieldLabel htmlFor="wish-name">술 이름 *</FieldLabel>
            <Input
              id="wish-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="예: 스프링뱅크 15년"
              required
            />
          </div>
          <div>
            <FieldLabel htmlFor="wish-price">목표가 (원)</FieldLabel>
            <Input
              id="wish-price"
              type="number"
              min={0}
              value={targetPrice}
              onChange={(e) => setTargetPrice(e.target.value)}
              placeholder="220000"
            />
          </div>
          <div>
            <FieldLabel htmlFor="wish-url">참고 링크</FieldLabel>
            <Input
              id="wish-url"
              type="url"
              value={referenceUrl}
              onChange={(e) => setReferenceUrl(e.target.value)}
              placeholder="https://..."
            />
          </div>
          <div>
            <FieldLabel htmlFor="wish-note">메모</FieldLabel>
            <Textarea
              id="wish-note"
              rows={1}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="면세점·보틀샵 확인 메모"
            />
          </div>
          <div className="sm:col-span-2 flex justify-end">
            <Button type="submit" variant="primary" size="sm" loading={createMutation.isPending}>
              <Plus className="h-4 w-4" />
              위시리스트 담기
            </Button>
          </div>
        </form>
      </Card>

      {wishQuery.isError ? (
        <QueryErrorState
          title="위시리스트를 불러오지 못했습니다"
          error={wishQuery.error}
          onRetry={() => void wishQuery.refetch()}
        />
      ) : (wishQuery.data?.length ?? 0) === 0 ? (
        <EmptyState
          icon={<Heart className="h-8 w-8" />}
          title="위시리스트가 비어 있습니다"
          description="눈여겨본 술과 목표가를 기록해 두면 매장에서 비교하고 바로 구매 전환할 수 있습니다."
        />
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {wishQuery.data?.map((item) => (
            <Card key={item.id} className="space-y-3 p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="font-display text-base font-bold">{item.name}</h3>
                  {item.target_price && (
                    <p className="tabular-nums text-xs font-semibold text-[var(--accent)]">
                      목표가 {formatMoney(item.target_price, { short: true })}
                    </p>
                  )}
                </div>
                <div className="flex items-center gap-1">
                  {(() => {
                    const safeHref = safeHttpUrl(item.reference_urls?.[0]);
                    return safeHref ? (
                      <a
                        href={safeHref}
                        target="_blank"
                        rel="noopener noreferrer"
                        aria-label="참고 링크 열기"
                        className="rounded p-1.5 text-[var(--ink-muted)] hover:text-[var(--accent)]"
                      >
                        <ExternalLink className="h-4 w-4" />
                      </a>
                    ) : null;
                  })()}
                  <button
                    type="button"
                    aria-label="위시 삭제"
                    onClick={() => setDeletingWishId(item.id)}
                    className="rounded p-1.5 text-[var(--ink-muted)] hover:text-[var(--danger)]"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
              {item.note && <p className="text-xs text-[var(--ink-muted)]">{item.note}</p>}

              {aiPreview?.itemId === item.id && (
                <div className="space-y-1.5 rounded-xl bg-[var(--accent-soft)] p-3 text-xs">
                  <p className="font-semibold text-[var(--accent)]">
                    AI 시세 요약 ({aiPreview.data.provider})
                  </p>
                  <p className="leading-relaxed">{aiPreview.data.summary}</p>
                  {(aiPreview.data.market_price_min_krw || aiPreview.data.market_price_max_krw) && (
                    <p className="tabular-nums font-medium">
                      시세: {formatMoney(aiPreview.data.market_price_min_krw, { short: true })} ~{" "}
                      {formatMoney(aiPreview.data.market_price_max_krw, { short: true })}
                    </p>
                  )}
                  {(aiPreview.data.sources?.length ?? 0) > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {(aiPreview.data.sources ?? []).slice(0, 3).map((src) => {
                        const href = safeHttpUrl(src.url);
                        if (!href) return null;
                        return (
                          <a
                            key={href}
                            href={href}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="rounded bg-[var(--surface)] px-2 py-0.5 text-[11px] text-[var(--accent)] underline"
                          >
                            {src.domain || src.title || "출처"}
                          </a>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}

              <div className="flex flex-wrap gap-2 pt-1">
                <Button
                  size="sm"
                  variant="secondary"
                  loading={aiLookupMutation.isPending && aiLookupMutation.variables?.id === item.id}
                  onClick={() => aiLookupMutation.mutate(item)}
                >
                  <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
                  AI 시세 조회
                </Button>
                <Button size="sm" variant="primary" onClick={() => setConverting(item)}>
                  <ShoppingBag className="h-3.5 w-3.5" />
                  구매 전환
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}

      {converting && (
        <ConvertWishlistModal
          item={converting}
          onClose={() => setConverting(null)}
          onConverted={(productId) => {
            setConverting(null);
            qc.invalidateQueries({ queryKey: ["wishlist"] });
            qc.invalidateQueries({ queryKey: ["products"] });
            qc.invalidateQueries({ queryKey: ["purchases"] });
            qc.invalidateQueries({ queryKey: ["bottles"] });
            qc.invalidateQueries({ queryKey: ["stats"] });
            toast.success("위시리스트를 내 술장 구매로 전환했습니다");
            navigate(`/cellar/${productId}`);
          }}
        />
      )}

      <ConfirmDialog
        open={Boolean(deletingWishId)}
        onOpenChange={(o) => !o && setDeletingWishId(null)}
        title="위시리스트 항목을 삭제할까요?"
        description="삭제된 항목은 목록에서 즉시 제거됩니다."
        loading={deleteMutation.isPending}
        onConfirm={() => {
          if (deletingWishId) deleteMutation.mutate(deletingWishId);
        }}
      />
    </div>
  );
}

function ConvertWishlistModal({
  item,
  onClose,
  onConverted,
}: {
  item: WishlistItem;
  onClose: () => void;
  onConverted: (productId: string) => void;
}) {
  const toast = useToast();
  const [volumeMl, setVolumeMl] = useState(String(item.volume_ml ?? 700));
  const [quantity, setQuantity] = useState("1");
  const [paidPrice, setPaidPrice] = useState(item.target_price ?? "");
  const [purchasedOn, setPurchasedOn] = useState(todayLocal());

  const mutation = useMutation({
    mutationFn: () =>
      api.convertWishlist(item.id, {
        volume_ml: Number(volumeMl) || 700,
        quantity: Math.max(1, Number(quantity) || 1),
        unit_paid_price: paidPrice || null,
        purchased_on: purchasedOn || null,
      }),
    onSuccess: (res) => onConverted(res.product_id),
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "전환 실패"),
  });

  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={`구매 전환: ${item.name}`} size="sm">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
        className="space-y-3"
      >
        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="conv-vol">용량 (ml)</FieldLabel>
            <Input
              id="conv-vol"
              type="number"
              value={volumeMl}
              onChange={(e) => setVolumeMl(e.target.value)}
            />
          </div>
          <div>
            <FieldLabel htmlFor="conv-qty">병수</FieldLabel>
            <Input
              id="conv-qty"
              type="number"
              min={1}
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="conv-paid">병당 실구매가 (원)</FieldLabel>
            <Input
              id="conv-paid"
              type="number"
              min={0}
              value={paidPrice}
              onChange={(e) => setPaidPrice(e.target.value)}
            />
          </div>
          <div>
            <FieldLabel htmlFor="conv-date">구매일</FieldLabel>
            <Input
              id="conv-date"
              type="date"
              value={purchasedOn}
              onChange={(e) => setPurchasedOn(e.target.value)}
            />
          </div>
        </div>
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={onClose}>
            취소
          </Button>
          <Button type="submit" variant="primary" loading={mutation.isPending}>
            내 술장에 추가
          </Button>
        </div>
      </form>
    </Modal>
  );
}
