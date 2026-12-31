import { CheckCircle2, Info, X, XCircle } from "lucide-react";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { cn } from "@/lib/cn";

export type ToastTone = "info" | "success" | "error";

interface ToastEntry {
  id: number;
  message: string;
  tone: ToastTone;
}

interface ToastContextValue {
  push: (message: string, tone?: ToastTone) => void;
  success: (message: string) => void;
  error: (message: string) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

let nextId = 1;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastEntry[]>([]);
  const timersRef = useRef<Set<number>>(new Set());

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      for (const timer of timers) window.clearTimeout(timer);
      timers.clear();
    };
  }, []);

  const dismiss = useCallback((id: number) => {
    setItems((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const push = useCallback(
    (message: string, tone: ToastTone = "info") => {
      const id = nextId++;
      setItems((prev) => [...prev.slice(-3), { id, message, tone }]);
      const timer = window.setTimeout(() => {
        timersRef.current.delete(timer);
        dismiss(id);
      }, 3600);
      timersRef.current.add(timer);
    },
    [dismiss],
  );

  const success = useCallback((m: string) => push(m, "success"), [push]);
  const error = useCallback((m: string) => push(m, "error"), [push]);

  return (
    <ToastContext.Provider value={{ push, success, error }}>
      {children}
      <output
        aria-live="polite"
        className="pointer-events-none fixed right-4 bottom-20 z-50 flex flex-col gap-2 md:bottom-6"
      >
        {items.map((item) => (
          <div
            key={item.id}
            data-toast
            className={cn(
              "pointer-events-auto flex items-center gap-2.5 rounded-xl border px-4 py-2.5 text-sm shadow-lg backdrop-blur-md transition-all",
              item.tone === "success" &&
                "border-[var(--success)]/40 bg-[var(--surface)] text-[var(--ink)]",
              item.tone === "error" &&
                "border-[var(--danger)]/50 bg-[var(--surface)] text-[var(--ink)]",
              item.tone === "info" && "border-[var(--border-strong)] bg-[var(--surface)]",
            )}
          >
            {item.tone === "success" && (
              <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--success)]" />
            )}
            {item.tone === "error" && <XCircle className="h-4 w-4 shrink-0 text-[var(--danger)]" />}
            {item.tone === "info" && <Info className="h-4 w-4 shrink-0 text-[var(--accent)]" />}
            <span className="max-w-xs leading-snug">{item.message}</span>
            <button
              type="button"
              onClick={() => dismiss(item.id)}
              className="ml-1 rounded p-0.5 text-[var(--ink-muted)] hover:text-[var(--ink)]"
              aria-label="닫기"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      </output>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used within ToastProvider");
  return ctx;
}
