import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Receipt, Sparkles } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { ApiError, api, type DuplicateProductCandidateOut } from "@/api/client";
import { Drawer } from "@/components/ui/ModalDrawer";
import {
  Badge,
  Button,
  FieldLabel,
  Input,
  Rating10Picker,
  SelectField,
  Textarea,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { todayLocal } from "@/format";

type DuplicateCandidate = DuplicateProductCandidateOut;

export function QuickIntakeDrawer({
  open,
  onOpenChange,
  prefill,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  prefill?: {
    name?: string | null;
    barcode?: string | null;
    volume_ml?: number | null;
    country?: string | null;
    abv?: string | null;
  };
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();

  const [labelFile, setLabelFile] = useState<File | null>(null);
  const [receiptFile, setReceiptFile] = useState<File | null>(null);
  const [duplicates, setDuplicates] = useState<DuplicateCandidate[]>([]);
  const [existingProductId, setExistingProductId] = useState<string>("");

  const [name, setName] = useState("");
  const [nameEn, setNameEn] = useState("");
  const [producerName, setProducerName] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [country, setCountry] = useState("");
  const [abv, setAbv] = useState("");
  const [vintage, setVintage] = useState("");
  const [volumeMl, setVolumeMl] = useState("700");
  const [barcode, setBarcode] = useState("");
  const [personalRating, setPersonalRating] = useState<number | null>(null);
  const [tagText, setTagText] = useState("");
  const [note, setNote] = useState("");

  const [addPurchase, setAddPurchase] = useState(true);
  const [vendorId, setVendorId] = useState("");
  const [newVendorName, setNewVendorName] = useState("");
  const [purchasedOn, setPurchasedOn] = useState(todayLocal());
  const [quantity, setQuantity] = useState("1");
  const [unitListPrice, setUnitListPrice] = useState("");
  const [unitPaidPrice, setUnitPaidPrice] = useState("");
  const [isGift, setIsGift] = useState(false);

  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: () => api.listCategories(),
    enabled: open,
  });

  const vendorsQuery = useQuery({
    queryKey: ["vendors"],
    queryFn: () => api.listVendors(),
    enabled: open,
  });

  useEffect(() => {
    if (!open || !prefill) return;
    if (prefill.name) setName(prefill.name);
    if (prefill.barcode) setBarcode(prefill.barcode);
    if (prefill.volume_ml) setVolumeMl(String(prefill.volume_ml));
    if (prefill.country) setCountry(prefill.country);
    if (prefill.abv) setAbv(prefill.abv);
  }, [open, prefill]);

  const ocrMutation = useMutation({
    mutationFn: async () => {
      if (!labelFile) throw new Error("라벨 사진을 먼저 선택하세요");
      const fd = new FormData();
      fd.append("label_image", labelFile);
      if (receiptFile) fd.append("receipt_image", receiptFile);
      return api.aiExtractIntake(fd);
    },
    onSuccess: (res) => {
      if (res.name) setName(res.name);
      if (res.name_en) setNameEn(res.name_en);
      if (res.producer_name) setProducerName(res.producer_name);
      if (res.country) setCountry(res.country);
      if (res.abv) setAbv(String(res.abv));
      if (res.vintage) setVintage(String(res.vintage));
      if (res.volume_ml) setVolumeMl(String(res.volume_ml));
      if (res.purchased_on) setPurchasedOn(res.purchased_on);
      if (res.unit_list_price) setUnitListPrice(String(res.unit_list_price));
      if (res.unit_paid_price) setUnitPaidPrice(String(res.unit_paid_price));
      if (res.quantity) setQuantity(String(res.quantity));
      if (res.note) setNote(res.note);
      if (res.vendor_name) {
        const matched = vendorsQuery.data?.find((v) => v.name === res.vendor_name);
        if (matched) setVendorId(matched.id);
        else setNewVendorName(res.vendor_name);
      }
      setDuplicates(res.duplicate_candidates ?? []);
      toast.success(`AI(${res.provider})가 라벨 정보를 자동으로 채웠습니다`);
    },
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.detail : String(err));
    },
  });

  const saveMutation = useMutation({
    mutationFn: async () => {
      let targetProductId = existingProductId;
      let targetSkuId: string | null = null;
      const vol = Number(volumeMl) || 700;

      if (targetProductId) {
        const existing = await api.getProduct(targetProductId);
        const foundSku = (existing.skus ?? []).find((s) => s.volume_ml === vol);
        if (foundSku) {
          targetSkuId = foundSku.id;
        } else {
          const createdSku = await api.addSku(targetProductId, {
            volume_ml: vol,
            barcode: barcode.trim() || null,
          });
          targetSkuId = createdSku.id;
        }
      } else {
        const tags = tagText
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean);
        const created = await api.createProduct({
          name: name.trim(),
          name_en: nameEn.trim() || null,
          producer_name: producerName.trim() || null,
          category_id: categoryId || null,
          country: country.trim() || null,
          abv: abv ? abv : null,
          vintage: vintage ? Number(vintage) : null,
          personal_rating: personalRating,
          tag_names: tags,
          note: note.trim() || null,
          skus: [{ volume_ml: vol, barcode: barcode.trim() || null }],
        });
        targetProductId = created.id;
        targetSkuId = created.skus?.[0]?.id ?? null;
      }

      if (labelFile && targetProductId) {
        const fd = new FormData();
        fd.append("file", labelFile);
        fd.append("kind", "label");
        fd.append("product_id", targetProductId);
        fd.append("set_as_cover", "true");
        await api.uploadAttachment(fd);
      }

      if (addPurchase && targetSkuId) {
        let resolvedVendorId = vendorId || null;
        if (!resolvedVendorId && newVendorName.trim()) {
          const createdVendor = await api.createVendor({
            name: newVendorName.trim(),
            kind: isGift ? "gift" : "other",
          });
          resolvedVendorId = createdVendor.id;
        }
        await api.createPurchase({
          sku_id: targetSkuId,
          vendor_id: resolvedVendorId,
          purchased_on: purchasedOn || null,
          quantity: Math.max(1, Number(quantity) || 1),
          unit_list_price: isGift ? "0" : unitListPrice || null,
          unit_paid_price: isGift ? "0" : unitPaidPrice || null,
          currency: "KRW",
          create_bottles: true,
        });
      }

      return targetProductId;
    },
    onSuccess: (productId) => {
      qc.invalidateQueries({ queryKey: ["products"] });
      qc.invalidateQueries({ queryKey: ["purchases"] });
      qc.invalidateQueries({ queryKey: ["bottles"] });
      qc.invalidateQueries({ queryKey: ["vendors"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      toast.success("술장에 등록했습니다");
      setName("");
      setNameEn("");
      setLabelFile(null);
      setReceiptFile(null);
      setDuplicates([]);
      setExistingProductId("");
      onOpenChange(false);
      navigate(`/cellar/${productId}`);
    },
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.detail : "등록에 실패했습니다");
    },
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!existingProductId && !name.trim()) {
      toast.error("술 이름을 입력하세요");
      return;
    }
    saveMutation.mutate();
  };

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title="산 술 등록 · AI 원샷 OCR"
      description="라벨과 영수증 사진으로 제품·구매를 한 번에 입력할 수 있습니다."
    >
      <form onSubmit={handleSubmit} className="space-y-4">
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
              disabled={!labelFile}
              loading={ocrMutation.isPending}
              onClick={() => ocrMutation.mutate()}
            >
              AI 분석하기
            </Button>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <label className="flex cursor-pointer items-center gap-2 rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--surface)] px-3 py-2 text-xs">
              <Camera className="h-4 w-4 shrink-0 text-[var(--accent)]" />
              <span className="truncate">{labelFile ? labelFile.name : "라벨 사진 선택"}</span>
              <input
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => setLabelFile(e.target.files?.[0] ?? null)}
              />
            </label>
            <label className="flex cursor-pointer items-center gap-2 rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--surface)] px-3 py-2 text-xs">
              <Receipt className="h-4 w-4 shrink-0 text-[var(--ink-muted)]" />
              <span className="truncate">{receiptFile ? receiptFile.name : "영수증 (선택)"}</span>
              <input
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => setReceiptFile(e.target.files?.[0] ?? null)}
              />
            </label>
          </div>
        </div>

        {/* Duplicate Candidates */}
        {duplicates.length > 0 && (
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
                    setExistingProductId((prev) =>
                      prev === cand.product_id ? "" : cand.product_id,
                    )
                  }
                  className={`rounded-lg border px-2.5 py-1 text-xs ${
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

        {!existingProductId && (
          <div className="space-y-3">
            <div>
              <FieldLabel htmlFor="intake-name">제품명 *</FieldLabel>
              <Input
                id="intake-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="예: 글렌알라키 15년"
                required
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <FieldLabel htmlFor="intake-name-en">영문명</FieldLabel>
                <Input
                  id="intake-name-en"
                  value={nameEn}
                  onChange={(e) => setNameEn(e.target.value)}
                  placeholder="GlenAllachie 15"
                />
              </div>
              <div>
                <FieldLabel htmlFor="intake-cat">주종</FieldLabel>
                <SelectField
                  id="intake-cat"
                  value={categoryId}
                  onChange={(e) => setCategoryId(e.target.value)}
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
                  type="number"
                  value={volumeMl}
                  onChange={(e) => setVolumeMl(e.target.value)}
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
                  onChange={(e) => setAbv(e.target.value)}
                  placeholder="46.0"
                />
              </div>
              <div>
                <FieldLabel htmlFor="intake-vintage">빈티지</FieldLabel>
                <Input
                  id="intake-vintage"
                  type="number"
                  value={vintage}
                  onChange={(e) => setVintage(e.target.value)}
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
                  onChange={(e) => setProducerName(e.target.value)}
                  placeholder="Springbank"
                />
              </div>
              <div>
                <FieldLabel htmlFor="intake-country">국가</FieldLabel>
                <Input
                  id="intake-country"
                  value={country}
                  onChange={(e) => setCountry(e.target.value)}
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
                  onChange={(e) => setBarcode(e.target.value)}
                  placeholder="EAN-13 / UPC"
                />
              </div>
              <div>
                <FieldLabel htmlFor="intake-tags">태그 (쉼표 구분)</FieldLabel>
                <Input
                  id="intake-tags"
                  value={tagText}
                  onChange={(e) => setTagText(e.target.value)}
                  placeholder="셰리, 데일리"
                />
              </div>
            </div>
            <Rating10Picker value={personalRating} onChange={setPersonalRating} />
            <div>
              <FieldLabel htmlFor="intake-note">메모</FieldLabel>
              <Textarea
                id="intake-note"
                rows={2}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="배치 번호, 구매 이유 등"
              />
            </div>
          </div>
        )}

        {/* Purchase Section */}
        <div className="space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--surface-raised)]/40 p-3.5">
          <div className="flex items-center justify-between">
            <label className="flex items-center gap-2 text-xs font-semibold">
              <input
                type="checkbox"
                checked={addPurchase}
                onChange={(e) => setAddPurchase(e.target.checked)}
                className="accent-[var(--accent)]"
              />
              구매 기록 함께 등록 (병 자동 생성)
            </label>
            {addPurchase && (
              <label className="flex items-center gap-1.5 text-xs text-[var(--ink-muted)]">
                <input
                  type="checkbox"
                  checked={isGift}
                  onChange={(e) => setIsGift(e.target.checked)}
                  className="accent-[var(--accent)]"
                />
                선물/무료 (0원)
              </label>
            )}
          </div>

          {addPurchase && (
            <>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <FieldLabel htmlFor="intake-vendor">구매처 선택</FieldLabel>
                  <SelectField
                    id="intake-vendor"
                    value={vendorId}
                    onChange={(e) => setVendorId(e.target.value)}
                  >
                    <option value="">구매처 미지정 / 직접 입력</option>
                    {vendorsQuery.data?.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.name}
                      </option>
                    ))}
                  </SelectField>
                </div>
                <div>
                  <FieldLabel htmlFor="intake-new-vendor">새 구매처명</FieldLabel>
                  <Input
                    id="intake-new-vendor"
                    value={newVendorName}
                    onChange={(e) => setNewVendorName(e.target.value)}
                    placeholder="목록에 없으면 입력"
                    disabled={Boolean(vendorId)}
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <FieldLabel htmlFor="intake-date">구매일</FieldLabel>
                  <Input
                    id="intake-date"
                    type="date"
                    value={purchasedOn}
                    onChange={(e) => setPurchasedOn(e.target.value)}
                  />
                </div>
                <div>
                  <FieldLabel htmlFor="intake-qty">병수</FieldLabel>
                  <Input
                    id="intake-qty"
                    type="number"
                    min={1}
                    max={99}
                    value={quantity}
                    onChange={(e) => setQuantity(e.target.value)}
                  />
                </div>
              </div>
              {!isGift && (
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <FieldLabel htmlFor="intake-paid" hint="비우면 미기록">
                      병당 실구매가 (원)
                    </FieldLabel>
                    <Input
                      id="intake-paid"
                      type="number"
                      min={0}
                      value={unitPaidPrice}
                      onChange={(e) => setUnitPaidPrice(e.target.value)}
                      placeholder="135000"
                    />
                  </div>
                  <div>
                    <FieldLabel htmlFor="intake-list" hint="선택">
                      병당 정가 (원)
                    </FieldLabel>
                    <Input
                      id="intake-list"
                      type="number"
                      min={0}
                      value={unitListPrice}
                      onChange={(e) => setUnitListPrice(e.target.value)}
                      placeholder="150000"
                    />
                  </div>
                </div>
              )}
              {isGift && <Badge tone="accent">선물/무료: 실구매가 0원으로 기록됩니다</Badge>}
            </>
          )}
        </div>

        <div className="flex justify-end gap-2 border-t border-[var(--border)] pt-3">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            취소
          </Button>
          <Button type="submit" variant="primary" loading={saveMutation.isPending}>
            술장에 등록
          </Button>
        </div>
      </form>
    </Drawer>
  );
}
