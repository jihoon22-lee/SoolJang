import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Receipt, TrendingUp } from "lucide-react";
import { useState } from "react";
import { ApiError, api, attachmentUrl, type PurchaseItem } from "@/api/client";
import { ConfirmDialog, Modal } from "@/components/ui/ModalDrawer";
import { Button, Card, QueryErrorState, Skeleton } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatMoney, formatVolume } from "@/format";

export function PriceTrend({
  purchases,
  partial,
}: {
  purchases: PurchaseItem[];
  partial: boolean;
}) {
  const groups = new Map<string, PurchaseItem[]>();
  for (const p of purchases) {
    if (!p.purchased_on || p.unit_paid_price == null) continue;
    const rows = groups.get(p.sku_id) ?? [];
    rows.push(p);
    groups.set(p.sku_id, rows);
  }
  return Array.from(groups, ([sku, rows]) => {
    if (rows.length < 2) return null;
    const maxPrice = rows.reduce((max, p) => Math.max(max, Number(p.unit_paid_price)), 1);
    return (
      <Card key={sku} className="space-y-2.5 p-4">
        <div className="flex flex-wrap items-center gap-1.5 text-xs font-semibold text-[var(--ink-muted)]">
          <TrendingUp className="h-3.5 w-3.5 text-[var(--accent)]" />
          병당 실구매가 추이 · {formatVolume(rows[0]?.volume_ml)} ({partial ? "불러온 " : ""}
          {rows.length}건)
        </div>
        <div className="space-y-1.5">
          {rows
            .slice()
            .reverse()
            .map((p) => (
              <div key={p.id} className="grid grid-cols-[84px_1fr_76px] items-center gap-2 text-xs">
                <span className="tabular-nums text-[var(--ink-muted)]">{p.purchased_on}</span>
                <div className="h-2.5 overflow-hidden rounded-full bg-[var(--surface-raised)]">
                  <div
                    className="h-full rounded-full bg-[var(--accent)]"
                    style={{ width: `${(Number(p.unit_paid_price) / maxPrice) * 100}%` }}
                  />
                </div>
                <span className="tabular-nums text-right font-semibold">
                  {formatMoney(p.unit_paid_price)}
                </span>
              </div>
            ))}
        </div>
      </Card>
    );
  });
}

export function ReceiptModal({
  purchase,
  onClose,
}: {
  purchase: PurchaseItem;
  onClose: () => void;
}) {
  const toast = useToast();
  const qc = useQueryClient();
  const [deleting, setDeleting] = useState<string | null>(null);
  const queryKey = ["attachments", "purchase", purchase.id];
  const query = useQuery({
    queryKey,
    queryFn: () => api.listAttachments({ purchase_id: purchase.id }),
  });
  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      form.append("kind", "receipt");
      form.append("purchase_id", purchase.id);
      return api.uploadAttachment(form);
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey });
      toast.success("영수증을 등록했습니다");
    },
    onError: (err) =>
      toast.error(err instanceof ApiError ? err.detail : "영수증 등록에 실패했습니다"),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.deleteAttachment(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey });
      setDeleting(null);
      toast.success("영수증을 삭제했습니다");
    },
    onError: (err) =>
      toast.error(err instanceof ApiError ? err.detail : "영수증 삭제에 실패했습니다"),
  });
  const receipts =
    query.data?.filter((a) => a.kind === "receipt" && a.purchase_id === purchase.id) ?? [];
  return (
    <Modal
      open
      onOpenChange={(v) => !v && onClose()}
      title="구매 영수증"
      description={`${purchase.purchased_on ?? "날짜 미기록"} · ${purchase.vendor_name ?? "구매처 미지정"} · ${formatVolume(purchase.volume_ml)}`}
    >
      <div className="space-y-4">
        <label className="flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-xl border border-dashed border-[var(--border)] text-sm">
          <Receipt className="h-4 w-4" />
          {upload.isPending ? "업로드 중..." : "영수증 추가"}
          <input
            type="file"
            accept="image/*"
            disabled={upload.isPending}
            className="sr-only"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) upload.mutate(file);
            }}
          />
        </label>
        {query.isError ? (
          <QueryErrorState
            title="영수증을 불러오지 못했습니다"
            error={query.error}
            onRetry={() => void query.refetch()}
          />
        ) : query.isPending ? (
          <Skeleton className="h-16" />
        ) : receipts.length === 0 ? (
          <p className="text-sm">등록된 영수증이 없습니다.</p>
        ) : (
          receipts.map((r, i) => (
            <div key={r.id} className="flex flex-wrap items-center justify-between gap-3">
              <a
                href={attachmentUrl(r.id, "original") ?? undefined}
                target="_blank"
                rel="noopener noreferrer"
                className="flex items-center gap-3 text-sm underline"
              >
                <img
                  src={attachmentUrl(r.id, "thumb") ?? undefined}
                  className="h-20 w-16 object-contain"
                  alt={`영수증 ${i + 1}`}
                />
                원본 보기
              </a>
              <Button variant="ghost" onClick={() => setDeleting(r.id)}>
                영수증 삭제
              </Button>
            </div>
          ))
        )}
      </div>
      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(o) => !o && setDeleting(null)}
        title="영수증을 삭제할까요?"
        description="이 구매의 선택한 영수증만 삭제됩니다."
        loading={remove.isPending}
        onConfirm={() => {
          if (deleting) remove.mutate(deleting);
        }}
      />
    </Modal>
  );
}
