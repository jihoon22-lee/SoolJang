import { cn } from "@/lib/cn";

interface Column {
  key: string;
  value: number;
  /** 막대에 올려 두면 보이는 글. */
  tip: string;
  tick?: string | undefined;
}

/**
 * 크기만 견주는 세로 막대. 견주는 것이 하나뿐이라 색도 하나만 쓴다.
 *
 * 그림이라 화면 낭독기에는 숨긴다. 같은 값을 글이나 표로 곁에 두는 것은 쓰는 쪽의 몫이다.
 */
export function Columns({ items, className }: { items: Column[]; className?: string }) {
  const top = Math.max(...items.map((item) => item.value), 0) || 1;
  return (
    <div aria-hidden="true">
      <div className={cn("flex gap-0.5 border-b border-[var(--border-strong)]", className)}>
        {items.map((item, index) => (
          <div
            key={item.key}
            className="group/column relative flex h-full min-w-0 flex-1 items-end justify-center"
          >
            {item.value > 0 && (
              <span
                className="w-full max-w-6 rounded-t-[3px] bg-[var(--data)]"
                style={{ height: `max(2px, ${(item.value / top) * 100}%)` }}
              />
            )}
            <span
              className={cn(
                "tabular-nums pointer-events-none absolute bottom-full z-10 mb-1 hidden rounded-lg border border-[var(--border-strong)] bg-[var(--surface-raised)] px-2 py-1 text-[11px] whitespace-nowrap text-[var(--ink)] group-hover/column:block",
                index < items.length / 3
                  ? "left-0"
                  : index < (items.length * 2) / 3
                    ? "left-1/2 -translate-x-1/2"
                    : "right-0",
              )}
            >
              {item.tip}
            </span>
          </div>
        ))}
      </div>
      {items.some((item) => item.tick) && (
        <div className="flex h-5 gap-0.5 text-[11px] text-[var(--ink-muted)]">
          {items.map((item) => (
            <span key={item.key} className="relative min-w-0 flex-1">
              <span className="tabular-nums absolute top-1 left-1/2 -translate-x-1/2 whitespace-nowrap">
                {item.tick}
              </span>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
