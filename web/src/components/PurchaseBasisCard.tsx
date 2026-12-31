import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { QueryErrorState, Skeleton } from "@/components/ui/primitives";
import { formatMoney, formatVolume } from "@/format";

export function usePurchaseBasis(productId: string | undefined) {
  return useQuery({
    queryKey: ["purchases", "basis", productId],
    queryFn: () => api.purchaseBasis(productId ?? ""),
    enabled: Boolean(productId),
  });
}

type BasisQuery = ReturnType<typeof usePurchaseBasis>;

export function selectedBasis(query: BasisQuery, skuId: string, volume: number) {
  return query.data?.find((row) => row.sku_id === skuId && row.volume_ml === volume);
}

function PriceRow({
  label,
  price,
  date,
  vendor,
}: {
  label: string;
  price: string | null | undefined;
  date: string | null | undefined;
  vendor: string | null | undefined;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
      <dt className="text-[var(--ink-muted)]">{label}</dt>
      <dd className="flex flex-wrap items-baseline justify-end gap-x-2 text-right">
        <span className="break-words text-[var(--ink-muted)]">
          {date ?? "날짜 미기록"} · {vendor ?? "구매처 미지정"}
        </span>
        <strong className="tabular-nums">{formatMoney(price, { short: true })}</strong>
      </dd>
    </div>
  );
}

export function PurchaseBasisCard({
  query,
  skuId,
  volume,
}: {
  query: BasisQuery;
  skuId: string;
  volume: number;
}) {
  const record = selectedBasis(query, skuId, volume);
  if (query.isError)
    return (
      <QueryErrorState
        title="구매가 비교 기준을 불러오지 못했습니다"
        error={query.error}
        onRetry={() => void query.refetch()}
      />
    );
  if (query.isPending)
    return query.fetchStatus === "paused" ? (
      <p className="text-xs text-[var(--ink-muted)]">
        저장된 구매가 정보가 없습니다. 연결 후 다시 확인하세요.
      </p>
    ) : (
      <Skeleton className="h-20" />
    );
  if (!record)
    return <p className="text-xs text-[var(--ink-muted)]">이 규격의 구매 이력이 없습니다.</p>;
  return (
    <section
      aria-label="내 구매가 비교 기준"
      className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3 text-xs"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-semibold">
          {formatVolume(record.volume_ml)} 실구매가 · 유료 {record.sample_count}건
        </h3>
        {record.sample_count > 0 && (
          <p className="font-medium text-[var(--accent)]">
            중앙값{" "}
            <strong className="tabular-nums text-sm">
              {formatMoney(record.median_price, { short: true })}
            </strong>
          </p>
        )}
      </div>
      {record.sample_count > 0 ? (
        <dl className="space-y-1.5">
          {record.recent_date && record.recent_price != null ? (
            <PriceRow
              label="최근 구매"
              price={record.recent_price}
              date={record.recent_date}
              vendor={record.recent_vendor}
            />
          ) : (
            <div className="flex flex-wrap justify-between gap-x-3 gap-y-1 text-[var(--ink-muted)]">
              <dt>최근 구매</dt>
              <dd>구매일이 확인된 거래 없음</dd>
            </div>
          )}
          <PriceRow
            label="최저가"
            price={record.min_price}
            date={record.min_date}
            vendor={record.min_vendor}
          />
        </dl>
      ) : (
        <p>비교할 유료 구매가 없습니다.</p>
      )}
      <p className="text-[11px] text-[var(--ink-muted)]">
        원화 환산 병당 가격 · 무료 {record.free_count}건과 가격 미기록 {record.missing_count}건 제외
        {record.sample_count > 0 && " · 최근가는 구매일을 기록한 거래 기준"}
      </p>
    </section>
  );
}
