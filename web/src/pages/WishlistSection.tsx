import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Heart, Plus, ShoppingBag, Sparkles, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router";
import { ApiError, api, type ProductLookupResult, type WishlistItem } from "@/api/client";
import { PurchaseInputs } from "@/components/drawers/PurchaseInputs";
import { foreignAmount, purchaseFields, purchaseValues } from "@/components/drawers/purchaseForm";
import { MarketEvidence, productLookupQuery } from "@/components/MarketEvidence";
import { RowItem, RowList, RowSkeleton } from "@/components/RowList";
import { ConfirmDialog, Modal } from "@/components/ui/ModalDrawer";
import {
  Button,
  Card,
  EmptyState,
  FieldLabel,
  Input,
  QueryErrorState,
  SelectField,
  Skeleton,
  Textarea,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { ViewToggle } from "@/components/ViewToggle";
import { FOREIGN_CURRENCIES } from "@/domain/purchaseFx";
import { formatMoney, formatVolume, safeHttpUrl } from "@/format";
import { isOffline, OFFLINE_MESSAGE } from "@/lib/recordDraft";
import { useViewMode } from "@/lib/viewMode";

function wishPrice(item: WishlistItem) {
  if (item.target_price == null) return "목표가 미기록";
  return item.currency === "KRW"
    ? formatMoney(item.target_price)
    : `${item.target_price} ${item.currency}`;
}

function wishSpec(item: WishlistItem) {
  return [
    item.vintage ? `${item.vintage} 빈티지` : "",
    item.age_years ? `${Number(item.age_years)}년 숙성` : "",
    item.abv != null ? `${item.abv}%` : "",
    item.volume_ml ? formatVolume(item.volume_ml) : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

export function WishlistSection() {
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();

  const [viewMode, setViewMode] = useViewMode("wishlist");
  const [name, setName] = useState("");
  const [targetPrice, setTargetPrice] = useState("");
  const [targetCurrency, setTargetCurrency] = useState("KRW");
  const [volume, setVolume] = useState("");
  const [vintage, setVintage] = useState("");
  const [abv, setAbv] = useState("");
  const [referenceUrl, setReferenceUrl] = useState("");
  const [note, setNote] = useState("");
  const [converting, setConverting] = useState<WishlistItem | null>(null);
  const [deletingWishId, setDeletingWishId] = useState<string | null>(null);
  const [aiPreview, setAiPreview] = useState<{ itemId: string; data: ProductLookupResult } | null>(
    null,
  );

  const wishQuery = useQuery({
    queryKey: ["wishlist"],
    queryFn: () => api.listWishlist({ include_archived: false }),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api.createWishlist({
        name: name.trim(),
        target_price: targetPrice || null,
        currency: targetCurrency,
        volume_ml: volume ? Number(volume) : null,
        vintage: vintage ? Number(vintage) : null,
        abv: abv || null,
        reference_urls: referenceUrl.trim() ? [referenceUrl.trim()] : [],
        note: note.trim() || null,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wishlist"] });
      setName("");
      setTargetPrice("");
      setTargetCurrency("KRW");
      setVolume("");
      setVintage("");
      setAbv("");
      setReferenceUrl("");
      setNote("");
      toast.success("위시리스트에 추가했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "추가 실패"),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteWishlist(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wishlist"] });
      setDeletingWishId(null);
      toast.success("위시리스트에서 삭제했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "삭제 실패"),
  });

  const aiLookupMutation = useMutation({
    mutationFn: async (item: WishlistItem) => ({
      itemId: item.id,
      data: await api.aiLookupProduct({
        query: productLookupQuery(item.name, item.vintage, item.age_years),
        volume_ml: item.volume_ml ?? null,
        use_web_search: true,
      }),
    }),
    onSuccess: (res) => setAiPreview(res),
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "AI 시세 조회 실패"),
  });

  const handleAdd = (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || createMutation.isPending) return;
    if (isOffline()) return toast.error(OFFLINE_MESSAGE);
    createMutation.mutate();
  };

  const evidenceFor = (item: WishlistItem) =>
    aiPreview?.itemId === item.id && (
      <div className="mt-2 space-y-1.5 rounded-xl bg-[var(--accent-soft)] p-3 text-xs">
        <p className="font-semibold text-[var(--accent)]">
          AI 시세 요약 ({aiPreview.data.provider})
        </p>
        <MarketEvidence info={aiPreview.data} volumeMl={item.volume_ml} />
      </div>
    );
  const actionsFor = (item: WishlistItem) => (
    <>
      <Button
        size="sm"
        variant="secondary"
        loading={aiLookupMutation.isPending && aiLookupMutation.variables?.id === item.id}
        onClick={() => aiLookupMutation.mutate(item)}
      >
        <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
        AI 시세 조회
      </Button>
      <Button size="sm" variant="primary" onClick={() => setConverting(item)}>
        <ShoppingBag className="h-3.5 w-3.5" />
        구매 전환
      </Button>
    </>
  );

  return (
    <div className="space-y-5">
      <Card className="p-4">
        <h2 className="font-display mb-3 text-base font-bold">사고 싶은 술 추가</h2>
        <form onSubmit={handleAdd}>
          <fieldset
            disabled={createMutation.isPending}
            className="grid grid-cols-1 gap-3 sm:grid-cols-2"
          >
            <div>
              <FieldLabel htmlFor="wish-name">술 이름 *</FieldLabel>
              <Input
                id="wish-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="예: 글렌모렌지 18년"
                required
              />
            </div>
            <div>
              <FieldLabel htmlFor="wish-price">
                목표가 ({targetCurrency === "KRW" ? "원" : targetCurrency})
              </FieldLabel>
              <div className="flex gap-2">
                <SelectField
                  className="w-24"
                  aria-label="목표 통화"
                  value={targetCurrency}
                  onChange={(e) => setTargetCurrency(e.target.value)}
                >
                  {["KRW", ...FOREIGN_CURRENCIES].map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </SelectField>
                <Input
                  id="wish-price"
                  step="0.01"
                  type="number"
                  min={0}
                  value={targetPrice}
                  onChange={(e) => setTargetPrice(e.target.value)}
                  placeholder="220000"
                />
              </div>
            </div>
            <div>
              <FieldLabel htmlFor="wish-url">참고 링크</FieldLabel>
              <Input
                id="wish-url"
                type="url"
                value={referenceUrl}
                onChange={(e) => setReferenceUrl(e.target.value)}
                placeholder="https://..."
              />
            </div>
            <div>
              <FieldLabel htmlFor="wish-note">메모</FieldLabel>
              <Textarea
                id="wish-note"
                rows={1}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="면세점·보틀샵 확인 메모"
              />
            </div>
            <details className="sm:col-span-2">
              <summary className="min-h-11 cursor-pointer py-3 text-sm">
                용량·판본 정보 추가
              </summary>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <FieldLabel htmlFor="wish-volume">희망 용량 (ml)</FieldLabel>
                  <Input
                    id="wish-volume"
                    type="number"
                    min={1}
                    max={100000}
                    value={volume}
                    onChange={(e) => setVolume(e.target.value)}
                  />
                </div>
                <div>
                  <FieldLabel htmlFor="wish-vintage">빈티지</FieldLabel>
                  <Input
                    id="wish-vintage"
                    type="number"
                    min={1800}
                    max={2200}
                    value={vintage}
                    onChange={(e) => setVintage(e.target.value)}
                  />
                </div>
                <div>
                  <FieldLabel htmlFor="wish-abv">도수 (%)</FieldLabel>
                  <Input
                    id="wish-abv"
                    type="number"
                    step="0.01"
                    min={0}
                    max={100}
                    value={abv}
                    onChange={(e) => setAbv(e.target.value)}
                  />
                </div>
              </div>
            </details>
            <div className="sm:col-span-2 flex justify-end">
              <Button type="submit" variant="primary" size="sm" loading={createMutation.isPending}>
                <Plus className="h-4 w-4" />
                위시리스트 담기
              </Button>
            </div>
          </fieldset>
        </form>
      </Card>

      {wishQuery.isError ? (
        <QueryErrorState
          title="위시리스트를 불러오지 못했습니다"
          error={wishQuery.error}
          onRetry={() => void wishQuery.refetch()}
        />
      ) : wishQuery.isPending ? (
        viewMode === "list" ? (
          <RowSkeleton rows={3} />
        ) : (
          <Skeleton className="h-32" />
        )
      ) : wishQuery.data.length === 0 ? (
        <EmptyState
          icon={<Heart className="h-8 w-8" />}
          title="위시리스트가 비어 있습니다"
          description="눈여겨본 술과 목표가를 기록해 두면 매장에서 비교하고 바로 구매 전환할 수 있습니다."
        />
      ) : (
        <section className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-display text-lg font-bold">
              담아 둔 술{" "}
              <span className="text-sm font-normal text-[var(--ink-muted)]">
                {wishQuery.data.length}종
              </span>
            </h2>
            <ViewToggle mode={viewMode} onChange={setViewMode} />
          </div>
          {viewMode === "list" ? (
            <RowList label="위시리스트 목록">
              {wishQuery.data.map((item) => (
                <RowItem
                  key={item.id}
                  title={item.name}
                  meta={
                    <>
                      <span>{wishSpec(item)}</span>
                      {item.target_price != null && (
                        <p className="tabular-nums font-semibold text-[var(--accent)]">
                          목표가 {wishPrice(item)}
                        </p>
                      )}
                    </>
                  }
                  note={item.note}
                  actions={actionsFor(item)}
                  trailing={<WishTools item={item} onDelete={() => setDeletingWishId(item.id)} />}
                >
                  {evidenceFor(item)}
                </RowItem>
              ))}
            </RowList>
          ) : (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {wishQuery.data.map((item) => (
                <Card key={item.id} className="space-y-3 p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h3 className="font-display text-base font-bold">{item.name}</h3>
                      <p className="text-xs text-[var(--ink-muted)]">{wishSpec(item)}</p>
                      {item.target_price != null && (
                        <p className="tabular-nums text-xs font-semibold text-[var(--accent)]">
                          목표가 {wishPrice(item)}
                        </p>
                      )}
                    </div>
                    <div className="flex items-center gap-1">
                      <WishTools item={item} onDelete={() => setDeletingWishId(item.id)} />
                    </div>
                  </div>
                  {item.note && <p className="text-xs text-[var(--ink-muted)]">{item.note}</p>}
                  {evidenceFor(item)}
                  <div className="flex flex-wrap gap-2 pt-1">{actionsFor(item)}</div>
                </Card>
              ))}
            </div>
          )}
        </section>
      )}

      {converting && (
        <ConvertWishlistModal
          item={converting}
          key={converting.id}
          onClose={() => setConverting(null)}
          onConverted={(productId) => {
            setConverting(null);
            qc.invalidateQueries({ queryKey: ["wishlist"] });
            qc.invalidateQueries({ queryKey: ["products"] });
            qc.invalidateQueries({ queryKey: ["purchases"] });
            qc.invalidateQueries({ queryKey: ["bottles"] });
            qc.invalidateQueries({ queryKey: ["stats"] });
            qc.invalidateQueries({ queryKey: ["quality"] });
            qc.invalidateQueries({ queryKey: ["vendors"] });
            toast.success("위시리스트를 내 술장 구매로 전환했습니다");
            navigate(`/cellar/${productId}`);
          }}
        />
      )}

      <ConfirmDialog
        open={Boolean(deletingWishId)}
        onOpenChange={(o) => !o && setDeletingWishId(null)}
        title="위시리스트 항목을 삭제할까요?"
        description="삭제된 항목은 목록에서 즉시 제거됩니다."
        loading={deleteMutation.isPending}
        onConfirm={() => {
          if (deletingWishId) deleteMutation.mutate(deletingWishId);
        }}
      />
    </div>
  );
}

function WishTools({ item, onDelete }: { item: WishlistItem; onDelete: () => void }) {
  const safeHref = safeHttpUrl(item.reference_urls?.[0]);
  return (
    <>
      {safeHref && (
        <a
          href={safeHref}
          target="_blank"
          rel="noopener noreferrer"
          aria-label="참고 링크 열기"
          className="inline-flex min-h-11 min-w-11 items-center justify-center rounded p-1.5 text-[var(--ink-muted)] hover:text-[var(--accent)]"
        >
          <ExternalLink className="h-4 w-4" />
        </a>
      )}
      <button
        type="button"
        aria-label="위시 삭제"
        onClick={onDelete}
        className="inline-flex min-h-11 min-w-11 items-center justify-center rounded p-1.5 text-[var(--ink-muted)] hover:text-[var(--danger)]"
      >
        <Trash2 className="h-4 w-4" />
      </button>
    </>
  );
}

function ConvertWishlistModal({
  item,
  onClose,
  onConverted,
}: {
  item: WishlistItem;
  onClose: () => void;
  onConverted: (productId: string) => void;
}) {
  const toast = useToast();
  const [volumeMl, setVolumeMl] = useState(String(item.volume_ml ?? ""));
  const [values, setValues] = useState(() => {
    const f = purchaseFields();
    if (item.currency && item.currency !== "KRW") {
      f.useForeign = true;
      f.currency = item.currency;
    }
    return f;
  });
  const mutation = useMutation({
    mutationFn: async () => {
      const purchase = purchaseValues(values);
      try {
        return await api.convertWishlist(item.id, {
          volume_ml: Number(volumeMl),
          quantity: purchase.quantity,
          purchased_on: purchase.purchased_on,
          vendor_id: purchase.vendor_id,
          currency: purchase.currency,
          unit_paid_price: purchase.unit_paid_price,
          unit_list_price: purchase.unit_list_price,
          fx_rate: purchase.fx_rate,
          foreign_unit_price: purchase.foreign_unit_price,
        });
      } catch (err) {
        if (!(err instanceof ApiError) || err.status === 409 || err.status >= 500) {
          const list = await api.listWishlist({ include_archived: true }).catch(() => []);
          const found = list.find((w) => w.id === item.id);
          if (found?.converted_purchase_id && found.converted_product_id)
            return { product_id: found.converted_product_id };
        }
        throw err;
      }
    },
    onSuccess: (res) => onConverted(res.product_id),
    onError: (err) =>
      toast.error(
        err instanceof ApiError
          ? err.detail
          : "전환 여부를 확인하지 못했습니다. 구매 이력을 확인해 주세요.",
      ),
  });
  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (mutation.isPending) return;
    if (isOffline()) return toast.error(OFFLINE_MESSAGE);
    const problem = foreignAmount(values).error;
    if (problem) return toast.error(problem);
    mutation.mutate();
  }
  return (
    <Modal
      open
      onOpenChange={(o) => !o && !mutation.isPending && onClose()}
      title={`구매 전환: ${item.name}`}
      description="기존 제품의 이름·빈티지·도수와 용량이 일치하면 그 규격에 구매를 추가합니다."
    >
      <form onSubmit={handleSubmit}>
        <fieldset disabled={mutation.isPending} className="space-y-3">
          <div className="space-y-1 rounded-xl bg-[var(--surface-raised)] p-3 text-sm">
            <p className="font-semibold">
              {item.target_price == null ? wishPrice(item) : `목표가 ${wishPrice(item)}`}
            </p>
            <p className="text-xs">
              실제 지불한 금액을 직접 입력하세요. 원화 금액을 비우면 미기록, 0은 선물 또는
              무료입니다.
            </p>
          </div>
          <div>
            <FieldLabel htmlFor="conv-vol">용량 (ml)</FieldLabel>
            <Input
              id="conv-vol"
              type="number"
              value={volumeMl}
              onChange={(e) => setVolumeMl(e.target.value)}
              min={1}
              max={100000}
              required
              placeholder="구매한 규격을 확인하세요"
            />
          </div>
          <PurchaseInputs
            converting
            values={values}
            update={(patch) => setValues((prev) => ({ ...prev, ...patch }))}
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" onClick={onClose}>
              취소
            </Button>
            <Button type="submit" variant="primary" loading={mutation.isPending}>
              내 술장에 추가
            </Button>
          </div>
        </fieldset>
      </form>
    </Modal>
  );
}
