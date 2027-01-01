import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, type BottleItem } from "@/api/client";
import type { PourBottle } from "@/components/drawers/tastingForm";
import { Fold, MoreButton } from "@/components/ui/Fold";
import { Badge, Button, Card, SelectField } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatBottleStatus, formatCount, formatVolume, plainDate, todayLocal } from "@/format";
import { OpenedOnControl } from "./OpenedOnControl";
import { RemainingControl } from "./RemainingControl";

/** 안 딴 병이 여럿이면 먼저 보이는 병 수. 한 병만 숨기려고 접지는 않는다. */
const UNOPENED_SHOWN = 2;

type Change =
  | { bottle: BottleItem; action: "open" | "reopen" | "gift" }
  | { bottle: BottleItem; action: "move"; locationId: string | null };

function inStock({ status }: BottleItem) {
  return status === "open" || status === "unopened";
}

function daysOpen(openedOn: string | null | undefined): number | null {
  if (!openedOn) return null;
  const days = (Date.parse(todayLocal()) - Date.parse(openedOn)) / 86400000;
  return Number.isInteger(days) && days >= 0 ? days : null;
}

function StatusBadge({ bottle }: { bottle: BottleItem }) {
  if (bottle.status !== "open")
    return <Badge tone="success">{formatBottleStatus(bottle.status)}</Badge>;
  const days = daysOpen(bottle.opened_on);
  return (
    <Badge tone={days !== null && days >= 90 ? "warn" : "accent"}>
      {days === null
        ? formatBottleStatus(bottle.status)
        : days === 0
          ? "오늘 개봉"
          : `개봉 후 ${formatCount(days)}일`}
    </Badge>
  );
}

