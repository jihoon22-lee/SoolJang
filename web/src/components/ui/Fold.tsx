import { ChevronDown } from "lucide-react";
import { type ReactNode, useState } from "react";
import { cn } from "@/lib/cn";
import { Button } from "./primitives";

/** 누르면 안쪽이 펼쳐지는 줄. 펼치기 전에는 안쪽을 그리지도 불러오지도 않는다. */
export function Fold({
  summary,
  className,
  children,
}: {
  summary: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  const [opened, setOpened] = useState(false);
  return (
    <details onToggle={(event) => event.currentTarget.open && setOpened(true)}>
      <summary
        className={cn(
          "flex min-h-11 cursor-pointer list-none items-center gap-3 rounded-lg py-2 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)] [&::-webkit-details-marker]:hidden",
          className,
        )}
      >
        {summary}
        <ChevronDown
          aria-hidden="true"
          className="h-4 w-4 shrink-0 text-[var(--ink-muted)] transition-transform motion-reduce:transition-none [details[open]>summary>&]:rotate-180"
        />
      </summary>
      {opened && children}
    </details>
  );
}

/** 앞의 몇 줄만 보이는 목록을 끝까지 편다. */
export function MoreButton({
  open,
  what = "",
  rest,
  unit,
  onToggle,
}: {
  open: boolean;
  /** 무엇이 더 있는지. 바로 위 목록만으로 알 수 있으면 비운다. */
  what?: string;
  rest: number;
  unit: string;
  onToggle: () => void;
}) {
  if (rest <= 0) return null;
  return (
    <Button size="sm" variant="ghost" aria-expanded={open} onClick={onToggle}>
      {open ? "접기" : `${what && `${what} `}${rest}${unit} 더 보기`}
    </Button>
  );
}
