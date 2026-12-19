import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, api, type HistoryItem, type HistoryKind } from "@/api/client";
import { ConfirmDialog, Modal } from "@/components/ui/ModalDrawer";
import { Button, QueryErrorState, Skeleton } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatBottleStatus, formatMoney, formatRating, formatVolume } from "@/format";
import { isOffline, OFFLINE_MESSAGE } from "@/lib/recordDraft";

const NAMES = { bottles: "병", purchases: "구매", tastings: "시음" };
const ACTIONS: Record<string, string> = {
  create: "등록",
  update: "수정",
  delete: "삭제",
  restore: "복구",
  revert: "수정 되돌리기",
  split: "구매 분할",
  merge: "구매처 병합",
  open: "개봉",
  finish: "소진",
  reopen: "다시 개봉",
  unopen: "개봉 취소",
  gift: "증여",
  sell: "판매",
  move: "보관 위치 이동",
  set_remaining: "잔량 조정",
  tasting: "시음",
};
const LABELS: Record<string, string> = {
  source: "등록 경로",
  quantity: "병수",
  sku_id: "규격",
  label_no: "병 번호",
  status: "상태",
  opened_on: "개봉일",
  finished_on: "종료일",
  remaining_ml: "잔량",
  storage_location_id: "보관 위치",
  from_location_id: "이전 위치",
  to_location_id: "새 위치",
  purchased_on: "구매일",
  vendor_id: "구매처",
  unit_paid_price: "병당 실구매가",
  unit_list_price: "병당 정가",
  currency: "통화",
  fx_rate: "환율",
  foreign_unit_price: "외화 단가",
  discount_note: "할인 메모",
  tasted_on: "시음일",
  poured_ml: "따른 양",
  rating: "평점",
  note: "메모",
  nose: "향",
  palate: "맛",
  finish: "여운",
  place: "장소",
  companions: "함께한 사람",
  flavor_tags: "향미 태그",
  sensory_profile: "감각 프로필",
  deleted_at: "삭제 시각",
  purchase_id: "구매 건",
  tasting_id: "시음 기록",
  bottle_id: "병",
};
const SOURCES: Record<string, string> = {
  manual: "직접 입력",
  legacy: "CSV 가져오기",
  wishlist: "위시리스트 전환",
  resize: "병수 조정",
  split: "구매 분할",
};

function describeValue(field: string, value: unknown, labels: Record<string, string>) {
  if (value == null || value === "") return "미기록";
  if (Array.isArray(value)) return value.join(", ") || "없음";
  if (typeof value === "object")
    return Object.entries(value)
      .map(([k, v]) => `${k} ${v}`)
      .join(" · ");
  const raw = String(value);
  if (field === "status") return formatBottleStatus(raw);
  if (field === "source") return Object.hasOwn(SOURCES, raw) ? SOURCES[raw] : raw;
  if (field === "unit_paid_price" || field === "unit_list_price") return formatMoney(raw);
  if (field === "rating") return formatRating(raw);
  if (field === "remaining_ml" || field === "poured_ml") return formatVolume(Number(value));
  return field.endsWith("_id") && Object.hasOwn(labels, raw) ? labels[raw] : raw;
}

