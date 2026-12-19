import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, api, type ProductItem, type SkuItem } from "@/api/client";
import { Modal } from "@/components/ui/ModalDrawer";
import {
  Button,
  FieldLabel,
  Input,
  Rating10Picker,
  SelectField,
  Textarea,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import {
  isOffline,
  isVersionConflict,
  OFFLINE_MESSAGE,
  type Submission,
  useRecordDraft,
} from "@/lib/recordDraft";
import { dirtyFields } from "./purchaseForm";
import { RecordNotice } from "./RecordNotice";

interface EditorProps {
  product: ProductItem;
  onClose: () => void;
  onSaved: () => void;
}

function productFields(p: ProductItem) {
  return {
    name: p.name,
    nameEn: p.name_en ?? "",
    country: p.country ?? "",
    abv: p.abv ?? "",
    categoryId: p.category_id ?? "",
    rating: p.personal_rating ?? null,
    tags: (p.tags ?? []).map((t) => t.name).join(", "),
    note: p.note ?? "",
  };
}
type Values = ReturnType<typeof productFields>;

function normalized(fields: Values) {
  return {
    name: fields.name.trim(),
    name_en: fields.nameEn.trim() || null,
    country: fields.country.trim() || null,
    abv: fields.abv || null,
    category_id: fields.categoryId || null,
    personal_rating: fields.rating,
    tag_names: fields.tags
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean),
    note: fields.note.trim() || null,
  };
}

export function EditProductModal({ product, onClose, onSaved }: EditorProps) {
  const toast = useToast();
  const [base] = useState(() => ({
    values: productFields(product),
    updatedAt: product.updated_at,
  }));
  const draft = useRecordDraft(`edit-product.${product.id}`, base.values, base);
  const { fields: f, update } = draft;
  const categories = useQuery({ queryKey: ["categories"], queryFn: () => api.listCategories() });
  const changes = (values: Values) =>
    dirtyFields(normalized(draft.progress.values), normalized(values));
  const mutation = useMutation({
    mutationFn: (submission: Submission<Values>) => {
      draft.checkOwner();
      const body = { ...changes(submission.fields), if_unmodified_since: draft.progress.updatedAt };
      return api.updateProduct(product.id, body);
    },
    onSuccess: (_res, submission) => {
      if (!draft.sameOwner()) return;
      onSaved();
      if (!draft.finish(submission)) return;
      toast.success("제품 정보를 수정했습니다");
      onClose();
    },
    onError: (err) => {
      draft.fail(err);
      toast.error(err instanceof ApiError ? err.detail : "수정 실패");
    },
  });
  const conflict =
    draft.progress.updatedAt !== product.updated_at || isVersionConflict(mutation.error);
  function save(replay = false) {
    if (mutation.isPending || conflict) return;
    if (isOffline()) return toast.error(OFFLINE_MESSAGE);
    if (!replay && !Object.keys(changes(f)).length)
      return toast.push("바뀐 내용이 없습니다.", "info");
    const submission = draft.start(replay);
    if (submission) mutation.mutate(submission);
  }
  return (
    <Modal open onOpenChange={(open) => !open && onClose()} title="제품 정보 편집">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
        className="space-y-3.5"
      >
        <RecordNotice editing draft={draft} busy={mutation.isPending} onReplay={() => save(true)} />
        {conflict && (
          <div role="alert" className="space-y-2 text-sm text-[var(--warn)]">
            <p>다른 곳에서 이 제품을 변경했습니다. 입력을 복사한 뒤 최신 기록을 확인하세요.</p>
            <Button
              onClick={() => {
                draft.discard();
                onSaved();
                onClose();
              }}
            >
              내 수정 취소하고 최신 제품 보기
            </Button>
          </div>
        )}
        <fieldset className="space-y-3.5" disabled={mutation.isPending}>
          <div>
            <FieldLabel htmlFor="edit-name">제품명</FieldLabel>
            <Input
              id="edit-name"
              value={f.name}
              onChange={(e) => update({ name: e.target.value })}
              required
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel htmlFor="edit-name-en">영문명</FieldLabel>
              <Input
                id="edit-name-en"
                value={f.nameEn}
                onChange={(e) => update({ nameEn: e.target.value })}
              />
            </div>
            <div>
              <FieldLabel htmlFor="edit-country">국가</FieldLabel>
              <Input
                id="edit-country"
                value={f.country}
                onChange={(e) => update({ country: e.target.value })}
              />
            </div>
            <div>
              <FieldLabel htmlFor="edit-abv">도수 (%)</FieldLabel>
              <Input
                id="edit-abv"
                type="number"
                step="0.01"
                min={0}
                max={100}
                value={f.abv}
                onChange={(e) => update({ abv: e.target.value })}
              />
            </div>
            <div>
              <FieldLabel htmlFor="edit-category">주종</FieldLabel>
              <SelectField
                id="edit-category"
                value={f.categoryId}
                disabled={!categories.data}
                onChange={(e) => update({ categoryId: e.target.value })}
              >
                <option value="">주종 미지정</option>
                {categories.data?.items.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.path.join(" › ")}
                  </option>
                ))}
              </SelectField>
            </div>
          </div>
          <div>
            <FieldLabel htmlFor="edit-tags">태그 (쉼표 구분)</FieldLabel>
            <Input
              id="edit-tags"
              value={f.tags}
              onChange={(e) => update({ tags: e.target.value })}
            />
          </div>
          <Rating10Picker value={f.rating} onChange={(rating) => update({ rating })} />
          <div>
            <FieldLabel htmlFor="edit-note">메모</FieldLabel>
            <Textarea
              id="edit-note"
              rows={3}
              value={f.note}
              onChange={(e) => update({ note: e.target.value })}
            />
          </div>
        </fieldset>
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={onClose}>
            취소
          </Button>
          <Button
            type="submit"
            variant="primary"
            loading={mutation.isPending}
            disabled={conflict || draft.conflict || draft.changedWhilePending || draft.savedEarlier}
          >
            저장
          </Button>
        </div>
      </form>
    </Modal>
  );
}

