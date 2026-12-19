import { useMutation } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { ApiError, api, type BottleItem } from "@/api/client";
import { useToast } from "@/components/ui/Toast";
import { formatVolume, todayLocal } from "@/format";
import { isOffline, OFFLINE_MESSAGE } from "@/lib/recordDraft";

/** 같은 병에서도 updated_at이 바뀌면 진행 중이던 슬라이더 입력을 폐기한다. */
export function RemainingControl({
  bottle,
  refresh,
}: {
  bottle: BottleItem;
  refresh: () => Promise<unknown>;
}) {
  const toast = useToast();
  const [draft, setDraft] = useState<number | null>(null);
  const pendingChange = useRef<number | null>(null);
  const submitting = useRef(false);
  const volume = bottle.volume_ml;
  const remaining = draft ?? bottle.remaining_ml;
  const mutation = useMutation({
    mutationFn: (ml: number) => {
      const body = { remaining_ml: ml, on: todayLocal(), if_unmodified_since: bottle.updated_at };
      return api.setRemaining(bottle.id, body);
    },
    onSuccess: () => toast.success("잔량을 저장했습니다"),
    onError: (err) =>
      toast.error(err instanceof ApiError ? err.detail : "잔량을 저장하지 못했습니다."),
    onSettled: async () => {
      try {
        await refresh();
      } finally {
        setDraft(null);
        submitting.current = false;
      }
    },
  });

  function commit(value = pendingChange.current) {
    pendingChange.current = null;
    if (submitting.current || value === null) return;
    if (value === bottle.remaining_ml) {
      setDraft(null);
      return;
    }
    if (isOffline()) {
      setDraft(null);
      toast.error(OFFLINE_MESSAGE);
      return;
    }
    submitting.current = true;
    setDraft(value);
    mutation.mutate(value);
  }
  if (!volume)
    return (
      <p className="text-xs text-[var(--warn)]">규격 용량을 확인한 뒤 잔량을 조절할 수 있습니다.</p>
    );
  return (
    <div className="space-y-1.5 rounded-xl bg-[var(--surface-raised)]/60 p-2.5">
      <div className="flex items-center justify-between text-[11px] text-[var(--ink-muted)]">
        <span>
          {remaining == null
            ? "잔량 미기록"
            : `잔량 조절 (${Math.round((remaining / volume) * 100)}%)`}
        </span>
        <span className="tabular-nums font-semibold text-[var(--ink)]">
          {formatVolume(remaining)} / {formatVolume(volume)}
        </span>
      </div>
      <input
        id={`bottle-remaining-${bottle.id}`}
        type="range"
        aria-label={`병 ${bottle.label_no} 잔량 조절`}
        aria-valuetext={remaining == null ? "잔량 미기록" : formatVolume(remaining)}
        min={0}
        max={volume}
        step={1}
        value={remaining ?? volume}
        disabled={mutation.isPending}
        onChange={(e) => {
          const ml = Number(e.target.value);
          pendingChange.current = ml;
          setDraft(ml);
        }}
        onMouseUp={() => commit()}
        onTouchEnd={() => commit()}
        onPointerUp={() => commit()}
        onKeyUp={() => commit()}
        onBlur={() => commit()}
        onPointerCancel={() => {
          pendingChange.current = null;
          setDraft(null);
        }}
        className="h-11 w-full accent-[var(--accent)]"
      />
      <div className="flex flex-wrap gap-1">
        {[100, 75, 50, 25, 10].map((pct) => (
          <button
            key={pct}
            type="button"
            disabled={mutation.isPending}
            onClick={() => commit(Math.max(1, Math.round((volume * pct) / 100)))}
            className="tabular-nums min-h-11 min-w-11 rounded-md border border-[var(--border)] bg-[var(--surface)] px-2 text-xs text-[var(--ink-muted)] hover:border-[var(--accent)] hover:text-[var(--accent)] disabled:opacity-50"
          >
            {pct}%
          </button>
        ))}
      </div>
    </div>
  );
}
