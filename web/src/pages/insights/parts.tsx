import type { UseQueryResult } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";
import { type ReactNode, useState } from "react";
import type { Schemas, StoryPick } from "@/api/client";
import { RowItem, RowList } from "@/components/RowList";
import { Button, QueryErrorState } from "@/components/ui/primitives";
import { formatPoints } from "@/format";
import { cn } from "@/lib/cn";

/** 인사이트의 한 단락. 제목 아래에는 무엇을 근거로 했는지만 적는다. */
export function Section({
  title,
  basis,
  children,
}: {
  title: string;
  basis?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-label={title} className="min-w-0 space-y-3">
      <div>
        <h2 className="font-display text-xl font-bold">{title}</h2>
        {basis && (
          <p className="tabular-nums mt-1 text-xs break-keep text-[var(--ink-muted)]">{basis}</p>
        )}
      </div>
      {children}
    </section>
  );
}

/** 불러온 내용. 새로 읽지 못했으면 앞서 읽은 내용을 지우지 않고, 그 위에 옛 내용임을 알린다. */
export function Loaded<T>({
  query,
  what,
  waiting,
  children,
}: {
  query: UseQueryResult<T>;
  /** "순위를"처럼 조사까지 붙인 이름. */
  what: string;
  waiting: ReactNode;
  children: (data: T) => ReactNode;
}) {
  const { data } = query;
  return (
    <>
      {query.isError && (
        <QueryErrorState
          title={
            data
              ? `${what} 새로 불러오지 못해 앞서 본 내용을 보여 줍니다`
              : `${what} 불러오지 못했습니다`
          }
          error={query.error}
          onRetry={() => void query.refetch()}
        />
      )}
      {data ? children(data) : !query.isError && waiting}
    </>
  );
}

/** 말할 근거가 아직 모자랄 때, 무엇을 남기면 채워지는지 적는다. */
export function NotYet({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-2xl border border-dashed border-[var(--border-strong)] px-4 py-5 text-sm leading-relaxed break-keep text-[var(--ink-muted)]">
      {children}
    </p>
  );
}

/** 누르면 근거가 펼쳐지는 줄. 펼치기 전에는 안쪽을 그리지도 불러오지도 않는다. */
export function Fold({
  summary,
  className,
  children,
}: {
  summary: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  const [opened, setOpened] = useState(false);
  return (
    <details onToggle={(event) => event.currentTarget.open && setOpened(true)}>
      <summary
        className={cn(
          "flex min-h-11 cursor-pointer list-none items-center gap-3 rounded-lg py-2 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)] [&::-webkit-details-marker]:hidden",
          className,
        )}
      >
        {summary}
        <ChevronDown
          aria-hidden="true"
          className="h-4 w-4 shrink-0 text-[var(--ink-muted)] transition-transform motion-reduce:transition-none [details[open]>summary>&]:rotate-180"
        />
      </summary>
      {opened && children}
    </details>
  );
}

/** 앞의 몇 줄만 보이는 목록을 끝까지 편다. */
export function MoreButton({
  open,
  rest,
  unit,
  onToggle,
}: {
  open: boolean;
  rest: number;
  unit: string;
  onToggle: () => void;
}) {
  if (rest <= 0) return null;
  return (
    <Button size="sm" variant="ghost" aria-expanded={open} onClick={onToggle}>
      {open ? "접기" : `${rest}${unit} 더 보기`}
    </Button>
  );
}

/** 고른 술과 고른 까닭. */
export function PickList({
  label,
  picks,
  first = 4,
  meta = (pick) => pick.reason,
  trailing,
}: {
  label: string;
  picks: Schemas["StoryPicksOut"];
  first?: number;
  meta?: (pick: StoryPick) => ReactNode;
  trailing: (pick: StoryPick) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className="space-y-1">
      <RowList label={label}>
        {(open ? picks.items : picks.items.slice(0, first)).map((pick) => (
          <PickRow
            key={pick.drink.id}
            drink={pick.drink}
            meta={meta(pick)}
            trailing={trailing(pick)}
          />
        ))}
      </RowList>
      <MoreButton
        open={open}
        rest={picks.items.length - first}
        unit="종"
        onToggle={() => setOpen(!open)}
      />
      {open && picks.total > picks.items.length && (
        <p className="tabular-nums px-3 text-xs text-[var(--ink-muted)]">
          모두 {picks.total}종이며 앞의 {picks.items.length}종을 보여 줍니다.
        </p>
      )}
    </div>
  );
}

export function PickRow({
  drink,
  meta,
  trailing,
}: {
  drink: StoryPick["drink"];
  meta?: ReactNode;
  trailing?: ReactNode;
}) {
  return (
    <RowItem
      title={drink.name}
      to={`/cellar/${drink.id}`}
      visual={{ coverId: drink.cover_id, categoryPath: drink.path }}
      meta={meta}
      trailing={trailing}
    />
  );
}

export function Points({ value }: { value: string | null }) {
  return <span className="tabular-nums text-sm font-bold">{formatPoints(value)}</span>;
}
