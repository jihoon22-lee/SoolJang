import { GlassWater } from "lucide-react";
import { Button } from "@/components/ui/primitives";

/** 이 병에서 바로 한 잔 기록한다. */
export function PourButton({ onClick }: { onClick: () => void }) {
  return (
    <Button size="sm" variant="secondary" onClick={onClick} className="shrink-0 whitespace-nowrap">
      <GlassWater className="h-3.5 w-3.5 text-[var(--accent)]" />한 잔
    </Button>
  );
}
