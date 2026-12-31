import * as Dialog from "@radix-ui/react-dialog";
import { ChevronLeft, ChevronRight, ExternalLink, ImageDown, Trash2, X } from "lucide-react";
import { type TouchEvent, useRef } from "react";
import { attachmentUrl, type GalleryItem } from "@/api/client";
import { safeHttpUrl, todayLocal } from "@/format";
import { cn } from "@/lib/cn";

const SWIPE_PX = 50;

const MATCH_NOTE: Record<string, string> = {
  edition: "연도나 도안이 다를 수 있습니다",
  pack: "용량이나 포장이 다를 수 있습니다",
  chosen: "직접 고른 이미지",
};

const CONTROL =
  "inline-flex min-h-11 min-w-11 items-center justify-center gap-1.5 rounded-full px-3 text-sm hover:bg-white/15 focus-visible:outline-2 focus-visible:outline-white disabled:opacity-30";

export function photoLabel(item: GalleryItem): string {
  if (item.kind === "cover") return "대표 이미지";
  if (item.tasted_on) return `${item.tasted_on} 시음 사진`;
  return `${todayLocal(new Date(item.created_at))}에 올린 사진`;
}

/** 대표 이미지와 내 사진을 화면 가득 넘겨 본다. 버튼·화살표 키·밀기로 움직인다. */
export function PhotoViewer({
  name,
  items,
  current,
  onMove,
  onClose,
  onDelete,
  onReplaceCover,
}: {
  name: string;
  items: GalleryItem[];
  current: GalleryItem;
  onMove: (id: string) => void;
  onClose: () => void;
  onDelete: (item: GalleryItem) => void;
  onReplaceCover: () => void;
}) {
  const touch = useRef<{ x: number; y: number } | null>(null);
  // 닫은 뒤 키보드 초점을 되돌릴 자리. 트리거 없이 여는 Radix Dialog는 스스로 되돌리지 않는다.
  const opener = useRef(document.activeElement);
  const index = items.findIndex((item) => item.id === current.id);
  const isCover = current.kind === "cover";
  const source = current.source;
  const page = safeHttpUrl(source?.page_url);
  const note = source && MATCH_NOTE[source.match];

  function move(step: number) {
    const next = items[index + step];
    if (next) onMove(next.id);
  }

  function endSwipe(event: TouchEvent) {
    const from = touch.current;
    const to = event.changedTouches[0];
    touch.current = null;
    if (!from || !to) return;
    const dx = to.clientX - from.x;
    if (Math.abs(dx) < SWIPE_PX || Math.abs(dx) < Math.abs(to.clientY - from.y)) return;
    move(dx < 0 ? 1 : -1);
  }

  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black" />
        {/* 삭제 확인 창(z-40·50)이 이 화면 위에 덮이도록 배경과 같은 층에 둔다. */}
        <Dialog.Content
          className="fixed inset-0 z-40 flex flex-col text-[#f2ece1] focus:outline-none"
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            if (opener.current instanceof HTMLElement) opener.current.focus();
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowLeft") move(-1);
            if (event.key === "ArrowRight") move(1);
          }}
        >
          <div className="flex items-center gap-3 px-3 pt-3">
            <Dialog.Title className="min-w-0 flex-1 truncate pl-1 text-sm font-semibold">
              {name}
            </Dialog.Title>
            {items.length > 1 && (
              <span className="tabular-nums text-sm text-[#f2ece1]/75">
                {index + 1} / {items.length}
              </span>
            )}
            <Dialog.Close className={CONTROL} aria-label="닫기">
              <X className="h-5 w-5" />
            </Dialog.Close>
          </div>

          <div
            data-testid="viewer-stage"
            className="relative min-h-0 flex-1 p-3 sm:px-20"
            onTouchStart={(event) => {
              // 두 손가락 확대를 넘기기로 읽지 않는다.
              const first = event.touches[0];
              touch.current =
                event.touches.length === 1 && first ? { x: first.clientX, y: first.clientY } : null;
            }}
            onTouchEnd={endSwipe}
          >
            <img
              key={current.id}
              src={attachmentUrl(current.id, "medium") ?? undefined}
              alt={isCover ? `${name} 대표 이미지` : current.caption || photoLabel(current)}
              className={cn(
                "mx-auto h-full rounded-2xl object-contain",
                isCover ? "cover-tile w-full max-w-xl p-6" : "max-w-full",
              )}
            />
            {items.length > 1 && (
              <>
                <button
                  type="button"
                  aria-label="이전 사진"
                  disabled={index <= 0}
                  onClick={() => move(-1)}
                  className={cn(CONTROL, "absolute top-1/2 left-3 -translate-y-1/2 bg-black/50")}
                >
                  <ChevronLeft className="h-5 w-5" />
                </button>
                <button
                  type="button"
                  aria-label="다음 사진"
                  disabled={index >= items.length - 1}
                  onClick={() => move(1)}
                  className={cn(CONTROL, "absolute top-1/2 right-3 -translate-y-1/2 bg-black/50")}
                >
                  <ChevronRight className="h-5 w-5" />
                </button>
              </>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
            <div className="min-w-0 text-sm">
              <Dialog.Description className="font-medium">{photoLabel(current)}</Dialog.Description>
              {note && <p className="text-xs text-[#f2ece1]/75">{note}</p>}
              {!isCover && current.caption && (
                <p className="text-xs text-[#f2ece1]/75">{current.caption}</p>
              )}
            </div>
            <div className="flex flex-wrap items-center">
              {isCover && page && (
                <a
                  href={page}
                  title={source?.title ?? undefined}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={CONTROL}
                >
                  <ExternalLink className="h-4 w-4" />
                  출처 {new URL(page).hostname.replace(/^www\./, "")}
                </a>
              )}
              {isCover && (
                <button type="button" onClick={onReplaceCover} className={CONTROL}>
                  <ImageDown className="h-4 w-4" />
                  다른 이미지 찾기
                </button>
              )}
              {!isCover && (
                <a
                  href={attachmentUrl(current.id, "original") ?? undefined}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={CONTROL}
                >
                  <ExternalLink className="h-4 w-4" />
                  원본 보기
                </a>
              )}
              <button
                type="button"
                aria-label={isCover ? "대표 이미지 삭제" : "사진 삭제"}
                onClick={() => onDelete(current)}
                className={CONTROL}
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
