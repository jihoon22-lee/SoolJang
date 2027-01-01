import { useMutation } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";
import { ApiError, api, type BottleItem } from "@/api/client";
import { Button, Input } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { plainDate, todayLocal } from "@/format";
import { isOffline, isVersionConflict, OFFLINE_MESSAGE } from "@/lib/recordDraft";

function reasonOf(error: Error) {
  return error instanceof ApiError
    ? error.detail
    : "개봉일을 저장하지 못했습니다. 다시 시도해 주세요.";
}

/** 열린 병의 연 날을 적거나 고친다. 모르는 날은 오늘로 채우지 않고 비워 둔다. */
export function OpenedOnControl({
  bottle,
  refresh,
}: {
  bottle: BottleItem;
  refresh: () => Promise<unknown>;
}) {
  const toast = useToast();
  const id = useId();
  const saved = bottle.opened_on ?? null;
  // 그 사이 다른 화면에서 개봉일이 바뀌면 적던 날짜로 덮지 않도록, 보고 고치기 시작한 날짜를 함께 둔다.
  const [draft, setDraft] = useState<{ from: string | null; value: string } | null>(null);
  const editing = draft?.from === saved ? draft : null;
  const open = editing !== null;
  const wasOpen = useRef(false);
  const save = useMutation({
    mutationFn: (opened_on: string | null) =>
      api.setOpenedOn(bottle.id, { opened_on, if_unmodified_since: bottle.updated_at }),
    // 새로 읽을 때까지 기다려야 다음 저장이 옛 버전으로 나가지 않는다.
    onSuccess: async () => {
      toast.success("개봉일을 저장했습니다");
      await refresh();
      setDraft(null);
    },
    onError: async (error) => {
      if (!isVersionConflict(error)) return;
      toast.error(reasonOf(error));
      await refresh();
    },
  });
  const problem = save.error && !isVersionConflict(save.error) ? reasonOf(save.error) : null;

  useEffect(() => {
    // 칸을 열면 바로 적게 하고, 칸이 닫혀 초점이 갈 곳을 잃으면 눌렀던 자리로 돌려준다.
    if (open) document.getElementById(`${id}-field`)?.focus();
    else if (wasOpen.current && document.activeElement === document.body)
      document.getElementById(`${id}-open`)?.focus();
    wasOpen.current = open;
  }, [open, id]);

  function edit(value: string) {
    save.reset();
    setDraft({ from: saved, value });
  }

  function send(openedOn: string | null) {
    if (save.isPending) return;
    if (isOffline()) toast.error(OFFLINE_MESSAGE);
    else save.mutate(openedOn);
  }

  if (!editing)
    return (
      <div className="flex items-center gap-2 text-xs">
        <span className="min-w-13 shrink-0 text-[var(--ink-muted)]">개봉일</span>
        <span className="min-w-0 flex-1 tabular-nums">{saved ? plainDate(saved) : "미기록"}</span>
        <Button
          id={`${id}-open`}
          size="sm"
          aria-label={`병 ${bottle.label_no} 개봉일 ${saved ? "고치기" : "적기"}`}
          onClick={() => edit(saved ?? "")}
          className="shrink-0"
        >
          {saved ? "고치기" : "적기"}
        </Button>
      </div>
    );
  return (
    <form
      className="space-y-2"
      onSubmit={(event) => {
        event.preventDefault();
        send(editing.value);
      }}
    >
      <div className="flex items-center gap-2">
        <label
          htmlFor={`${id}-field`}
          className="min-w-13 shrink-0 text-xs text-[var(--ink-muted)]"
        >
          <span className="sr-only">병 {bottle.label_no} </span>개봉일
        </label>
        <Input
          id={`${id}-field`}
          type="date"
          required
          min="1900-01-01"
          max={todayLocal()}
          value={editing.value}
          disabled={save.isPending}
          aria-invalid={problem !== null}
          aria-describedby={problem ? `${id}-problem` : undefined}
          onChange={(event) => edit(event.target.value)}
          className="w-auto min-w-0 flex-1"
        />
      </div>
      {problem && (
        <p id={`${id}-problem`} role="alert" className="text-xs text-[var(--warn)]">
          {problem}
        </p>
      )}
      <div className="flex flex-wrap gap-1.5">
        <Button type="submit" size="sm" variant="primary" loading={save.isPending}>
          저장
        </Button>
        <Button size="sm" disabled={save.isPending} onClick={() => setDraft(null)}>
          취소
        </Button>
        {saved && (
          <Button
            size="sm"
            variant="ghost"
            disabled={save.isPending}
            onClick={() => send(null)}
            className="ml-auto"
          >
            날짜 지우기
          </Button>
        )}
      </div>
    </form>
  );
}
