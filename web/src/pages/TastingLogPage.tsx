import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Edit3,
  GlassWater,
  Plus,
  Trash2,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { ApiError, api, type TastingItem } from "@/api/client";
import { EditTastingModal } from "@/components/drawers/EditTastingModal";
import { RowItem, RowList, RowSkeleton } from "@/components/RowList";
import { ConfirmDialog } from "@/components/ui/ModalDrawer";
import {
  Badge,
  BottleVisual,
  Button,
  Card,
  EmptyState,
  QueryErrorState,
  Skeleton,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { ViewToggle } from "@/components/ViewToggle";
import { formatRating } from "@/format";
import { useViewMode } from "@/lib/viewMode";

function monthString(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

function shiftMonth(ym: string, delta: number): string {
  const [yStr, mStr] = ym.split("-");
  const d = new Date(Number(yStr), Number(mStr) - 1 + delta, 1);
  return monthString(d);
}

export function TastingLogPage({ onOpenQuickPour }: { onOpenQuickPour: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();

  const [viewMode, setViewMode] = useViewMode("tastings");
  const [month, setMonth] = useState(() => monthString(new Date()));
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  const [editingTasting, setEditingTasting] = useState<TastingItem | null>(null);
  const [deletingTasting, setDeletingTasting] = useState<TastingItem | null>(null);

  const calendarQuery = useQuery({
    queryKey: ["tastings", "calendar", month],
    queryFn: () => api.tastingCalendar(month),
  });

  const tastingsQuery = useInfiniteQuery({
    queryKey: ["tastings", "list", selectedDay],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      api.listTastings({
        tasted_on_min: selectedDay ?? undefined,
        tasted_on_max: selectedDay ?? undefined,
        limit: 30,
        cursor: pageParam,
      }),
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });

  const deleteMutation = useMutation({
    mutationFn: (t: TastingItem) => api.deleteTasting(t.id, t.updated_at),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tastings"] });
      qc.invalidateQueries({ queryKey: ["history"] });
      qc.invalidateQueries({ queryKey: ["bottles"] });
      qc.invalidateQueries({ queryKey: ["products"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      setDeletingTasting(null);
      toast.success("시음 기록을 삭제했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "삭제 실패"),
  });

  const calendarCells = useMemo(() => {
    const [yStr, mStr] = month.split("-");
    const year = Number(yStr);
    const mon = Number(mStr) - 1;
    const firstWeekday = new Date(year, mon, 1).getDay();
    const daysInMonth = new Date(year, mon + 1, 0).getDate();
    const byDate = new Map((calendarQuery.data ?? []).map((d) => [d.date, d]));

    const cells: {
      key: string;
      date: string | null;
      day: number | null;
      count: number;
      pouredMl: number;
    }[] = [];
    for (let i = 0; i < firstWeekday; i++) {
      cells.push({ key: `pad-${month}-${i}`, date: null, day: null, count: 0, pouredMl: 0 });
    }
    for (let day = 1; day <= daysInMonth; day++) {
      const iso = `${month}-${String(day).padStart(2, "0")}`;
      const hit = byDate.get(iso);
      cells.push({
        key: iso,
        date: iso,
        day,
        count: hit?.count ?? 0,
        pouredMl: hit?.total_poured_ml ?? 0,
      });
    }
    return cells;
  }, [month, calendarQuery.data]);

  const items = useMemo(
    () => tastingsQuery.data?.pages.flatMap((page) => page.items) ?? [],
    [tastingsQuery.data],
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold">시음 노트</h1>
          <p className="text-xs text-[var(--ink-muted)]">
            월별 음주 캘린더와 향미 기록을 한눈에 돌아봅니다
          </p>
        </div>
        <Button variant="primary" size="sm" onClick={onOpenQuickPour}>
          <Plus className="h-4 w-4" />한 잔 기록
        </Button>
      </div>

      {/* Monthly Heatmap Calendar */}
      <Card className="p-4 sm:p-5">
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <CalendarDays className="h-4 w-4 text-[var(--accent)]" />
            <h2 className="font-display text-base font-bold">{month} 음주 캘린더</h2>
          </div>
          <div className="flex items-center gap-1">
            {selectedDay && (
              <Button size="sm" variant="ghost" onClick={() => setSelectedDay(null)}>
                {selectedDay} 필터 해제
              </Button>
            )}
            <button
              type="button"
              aria-label="이전 달"
              onClick={() => setMonth((m) => shiftMonth(m, -1))}
              className="flex min-h-10 min-w-10 items-center justify-center rounded-lg text-[var(--ink-muted)] hover:bg-[var(--surface-raised)]"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <button
              type="button"
              aria-label="다음 달"
              onClick={() => setMonth((m) => shiftMonth(m, 1))}
              className="flex min-h-10 min-w-10 items-center justify-center rounded-lg text-[var(--ink-muted)] hover:bg-[var(--surface-raised)]"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="grid grid-cols-7 gap-1.5 text-center text-[11px] text-[var(--ink-muted)]">
          {["일", "월", "화", "수", "목", "금", "토"].map((d) => (
            <div key={d} className="py-1 font-medium">
              {d}
            </div>
          ))}
          {calendarCells.map((cell) => {
            if (!cell.date || cell.day === null) {
              return <div key={cell.key} className="h-10" />;
            }
            const active = selectedDay === cell.date;
            const intensity =
              cell.count === 0
                ? "bg-[var(--surface-raised)]/40 text-[var(--ink-muted)]"
                : cell.count === 1
                  ? "bg-[var(--accent)]/25 text-[var(--ink)] font-semibold"
                  : "bg-[var(--accent)] text-[var(--accent-ink)] font-bold";
            return (
              <button
                key={cell.date}
                type="button"
                onClick={() => setSelectedDay((prev) => (prev === cell.date ? null : cell.date))}
                className={`tabular-nums flex h-10 flex-col items-center justify-center rounded-xl border text-xs transition-all ${intensity} ${
                  active ? "border-[var(--ink)] ring-2 ring-[var(--accent)]" : "border-transparent"
                }`}
              >
                <span>{cell.day}</span>
                {cell.count > 0 && <span className="text-[9px] leading-none">{cell.count}잔</span>}
              </button>
            );
          })}
        </div>
      </Card>

      {/* Tasting Diary Feed */}
      <section className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="font-display text-lg font-bold">
            {selectedDay ? `${selectedDay} 시음 기록` : "전체 시음 타임라인"}
          </h2>
          <div className="flex items-center gap-3">
            <span className="text-xs text-[var(--ink-muted)]">{items.length}건</span>
            <ViewToggle mode={viewMode} onChange={setViewMode} />
          </div>
        </div>

        {tastingsQuery.isError ? (
          <QueryErrorState
            title="시음 기록을 불러오지 못했습니다"
            error={tastingsQuery.error}
            onRetry={() => void tastingsQuery.refetch()}
          />
        ) : tastingsQuery.isLoading ? (
          viewMode === "list" ? (
            <RowSkeleton />
          ) : (
            <div className="space-y-3">
              {[0, 1, 2].map((k) => (
                <Skeleton key={k} className="h-28" />
              ))}
            </div>
          )
        ) : items.length === 0 ? (
          <EmptyState
            icon={<GlassWater className="h-8 w-8" />}
            title="표시할 시음 기록이 없습니다"
            description="오늘 마신 한 잔의 향과 여운을 남겨보세요."
            action={
              <Button variant="primary" size="sm" onClick={onOpenQuickPour}>
                첫 시음 기록하기
              </Button>
            }
          />
        ) : viewMode === "list" ? (
          <RowList label="시음 기록 목록">
            {items.map((t) => (
              <RowItem
                key={t.id}
                title={t.product_name}
                to={`/cellar/${t.product_id}`}
                visual={{
                  photoId: t.photo_attachment_id,
                  coverId: t.cover_attachment_id,
                  categoryPath: t.category_path,
                }}
                meta={
                  <span className="tabular-nums break-keep">
                    <strong className="text-[var(--accent)]">{formatRating(t.rating)}</strong>
                    {` · ${t.tasted_on}`}
                    {t.poured_ml ? ` · ${t.poured_ml}ml` : ""}
                    {t.place ? ` · ${t.place}` : ""}
                    {t.bottle_id ? "" : " · 비보유"}
                  </span>
                }
                note={t.note || [t.nose, t.palate, t.finish].filter(Boolean).join(" · ")}
                trailing={
                  <TastingActions
                    onEdit={() => setEditingTasting(t)}
                    onDelete={() => setDeletingTasting(t)}
                  />
                }
              />
            ))}
          </RowList>
        ) : (
          <div className="space-y-3">
            {items.map((t) => (
              <Card key={t.id} className="flex items-start gap-3.5 p-4">
                <Link to={`/cellar/${t.product_id}`} className="shrink-0">
                  <BottleVisual
                    photoId={t.photo_attachment_id}
                    coverId={t.cover_attachment_id}
                    categoryPath={t.category_path}
                    alt={t.product_name}
                    size="sm"
                  />
                </Link>
                <div className="min-w-0 flex-1 space-y-1.5">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <Link
                        to={`/cellar/${t.product_id}`}
                        className="font-display text-base font-bold hover:text-[var(--accent)]"
                      >
                        {t.product_name}
                      </Link>
                      <p className="tabular-nums text-xs text-[var(--ink-muted)]">
                        {t.tasted_on}
                        {t.poured_ml ? ` · ${t.poured_ml}ml` : ""}
                        {t.place ? ` · ${t.place}` : ""}
                        {t.companions ? ` · ${t.companions}` : ""}
                      </p>
                    </div>
                    <div className="flex items-center gap-1">
                      {!t.bottle_id && <Badge tone="accent">바/비보유</Badge>}
                      <span className="tabular-nums mr-1 text-sm font-bold whitespace-nowrap text-[var(--accent)]">
                        {formatRating(t.rating)}
                      </span>
                      <TastingActions
                        onEdit={() => setEditingTasting(t)}
                        onDelete={() => setDeletingTasting(t)}
                      />
                    </div>
                  </div>

                  {t.note && <p className="text-sm leading-relaxed">{t.note}</p>}
                  {(t.nose || t.palate || t.finish) && (
                    <p className="text-xs text-[var(--ink-muted)]">
                      {t.nose ? `향: ${t.nose} ` : ""}
                      {t.palate ? `· 맛: ${t.palate} ` : ""}
                      {t.finish ? `· 여운: ${t.finish}` : ""}
                    </p>
                  )}
                  {(t.flavor_tags?.length ?? 0) > 0 && (
                    <div className="flex flex-wrap gap-1 pt-0.5">
                      {(t.flavor_tags ?? []).map((tag) => (
                        <Badge key={tag} tone="accent">
                          #{tag}
                        </Badge>
                      ))}
                    </div>
                  )}
                </div>
              </Card>
            ))}
          </div>
        )}

        {tastingsQuery.hasNextPage && (
          <div className="flex justify-center pt-2">
            <Button
              variant="secondary"
              loading={tastingsQuery.isFetchingNextPage}
              onClick={() => void tastingsQuery.fetchNextPage()}
            >
              더 보기
            </Button>
          </div>
        )}
      </section>

      <EditTastingModal tasting={editingTasting} onClose={() => setEditingTasting(null)} />

      <ConfirmDialog
        open={Boolean(deletingTasting)}
        onOpenChange={(o) => !o && setDeletingTasting(null)}
        title="이 시음 기록을 삭제할까요?"
        description="삭제된 시음 기록은 설정 > 휴지통에서 30일간 복구할 수 있습니다."
        loading={deleteMutation.isPending}
        onConfirm={() => {
          if (deletingTasting) deleteMutation.mutate(deletingTasting);
        }}
      />
    </div>
  );
}

function TastingActions({ onEdit, onDelete }: { onEdit: () => void; onDelete: () => void }) {
  const base =
    "flex min-h-11 min-w-11 items-center justify-center rounded-lg text-[var(--ink-muted)] hover:bg-[var(--surface-raised)]";
  return (
    <div className="flex">
      <button
        type="button"
        aria-label="시음 수정"
        onClick={onEdit}
        className={`${base} hover:text-[var(--accent)]`}
      >
        <Edit3 className="h-4 w-4" />
      </button>
      <button
        type="button"
        aria-label="시음 삭제"
        onClick={onDelete}
        className={`${base} hover:text-[var(--danger)]`}
      >
        <Trash2 className="h-4 w-4" />
      </button>
    </div>
  );
}
