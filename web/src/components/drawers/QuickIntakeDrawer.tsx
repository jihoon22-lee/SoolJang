import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Receipt, Sparkles } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router";
import { ApiError, api, type DuplicateProductCandidateOut } from "@/api/client";
import { useCoverSearch } from "@/components/CoverFinder";
import { Drawer } from "@/components/ui/ModalDrawer";
import {
  Button,
  FieldLabel,
  Input,
  Rating10Picker,
  SelectField,
  Textarea,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { useDeviceSetting } from "@/lib/deviceSetting";
import { isOffline, OFFLINE_MESSAGE, type Submission, useRecordDraft } from "@/lib/recordDraft";
import { type FailedPhoto, type Photo, PhotoRecovery, uploadPhotos } from "./PhotoRecovery";
import { PurchaseInputs } from "./PurchaseInputs";
import {
  existingOrNewSku,
  foreignAmount,
  type PurchaseProgress,
  purchaseFields,
  submitPurchase,
} from "./purchaseForm";
import { RecordNotice } from "./RecordNotice";

export interface IntakePrefill {
  name?: string | null;
  barcode?: string | null;
  volume_ml?: number | null;
  country?: string | null;
  abv?: string | null;
  existingProductId?: string;
  existingSkuId?: string;
  unitPaidPrice?: string;
}

function newIntake(prefill?: IntakePrefill) {
  return {
    ...purchaseFields(),
    name: prefill?.name ?? "",
    nameEn: "",
    producerName: "",
    categoryId: "",
    country: prefill?.country ?? "",
    abv: prefill?.abv ?? "",
    vintage: "",
    volumeMl: String(prefill?.volume_ml ?? 700),
    barcode: prefill?.barcode ?? "",
    personalRating: null as number | null,
    tagText: "",
    note: "",
    addPurchase: true,
    existingProductId: prefill?.existingProductId ?? "",
    existingSkuId: prefill?.existingSkuId ?? "",
    unitPaidPrice: prefill?.unitPaidPrice ?? "",
    duplicates: [] as DuplicateProductCandidateOut[],
  };
}
type IntakeFields = ReturnType<typeof newIntake>;

export function QuickIntakeDrawer({
  open,
  onOpenChange,
  prefill,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  prefill?: IntakePrefill;
}) {
  if (!open) return null;
  const target = prefill?.existingSkuId || prefill?.barcode || "new";
  return (
    <IntakeForm
      key={target}
      scope={`intake.${target}`}
      onOpenChange={onOpenChange}
      initial={newIntake(prefill)}
    />
  );
}

function IntakeForm({
  onOpenChange,
  initial,
  scope,
}: {
  onOpenChange: (open: boolean) => void;
  initial: IntakeFields;
  scope: string;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const coverSearch = useCoverSearch();
  // 술 정보를 밖으로 보내는 일이라 처음에는 꺼 두고, 켜면 다음 등록에도 이어 간다.
  const [findCover, setFindCover] = useDeviceSetting("sooljang.intake.findCover");
  const [labelFile, setLabelFile] = useState<File | null>(null);
  const [receiptFile, setReceiptFile] = useState<File | null>(null);
  const [recovery, setRecovery] = useState<{
    failed: FailedPhoto[];
    productId: string;
    done: boolean;
    isNew: boolean;
  } | null>(null);
  const draft = useRecordDraft<IntakeFields, PurchaseProgress>(scope, initial, {});
  const { fields, update } = draft;
  const {
    name,
    nameEn,
    producerName,
    categoryId,
    country,
    abv,
    vintage,
    volumeMl,
    barcode,
    personalRating,
    tagText,
    note,
    addPurchase,
    isGift,
    duplicates,
  } = fields;
  const existingProductId = draft.progress.product?.id ?? fields.existingProductId;
  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: () => api.listCategories(),
  });
  const vendorsQuery = useQuery({ queryKey: ["vendors"], queryFn: () => api.listVendors() });

  const ocrMutation = useMutation({
    mutationFn: async (revision: string) => {
      if (!labelFile) throw new Error("라벨 사진을 먼저 선택하세요");
      const fd = new FormData();
      fd.append("label_image", labelFile);
      if (receiptFile) fd.append("receipt_image", receiptFile);
      return { res: await api.aiExtractIntake(fd), revision };
    },
    onSuccess: ({ res, revision }) => {
      if (!draft.isMounted() || !draft.sameOwner()) return;
      if (revision !== draft.revision || !draft.isCurrent()) {
        toast.push("분석 중 입력이 바뀌어 결과를 적용하지 않았습니다.", "info");
        return;
      }
      const currency = (res.currency || "KRW").toUpperCase();
      const foreign = currency !== "KRW";
      const matched = vendorsQuery.data?.find((v) => v.name === res.vendor_name);
      update({
        ...(!existingProductId && {
          name: res.name ?? name,
          nameEn: res.name_en ?? nameEn,
          producerName: res.producer_name ?? producerName,
          country: res.country ?? country,
          abv: String(res.abv ?? abv),
          vintage: String(res.vintage ?? vintage),
          volumeMl: String(res.volume_ml ?? volumeMl),
          note: res.note ?? note,
          duplicates: res.duplicate_candidates ?? [],
        }),
        ...(res.purchased_on && { purchasedOn: res.purchased_on }),
        ...(res.quantity && { quantity: String(res.quantity) }),
        ...(res.vendor_name && {
          vendorId: matched?.id ?? "",
          newVendorName: matched ? "" : res.vendor_name,
        }),
        ...((res.unit_paid_price != null || res.unit_list_price != null) && {
          isGift: false,
          useForeign: foreign,
          currency: foreign ? currency : "JPY",
          fxRate: "",
          foreignUnitPrice: foreign ? String(res.unit_paid_price ?? "") : "",
          unitPaidPrice: foreign ? "" : String(res.unit_paid_price ?? ""),
          unitListPrice: foreign ? "" : String(res.unit_list_price ?? ""),
        }),
      });
      if (foreign)
        toast.push(
          `${currency} 단가를 확인하고 구매 당시 환율을 입력해 주세요. 정가는 원화로 직접 입력하세요.`,
          "info",
        );
      else toast.success(`AI(${res.provider})가 라벨 정보를 자동으로 채웠습니다`);
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : String(err)),
  });

  const saveMutation = useMutation({
    mutationFn: async ({
      submission,
      label,
      receipt,
    }: {
      submission: Submission<IntakeFields>;
      label: File | null;
      receipt: File | null;
    }) => {
      const { fields: f, key } = submission;
      const vol = Number(f.volumeMl);
      const barcode = f.barcode.trim();
      let productId = draft.progress.product?.id || f.existingProductId;
      let skuId = "";
      draft.checkOwner();
      if (!productId) {
        const created = await api.createProduct(
          {
            name: f.name.trim(),
            name_en: f.nameEn.trim() || null,
            producer_name: f.producerName.trim() || null,
            category_id: f.categoryId || null,
            country: f.country.trim() || null,
            abv: f.abv || null,
            vintage: f.vintage ? Number(f.vintage) : null,
            personal_rating: f.personalRating,
            tag_names: f.tagText
              .split(",")
              .map((t) => t.trim())
              .filter(Boolean),
            note: f.note.trim() || null,
            skus: [{ volume_ml: vol, barcode: barcode || null }],
          },
          `${key}-product`,
        );
        productId = created.id;
        skuId = created.skus?.find((s) => s.volume_ml === vol)?.id ?? "";
        draft.remember({
          product: { id: productId, name: f.name.trim() },
          ...(skuId && { sku: { id: skuId, productId, volumeMl: vol, barcode } }),
        });
      }
      let purchaseId: string | undefined;
      if (f.addPurchase) {
        if (!skuId) skuId = await existingOrNewSku(draft, productId, vol, barcode, f.existingSkuId);
        const purchase = await submitPurchase(draft, `${key}-purchase`, skuId, f);
        purchaseId = purchase.id;
      }
      const photos: Photo[] = [];
      if (label) photos.push({ file: label, kind: "label", id: productId });
      if (receipt && purchaseId) photos.push({ file: receipt, kind: "receipt", id: purchaseId });
      return { productId, failed: await uploadPhotos(photos, draft.checkOwner) };
    },
    onSuccess: ({ productId, failed }, { submission, label, receipt }) => {
      if (!draft.sameOwner()) return;
      for (const key of [
        "products",
        "purchases",
        "bottles",
        "vendors",
        "tags",
        "producers",
        "quality",
        "attachments",
        "stats",
      ]) {
        void qc.invalidateQueries({ queryKey: [key] });
      }
      const done = draft.finish(submission);
      if (label) setLabelFile(null);
      if (receipt) setReceiptFile(null);
      const isNew = !submission.fields.existingProductId;
      if (failed.length && draft.isMounted()) {
        setRecovery({ failed, productId, done, isNew });
        return;
      }
      if (done) {
        toast.success("술장에 등록했습니다");
        finishRegistration(productId, isNew);
      }
    },
    onError: (err) => {
      draft.fail(err);
      if (!draft.sameOwner()) return;
      void qc.invalidateQueries({ queryKey: ["products"] });
      void qc.invalidateQueries({ queryKey: ["vendors"] });
      toast.error(err instanceof ApiError ? err.detail : "등록에 실패했습니다");
    },
  });

  function finishRegistration(productId: string, isNew: boolean) {
    if (isNew && findCover === "on") coverSearch.mutate(productId);
    onOpenChange(false);
    navigate(`/cellar/${productId}`);
  }
  function submit(replay = false) {
    if (saveMutation.isPending || ocrMutation.isPending) return;
    if (isOffline()) return toast.error(OFFLINE_MESSAGE);
    if (!replay) {
      if (!existingProductId && !name.trim()) return toast.error("술 이름을 입력하세요");
      if (!addPurchase && receiptFile)
        return toast.error("영수증은 구매 기록과 함께 등록해 주세요.");
      if (existingProductId && !addPurchase && !labelFile)
        return toast.error("기존 제품에 추가할 구매 기록이나 라벨 사진을 선택하세요.");
      const fxProblem = foreignAmount(fields).error;
      if (addPurchase && fxProblem) return toast.error(fxProblem);
    }
    const submission = draft.start(replay);
    if (submission)
      saveMutation.mutate({
        submission,
        label: draft.changedWhilePending ? null : labelFile,
        receipt: draft.changedWhilePending ? null : receiptFile,
      });
  }
  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    submit();
  };
  const busy = saveMutation.isPending || ocrMutation.isPending;
  const resetFiles = () => {
    setLabelFile(null);
    setReceiptFile(null);
  };

  if (recovery)
    return (
      <PhotoRecovery
        failed={recovery.failed}
        checkOwner={draft.checkOwner}
        onDone={() => {
          setRecovery(null);
          if (recovery.done) finishRegistration(recovery.productId, recovery.isNew);
        }}
      />
    );
  return (
    <Drawer
      open
      onOpenChange={onOpenChange}
      title="산 술 등록 · AI 원샷 OCR"
      description="라벨과 영수증 사진으로 제품·구매를 한 번에 입력할 수 있습니다."
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <RecordNotice
          draft={draft}
          busy={busy}
          onReplay={() => submit(true)}
          onReset={resetFiles}
        />
        {existingProductId && (
          <p className="text-sm text-[var(--accent)]">
            {draft.progress.product ? "이미 저장한 제품" : "기존 제품"} ·{" "}
            {draft.progress.product?.name ??
              duplicates.find((d) => d.product_id === existingProductId)?.name ??
              name}
          </p>
        )}
        {/* AI OCR Panel */}
        <div className="rounded-2xl border border-[var(--accent)]/35 bg-[var(--accent-soft)] p-3.5">
          <div className="mb-2.5 flex items-center justify-between gap-2">
            <span className="flex items-center gap-1.5 text-xs font-semibold text-[var(--accent)]">
              <Sparkles className="h-4 w-4" />
              라벨 + 영수증 AI 자동 입력
            </span>
            <Button
              size="sm"
              variant="primary"
              disabled={!labelFile || saveMutation.isPending}
              loading={ocrMutation.isPending}
              onClick={() => ocrMutation.mutate(draft.revision)}
            >
              AI 분석하기
            </Button>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <label className="flex min-h-11 cursor-pointer items-center gap-2 rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--surface)] px-3 py-2 text-xs">
              <Camera className="h-4 w-4 shrink-0 text-[var(--accent)]" />
              <span className="truncate">{labelFile ? labelFile.name : "라벨 사진 선택"}</span>
              <input
                type="file"
                accept="image/*"
                className="hidden"
                disabled={busy}
                onChange={(e) => {
                  setLabelFile(e.target.files?.[0] ?? null);
                  e.target.value = "";
                }}
              />
            </label>
            <label className="flex min-h-11 cursor-pointer items-center gap-2 rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--surface)] px-3 py-2 text-xs">
              <Receipt className="h-4 w-4 shrink-0 text-[var(--ink-muted)]" />
              <span className="truncate">{receiptFile ? receiptFile.name : "영수증 (선택)"}</span>
              <input
                type="file"
                accept="image/*"
                className="hidden"
                disabled={busy}
                onChange={(e) => {
                  setReceiptFile(e.target.files?.[0] ?? null);
                  e.target.value = "";
                }}
              />
            </label>
          </div>
        </div>

        {/* Duplicate Candidates */}
        {!draft.progress.product && duplicates.length > 0 && (
          <div className="rounded-xl border border-[var(--warn)]/40 bg-[var(--warn-soft)] p-3">
            <p className="mb-2 text-xs font-semibold text-[var(--warn)]">
              비슷한 술이 이미 술장에 있습니다. 기존 제품에 구매만 추가할까요?
            </p>
            <div className="flex flex-wrap gap-1.5">
              {duplicates.map((cand) => (
                <button
                  key={cand.product_id}
                  type="button"
                  onClick={() =>
                    update({
                      existingProductId:
                        existingProductId === cand.product_id ? "" : cand.product_id,
                    })
                  }
                  className={`min-h-11 rounded-lg border px-2.5 py-1 text-xs ${
                    existingProductId === cand.product_id
                      ? "border-[var(--accent)] bg-[var(--accent)] text-[var(--accent-ink)]"
                      : "border-[var(--border)] bg-[var(--surface)] text-[var(--ink)]"
                  }`}
                >
                  {cand.name} (보유 {cand.in_stock_count}병)
                </button>
              ))}
            </div>
          </div>
        )}

        {existingProductId && (
          <div className="grid grid-cols-2 gap-3 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)]/40 p-3">
            <div>
              <FieldLabel htmlFor="intake-existing-vol">규격 용량 (ml)</FieldLabel>
              <Input
                id="intake-existing-vol"
                disabled={Boolean(fields.existingSkuId)}
                min={1}
                max={100000}
                type="number"
                value={volumeMl}
                onChange={(e) => update({ volumeMl: e.target.value })}
                required
              />
            </div>
            <div>
              <FieldLabel htmlFor="intake-existing-barcode">바코드 (신규 규격용)</FieldLabel>
              <Input
                id="intake-existing-barcode"
                disabled={Boolean(fields.existingSkuId)}
                value={barcode}
                onChange={(e) => update({ barcode: e.target.value })}
                placeholder="EAN-13 / UPC"
              />
            </div>
          </div>
        )}

        {!existingProductId && (
          <div className="space-y-3">
            <div>
              <FieldLabel htmlFor="intake-name">제품명 *</FieldLabel>
              <Input
                id="intake-name"
                value={name}
                onChange={(e) => update({ name: e.target.value })}
                placeholder="예: 글렌모렌지 10년"
                required
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <FieldLabel htmlFor="intake-name-en">영문명</FieldLabel>
                <Input
                  id="intake-name-en"
                  value={nameEn}
                  onChange={(e) => update({ nameEn: e.target.value })}
                  placeholder="Glenmorangie 10"
                />
              </div>
              <div>
                <FieldLabel htmlFor="intake-cat">주종</FieldLabel>
                <SelectField
                  id="intake-cat"
                  value={categoryId}
                  onChange={(e) => update({ categoryId: e.target.value })}
                >
                  <option value="">주종 미지정</option>
                  {categoriesQuery.data?.items.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.path.join(" › ")}
                    </option>
                  ))}
                </SelectField>
              </div>
            </div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <FieldLabel htmlFor="intake-vol">용량 (ml)</FieldLabel>
                <Input
                  id="intake-vol"
                  min={1}
                  max={100000}
                  type="number"
                  value={volumeMl}
                  onChange={(e) => update({ volumeMl: e.target.value })}
                  required
                />
              </div>
              <div>
                <FieldLabel htmlFor="intake-abv">도수 (%)</FieldLabel>
                <Input
                  id="intake-abv"
                  type="number"
                  step="0.1"
                  value={abv}
                  onChange={(e) => update({ abv: e.target.value })}
                  placeholder="46.0"
                />
              </div>
              <div>
                <FieldLabel htmlFor="intake-vintage">빈티지</FieldLabel>
                <Input
                  id="intake-vintage"
                  type="number"
                  value={vintage}
                  onChange={(e) => update({ vintage: e.target.value })}
                  placeholder="2020"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <FieldLabel htmlFor="intake-producer">생산자 · 증류소</FieldLabel>
                <Input
                  id="intake-producer"
                  value={producerName}
                  onChange={(e) => update({ producerName: e.target.value })}
                  placeholder="Springbank"
                />
              </div>
              <div>
                <FieldLabel htmlFor="intake-country">국가</FieldLabel>
                <Input
                  id="intake-country"
                  value={country}
                  onChange={(e) => update({ country: e.target.value })}
                  placeholder="스코틀랜드"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <FieldLabel htmlFor="intake-barcode">바코드</FieldLabel>
                <Input
                  id="intake-barcode"
                  value={barcode}
                  onChange={(e) => update({ barcode: e.target.value })}
                  placeholder="EAN-13 / UPC"
                />
              </div>
              <div>
                <FieldLabel htmlFor="intake-tags">태그 (쉼표 구분)</FieldLabel>
                <Input
                  id="intake-tags"
                  value={tagText}
                  onChange={(e) => update({ tagText: e.target.value })}
                  placeholder="셰리, 데일리"
                />
              </div>
            </div>
            <Rating10Picker
              value={personalRating}
              onChange={(personalRating) => update({ personalRating })}
            />
            <div>
              <FieldLabel htmlFor="intake-note">메모</FieldLabel>
              <Textarea
                id="intake-note"
                rows={2}
                value={note}
                onChange={(e) => update({ note: e.target.value })}
                placeholder="배치 번호, 구매 이유 등"
              />
            </div>
            <label className="flex min-h-11 items-center gap-2 text-xs">
              <input
                type="checkbox"
                checked={findCover === "on"}
                onChange={(e) => setFindCover(e.target.checked ? "on" : "off")}
                className="accent-[var(--accent)]"
              />
              <span>
                <span className="font-semibold">대표 이미지도 찾기</span>
                <span className="block text-[var(--ink-muted)]">
                  이름·주종·빈티지를 Exa와 설정한 AI로 보냅니다
                </span>
              </span>
            </label>
          </div>
        )}

        {/* Purchase Section */}
        <div className="space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--surface-raised)]/40 p-3.5">
          <div className="flex items-center justify-between">
            <label className="flex min-h-11 items-center gap-2 text-xs font-semibold">
              <input
                type="checkbox"
                checked={addPurchase}
                onChange={(e) => update({ addPurchase: e.target.checked })}
                className="accent-[var(--accent)]"
              />
              구매 기록 함께 등록 (병 자동 생성)
            </label>
            {addPurchase && (
              <label className="flex min-h-11 items-center gap-1.5 text-xs text-[var(--ink-muted)]">
                <input
                  type="checkbox"
                  checked={isGift}
                  onChange={(e) => update({ isGift: e.target.checked })}
                  className="accent-[var(--accent)]"
                />
                선물/무료 (0원)
              </label>
            )}
          </div>

          {addPurchase && <PurchaseInputs values={fields} update={update} intake />}
        </div>
        <div className="flex justify-end gap-2 border-t border-[var(--border)] pt-3">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            취소
          </Button>
          <Button
            type="submit"
            variant="primary"
            loading={saveMutation.isPending}
            disabled={
              ocrMutation.isPending ||
              draft.changedWhilePending ||
              draft.savedEarlier ||
              draft.conflict
            }
          >
            술장에 등록
          </Button>
        </div>
      </form>
    </Drawer>
  );
}
