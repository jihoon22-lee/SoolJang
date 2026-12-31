import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, GlassWater, Home, Search, Settings, Sparkles, Wine } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { api } from "@/api/client";
import { formatCategoryPath, formatRating } from "@/format";
import { useOffline } from "@/lib/connectivity";
import { cachedProducts, searchSaved } from "@/lib/savedCellar";
import { Modal } from "./ui/ModalDrawer";

export function CommandPalette({
  open,
  onOpenChange,
  onQuickAction,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onQuickAction: (action: "pour" | "intake" | "sommelier" | "scan") => void;
}) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const offline = useOffline();
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(query.trim());
      setActiveIndex(0);
    }, 90);
    return () => window.clearTimeout(timer);
  }, [query]);

  const productsQuery = useQuery({
    queryKey: ["products", "cmd", debouncedQuery],
    queryFn: () => api.listProducts({ q: debouncedQuery || undefined, limit: 8 }),
    enabled: open && !offline,
  });

  const typing = query.trim() !== debouncedQuery;
  const items = typing
    ? []
    : offline
      ? searchSaved(cachedProducts(qc), debouncedQuery).slice(0, 8)
      : (productsQuery.data?.items ?? []);

  const go = (to: string) => {
    onOpenChange(false);
    setQuery("");
    setDebouncedQuery("");
    setActiveIndex(0);
    navigate(to);
  };

  const trigger = (action: "pour" | "intake" | "sommelier" | "scan") => {
    onOpenChange(false);
    setQuery("");
    setDebouncedQuery("");
    onQuickAction(action);
  };

  return (
    <Modal open={open} onOpenChange={onOpenChange} title="빠른 검색 · 명령" size="md">
      <div className="relative mb-3">
        <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[var(--ink-muted)]" />
        <input
          type="search"
          data-autofocus
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing || items.length === 0) return;
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActiveIndex((prev) => (prev + 1) % items.length);
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActiveIndex((prev) => (prev - 1 + items.length) % items.length);
            } else if (e.key === "Enter") {
              const target = items[activeIndex];
              if (target) {
                e.preventDefault();
                go(`/cellar/${target.id}`);
              }
            }
          }}
          placeholder="술 이름, 초성(ㄱㄹㅇㄹㅋ), 영문명 검색..."
          className="h-11 w-full rounded-xl border border-[var(--border-strong)] bg-[var(--surface-raised)] pr-3 pl-9 text-sm text-[var(--ink)] focus:border-[var(--accent)] focus:outline-none"
        />
      </div>

      <div className="space-y-3">
        <div>
          <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
            빠른 실행
          </p>
          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              onClick={() => trigger("pour")}
              className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] px-3 py-2 text-left text-xs font-medium hover:border-[var(--accent)]"
            >
              <GlassWater className="h-4 w-4 text-[var(--accent)]" />한 잔 기록
            </button>
            <button
              type="button"
              onClick={() => trigger("intake")}
              className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] px-3 py-2 text-left text-xs font-medium hover:border-[var(--accent)]"
            >
              <Wine className="h-4 w-4 text-[var(--accent)]" />산 술 등록 / AI OCR
            </button>
            <button
              type="button"
              onClick={() => trigger("sommelier")}
              className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] px-3 py-2 text-left text-xs font-medium hover:border-[var(--accent)]"
            >
              <Sparkles className="h-4 w-4 text-[var(--accent)]" />
              오늘 뭐 마실까? (AI)
            </button>
            <button
              type="button"
              onClick={() => trigger("scan")}
              className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] px-3 py-2 text-left text-xs font-medium hover:border-[var(--accent)]"
            >
              <Search className="h-4 w-4 text-[var(--accent)]" />
              매장 바코드 스캔
            </button>
          </div>
        </div>

        <div>
          <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
            {offline ? "이 기기에 저장된 제품" : "내 술장 제품"}
          </p>
          <div className="max-h-52 space-y-1 overflow-y-auto">
            {items.map((item, idx) => (
              <button
                key={item.id}
                type="button"
                onClick={() => go(`/cellar/${item.id}`)}
                onMouseEnter={() => setActiveIndex(idx)}
                className={`flex w-full items-center justify-between rounded-xl px-3 py-2 text-left transition-colors ${
                  idx === activeIndex
                    ? "bg-[var(--accent-soft)] ring-1 ring-[var(--accent)]/40"
                    : "hover:bg-[var(--surface-raised)]"
                }`}
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-[var(--ink)]">{item.name}</p>
                  <p className="truncate text-xs text-[var(--ink-muted)]">
                    {formatCategoryPath(item.category_path)} · 보유{" "}
                    {item.metrics?.in_stock_count ?? 0}병
                  </p>
                </div>
                <span className="tabular-nums ml-2 shrink-0 text-xs font-semibold text-[var(--accent)]">
                  {formatRating(item.effective_rating)}
                </span>
              </button>
            ))}
            {(typing || productsQuery.isLoading) && (
              <output className="p-3 text-xs">검색 중…</output>
            )}
            {!typing && (offline ? !items.length : productsQuery.data?.items.length === 0) && (
              <p className="px-3 py-3 text-xs text-[var(--ink-muted)]">검색 결과가 없습니다.</p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap gap-1.5 border-t border-[var(--border)] pt-2.5">
          {[
            { to: "/", label: "홈", icon: Home },
            { to: "/cellar", label: "내 셀러", icon: Wine },
            { to: "/tastings", label: "시음 노트", icon: GlassWater },
            { to: "/insights", label: "인사이트 & 위시", icon: BarChart3 },
            { to: "/settings", label: "설정", icon: Settings },
          ].map(({ to, label, icon: Icon }) => (
            <button
              key={to}
              type="button"
              onClick={() => go(to)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--surface-raised)] px-2.5 py-1.5 text-xs text-[var(--ink-muted)] hover:text-[var(--ink)]"
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          ))}
        </div>
      </div>
    </Modal>
  );
}
