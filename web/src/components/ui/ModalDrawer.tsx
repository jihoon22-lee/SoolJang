import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { type ReactNode, useRef } from "react";
import { cn } from "@/lib/cn";
import { Button } from "./primitives";

// 창과 그 배경은 모두 z-40이다. 같은 층에서는 나중에 연 창의 배경이 먼저 연 창까지 덮는다.

/**
 * 모든 창이 함께 쓰는 동작.
 * 열면 `data-autofocus`가 붙은 칸으로, 닫으면 연 자리로 키보드 초점을 옮긴다.
 * 트리거 없이 여는 Radix Dialog는 스스로 되돌리지 않는다. 연 버튼이 사라졌으면 본문으로 보낸다.
 * 알림은 창 밖에 그려지지만, 알림을 닫았다고 적던 창까지 닫히면 안 된다.
 */
export function useDialogContent() {
  const opener = useRef<Element | null>(null);
  return {
    onOpenAutoFocus: (event: Event) => {
      opener.current = document.activeElement;
      const first = (event.target as Element | null)?.querySelector<HTMLElement>(
        "[data-autofocus]",
      );
      if (!first) return;
      event.preventDefault();
      first.focus();
    },
    onCloseAutoFocus: (event: Event) => {
      event.preventDefault();
      const from = opener.current;
      if (from instanceof HTMLElement && from !== document.body && from.isConnected)
        from.focus({ preventScroll: true });
      else if (document.activeElement === document.body)
        document.querySelector("main")?.focus({ preventScroll: true });
    },
    onInteractOutside: (event: Event) => {
      if (event.target instanceof Element && event.target.closest("[data-toast]"))
        event.preventDefault();
    },
  };
}

export function Modal({
  open,
  onOpenChange,
  title,
  description,
  children,
  size = "md",
  atTop = false,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  size?: "sm" | "md" | "lg";
  /** 적는 동안 결과가 바뀌는 창. 위에 붙여, 높이가 달라져도 적는 칸이 움직이지 않게 한다. */
  atTop?: boolean;
}) {
  const content = useDialogContent();
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/60 backdrop-blur-[2px]" />
        <Dialog.Content
          {...content}
          className={cn(
            "fixed left-1/2 z-40 w-[calc(100vw-2rem)] -translate-x-1/2 overflow-y-auto rounded-2xl border border-[var(--border-strong)] bg-[var(--surface)] p-5 shadow-2xl focus:outline-none sm:p-6",
            atTop
              ? "top-3 max-h-[calc(100vh-1.5rem)] sm:top-[10vh] sm:max-h-[80vh]"
              : "top-1/2 max-h-[90vh] -translate-y-1/2",
            size === "sm" && "max-w-md",
            size === "md" && "max-w-xl",
            size === "lg" && "max-w-3xl",
          )}
        >
          <div className="mb-4 flex items-start justify-between gap-3">
            <div className="min-w-0">
              <Dialog.Title className="font-display text-lg font-bold text-[var(--ink)]">
                {title}
              </Dialog.Title>
              {description && (
                <Dialog.Description className="mt-1 text-xs text-[var(--ink-muted)]">
                  {description}
                </Dialog.Description>
              )}
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label="닫기"
                className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg p-1.5 text-[var(--ink-muted)] hover:bg-[var(--surface-raised)] hover:text-[var(--ink)]"
              >
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** 데스크톱에서는 우측 드로어, 모바일에서는 하단 시트로 열리는 반응형 패널 */
export function Drawer({
  open,
  onOpenChange,
  title,
  description,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
}) {
  const content = useDialogContent();
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/60 backdrop-blur-[2px]" />
        <Dialog.Content
          {...content}
          className="fixed right-0 bottom-0 left-0 z-40 max-h-[92vh] overflow-y-auto rounded-t-3xl border-t border-[var(--border-strong)] bg-[var(--surface)] p-5 shadow-2xl focus:outline-none md:top-0 md:left-auto md:max-h-screen md:w-full md:max-w-lg md:rounded-none md:border-t-0 md:border-l md:p-6"
        >
          <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-[var(--border-strong)] md:hidden" />
          <div className="mb-4 flex items-start justify-between gap-3">
            <div className="min-w-0">
              <Dialog.Title className="font-display text-lg font-bold text-[var(--ink)]">
                {title}
              </Dialog.Title>
              {description && (
                <Dialog.Description className="mt-1 text-xs text-[var(--ink-muted)]">
                  {description}
                </Dialog.Description>
              )}
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label="닫기"
                className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg p-1.5 text-[var(--ink-muted)] hover:bg-[var(--surface-raised)] hover:text-[var(--ink)]"
              >
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** 내용이 길어도 늘 손에 닿는 저장 줄. 음수 위치로 `Drawer`의 안쪽 여백까지 덮어 바닥에 붙는다. */
export function DrawerFooter({ children }: { children: ReactNode }) {
  return (
    <div className="sticky -bottom-5 z-10 -mx-5 -mb-5 flex gap-2 border-t border-[var(--border)] bg-[var(--surface)] px-5 pt-3 pb-[max(1.25rem,env(safe-area-inset-bottom))] md:-bottom-6 md:-mx-6 md:-mb-6 md:px-6">
      {children}
    </div>
  );
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel = "삭제",
  onConfirm,
  loading = false,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  confirmLabel?: string;
  onConfirm: () => void;
  loading?: boolean;
}) {
  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      description={description}
      size="sm"
    >
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="ghost" onClick={() => onOpenChange(false)}>
          취소
        </Button>
        <Button variant="danger" loading={loading} onClick={onConfirm}>
          {confirmLabel}
        </Button>
      </div>
    </Modal>
  );
}
