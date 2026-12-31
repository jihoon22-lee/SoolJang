import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api, type Schemas } from "@/api/client";
import { Card, QueryErrorState, Skeleton } from "@/components/ui/primitives";
import { formatMoney, formatPoints } from "@/format";
import { cn } from "@/lib/cn";
import { NotYet } from "./parts";

type Entry = Schemas["RankingEntryOut"];
/** 점수마다 이름을 이만큼만 늘어놓는다. */
const NAMES = 12;
/** 사진 없이 이름만 있는 링크라 휴대폰에서는 누를 자리를 넓힌다. */
const TAP = "inline-flex min-h-11 min-w-0 items-center break-keep md:min-h-0";

/** 점수가 같은 술은 순서를 매기지 않고 함께 보인다. */
export function Rankings() {
  const query = useQuery({
    queryKey: ["stats", "rankings"],
    queryFn: () => api.statsRankings(10),
  });
  if (query.isPending) return <Skeleton className="h-40" />;
  if (!query.data)
    return (
      <QueryErrorState
        title="순위를 불러오지 못했습니다"
        error={query.error}
        onRetry={() => void query.refetch()}
      />
    );
  const {
    by_personal_rating: rated,
    by_bottle_price: bottle,
    by_price_per_100ml: per,
  } = query.data;
  if (rated.length + bottle.length === 0)
    return <NotYet>점수나 산 값을 적은 술이 생기면 순위를 보여 줍니다.</NotYet>;
  const scores = [...new Set(rated.map((entry) => entry.value))];
  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      {scores.length > 0 && (
        <Card className="space-y-3 lg:col-span-2">
          <h3 className="font-display text-base font-bold">점수가 가장 높은 술</h3>
          {scores.map((score) => (
            <SameScore
              key={score}
              score={score}
              entries={rated.filter((entry) => entry.value === score)}
            />
          ))}
        </Card>
      )}
      {bottle.length > 0 && <PriceRanking title="한 병 실구매가" entries={bottle} />}
      {per.length > 0 && <PriceRanking title="100ml당 실구매가" entries={per} />}
    </div>
  );
}

function SameScore({ score, entries }: { score: string; entries: Entry[] }) {
  return (
    <div className="flex flex-col gap-1 sm:flex-row sm:gap-4">
      <p className="tabular-nums w-24 shrink-0 text-sm font-bold">
        {formatPoints(score)}{" "}
        <span className="text-xs font-normal text-[var(--ink-muted)]">{entries.length}종</span>
      </p>
      <ul className="flex min-w-0 flex-wrap gap-x-4 text-sm md:gap-y-1">
        {entries.slice(0, NAMES).map((entry) => (
          <li key={entry.product_id} className="min-w-0">
            <DrinkLink entry={entry} />
          </li>
        ))}
        {entries.length > NAMES && (
          <li>
            <Link
              to="/cellar?sort=personal_rating&order=desc"
              className={cn(
                TAP,
                "text-[var(--ink-muted)] underline underline-offset-4 hover:text-[var(--ink)]",
              )}
            >
              외 {entries.length - NAMES}종
            </Link>
          </li>
        )}
      </ul>
    </div>
  );
}

function PriceRanking({ title, entries }: { title: string; entries: Entry[] }) {
  return (
    <Card>
      <h3 className="font-display mb-3 text-base font-bold">{title}</h3>
      <ol className="text-sm md:space-y-2">
        {entries.slice(0, 5).map((entry) => (
          <li
            key={entry.product_id}
            className="flex items-center justify-between gap-3 md:items-baseline"
          >
            <DrinkLink entry={entry} />
            <span className="tabular-nums shrink-0 font-semibold">{formatMoney(entry.value)}</span>
          </li>
        ))}
      </ol>
    </Card>
  );
}

function DrinkLink({ entry }: { entry: Entry }) {
  return (
    <Link to={`/cellar/${entry.product_id}`} className={cn(TAP, "hover:text-[var(--accent)]")}>
      {entry.product_name}
    </Link>
  );
}
