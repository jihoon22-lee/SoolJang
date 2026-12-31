import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { api, type PeriodInsights, type Schemas, type TimeSeriesPoint } from "@/api/client";
import { Columns } from "@/components/Columns";
import { Fold } from "@/components/ui/Fold";
import { Card, Chip, SelectField, Skeleton } from "@/components/ui/primitives";
import {
  formatCount,
  formatMoney,
  formatPoints,
  formatRating,
  formatVolume,
  plainDate,
  todayLocal,
} from "@/format";
import { Loaded, NotYet, Section } from "./parts";

const PERIODS = { all: "전체 기간", year: "올해", "6m": "최근 6개월" } as const;
export type PeriodKey = keyof typeof PERIODS;
type Range = { date_from: string; date_to: string } | undefined;

function rangeOf(period: PeriodKey, now = new Date()): Range {
  if (period === "all") return undefined;
  const from =
    period === "year"
      ? new Date(now.getFullYear(), 0, 1)
      : new Date(now.getFullYear(), now.getMonth() - 5, 1);
  return { date_from: todayLocal(from), date_to: todayLocal(now) };
}

/** 날짜를 적은 기록을 기간으로 나눠 본다. */
export function Period({
  period,
  onChange,
}: {
  period: PeriodKey;
  onChange: (period: PeriodKey) => void;
}) {
  const range = rangeOf(period);
  const query = useQuery({
    queryKey: ["stats", "insights", range ?? "all"],
    queryFn: () => api.statsInsights(range),
  });
  return (
    <Section
      title="기간별 기록"
      basis={range && `${plainDate(range.date_from)}부터 산 날과 마신 날 기준`}
    >
      <div className="flex flex-wrap gap-1.5">
        {Object.entries(PERIODS).map(([key, label]) => (
          <Chip key={key} pressed={key === period} onClick={() => onChange(key as PeriodKey)}>
            {label}
          </Chip>
        ))}
      </div>
      <Loaded query={query} what="기간별 기록을" waiting={<Skeleton className="h-64" />}>
        {(insights) => <Figures insights={insights} within={range !== undefined} />}
      </Loaded>
      <Fold className="inline-flex" summary={<span>직접 나눠 보기</span>}>
        <Pivot range={range} />
      </Fold>
    </Section>
  );
}

function Figure({ label, value, basis }: { label: string; value: string; basis: string }) {
  return (
    <div className="min-w-0 py-3 first:pt-0 last:pb-0 sm:px-5 sm:py-0 sm:first:pl-0 sm:last:pr-0">
      <dt className="text-xs text-[var(--ink-muted)]">{label}</dt>
      <dd className="mt-0.5 text-xl font-bold">{value}</dd>
      <dd className="text-xs text-[var(--ink-muted)]">{basis}</dd>
    </div>
  );
}

