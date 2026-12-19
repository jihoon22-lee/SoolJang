import {
  BarChart3,
  Camera,
  GlassWater,
  Home,
  LogOut,
  Moon,
  Plus,
  ScanBarcode,
  Search,
  Settings,
  Sparkles,
  Sun,
  WifiOff,
  Wine,
} from "lucide-react";
import { lazy, type ReactNode, Suspense, useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router";
import { cn } from "@/lib/cn";
import { useTheme } from "@/lib/theme";
import { useAuth } from "./AuthGate";

const CommandPalette = lazy(() =>
  import("./CommandPalette").then((m) => ({ default: m.CommandPalette })),
);
const Modal = lazy(() => import("./ui/ModalDrawer").then((m) => ({ default: m.Modal })));

export interface ShellQuickActions {
  openQuickPour: () => void;
  openQuickIntake: () => void;
  openSommelier: () => void;
  openBarcodeScan: () => void;
}

const NAV_ITEMS = [
  { to: "/", label: "홈", icon: Home, end: true },
  { to: "/cellar", label: "내 셀러", icon: Wine, end: false },
  { to: "/tastings", label: "시음 노트", icon: GlassWater, end: false },
  { to: "/insights", label: "인사이트", icon: BarChart3, end: false },
] as const;

export function AppShell({
  quickActions,
  children,
}: {
  quickActions: ShellQuickActions;
  children?: ReactNode;
}) {
  const { user, logout } = useAuth();
  const { resolved, cycleTheme } = useTheme();
  const [cmdOpen, setCmdOpen] = useState(false);
  const [hubOpen, setHubOpen] = useState(false);
  const [offline, setOffline] = useState(() =>
    typeof navigator !== "undefined" ? !navigator.onLine : false,
  );
  const [swUpdater, setSwUpdater] = useState<((reloadPage?: boolean) => Promise<void>) | null>(
    null,
  );

  useEffect(() => {
    const onCommand = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && !e.isComposing && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setHubOpen(false);
        setCmdOpen((prev) => !prev);
      }
    };
    const goOff = () => setOffline(true);
    const goOn = () => setOffline(false);
    const onSwUpdate = (ev: Event) => {
      const detail = (ev as CustomEvent).detail;
      if (typeof detail === "function") {
        setSwUpdater(() => detail as (reloadPage?: boolean) => Promise<void>);
      }
    };
    window.addEventListener("keydown", onCommand);
    window.addEventListener("offline", goOff);
    window.addEventListener("online", goOn);
    window.addEventListener("sooljang:sw-update", onSwUpdate);
    return () => {
      window.removeEventListener("keydown", onCommand);
      window.removeEventListener("offline", goOff);
      window.removeEventListener("online", goOn);
      window.removeEventListener("sooljang:sw-update", onSwUpdate);
    };
  }, []);

  const dispatchAction = (action: "pour" | "intake" | "sommelier" | "scan") => {
    setHubOpen(false);
    if (action === "pour") quickActions.openQuickPour();
    else if (action === "intake") quickActions.openQuickIntake();
    else if (action === "sommelier") quickActions.openSommelier();
    else quickActions.openBarcodeScan();
  };

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--ink)]">
      {/* Desktop Left Sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 flex-col border-r border-[var(--border)] bg-[var(--surface)] px-4 py-5 md:flex">
        <div className="mb-6 flex items-center justify-between px-1">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[var(--accent-soft)] text-[var(--accent)]">
              <Wine className="h-5 w-5" />
            </div>
            <div>
              <span className="font-display block text-lg font-bold leading-none">술장</span>
              <span className="text-[11px] text-[var(--ink-muted)]">{user.display_name}</span>
            </div>
          </div>
          <button
            type="button"
            onClick={cycleTheme}
            aria-label={resolved === "dark" ? "라이트 테마로 전환" : "다크 테마로 전환"}
            className="rounded-lg p-1.5 text-[var(--ink-muted)] hover:bg-[var(--surface-raised)] hover:text-[var(--ink)]"
          >
            {resolved === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>

        <button
          type="button"
          onClick={() => setCmdOpen(true)}
          className="mb-4 flex h-9 items-center justify-between rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] px-3 text-xs text-[var(--ink-muted)] hover:border-[var(--accent)]/60"
        >
          <span className="flex items-center gap-2">
            <Search className="h-3.5 w-3.5" />
            빠른 검색
          </span>
          <kbd className="rounded bg-[var(--surface)] px-1.5 py-0.5 text-[10px]">⌘K</kbd>
        </button>

        <button
          type="button"
          onClick={() => setHubOpen(true)}
          className="mb-5 flex h-10 items-center justify-center gap-2 rounded-xl bg-[var(--accent)] text-sm font-semibold text-[var(--accent-ink)] shadow-sm transition-colors hover:bg-[var(--accent-hover)]"
        >
          <Plus className="h-4 w-4" />
          빠른 기록 · 등록
        </button>

        <nav className="flex-1 space-y-1" aria-label="주 메뉴">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors",
                  isActive
                    ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                    : "text-[var(--ink-muted)] hover:bg-[var(--surface-raised)] hover:text-[var(--ink)]",
                )
              }
            >
              <Icon className="h-4 w-4" />
              {label}
            </NavLink>
          ))}
        </nav>

        <div className="space-y-1 border-t border-[var(--border)] pt-3">
          <NavLink
            to="/settings"
            className={({ isActive }) =>
              cn(
                "flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition-colors",
                isActive
                  ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "text-[var(--ink-muted)] hover:bg-[var(--surface-raised)] hover:text-[var(--ink)]",
              )
            }
          >
            <Settings className="h-4 w-4" />
            설정
          </NavLink>
          <button
            type="button"
            onClick={() => void logout()}
            className="flex w-full items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium text-[var(--ink-muted)] hover:bg-[var(--surface-raised)] hover:text-[var(--ink)]"
          >
            <LogOut className="h-4 w-4" />
            로그아웃
          </button>
        </div>
      </aside>

      {/* Mobile Top Header */}
      <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-[var(--border)] bg-[var(--surface)]/90 px-4 backdrop-blur-md md:hidden">
        <div className="flex items-center gap-2">
          <Wine className="h-5 w-5 text-[var(--accent)]" />
          <span className="font-display text-lg font-bold">술장</span>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setCmdOpen(true)}
            aria-label="빠른 검색"
            className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg p-2 text-[var(--ink-muted)] hover:text-[var(--ink)]"
          >
            <Search className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={cycleTheme}
            aria-label="테마 전환"
            className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg p-2 text-[var(--ink-muted)] hover:text-[var(--ink)]"
          >
            {resolved === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
          <NavLink
            to="/settings"
            aria-label="설정"
            className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg p-2 text-[var(--ink-muted)] hover:text-[var(--ink)]"
          >
            <Settings className="h-4 w-4" />
          </NavLink>
        </div>
      </header>

      {/* PWA Update Banner */}
      {swUpdater && (
        <output className="flex flex-wrap items-center justify-center gap-3 bg-[var(--accent-soft)] px-4 py-2 text-xs font-medium text-[var(--accent)] md:pl-60">
          <span>술장 새 버전이 준비되었습니다.</span>
          <button
            type="button"
            onClick={() => void swUpdater(true)}
            className="rounded-lg bg-[var(--accent)] px-3 py-1 text-xs font-semibold text-white hover:opacity-90"
          >
            지금 새로고침
          </button>
        </output>
      )}

      {/* Offline Read Notice */}
      {offline && (
        <div className="flex items-center justify-center gap-2 bg-[var(--warn-soft)] px-4 py-2 text-xs font-medium text-[var(--warn)] md:pl-60">
          <WifiOff className="h-3.5 w-3.5" />
          오프라인 읽기 모드입니다. 캐시된 컬렉션을 조회할 수 있으며 저장은 온라인 복구 후
          가능합니다.
        </div>
      )}

      {/* Main Content */}
      <main className="mx-auto max-w-6xl px-4 pt-5 pb-24 md:ml-60 md:px-8 md:pt-7 md:pb-10">
        {children ?? <Outlet />}
      </main>

      {/* Mobile Bottom 4+1 Navigation */}
      <nav
        aria-label="모바일 하단 메뉴"
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 items-center border-t border-[var(--border)] bg-[var(--surface)]/95 px-2 py-1.5 backdrop-blur-md md:hidden"
      >
        {NAV_ITEMS.slice(0, 2).map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              cn(
                "flex flex-col items-center gap-0.5 rounded-xl py-1.5 text-[11px] font-medium",
                isActive ? "text-[var(--accent)]" : "text-[var(--ink-muted)]",
              )
            }
          >
            <Icon className="h-5 w-5" />
            {label}
          </NavLink>
        ))}

        <button
          type="button"
          onClick={() => setHubOpen(true)}
          aria-label="빠른 기록 및 등록"
          className="mx-auto flex h-12 w-12 -translate-y-2 items-center justify-center rounded-2xl bg-[var(--accent)] text-[var(--accent-ink)] shadow-lg"
        >
          <Plus className="h-6 w-6" />
        </button>

        {NAV_ITEMS.slice(2).map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              cn(
                "flex flex-col items-center gap-0.5 rounded-xl py-1.5 text-[11px] font-medium",
                isActive ? "text-[var(--accent)]" : "text-[var(--ink-muted)]",
              )
            }
          >
            <Icon className="h-5 w-5" />
            {label}
          </NavLink>
        ))}
      </nav>

      {/* + Quick-Log Hub Modal */}
      <Suspense fallback={null}>
        {hubOpen && (
          <Modal
            open={hubOpen}
            onOpenChange={setHubOpen}
            title="무엇을 기록할까요?"
            description="자주 쓰는 작업을 한 번에 실행합니다."
            size="sm"
          >
            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => dispatchAction("pour")}
                className="flex flex-col items-start gap-2 rounded-2xl border border-[var(--border)] bg-[var(--surface-raised)] p-4 text-left transition-colors hover:border-[var(--accent)]"
              >
                <GlassWater className="h-5 w-5 text-[var(--accent)]" />
                <div>
                  <p className="text-sm font-semibold">한 잔 기록</p>
                  <p className="mt-0.5 text-xs text-[var(--ink-muted)]">열린 병 또는 바 한 잔</p>
                </div>
              </button>
              <button
                type="button"
                onClick={() => dispatchAction("intake")}
                className="flex flex-col items-start gap-2 rounded-2xl border border-[var(--border)] bg-[var(--surface-raised)] p-4 text-left transition-colors hover:border-[var(--accent)]"
              >
                <Camera className="h-5 w-5 text-[var(--accent)]" />
                <div>
                  <p className="text-sm font-semibold">산 술 등록</p>
                  <p className="mt-0.5 text-xs text-[var(--ink-muted)]">라벨·영수증 AI OCR 지원</p>
                </div>
              </button>
              <button
                type="button"
                onClick={() => dispatchAction("scan")}
                className="flex flex-col items-start gap-2 rounded-2xl border border-[var(--border)] bg-[var(--surface-raised)] p-4 text-left transition-colors hover:border-[var(--accent)]"
              >
                <ScanBarcode className="h-5 w-5 text-[var(--accent)]" />
                <div>
                  <p className="text-sm font-semibold">매장 바코드 스캔</p>
                  <p className="mt-0.5 text-xs text-[var(--ink-muted)]">보유·구매가·시세 확인</p>
                </div>
              </button>
              <button
                type="button"
                onClick={() => dispatchAction("sommelier")}
                className="flex flex-col items-start gap-2 rounded-2xl border border-[var(--border)] bg-[var(--surface-raised)] p-4 text-left transition-colors hover:border-[var(--accent)]"
              >
                <Sparkles className="h-5 w-5 text-[var(--accent)]" />
                <div>
                  <p className="text-sm font-semibold">AI 소믈리에</p>
                  <p className="mt-0.5 text-xs text-[var(--ink-muted)]">오늘 뭐 마실까 추천</p>
                </div>
              </button>
            </div>
          </Modal>
        )}

        {cmdOpen && (
          <CommandPalette open={cmdOpen} onOpenChange={setCmdOpen} onQuickAction={dispatchAction} />
        )}
      </Suspense>
    </div>
  );
}
