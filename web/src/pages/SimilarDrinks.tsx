import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { ApiError, api, type SimilarProductItem } from "@/api/client";
import { RowItem, RowList } from "@/components/RowList";
import { Badge, Button, QueryErrorState } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatCategoryPath, formatRating } from "@/format";
import { isOffline } from "@/lib/recordDraft";

const AXIS: Record<string, string> = {
  body: "바디감",
  sweetness: "당도",
  acidity: "산미",
  intensity: "향 강도",
  finish: "여운 길이",
};
type Vote = "helpful" | "irrelevant" | null;

/** 향·맛 기록이 겹쳐 실제로 견준 술. 아니면 같은 종류라는 것 말고는 말할 근거가 없다. */
function isCompared(row: SimilarProductItem) {
  return (
    (row.shared_flavors?.length ?? 0) > 0 || Object.keys(row.axis_differences ?? {}).length > 0
  );
}

export function SimilarDrinks({ productId }: { productId: string }) {
  const query = useQuery({
    queryKey: ["products", productId, "similar"],
    queryFn: () => api.similarProducts(productId, 4),
  });
  const found = query.data ?? [];
  const compared = found.some(isCompared);
  const rows = compared ? found.filter(isCompared) : found;
  const title = compared ? "유사한 취향의 술" : "같은 종류의 다른 술";
  return (
    <>
      {rows.length > 0 && (
        <section aria-label={title} className="space-y-2.5">
          <div>
            <h2 className="font-display text-lg font-bold">{title}</h2>
            {!compared && (
              <p className="mt-0.5 text-xs text-[var(--ink-muted)]">
                향과 맛을 적은 술이 늘면 취향이 비슷한 술을 찾아 줍니다.
              </p>
            )}
          </div>
          <RowList label={title}>
            {rows.map((row) => (
              <SimilarRow key={row.product_id} productId={productId} similar={row} />
            ))}
          </RowList>
        </section>
      )}
      {query.isError && (
        <QueryErrorState
          title="유사한 취향의 술을 불러오지 못했습니다"
          error={query.error}
          onRetry={() => void query.refetch()}
        />
      )}
    </>
  );
}

function SimilarRow({ productId, similar }: { productId: string; similar: SimilarProductItem }) {
  const compared = isCompared(similar);
  const axes = Object.entries(similar.axis_differences ?? {});
  const shared = similar.shared_flavors ?? [];
  return (
    <RowItem
      title={similar.product_name}
      to={`/cellar/${similar.product_id}`}
      visual={{ coverId: similar.cover_attachment_id, categoryPath: similar.category_path }}
      meta={
        <span className="tabular-nums flex flex-wrap items-center gap-x-1.5 gap-y-1">
          {compared ? (
            <Badge tone="accent">유사도 {Math.round(similar.score * 100)}%</Badge>
          ) : (
            <span>{formatCategoryPath(similar.category_path?.slice(-1))}</span>
          )}
          {similar.in_stock_count > 0 && (
            <Badge tone="success">보유 {similar.in_stock_count}병</Badge>
          )}
          {similar.rating_count > 0 && <span>시음 평점 {similar.rating_count}건</span>}
        </span>
      }
      trailing={
        <span className="tabular-nums text-xs font-bold text-[var(--accent)]">
          {formatRating(similar.effective_rating)}
        </span>
      }
    >
      {(compared || similar.feedback) && (
        <div className="mt-2 space-y-1.5 text-xs sm:pl-17">
          {shared.length > 0 && <p>공통 향미 · {shared.join(" · ")}</p>}
          {axes.length > 0 && (
            <>
              <p className="text-[var(--ink-muted)]">이 술과 비교한 감각 차이 (5점 척도)</p>
              <ul className="flex flex-wrap gap-1.5">
                {axes.map(([axis, difference]) => (
                  <li
                    key={axis}
                    className="tabular-nums rounded-lg bg-[var(--surface-raised)] px-2 py-1"
                  >
                    {AXIS[axis] ?? axis} {difference > 0 ? "+" : ""}
                    {Number(difference.toFixed(2))}
                  </li>
                ))}
              </ul>
            </>
          )}
          <Feedback productId={productId} similar={similar} />
        </div>
      )}
    </RowItem>
  );
}

function Feedback({ productId, similar }: { productId: string; similar: SimilarProductItem }) {
  const qc = useQueryClient();
  const toast = useToast();
  const mutation = useMutation({
    mutationFn: (feedback: Vote) => api.rateRecommendation(productId, similar.product_id, feedback),
    onSuccess: (result) => {
      qc.setQueryData<SimilarProductItem[]>(["products", productId, "similar"], (list) =>
        list?.map((row) =>
          row.product_id === similar.product_id ? { ...row, feedback: result.feedback } : row,
        ),
      );
      toast.success(result.feedback ? "추천 평가를 저장했습니다" : "추천 평가를 취소했습니다");
    },
    onError: (err) =>
      toast.error(err instanceof ApiError ? err.detail : "추천 평가를 저장하지 못했습니다."),
  });
  function vote(value: Vote) {
    if (mutation.isPending) return;
    if (isOffline()) return toast.error("온라인일 때 추천을 평가할 수 있습니다.");
    mutation.mutate(value);
  }
  return (
    <fieldset disabled={mutation.isPending} className="flex flex-wrap items-center gap-1">
      <legend className="sr-only">{similar.product_name} 추천 평가</legend>
      <Button
        size="sm"
        aria-pressed={similar.feedback === "helpful"}
        onClick={() => vote("helpful")}
        variant={similar.feedback === "helpful" ? "primary" : "secondary"}
      >
        <ThumbsUp className="h-3.5 w-3.5" />
        도움돼요
      </Button>
      <Button
        size="sm"
        aria-pressed={similar.feedback === "irrelevant"}
        onClick={() => vote("irrelevant")}
        variant={similar.feedback === "irrelevant" ? "primary" : "secondary"}
      >
        <ThumbsDown className="h-3.5 w-3.5" />안 맞아요
      </Button>
      {similar.feedback && (
        <Button size="sm" variant="ghost" onClick={() => vote(null)}>
          평가 취소
        </Button>
      )}
    </fieldset>
  );
}
