import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { Link } from "react-router";
import { ApiError, api, type SimilarProductItem } from "@/api/client";
import { Badge, Button, Card } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatRating } from "@/format";
import { isOffline } from "@/lib/recordDraft";

const AXIS: Record<string, string> = {
  body: "바디감",
  sweetness: "당도",
  acidity: "산미",
  intensity: "향 강도",
  finish: "피니시 길이",
};
type Vote = "helpful" | "irrelevant" | null;

export function RecommendationCard({
  productId,
  similar,
}: {
  productId: string;
  similar: SimilarProductItem;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const axes = Object.entries(similar.axis_differences ?? {});
  const shared = similar.shared_flavors ?? [];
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
    <Card className="flex min-w-0 flex-col gap-2 p-3.5">
      <Link
        to={`/cellar/${similar.product_id}`}
        className="flex min-h-11 items-center justify-between gap-3"
      >
        <span className="min-w-0 break-words text-sm font-semibold hover:underline">
          {similar.product_name}
        </span>
        <span className="tabular-nums shrink-0 text-xs font-bold text-[var(--accent)]">
          {formatRating(similar.effective_rating)}
        </span>
      </Link>
      <div className="flex flex-wrap items-center gap-1.5 text-xs text-[var(--ink-muted)]">
        <Badge tone="accent">유사도 {Math.round(similar.score * 100)}%</Badge>
        {similar.in_stock_count > 0 && (
          <Badge tone="success">보유 {similar.in_stock_count}병</Badge>
        )}
        <span>시음 평점 {similar.rating_count}건</span>
      </div>
      {shared.length > 0 && <p className="text-xs">공통 향미 · {shared.join(" · ")}</p>}
      {axes.length > 0 ? (
        <div className="space-y-1.5 text-xs">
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
        </div>
      ) : (
        shared.length === 0 && (
          <p className="text-xs text-[var(--ink-muted)]">
            같은 주종으로 추천합니다. 비교 가능한 감각·향미 기록은 없습니다.
          </p>
        )
      )}
      <fieldset
        disabled={mutation.isPending}
        className="mt-auto flex flex-wrap items-center gap-1 pt-1"
      >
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
    </Card>
  );
}
