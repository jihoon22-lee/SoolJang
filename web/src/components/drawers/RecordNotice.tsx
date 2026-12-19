import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/primitives";

interface DraftActions {
  conflict: boolean;
  restored: boolean;
  temporary: boolean;
  savedEarlier: boolean;
  changedWhilePending: boolean;
  pending: object | null;
  acceptNew: () => void;
  reload: () => void;
  discard: () => void;
}

export function RecordNotice({
  draft,
  busy,
  onReplay,
  onReset,
  editing = false,
}: {
  draft: DraftActions;
  editing?: boolean;
  busy: boolean;
  onReplay: () => void;
  onReset?: () => void;
}) {
  const [discarding, setDiscarding] = useState(false);
  const notice = useRef<HTMLDivElement>(null);
  const needsAttention = !busy && Boolean(draft.conflict || draft.pending || draft.savedEarlier);
  useEffect(() => {
    if (needsAttention) notice.current?.scrollIntoView?.({ block: "center", behavior: "instant" });
  }, [needsAttention]);
  if (busy) return null;
  if (draft.conflict)
    return (
      <div ref={notice} role="alert" className="space-y-2 text-sm text-[var(--warn)]">
        <p>
          다른 탭에서 이 초안을 바꿨습니다. 현재 입력을 따로 복사한 뒤 다른 탭의 최신 내용을
          확인하세요.
        </p>
        <Button
          onClick={() => {
            draft.reload();
            onReset?.();
          }}
        >
          최신 초안 불러오기
        </Button>
      </div>
    );
  return (
    <>
      {draft.temporary && (
        <p role="alert" className="text-xs text-[var(--warn)]">
          기기 저장 공간에 초안을 보관하지 못했습니다. 이 창을 닫으면 입력과 재시도 정보가
          사라집니다.
        </p>
      )}
      {draft.pending || draft.savedEarlier ? (
        <div
          ref={notice}
          role="alert"
          className="space-y-2 rounded-xl bg-[var(--warn-soft)] p-3 text-sm"
        >
          <p>
            {draft.pending
              ? editing
                ? "이전 수정의 저장 여부를 확인할 수 없습니다. 같은 기준 시각으로 다시 확인하거나 최신 내용을 불러오세요."
                : "이전 요청의 저장 결과를 확인하지 못했습니다. 같은 요청으로 확인하면 저장이 끝난 기록은 중복되지 않습니다."
              : "먼저 보낸 기록은 저장됐습니다. 그 후 바꾼 입력은 초안에 남겼습니다."}
          </p>
          {draft.pending && <Button onClick={onReplay}>이전 요청 다시 확인</Button>}
          {(draft.changedWhilePending || draft.savedEarlier) && (
            <div>
              {!editing && <p>이전 기록을 확인한 뒤 새 기록으로 저장할 때만 선택하세요.</p>}
              <Button onClick={draft.acceptNew}>
                {editing ? "현재 입력으로 다시 수정" : "현재 입력을 새 기록으로 준비"}
              </Button>
            </div>
          )}
        </div>
      ) : (
        draft.restored && (
          <p className="text-xs text-[var(--ink-muted)]">
            작성하던 초안을 불러왔습니다. {onReset && "사진은 다시 선택해 주세요."}
          </p>
        )
      )}
      {(draft.restored || draft.savedEarlier || draft.pending) && (
        <div>
          {discarding ? (
            <div>
              <p className="text-xs">
                입력과 재시도 정보를 지울까요? 서버에 저장된 기록은 유지됩니다.
              </p>
              <Button
                variant="danger"
                onClick={() => {
                  draft.discard();
                  onReset?.();
                  setDiscarding(false);
                }}
              >
                초안 지우기
              </Button>
              <Button variant="ghost" onClick={() => setDiscarding(false)}>
                계속 작성
              </Button>
            </div>
          ) : (
            <Button variant="ghost" size="sm" onClick={() => setDiscarding(true)}>
              초안 초기화
            </Button>
          )}
        </div>
      )}
    </>
  );
}
