import { useMutation } from "@tanstack/react-query";
import { GlassWater, Sparkles, Utensils } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router";
import { ApiError, api, type SommelierResponse } from "@/api/client";
import { Drawer } from "@/components/ui/ModalDrawer";
import { Badge, Button, FieldLabel, Input } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatBottleStatus, formatVolume } from "@/format";
import type { PourBottle } from "./tastingForm";

const MOOD_PRESETS = [
  "퇴근 후 편하게 마실 한 잔",
  "비 오는 밤 묵직하고 스모키하게",
  "상큼하고 가볍게 하이볼용",
  "열려 있는 병 중 먼저 마셔야 할 술",
];

export function SommelierDrawer({
  open,
  onOpenChange,
  onPourBottle,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onPourBottle: PourBottle;
}) {
  const toast = useToast();
  const navigate = useNavigate();
  const [mood, setMood] = useState(MOOD_PRESETS[0] ?? "");
  const [pairing, setPairing] = useState("");
  const [openOnly, setOpenOnly] = useState(false);
  const [result, setResult] = useState<SommelierResponse | null>(null);

  const mutation = useMutation({
    mutationFn: () =>
      api.aiSommelier({
        mood,
        pairing: pairing.trim() || null,
        open_only: openOnly,
      }),
    onSuccess: (res) => setResult(res),
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.detail : "소믈리에 추천에 실패했습니다");
    },
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    mutation.mutate();
  };

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title="오늘 뭐 마실까? AI 소믈리에"
      description="현재 보유한 병과 취향만 참고해(가격·구매처 제외) 오늘의 3병을 추천합니다."
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="flex flex-wrap gap-1.5">
          {MOOD_PRESETS.map((preset) => (
            <button
              key={preset}
              type="button"
              onClick={() => setMood(preset)}
              className={`rounded-full border px-2.5 py-1 text-xs transition-colors ${
                mood === preset
                  ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "border-[var(--border)] text-[var(--ink-muted)] hover:text-[var(--ink)]"
              }`}
            >
              {preset}
            </button>
          ))}
        </div>

        <div>
          <FieldLabel htmlFor="somm-mood">오늘 기분 · 원하는 스타일</FieldLabel>
          <Input
            id="somm-mood"
            value={mood}
            onChange={(e) => setMood(e.target.value)}
            placeholder="예: 달콤한 셰리 계열, 도수 높지 않은 와인..."
          />
        </div>

        <div>
          <FieldLabel htmlFor="somm-pairing" hint="선택">
            안주 · 식사 페어링
          </FieldLabel>
          <Input
            id="somm-pairing"
            value={pairing}
            onChange={(e) => setPairing(e.target.value)}
            placeholder="예: 스테이크, 다크초콜릿, 회, 치즈"
          />
        </div>

        <label className="flex items-center gap-2 text-xs text-[var(--ink-muted)]">
          <input
            type="checkbox"
            checked={openOnly}
            onChange={(e) => setOpenOnly(e.target.checked)}
            className="accent-[var(--accent)]"
          />
          이미 개봉된 병 중에서만 추천받기
        </label>

        <Button type="submit" variant="primary" loading={mutation.isPending} className="w-full">
          <Sparkles className="h-4 w-4" />내 술장에서 추천받기
        </Button>
      </form>

      {result && (
        <div className="mt-5 space-y-3 border-t border-[var(--border)] pt-4">
          <div className="flex items-center justify-between">
            <p className="text-sm font-medium text-[var(--ink)]">{result.greeting}</p>
            <Badge tone="accent">{result.provider}</Badge>
          </div>

          {result.picks.length === 0 ? (
            <p className="text-xs text-[var(--ink-muted)]">
              조건에 맞는 보유 병이 없습니다. 옵션을 조정해 다시 시도해 보세요.
            </p>
          ) : (
            <div className="space-y-3">
              {result.picks.map((pick, idx) => (
                <div
                  key={pick.product_id}
                  className="rounded-2xl border border-[var(--border)] bg-[var(--surface-raised)]/60 p-3.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <span className="text-[11px] font-bold text-[var(--accent)]">
                        추천 #{idx + 1}
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          onOpenChange(false);
                          navigate(`/cellar/${pick.product_id}`);
                        }}
                        className="font-display block text-left text-base font-bold text-[var(--ink)] hover:text-[var(--accent)]"
                      >
                        {pick.product_name}
                      </button>
                      <p className="text-xs text-[var(--ink-muted)]">
                        {pick.category_label}
                        {pick.status ? ` · ${formatBottleStatus(pick.status)}` : ""}
                        {pick.remaining_ml !== null && pick.remaining_ml !== undefined
                          ? ` · 잔량 ${formatVolume(pick.remaining_ml)}`
                          : ""}
                      </p>
                    </div>
                    {pick.bottle_id && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => {
                          onOpenChange(false);
                          if (pick.bottle_id)
                            onPourBottle(pick.bottle_id, { productId: pick.product_id });
                        }}
                      >
                        <GlassWater className="h-3.5 w-3.5" />한 잔
                      </Button>
                    )}
                  </div>
                  <p className="mt-2 text-xs leading-relaxed text-[var(--ink)]">{pick.reason}</p>
                  <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-[var(--ink-muted)]">
                    {pick.serving_tip && <span>팁: {pick.serving_tip}</span>}
                    {pick.pairing_note && (
                      <span className="inline-flex items-center gap-1">
                        <Utensils className="h-3 w-3" />
                        {pick.pairing_note}
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </Drawer>
  );
}
