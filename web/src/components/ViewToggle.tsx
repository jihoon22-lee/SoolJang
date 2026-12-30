import { LayoutGrid, List } from "lucide-react";
import { cn } from "@/lib/cn";
import type { ViewMode } from "@/lib/viewMode";

const OPTIONS = [
  { mode: "grid", label: "카드로 보기", Icon: LayoutGrid },
  { mode: "list", label: "목록으로 보기", Icon: List },
] as const;

export function ViewToggle({
  mode,
  onChange,
}: {
  mode: ViewMode;
  onChange: (next: ViewMode) => void;
}) {
  return (
    <fieldset className="flex shrink-0 rounded-xl border border-[var(--border-strong)] bg-[var(--surface)]">
      <legend className="sr-only">보기 방식</legend>
      {OPTIONS.map(({ mode: value, label, Icon }) => (
        <button
          key={value}
          type="button"
          aria-label={label}
          aria-pressed={mode === value}
          onClick={() => onChange(value)}
          className={cn(
            "flex h-11 w-11 items-center justify-center rounded-[11px]",
            mode === value
              ? "bg-[var(--accent-soft)] text-[var(--accent)]"
              : "text-[var(--ink-muted)] hover:text-[var(--ink)]",
          )}
        >
          <Icon className="h-4 w-4" />
        </button>
      ))}
    </fieldset>
  );
}
