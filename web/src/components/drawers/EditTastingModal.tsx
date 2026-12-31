import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { ApiError, api, type TastingItem } from "@/api/client";
import { Drawer, DrawerFooter } from "@/components/ui/ModalDrawer";
import { BottleVisual, Button, FieldLabel, Input } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatCategoryPath } from "@/format";
import {
  isOffline,
  isVersionConflict,
  OFFLINE_MESSAGE,
  type Submission,
  useRecordDraft,
} from "@/lib/recordDraft";
import { dirtyFields } from "./purchaseForm";
import { RecordNotice } from "./RecordNotice";
import { TastingFields } from "./TastingFields";
import { editBody, editValues, type TastingValues, upgradeEdit } from "./tastingForm";

interface EditProps {
  tasting: TastingItem | null;
  onClose: () => void;
  onSaved?: () => void;
}

export function EditTastingModal(props: EditProps) {
  if (!props.tasting) return null;
  return <TastingEditor {...props} key={props.tasting.id} tasting={props.tasting} />;
}

function TastingEditor({ tasting, onClose, onSaved }: EditProps & { tasting: TastingItem }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [base] = useState(() => ({ values: editValues(tasting), updatedAt: tasting.updated_at }));
  const convert = (saved: TastingValues) => upgradeEdit(saved, tasting);
  const draft = useRecordDraft(`edit-tasting.${tasting.id}`, base.values, base, {
    fields: convert,
    progress: (saved) => ({ ...saved, values: convert(saved.values) }),
  });
  const { fields, update } = draft;
  const changes = (values: TastingValues) =>
    dirtyFields(editBody(draft.progress.values), editBody(values));
  const stale = draft.progress.updatedAt !== tasting.updated_at;
  const mutation = useMutation({
    mutationFn: (submission: Submission<TastingValues>) => {
      draft.checkOwner();
      const body = { ...changes(submission.fields), if_unmodified_since: draft.progress.updatedAt };
      return api.updateTasting(tasting.id, body);
    },
    onSuccess: (_res, submission) => {
      if (!draft.sameOwner()) return;
      for (const key of ["tastings", "products", "bottles", "stats"])
        void qc.invalidateQueries({ queryKey: [key] });
      if (!draft.finish(submission)) return;
      toast.success("시음 기록을 수정했습니다");
      onSaved?.();
      onClose();
    },
    onError: (err) => {
      draft.fail(err);
      if (isVersionConflict(err)) void qc.invalidateQueries({ queryKey: ["tastings"] });
      toast.error(err instanceof ApiError ? err.detail : "시음 수정에 실패했습니다");
    },
  });
  const conflict = stale || isVersionConflict(mutation.error);
  function save(replay = false) {
    if (mutation.isPending || conflict) return;
    if (isOffline()) return toast.error(OFFLINE_MESSAGE);
    if (!replay && !fields.tastedOn) return toast.error("마신 날짜를 골라 주세요");
    if (!replay && !Object.keys(changes(fields)).length)
      return toast.push("바뀐 내용이 없습니다.", "info");
    const submission = draft.start(replay);
    if (submission) mutation.mutate(submission);
  }
  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    save();
  }
  return (
    <Drawer open onOpenChange={(o) => !o && onClose()} title="시음 수정">
      <form onSubmit={handleSubmit} className="space-y-4">
        <RecordNotice editing draft={draft} busy={mutation.isPending} onReplay={() => save(true)} />
        {conflict && (
          <div role="alert" className="space-y-2 text-sm text-[var(--warn)]">
            <p>
              다른 곳에서 이 시음이 변경됐습니다. 입력을 복사한 뒤 최신 기록을 다시 열어 주세요.
            </p>
            <Button
              onClick={() => {
                draft.discard();
                void qc.invalidateQueries({ queryKey: ["tastings"] });
                onClose();
              }}
            >
              내 수정 취소하고 최신 목록 보기
            </Button>
          </div>
        )}
        <div className="flex items-center gap-3">
          <BottleVisual
            coverId={tasting.cover_attachment_id}
            categoryPath={tasting.category_path}
            alt=""
            size="sm"
          />
          <div className="min-w-0">
            <p className="line-clamp-2 text-sm font-semibold break-keep">{tasting.product_name}</p>
            <p className="mt-0.5 text-xs text-[var(--ink-muted)]">
              {formatCategoryPath(tasting.category_path?.slice(-1))}
            </p>
          </div>
        </div>
        <fieldset disabled={mutation.isPending} className="min-w-0 space-y-4">
          <TastingFields
            id="edit-tasting"
            values={fields}
            update={update}
            categoryPath={tasting.category_path ?? []}
            draft={draft}
            amount={
              <div>
                <FieldLabel
                  htmlFor="edit-tasting-ml"
                  hint={tasting.bottle_id ? "양을 고쳐도 병의 잔량은 그대로입니다" : undefined}
                >
                  마신 양 (ml)
                </FieldLabel>
                <Input
                  id="edit-tasting-ml"
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={100000}
                  value={fields.pouredMl ?? ""}
                  onChange={(e) => update({ pouredMl: e.target.value })}
                />
              </div>
            }
          />
        </fieldset>
        <DrawerFooter>
          <Button variant="ghost" size="lg" onClick={onClose}>
            취소
          </Button>
          <Button
            type="submit"
            variant="primary"
            size="lg"
            className="flex-1"
            loading={mutation.isPending}
            disabled={conflict || draft.conflict || draft.changedWhilePending || draft.savedEarlier}
          >
            수정 저장
          </Button>
        </DrawerFooter>
      </form>
    </Drawer>
  );
}