/** `within`이면 고른 기간만의 기록이다. 산 날을 적지 않은 구매는 전체 기간의 합계에만 든다. */
function Figures({ insights, within }: { insights: PeriodInsights; within: boolean }) {
  const steps = stepsOf(insights.monthly_series);
  const { undated_purchases_count: undated, unpriced_purchases_count: unpriced } = insights;
  return (
    <div className="space-y-4">
      <Card>
        <dl className="grid divide-[var(--border)] max-sm:divide-y sm:grid-cols-3 sm:divide-x">
          <Figure
            label="쓴 돈"
            value={insights.purchases_count > 0 ? formatMoney(insights.spend_total) : "—"}
            basis={`${formatCount(insights.bottles_bought)}병 구매`}
          />
          <Figure
            label="시음"
            value={`${formatCount(insights.tastings_count)}회`}
            basis={`마신 양 ${formatVolume(insights.poured_ml_total)}`}
          />
          <Figure
            label="시음 점수의 평균"
            value={formatPoints(insights.avg_tasting_rating)}
            basis={`점수를 적은 시음 ${formatCount(insights.rated_tastings_count)}회`}
          />
        </dl>
      </Card>
      {steps.length === 0 ? (
        <NotYet>
          {within
            ? "이 기간에 산 날이나 마신 날을 적은 기록이 없습니다."
            : "산 날이나 마신 날을 적으면 달마다 쓴 돈과 마신 횟수를 보여 줍니다."}
        </NotYet>
      ) : (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <StepColumns
              title="쓴 돈"
              steps={steps}
              value={(step) => step.paid ?? 0}
              text={paidIn}
              none={
                steps.every((step) => step.bottles === 0)
                  ? "산 날을 적은 구매가 없습니다."
                  : steps.every((step) => step.paid === null)
                    ? "산 날과 값을 함께 적은 구매가 없습니다."
                    : "산 날을 적은 구매는 모두 0원입니다."
              }
            />
            <StepColumns
              title="시음 횟수"
              steps={steps}
              value={(step) => step.tastings}
              text={(step) => `${step.tastings}회`}
              none="시음 기록이 없습니다."
            />
          </div>
          <Fold className="inline-flex" summary={<span>그래프의 숫자 보기</span>}>
            <StepTable steps={steps} />
          </Fold>
        </>
      )}
      {undated + unpriced > 0 && (
        <ul className="tabular-nums space-y-1 text-xs text-[var(--ink-muted)]">
          {undated > 0 && (
            <li>
              산 날을 적지 않은 구매 {undated}건은{" "}
              {within ? "어느 기간에도 넣지 않았습니다." : "그래프에 없습니다."}
            </li>
          )}
          {unpriced > 0 && (
            <li>
              값을 적지 않은 구매 {unpriced}건은 쓴 돈에 없습니다.{" "}
              <Link
                to="/settings?tab=maintenance"
                className="-my-3.5 inline-flex min-h-11 items-center underline underline-offset-4 hover:text-[var(--ink)]"
              >
                어느 구매인지 보기
              </Link>
            </li>
          )}
        </ul>
      )}
    </div>
  );
}

/** 달마다 또는 해마다의 크기. 가장 큰 막대가 얼마인지 글로 적어 눈금을 대신한다. */
function StepColumns({
  title,
  steps,
  value,
  text,
  none,
}: {
  title: string;
  steps: Step[];
  value: (step: Step) => number;
  text: (step: Step) => string;
  /** 그릴 막대가 하나도 없는 까닭. */
  none: string;
}) {
  const every = Math.ceil(steps.length / 6);
  const top = steps.reduce((best, step) => (value(step) > value(best) ? step : best));
  return (
    <Card className="min-w-0">
      <h3 className="text-sm font-semibold">{title}</h3>
      <p className="tabular-nums text-xs text-[var(--ink-muted)]">
        {value(top) > 0 ? `가장 많은 때는 ${top.name}, ${text(top)}입니다.` : none}
      </p>
      {value(top) > 0 && (
        <div className="pt-6">
          <Columns
            className="h-32"
            items={steps.map((step, index) => ({
              key: step.key,
              value: value(step),
              tip: `${step.name} ${text(step)}`,
              tick: index % every === 0 ? step.tick : undefined,
            }))}
          />
        </div>
      )}
    </Card>
  );
}

interface Step {
  key: string;
  name: string;
  tick: string;
  /** 값을 적은 구매가 없으면 `null`. */
  paid: number | null;
  bottles: number;
  tastings: number;
  poured: number;
}

/** 두 해가 넘으면 달 대신 해로 묶는다. */
function stepsOf(series: TimeSeriesPoint[]): Step[] {
  const yearly = series.length > 24;
  const steps = new Map<string, Step>();
  for (const point of series) {
    const [year = "", month = ""] = point.month.split("-");
    const key = yearly ? year : point.month;
    const step = steps.get(key) ?? {
      key,
      name: yearly ? `${year}년` : `${year}년 ${Number(month)}월`,
      tick: yearly ? year : `${year.slice(2)}.${Number(month)}`,
      paid: null,
      bottles: 0,
      tastings: 0,
      poured: 0,
    };
    if (point.paid_total !== null) step.paid = (step.paid ?? 0) + Number(point.paid_total);
    step.bottles += point.bottle_count;
    step.tastings += point.tasting_count;
    step.poured += point.poured_ml;
    steps.set(key, step);
  }
  return [...steps.values()];
}

function paidIn({ bottles, paid }: Step): string {
  return bottles === 0 ? "구매 없음" : formatMoney(paid);
}

