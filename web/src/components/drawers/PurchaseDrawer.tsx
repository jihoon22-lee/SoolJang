import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, api, type ProductItem, type PurchaseItem } from "@/api/client";
import { Drawer } from "@/components/ui/ModalDrawer";
import { Button, FieldLabel, Input, SelectField } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatVolume } from "@/format";
import {
  isOffline,
  isVersionConflict,
  OFFLINE_MESSAGE,
  type Submission,
  useRecordDraft,
} from "@/lib/recordDraft";
import { PurchaseInputs } from "./PurchaseInputs";
import {
  dirtyFields,
  existingOrNewSku,
  foreignAmount,
  type PurchaseProgress,
  purchaseFields,
  purchaseValues,
  submitPurchase,
} from "./purchaseForm";
import { RecordNotice } from "./RecordNotice";

interface PurchaseProps {
  product: ProductItem;
  purchase?: PurchaseItem;
  onClose: () => void;
  onSaved: () => void;
}
function valuesFor(product: ProductItem, purchase?: PurchaseItem) {
  return {
    ...purchaseFields(purchase),
    skuId: purchase?.sku_id ?? product.skus?.[0]?.id ?? "",
    newVolume: "700",
  };
}
type Values = ReturnType<typeof valuesFor>;
interface Progress extends PurchaseProgress {
  base: Values;
  updatedAt: string | null;
}

export function PurchaseDrawer({ product, purchase, onClose, onSaved }: PurchaseProps) {
  const toast = useToast();
  const [base] = useState(() => valuesFor(product, purchase));
  const scope = purchase ? `edit-purchase.${purchase.id}` : `purchase.${product.id}`;
  const draft = useRecordDraft<Values, Progress>(scope, base, {
    base,
    updatedAt: purchase?.updated_at ?? null,
  });
  const { fields, update } = draft;
  const changes = (values: Values) =>
    dirtyFields(purchaseValues(draft.progress.base), purchaseValues(values));
  const mutation = useMutation({
    mutationFn: async ({ fields: f, key }: Submission<Values>) => {
      draft.checkOwner();
      if (purchase) {
        const body = { ...changes(f), if_unmodified_since: draft.progress.updatedAt };
        return api.updatePurchase(purchase.id, body);
      }
      const skuId = f.skuId || (await existingOrNewSku(draft, product.id, Number(f.newVolume), ""));
      return submitPurchase(draft, key, skuId, f);
    },
    onSuccess: (_res, submission) => {
      if (!draft.sameOwner()) return;
      onSaved();
      if (!draft.finish(submission)) return;
      toast.success(purchase ? "구매 기록을 수정했습니다" : "구매 기록과 병을 추가했습니다");
      onClose();
    },
    onError: (err) => {
      draft.fail(err);
      if (!draft.sameOwner()) return;
      toast.error(err instanceof ApiError ? err.detail : "구매 저장에 실패했습니다");
    },
  });
  const conflict = Boolean(
    purchase &&
      (draft.progress.updatedAt !== (purchase.updated_at ?? null) ||
        isVersionConflict(mutation.error)),
  );
  function save(replay = false) {
    if (mutation.isPending || conflict) return;
    if (isOffline()) return toast.error(OFFLINE_MESSAGE);
    if (!replay) {
      const problem = foreignAmount(fields).error;
      if (problem) return toast.error(problem);
      if (purchase && !Object.keys(changes(fields)).length)
        return toast.push("바뀐 내용이 없습니다.", "info");
      if (fields.skuId && !product.skus?.some((s) => s.id === fields.skuId))
        return toast.error("규격을 다시 선택하세요.");
    }
    const submission = draft.start(replay);
    if (submission) mutation.mutate(submission);
  }
  return (
    <Drawer
      open
      onOpenChange={(open) => !open && onClose()}
      title={purchase ? "구매 기록 수정" : "구매 기록 추가"}
      description={product.name}
    >
      <form
        className="space-y-3.5"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <RecordNotice
          draft={draft}
          busy={mutation.isPending}
          onReplay={() => save(true)}
          editing={Boolean(purchase)}
        />
        {conflict && (
          <div role="alert" className="space-y-2 text-sm text-[var(--warn)]">
            <p>
              다른 곳에서 이 구매 기록을 변경했습니다. 입력을 확인한 뒤 최신 기록을 열어 주세요.
            </p>
            <Button
              onClick={() => {
                draft.discard();
                onSaved();
                onClose();
              }}
            >
              내 수정 취소하고 최신 목록 보기
            </Button>
          </div>
        )}
        <fieldset className="space-y-3.5" disabled={Boolean(purchase) && mutation.isPending}>
          {purchase ? (
            <p className="text-sm">
              {formatVolume(purchase.volume_ml)} · 수량을 바꾸면 연결된 병 수도 조정됩니다.
            </p>
          ) : (
            <>
              {Boolean(product.skus?.length) && (
                <div>
                  <FieldLabel htmlFor="pu-sku">용량 (SKU)</FieldLabel>
                  <SelectField
                    id="pu-sku"
                    value={fields.skuId}
                    onChange={(e) => update({ skuId: e.target.value })}
                  >
                    {product.skus?.map((s) => (
                      <option key={s.id} value={s.id}>
                        {formatVolume(s.volume_ml)}
                      </option>
                    ))}
                    <option value="">새 용량 추가...</option>
                  </SelectField>
                </div>
              )}
              {!fields.skuId && (
                <div>
                  <FieldLabel htmlFor="pu-vol">새 용량 (ml)</FieldLabel>
                  <Input
                    id="pu-vol"
                    type="number"
                    min={1}
                    max={100000}
                    required
                    value={fields.newVolume}
                    onChange={(e) => update({ newVolume: e.target.value })}
                  />
                </div>
              )}
            </>
          )}
          <PurchaseInputs values={fields} update={update} edit={Boolean(purchase)} />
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
            구매 저장
          </Button>
        </div>
      </form>
    </Drawer>
  );
}
