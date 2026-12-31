import type { ReactNode } from "react";
import { Link } from "react-router";
import { BottleVisual, Skeleton } from "@/components/ui/primitives";

/** 카드 대신 고르는 한 줄 목록. 사진·이름·요약은 왼쪽, 값과 동작은 오른쪽에 둔다. */
export function RowList({ label, children }: { label: string; children: ReactNode }) {
  return (
    <ul
      aria-label={label}
      className="surface-card divide-y divide-[var(--border)] overflow-hidden rounded-2xl"
    >
      {children}
    </ul>
  );
}

export function RowItem({
  title,
  to,
  visual,
  meta,
  note,
  actions,
  trailing,
  children,
}: {
  title: string;
  to?: string;
  visual?: {
    coverId?: string | null | undefined;
    photoId?: string | null | undefined;
    categoryPath?: string[] | undefined;
    fillRatio?: number | null;
  };
  meta?: ReactNode;
  note?: string | null | undefined;
  /** 글자가 있는 버튼. 좁은 화면에서는 아래 줄로 내려 이름이 눌리지 않게 한다. */
  actions?: ReactNode;
  trailing?: ReactNode;
  children?: ReactNode;
}) {
  const picture = visual && <BottleVisual {...visual} alt="" size="sm" />;
  return (
    <li className="px-3 py-2.5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        {picture &&
          (to ? (
            // 이름 링크와 같은 곳으로 가므로 키보드와 화면 낭독기에는 한 번만 노출한다.
            <Link to={to} tabIndex={-1} aria-hidden="true" className="shrink-0">
              {picture}
            </Link>
          ) : (
            picture
          ))}
        <div className="min-w-0 flex-1">
          {to ? (
            <Link
              to={to}
              className="line-clamp-2 text-sm font-semibold break-keep wrap-anywhere hover:text-[var(--accent)]"
            >
              {title}
            </Link>
          ) : (
            <h3 className="line-clamp-2 text-sm font-semibold break-keep wrap-anywhere">{title}</h3>
          )}
          {meta && (
            <div className="mt-0.5 text-xs break-keep wrap-anywhere text-[var(--ink-muted)]">
              {meta}
            </div>
          )}
          {note && <p className="mt-0.5 truncate text-xs">{note}</p>}
        </div>
        {actions && <div className="flex gap-2 max-md:order-last max-md:w-full">{actions}</div>}
        {trailing && <div className="flex shrink-0 items-center gap-1">{trailing}</div>}
      </div>
      {children}
    </li>
  );
}

export function RowSkeleton({ rows = 6 }: { rows?: number }) {
  return (
    <div data-testid="row-skeleton" className="space-y-2">
      {Array.from({ length: rows }, (_, i) => `row-${i}`).map((key) => (
        <Skeleton key={key} className="h-[76px]" />
      ))}
    </div>
  );
}