function StepTable({ steps }: { steps: Step[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="tabular-nums w-full text-right text-xs whitespace-nowrap">
        <thead className="border-b border-[var(--border)] text-[var(--ink-muted)]">
          <tr>
            <th scope="col" className="py-2 pr-3 text-left font-medium">
              때
            </th>
            {["쓴 돈", "산 병", "시음", "마신 양"].map((name) => (
              <th key={name} scope="col" className="py-2 pl-3 font-medium">
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-[var(--border)]">
          {steps
            .filter((step) => step.bottles + step.tastings > 0)
            .map((step) => (
              <tr key={step.key}>
                <th scope="row" className="py-2 pr-3 text-left font-medium">
                  {step.name}
                </th>
                <td className="py-2 pl-3">{paidIn(step)}</td>
                <td className="py-2 pl-3">{step.bottles}병</td>
                <td className="py-2 pl-3">{step.tastings}회</td>
                <td className="py-2 pl-3">{formatVolume(step.poured)}</td>
              </tr>
            ))}
        </tbody>
      </table>
    </div>
  );
}

const ROWS = {
  category: "주종별",
  vendor: "구매처별",
  country: "국가별",
  vintage_decade: "빈티지 연대별",
} as const;
const METRICS = {
  paid_total: "총 실지출",
  bottle_count: "구매 병수",
  avg_price_per_100ml: "평균 100ml당",
  avg_rating: "술마다 준 점수의 평균",
} as const;

function metricOf(metric: keyof typeof METRICS, value: string | null): string {
  if (value === null) return "—";
  if (metric === "bottle_count") return `${Number(value)}병`;
  return metric === "avg_rating" ? formatRating(value) : formatMoney(value, { short: true });
}

function Pivot({ range }: { range: Range }) {
  const [row, setRow] = useState<keyof typeof ROWS>("category");
  const [metric, setMetric] = useState<keyof typeof METRICS>("paid_total");
  const body: Schemas["PivotRequest"] = {
    row_dimension: row,
    metric,
    purchased_on_min: range?.date_from ?? null,
    purchased_on_max: range?.date_to ?? null,
  };
  const query = useQuery({
    queryKey: ["stats", "pivot", body],
    queryFn: () => api.statsPivot(body),
  });
  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <SelectField
          aria-label="피벗 분류 기준"
          value={row}
          onChange={(event) => setRow(event.target.value as keyof typeof ROWS)}
          className="w-36"
        >
          {Object.entries(ROWS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
        <SelectField
          aria-label="피벗 지표"
          value={metric}
          onChange={(event) => setMetric(event.target.value as keyof typeof METRICS)}
          className="w-48"
        >
          {Object.entries(METRICS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
      </div>
      <Loaded query={query} what="나눠 본 결과를" waiting={<Skeleton className="h-32" />}>
        {(found) =>
          found.length === 0 ? (
            <p className="py-4 text-center text-xs text-[var(--ink-muted)]">
              {range ? "이 기간에 산 날을 적은 구매가 없습니다." : "구매 기록이 없습니다."}
            </p>
          ) : (
            <PivotTable
              // 연대는 차례대로, 나머지는 큰 것부터 본다.
              cells={
                row === "vintage_decade"
                  ? found
                  : found.toSorted((a, b) => Number(b.value ?? -1) - Number(a.value ?? -1))
              }
              metric={metric}
            />
          )
        }
      </Loaded>
    </Card>
  );
}

function PivotTable({
  cells,
  metric,
}: {
  cells: Schemas["PivotCellOut"][];
  metric: keyof typeof METRICS;
}) {
  return (
    <table className="tabular-nums w-full text-xs">
      <thead className="border-b border-[var(--border)] text-[var(--ink-muted)]">
        <tr>
          <th scope="col" className="py-2 pr-3 text-left font-medium">
            구분
          </th>
          <th scope="col" className="px-3 py-2 text-right font-medium">
            병수
          </th>
          <th scope="col" className="py-2 pl-3 text-right font-medium">
            {METRICS[metric]}
          </th>
        </tr>
      </thead>
      <tbody className="divide-y divide-[var(--border)]">
        {cells.map((cell) => (
          // 이름이 "미상"인 곳과 적지 않은 곳을 구별한다.
          <tr key={String(cell.row_key)}>
            <th scope="row" className="py-2 pr-3 text-left font-medium wrap-anywhere">
              {cell.row_label}
            </th>
            <td className="px-3 py-2 text-right whitespace-nowrap text-[var(--ink-muted)]">
              {cell.bottle_count}병
            </td>
            <td className="py-2 pl-3 text-right font-semibold whitespace-nowrap">
              {metricOf(metric, cell.value)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
