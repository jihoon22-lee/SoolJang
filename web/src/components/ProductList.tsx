import { Link } from "react-router";
import type { ProductItem } from "@/api/client";
import { Badge, BottleVisual, Card } from "@/components/ui/primitives";
import { formatAbv, formatCategoryPath, formatMoney, formatRating } from "@/format";
import type { ViewMode } from "@/lib/viewMode";

/** 셀러 제품을 고른 보기 방식으로 그린다. `onToggleSelect`가 없으면 선택 칸을 숨긴다. */
export function ProductList({
  products,
  mode,
  selectedIds = [],
  onToggleSelect,
}: {
  products: ProductItem[];
  mode: ViewMode;
  selectedIds?: string[];
  onToggleSelect?: (id: string) => void;
}) {
  if (mode === "list") {
    return (
      <ProductTable products={products} selectedIds={selectedIds} onToggleSelect={onToggleSelect} />
    );
  }
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {products.map((product) => (
        <ProductGridCard
          key={product.id}
          product={product}
          selected={selectedIds.includes(product.id)}
          onToggleSelect={onToggleSelect && (() => onToggleSelect(product.id))}
        />
      ))}
    </div>
  );
}

const CELL = "px-2 py-2 md:px-3";
const NUMBER = `${CELL} tabular-nums whitespace-nowrap text-right text-xs`;
const WIDE = "max-lg:hidden";