/** 이 술의 병. 지금 마실 수 있는 병이 먼저 오고, 다 마셨거나 보낸 병은 접어 둔다. */
export function ProductBottles({
  productId,
  bottles,
  selectedId,
  more,
  onPourBottle,
  onHistory,
  onChanged,
  onError,
  refresh,
}: {
  productId: string;
  bottles: BottleItem[];
  /** 품질 점검에서 골라 온 병. 상태와 상관없이 맨 위에 펼쳐 둔다. */
  selectedId: string | null;
  /** 아직 불러오지 않은 병이 있다. */
  more: boolean;
  onPourBottle: PourBottle;
  onHistory: (bottleId: string) => void;
  onChanged: () => void;
  onError: (error: unknown, fallback: string) => void;
  refresh: () => Promise<unknown>;
}) {
  const toast = useToast();
  const [allUnopened, setAllUnopened] = useState(false);
  const locations = useQuery({
    queryKey: ["storage-locations"],
    queryFn: () => api.listStorageLocations(),
  });
  const change = useMutation({
    mutationFn: async (input: Change) => {
      const { id, updated_at: if_unmodified_since } = input.bottle;
      if (input.action === "move")
        return api.moveBottleLocation(id, input.locationId, if_unmodified_since);
      if (input.action === "reopen") return api.reopenBottle(id, if_unmodified_since);
      if (input.action === "gift")
        return api.giftBottle(id, { on: todayLocal(), if_unmodified_since });
      return api.openBottle(id, { opened_on: todayLocal(), if_unmodified_since });
    },
    onSuccess: () => {
      onChanged();
      toast.success("병 상태를 업데이트했습니다");
    },
    onError: (error) => onError(error, "상태 변경 실패"),
  });

  const selected = bottles.find((bottle) => bottle.id === selectedId);
  const others = bottles.filter((bottle) => bottle !== selected);
  const opened = others.filter((bottle) => bottle.status === "open");
  const unopened = others.filter((bottle) => bottle.status === "unopened");
  const gone = others.filter((bottle) => !inStock(bottle));
  const hidden = unopened.length > UNOPENED_SHOWN + 1 ? unopened.length - UNOPENED_SHOWN : 0;
  const present = [
    ...opened,
    ...(hidden && !allUnopened ? unopened.slice(0, UNOPENED_SHOWN) : unopened),
  ];

  function presentCard(bottle: BottleItem) {
    return (
      <Card key={bottle.id} className="space-y-3 p-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="font-semibold">
              #{bottle.label_no} 병 · {formatVolume(bottle.volume_ml)}
            </span>
            <StatusBadge bottle={bottle} />
          </div>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => onHistory(bottle.id)}
            className="-my-1.5 -mr-2 shrink-0"
          >
            병 이력
          </Button>
        </div>
        {bottle.status === "open" && (
          <>
            <RemainingControl
              key={`${bottle.id}-${bottle.updated_at}-${bottle.remaining_ml}`}
              bottle={bottle}
              refresh={refresh}
            />
            <OpenedOnControl bottle={bottle} refresh={refresh} />
          </>
        )}
        {(locations.data?.length ?? 0) > 0 && (
          <div className="flex items-center gap-2">
            <span className="shrink-0 text-xs text-[var(--ink-muted)]">보관 위치</span>
            <SelectField
              aria-label={`병 ${bottle.label_no} 보관 위치`}
              value={bottle.storage_location_id ?? ""}
              onChange={(e) =>
                change.mutate({ bottle, action: "move", locationId: e.target.value || null })
              }
              className="min-h-11 min-w-0 flex-1 text-xs"
            >
              <option value="">위치 미지정</option>
              {locations.data?.map((location) => (
                <option key={location.id} value={location.id}>
                  {location.name}
                </option>
              ))}
            </SelectField>
          </div>
        )}
        <div className="flex flex-wrap gap-1.5">
          {bottle.status === "unopened" && (
            <Button
              size="sm"
              variant="primary"
              onClick={() => change.mutate({ bottle, action: "open" })}
            >
              개봉하기
            </Button>
          )}
          <Button size="sm" onClick={() => onPourBottle(bottle.id, { productId })}>
            한 잔
          </Button>
          <Button size="sm" onClick={() => onPourBottle(bottle.id, { productId, finishing: true })}>
            다 마심
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => change.mutate({ bottle, action: "gift" })}
          >
            증여
          </Button>
        </div>
      </Card>
    );
  }

  function goneList(rows: BottleItem[]) {
    return (
      <ul className="surface-card divide-y divide-[var(--border)] rounded-2xl">
        {rows.map((bottle) => (
          <li
            key={bottle.id}
            className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-4 py-2"
          >
            <div>
              <p className="text-sm font-semibold">
                #{bottle.label_no} 병 · {formatVolume(bottle.volume_ml)}
              </p>
              <p className="tabular-nums text-xs text-[var(--ink-muted)]">
                {bottle.finished_on && `${plainDate(bottle.finished_on)} `}
                {formatBottleStatus(bottle.status)}
              </p>
            </div>
            <div className="flex flex-wrap gap-1">
              {bottle.status === "finished" && bottle.finished_on && (
                <Button
                  size="sm"
                  onClick={() =>
                    onPourBottle(bottle.id, { productId, tastedOn: bottle.finished_on ?? null })
                  }
                >
                  시음 남기기
                </Button>
              )}
              <Button
                size="sm"
                variant="ghost"
                onClick={() => change.mutate({ bottle, action: "reopen" })}
              >
                개봉으로 되돌리기
              </Button>
              <Button size="sm" variant="ghost" onClick={() => onHistory(bottle.id)}>
                병 이력
              </Button>
            </div>
          </li>
        ))}
      </ul>
    );
  }

  return (
    <div className="space-y-3">
      {selected && (
        <div className="space-y-2">
          <p
            id="selected-bottle"
            tabIndex={-1}
            className="text-sm font-semibold text-[var(--accent)]"
          >
            품질 점검에서 선택한 병
          </p>
          {inStock(selected) ? presentCard(selected) : goneList([selected])}
        </div>
      )}
      {present.length > 0 ? (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">{present.map(presentCard)}</div>
      ) : (
        !selected &&
        !more && <p className="text-sm text-[var(--ink-muted)]">지금 가진 병이 없습니다.</p>
      )}
      <MoreButton
        open={allUnopened}
        what="안 딴 병"
        rest={hidden}
        unit={more ? "+병" : "병"}
        onToggle={() => setAllUnopened(!allUnopened)}
      />
      {gone.length > 0 && (
        <Fold
          className="inline-flex"
          summary={
            <span className="tabular-nums font-medium">
              {gone.every((bottle) => bottle.status === "finished")
                ? "다 마신 병"
                : "다 마셨거나 보낸 병"}{" "}
              {formatCount(gone.length)}
              {more && "+"}병
            </span>
          }
        >
          {goneList(gone)}
        </Fold>
      )}
    </div>
  );
}