export function SkuModal({
  product,
  sku,
  onClose,
  onSaved,
}: EditorProps & { sku?: SkuItem | undefined }) {
  const toast = useToast();
  const [original] = useState(sku);
  const conflict =
    original?.updated_at !== sku?.updated_at ||
    original?.volume_ml !== sku?.volume_ml ||
    original?.barcode !== sku?.barcode;
  const [volume, setVolume] = useState(String(sku?.volume_ml ?? ""));
  const [barcode, setBarcode] = useState(sku?.barcode ?? "");
  const mutation = useMutation({
    mutationFn: () => {
      const body = { volume_ml: Number(volume), barcode: barcode.trim() || null };
      return original
        ? api.updateSku(original.id, {
            ...dirtyFields({ volume_ml: original.volume_ml, barcode: original.barcode }, body),
            if_unmodified_since: original.updated_at,
          })
        : api.addSku(product.id, body);
    },
    onSuccess: () => {
      onSaved();
      onClose();
      toast.success("규격을 저장했습니다");
    },
    onError: (err) => {
      if (isVersionConflict(err)) onSaved();
      toast.error(err instanceof ApiError ? err.detail : "규격 저장 실패");
    },
  });
  return (
    <Modal
      open
      onOpenChange={(o) => !o && onClose()}
      title={sku ? "규격 수정" : "규격 추가"}
      description={product.name}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (isOffline()) return toast.error(OFFLINE_MESSAGE);
          if (
            original &&
            Number(volume) === original.volume_ml &&
            (barcode.trim() || null) === original.barcode
          )
            return toast.push("바뀐 내용이 없습니다.", "info");
          if (!mutation.isPending && !conflict) mutation.mutate();
        }}
        className="space-y-3.5"
      >
        {conflict && (
          <p role="alert">
            다른 곳에서 이 규격을 변경했습니다. 입력을 복사한 뒤 닫고 다시 확인하세요.
          </p>
        )}
        <FieldLabel htmlFor="sku-volume">규격 용량 (ml)</FieldLabel>
        <Input
          id="sku-volume"
          type="number"
          min={1}
          max={100000}
          required
          value={volume}
          onChange={(e) => setVolume(e.target.value)}
        />
        <FieldLabel htmlFor="sku-code">바코드</FieldLabel>
        <Input
          id="sku-code"
          value={barcode}
          maxLength={64}
          onChange={(e) => setBarcode(e.target.value)}
        />
        {sku && (
          <p className="text-xs text-[var(--ink-muted)]">
            용량을 수정하면 이 규격의 모든 구매에 적용됩니다.
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            취소
          </Button>
          <Button type="submit" variant="primary" disabled={conflict} loading={mutation.isPending}>
            규격 저장
          </Button>
        </div>
      </form>
    </Modal>
  );
}