function ProductTable({
  products,
  selectedIds,
  onToggleSelect,
}: {
  products: ProductItem[];
  selectedIds: string[];
  onToggleSelect: ((id: string) => void) | undefined;
}) {
  return (
    <div className="surface-card overflow-hidden rounded-2xl">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-[var(--border)] text-xs text-[var(--ink-muted)]">
          <tr>
            {onToggleSelect && (
              <th className="w-10 pl-1">
                <span className="sr-only">선택</span>
              </th>
            )}
            <th className={`${CELL} w-14`}>
              <span className="sr-only">사진</span>
            </th>
            <th className={`${CELL} py-3`}>제품명</th>
            <th className={`${CELL} ${WIDE}`}>주종</th>
            <th className={`${NUMBER} ${WIDE}`}>도수</th>
            <th className={`${NUMBER} ${WIDE}`}>보유</th>
            <th className={`${NUMBER} ${WIDE}`}>실평단가</th>
            <th className={`${NUMBER} ${WIDE}`}>100ml당</th>
            <th className={NUMBER}>평점</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[var(--border)]">
          {products.map((p) => (
            <tr key={p.id} className="hover:bg-[var(--surface-raised)]/50">
              {onToggleSelect && (
                <td className="pl-1">
                  <label className="flex h-11 w-9 cursor-pointer items-center justify-center">
                    <input
                      type="checkbox"
                      aria-label={`${p.name} 선택`}
                      checked={selectedIds.includes(p.id)}
                      onChange={() => onToggleSelect(p.id)}
                      className="h-4 w-4 accent-[var(--accent)]"
                    />
                  </label>
                </td>
              )}
              <td className={CELL}>
                {/* 이름 링크와 같은 곳으로 가므로 키보드와 화면 낭독기에는 한 번만 노출한다. */}
                <Link to={`/cellar/${p.id}`} tabIndex={-1} aria-hidden="true" className="block">
                  <BottleVisual
                    coverId={p.cover_attachment_id}
                    categoryPath={p.category_path}
                    alt=""
                    size="sm"
                  />
                </Link>
              </td>
              {/* 긴 낱말이 이 칸을 넓혀 오른쪽 평점을 밀어내지 않게 한다. */}
              <td className={`${CELL} wrap-anywhere`}>
                <Link
                  to={`/cellar/${p.id}`}
                  className="block font-medium hover:text-[var(--accent)]"
                >
                  {p.name}
                </Link>
                {p.vintage && (
                  <span className={`text-xs text-[var(--ink-muted)] ${WIDE}`}>{p.vintage}</span>
                )}
                <p className="tabular-nums mt-0.5 text-xs text-[var(--ink-muted)] lg:hidden">
                  {[
                    p.vintage,
                    p.category_path?.at(-1),
                    p.metrics?.avg_paid_price != null &&
                      formatMoney(p.metrics.avg_paid_price, { short: true }),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              </td>
              <td className={`${CELL} ${WIDE} text-xs text-[var(--ink-muted)]`}>
                {formatCategoryPath(p.category_path)}
              </td>
              <td className={`${NUMBER} ${WIDE}`}>{formatAbv(p.abv)}</td>
              <td className={`${NUMBER} ${WIDE}`}>{p.metrics?.in_stock_count ?? 0}병</td>
              <td className={`${NUMBER} ${WIDE}`}>
                {formatMoney(p.metrics?.avg_paid_price, { short: true })}
              </td>
              <td className={`${NUMBER} ${WIDE}`}>
                {formatMoney(p.metrics?.price_per_100ml, { short: true })}
              </td>
              <td className={NUMBER}>
                <span className="font-semibold text-[var(--accent)]">
                  {formatRating(p.effective_rating)}
                </span>
                {/* 좁은 화면에서는 보유 칸을 접어 이름이 그 폭을 쓴다. */}
                <span className="mt-0.5 block text-[var(--ink-muted)] lg:hidden">
                  <span className="sr-only">보유 </span>
                  {p.metrics?.in_stock_count ?? 0}병
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ProductGridCard({
  product,
  selected,
  onToggleSelect,
}: {
  product: ProductItem;
  selected: boolean;
  onToggleSelect: (() => void) | undefined;
}) {
  return (
    <Card className="group relative flex flex-col gap-3 p-3.5 transition-colors hover:border-[var(--accent)]/60">
      <div className="relative">
        <Link to={`/cellar/${product.id}`} aria-label={`${product.name} 상세`} className="block">
          <BottleVisual
            coverId={product.cover_attachment_id}
            categoryPath={product.category_path}
            alt={product.name}
          />
        </Link>
        {onToggleSelect && (
          <label className="absolute top-0 left-0 flex h-11 w-11 cursor-pointer items-center justify-center">
            <input
              type="checkbox"
              aria-label={`${product.name} 선택`}
              checked={selected}
              onChange={onToggleSelect}
              className="h-4 w-4 rounded accent-[var(--accent)]"
            />
          </label>
        )}
        {product.effective_rating && (
          <span className="tabular-nums absolute top-2.5 right-2.5 rounded-full bg-black/70 px-2.5 py-0.5 text-xs font-bold text-[#f2ece1] backdrop-blur-sm">
            ★ {product.effective_rating}
          </span>
        )}
      </div>

      <div className="flex-1 space-y-1">
        <Link
          to={`/cellar/${product.id}`}
          className="font-display block text-base font-bold wrap-anywhere hover:text-[var(--accent)]"
        >
          {product.name}
        </Link>
        <p className="text-xs text-[var(--ink-muted)]">
          {formatCategoryPath(product.category_path)}
          {product.abv ? ` · ${formatAbv(product.abv)}` : ""}
          {product.vintage ? ` · ${product.vintage}` : ""}
        </p>
        {(product.tags?.length ?? 0) > 0 && (
          <div className="flex flex-wrap gap-1 pt-0.5">
            {(product.tags ?? []).slice(0, 3).map((tag) => (
              <Badge key={tag.id} tone="default">
                #{tag.name}
              </Badge>
            ))}
          </div>
        )}
      </div>

      <div className="flex items-center justify-between border-t border-[var(--border)] pt-2.5 text-xs">
        <div className="tabular-nums">
          <span className="text-[var(--ink-muted)]">실평단가 </span>
          <strong className="text-[var(--ink)]">
            {formatMoney(product.metrics?.avg_paid_price, { short: true })}
          </strong>
        </div>
        <Badge tone={(product.metrics?.in_stock_count ?? 0) > 0 ? "success" : "default"}>
          {(product.metrics?.in_stock_count ?? 0) > 0
            ? `보유 ${product.metrics?.in_stock_count ?? 0}병`
            : product.metrics?.consumed_count
              ? "소진"
              : product.metrics?.purchased_count
                ? "보유 없음"
                : "산 적 없음"}
        </Badge>
      </div>
    </Card>
  );
}