function EventDetail({ event }: { event: HistoryItem }) {
  return (
    <dl className="mt-2 grid grid-cols-[minmax(4.5rem,auto)_1fr] gap-x-3 gap-y-1 text-xs">
      {Object.entries(event.detail).map(([field, value]) => {
        const format = (v: unknown) => describeValue(field, v, event.labels);
        return (
          <div className="contents" key={field}>
            <dt className="text-[var(--ink-muted)]">{LABELS[field] ?? field}</dt>
            <dd className="min-w-0 whitespace-pre-wrap break-words">
              {Array.isArray(value) && value.length === 2 ? (
                <>
                  <span className="text-[var(--ink-muted)]">{format(value[0])}</span> →{" "}
                  <strong>{format(value[1])}</strong>
                </>
              ) : (
                format(value)
              )}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

interface Decision {
  action: "restore" | "revert";
  revision: string;
  eventId: string;
}

export function HistoryModal({
  kind,
  id,
  onClose,
  onCorrect,
}: {
  kind: HistoryKind;
  id: string;
  onClose: () => void;
  onCorrect?: (() => void) | undefined;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [decision, setDecision] = useState<Decision | null>(null);
  const [blocked, setBlocked] = useState(false);
  const history = useQuery({
    queryKey: ["history", kind, id],
    queryFn: () => api.recordHistory(kind, id),
    staleTime: 0,
    gcTime: 0,
  });
  const mutation = useMutation({
    mutationFn: ({ action, eventId, revision }: Decision) =>
      action === "restore"
        ? api.restoreTasting(id, revision)
        : api.revertTasting(id, eventId, { if_unmodified_since: revision }),
    onSuccess: (_, vars) => {
      for (const key of ["history", "tastings", "products", "bottles", "stats"]) {
        void qc.invalidateQueries({ queryKey: [key] });
      }
      toast.success(
        vars.action === "restore" ? "시음 기록을 복구했습니다" : "마지막 시음 수정을 되돌렸습니다",
      );
      setDecision(null);
      onClose();
    },
    onError: (err) => {
      setDecision(null);
      setBlocked(true);
      toast.error(err instanceof ApiError ? err.detail : "시음 변경 결과를 확인할 수 없습니다.");
      void qc.invalidateQueries({ queryKey: ["tastings"] });
    },
  });
  const correcting = kind === "bottles" ? "잔량 정정" : `${NAMES[kind]} 수정하기`;
  const reverting = decision?.action === "revert";
  return (
    <Modal
      open
      onOpenChange={(open) => !open && onClose()}
      title={`${NAMES[kind]} 변경 이력`}
      description="최근 기록부터 변경 전과 후를 표시합니다."
    >
      <div className="space-y-3">
        {history.isError ? (
          <QueryErrorState
            title="이력을 불러오지 못했습니다"
            error={history.error}
            onRetry={() => void history.refetch()}
          />
        ) : history.isPending ? (
          <Skeleton className="h-20" />
        ) : history.data.length === 0 ? (
          <p className="text-sm text-[var(--ink-muted)]">기록된 변경 이력이 없습니다.</p>
        ) : (
          <ol className="space-y-3">
            {history.data.map((event) => {
              const action = event.can_restore ? "restore" : event.can_revert ? "revert" : null;
              const version = event.record_updated_at;
              return (
                <li
                  key={event.id ?? `${event.at}-${event.action}`}
                  className="rounded-xl border border-[var(--border)] p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong className="text-sm">{ACTIONS[event.action] ?? event.action}</strong>
                    <time dateTime={event.at} className="text-xs text-[var(--ink-muted)]">
                      {new Date(event.at).toLocaleString("ko-KR")}
                    </time>
                  </div>
                  <EventDetail event={event} />
                  {kind === "tastings" && action && version && event.id && (
                    <Button
                      size="sm"
                      className="mt-2"
                      disabled={blocked || mutation.isPending || history.isFetching}
                      onClick={() =>
                        setDecision({ action, revision: version, eventId: event.id ?? "" })
                      }
                    >
                      {action === "restore" ? "삭제한 시음 복구" : "마지막 수정 되돌리기"}
                    </Button>
                  )}
                </li>
              );
            })}
          </ol>
        )}
        {blocked && (
          <div role="alert" className="space-y-2 text-sm text-[var(--warn)]">
            <p>최신 이력을 확인한 후에 다시 시도하세요. 입력한 변경은 자동 적용되지 않습니다.</p>
            <Button
              loading={history.isFetching}
              onClick={async () => {
                const result = await history.refetch();
                if (!result.isError) setBlocked(false);
              }}
            >
              최신 이력 확인
            </Button>
          </div>
        )}
        {onCorrect && (
          <Button
            variant="primary"
            onClick={() => {
              onClose();
              onCorrect();
            }}
          >
            {correcting}
          </Button>
        )}
      </div>
      <ConfirmDialog
        open={decision !== null}
        onOpenChange={(open) => !open && setDecision(null)}
        title={reverting ? "마지막 수정 전으로 되돌릴까요?" : "삭제한 시음을 복구할까요?"}
        description="시음 내용만 변경됩니다. 현재 병의 잔량과 상태는 유지됩니다."
        confirmLabel={reverting ? "되돌리기" : "복구"}
        loading={mutation.isPending}
        onConfirm={() => {
          if (!decision || mutation.isPending) return;
          if (isOffline()) {
            toast.error(OFFLINE_MESSAGE);
            return;
          }
          mutation.mutate(decision);
        }}
      />
    </Modal>
  );
}
