import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { ApiError, api, type CategoryNode } from "@/api/client";
import { ConfirmDialog, Drawer, DrawerFooter } from "@/components/ui/ModalDrawer";
import { Button, FieldLabel, SelectField } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatRating } from "@/format";
import { isOffline, OFFLINE_MESSAGE, type Submission, useRecordDraft } from "@/lib/recordDraft";
import { ChosenDrink, type Drink, DrinkPicker, useDrink } from "./DrinkPicker";
import { type FailedPhoto, PhotoRecovery, uploadPhotos } from "./PhotoRecovery";
import { RecordNotice } from "./RecordNotice";
import { PourAmount, TastingFields } from "./TastingFields";
import {
  afterPour,
  isWorthKeeping,
  newTasting,
  pourOf,
  pourTargetOf,
  spokenDate,
  type TastingDraft,
  type TastingTarget,
  tastingBody,
  upgradeTasting,
} from "./tastingForm";

interface Progress {
  /** 시음 저장이 끊겨도 새 술을 두 번 만들지 않게 기억한다. */
  product?: { id: string; name: string };
}

interface TastingProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  target?: TastingTarget;
}

export function QuickTastingDrawer({ open, onOpenChange, target = {} }: TastingProps) {
  if (!open) return null;
  const { bottleId, productId, finishing } = target;
  const scope = bottleId
    ? `${finishing ? "finish" : "bottle"}.${bottleId}`
    : productId
      ? `product.${productId}`
      : "quick";
  return <TastingForm key={scope} scope={scope} target={target} onOpenChange={onOpenChange} />;
}

function TastingForm({
  onOpenChange,
  target,
  scope,
}: {
  onOpenChange: (open: boolean) => void;
  target: TastingTarget;
  scope: string;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const finishing = Boolean(target.finishing);
  const [initial] = useState(() => newTasting(target));
  const draft = useRecordDraft<TastingDraft, Progress>(
    `tasting.${scope}`,
    initial,
    {},
    { fields: upgradeTasting },
  );
  const { fields, update } = draft;
  const [photoFiles, setPhotoFiles] = useState<File[]>([]);
  const [recovery, setRecovery] = useState<{ failed: FailedPhoto[]; done: boolean } | null>(null);
  const [choosing, setChoosing] = useState(false);
  const [askDrop, setAskDrop] = useState(false);
  // 병 없이 적는 술은 대개 밖에서 마신 것이라 장소부터 묻는다.
  const [askPlace, setAskPlace] = useState(initial.mode === "bar");
  const keep = useRef(false);
  const chosenRef = useRef<HTMLDivElement>(null);

  const nothing = !fields.bottleId && !fields.productId && !fields.newName;
  const picking = choosing || nothing;
  const categories = useQuery({
    queryKey: ["categories"],
    queryFn: () => api.listCategories(),
    enabled: Boolean(fields.newName),
  });
  const newCategory = categories.data?.items.find((c) => c.id === fields.newCategoryId);
  const drink = useDrink(fields, newCategory?.path ?? []);
  const bottleGone =
    fields.mode === "bottle" && Boolean(fields.bottleId) && !drink.bottle && !drink.loading;
  const pourTarget = drink.bottle ? pourTargetOf(drink.bottle) : null;
  const pour = pourOf(fields, drink.categoryPath, drink.abv, pourTarget);
  const after = afterPour(pourTarget, pour, fields.tastedOn);
  const lastRecord = useLastRecord(drink);

  // 고르고 나면 목록이 사라지므로 초점을 고른 술로 옮긴다.
  const wasPicking = useRef(picking);
  useEffect(() => {
    if (wasPicking.current && !picking) chosenRef.current?.focus();
    wasPicking.current = picking;
  }, [picking]);

  const createMutation = useMutation({
    mutationFn: async ({
      submission,
      photos,
    }: {
      submission: Submission<TastingDraft>;
      photos: File[];
      emptied: boolean;
    }) => {
      const { fields: f, key } = submission;
      draft.checkOwner();
      let productId = f.productId;
      if (f.mode === "bar" && f.newName) {
        const saved = draft.progress.product;
        if (saved?.name === f.newName) productId = saved.id;
        else {
          const product = await createDrink(f, `${key}-product`);
          productId = product.id;
          draft.remember({ product: { id: product.id, name: f.newName } });
        }
        draft.checkOwner();
      }
      const created = await api.createTasting(tastingBody(f, productId), key);
      return uploadPhotos(
        photos.map((file) => ({ kind: "tasting", id: created.id, file })),
        draft.checkOwner,
      );
    },
    onSuccess: (failed, { submission, photos, emptied }) => {
      if (!draft.sameOwner()) return;
      for (const key of [
        "tastings",
        "bottles",
        "quality",
        "history",
        "products",
        "stats",
        "attachments",
        "storage-locations",
        ...(submission.fields.newName ? ["categories"] : []),
      ]) {
        void qc.invalidateQueries({ queryKey: [key] });
      }
      const done = draft.finish(submission);
      if (photos.length) setPhotoFiles([]);
      if (failed.length && draft.isMounted()) {
        setRecovery({ failed, done });
        return;
      }
      // 저장하는 사이 창을 닫았다면 다시 보낼 화면이 없다. 모르고 지나가지 않게 알린다.
      if (failed.length)
        toast.error(
          `시음은 저장했지만 사진 ${failed.length}장은 올리지 못했습니다. 술 상세의 ‘사진 추가’에서 다시 올려 주세요.`,
        );
      if (done) {
        toast.success(
          emptied ? "시음 기록을 저장하고 다 마신 병으로 옮겼습니다" : "시음 기록을 저장했습니다",
        );
        onOpenChange(false);
      }
    },
    onError: (err) => {
      draft.fail(err);
      if (draft.sameOwner())
        toast.error(err instanceof ApiError ? err.detail : "시음 저장에 실패했습니다");
    },
  });

  const finishOnly = useMutation({
    mutationFn: ({ id, version }: { id: string; version: string }) =>
      api.finishBottle(id, {
        finished_on: fields.tastedOn || null,
        if_unmodified_since: version,
      }),
    onSuccess: () => {
      for (const key of ["bottles", "products", "stats", "storage-locations", "quality", "history"])
        void qc.invalidateQueries({ queryKey: [key] });
      if (draft.revision) draft.discard();
      toast.success("다 마신 병으로 옮겼습니다");
      onOpenChange(false);
    },
    onError: (err) => {
      void qc.invalidateQueries({ queryKey: ["bottles"] });
      toast.error(err instanceof ApiError ? err.detail : "병 상태를 바꾸지 못했습니다");
    },
  });
  const busy = createMutation.isPending || finishOnly.isPending;

  function close() {
    const untouched =
      draft.revision &&
      !draft.pending &&
      !draft.savedEarlier &&
      !keep.current &&
      !isWorthKeeping(fields, initial);
    if (untouched) draft.discard();
    onOpenChange(false);
  }
  // 다 마심으로 연 창은 병을 바꿔도 그 병을 비운 것으로 적는다.
  const emptying = { pouredMl: null, left: "0" };
  function pickBottle(bottleId: string) {
    // 병을 바꾸면 그 병에 맞춰 다시 셈한다. 직접 적은 양만 남긴다.
    const amount =
      finishing && bottleId
        ? emptying
        : { pouredMl: fields.left === "" ? fields.pouredMl : null, left: "" };
    setAskPlace(!bottleId);
    update({
      ...amount,
      mode: bottleId ? "bottle" : "bar",
      bottleId,
      productId: drink.productId,
    });
  }
  function submit(replay = false) {
    if (busy) return;
    if (isOffline()) {
      keep.current = true;
      return toast.error(OFFLINE_MESSAGE);
    }
    if (!replay) {
      if (nothing) return toast.error("무엇을 마셨는지 먼저 골라 주세요");
      if (bottleGone) return toast.error("마신 병을 다시 골라 주세요");
      if (!drink.ready) return toast.error("술 정보를 불러온 뒤 저장할 수 있습니다");
      if (!fields.tastedOn) return toast.error("마신 날짜를 골라 주세요");
      if (after?.blocked) return toast.error(after.text);
      // 손대지 않은 양도 지금 보이는 값으로 굳힌다. 다시 보낼 때 같은 내용이어야 한다.
      update(pour);
    }
    const submission = draft.start(replay);
    if (submission)
      createMutation.mutate({
        submission,
        photos: draft.changedWhilePending ? [] : photoFiles,
        emptied: Boolean(!replay && after?.emptied),
      });
  }
  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    // 답을 받지 못한 요청은 병이 그사이 바뀌었어도 보냈던 내용 그대로 다시 확인한다.
    submit(Boolean(draft.pending));
  };
  function emptyOnly() {
    if (isOffline()) return toast.error("오프라인입니다. 연결한 뒤 다시 눌러 주세요.");
    if (drink.bottle) finishOnly.mutate({ id: drink.bottle.id, version: drink.bottle.updated_at });
  }
  // 날짜는 비운 날로 쓰므로 잃는 것이 아니다.
  const written =
    photoFiles.length > 0 || isWorthKeeping({ ...fields, tastedOn: initial.tastedOn }, initial);

  if (recovery)
    return (
      <PhotoRecovery
        failed={recovery.failed}
        checkOwner={draft.checkOwner}
        onDone={() => {
          setRecovery(null);
          if (recovery.done) onOpenChange(false);
        }}
      />
    );
  // 고르는 동안에는 목록만 보인다. 술 없이 적어 둔 초안은 사라진 듯 보이지 않게 함께 둔다.
  const showFields = !picking || (nothing && isWorthKeeping(fields, initial));
  return (
    <Drawer
      open
      onOpenChange={(next) => !next && close()}
      title={finishing ? "다 마신 병 기록" : "한 잔 기록"}
      description="양과 평점만 남겨도 됩니다."
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <RecordNotice
          draft={draft}
          busy={busy}
          onReplay={() => submit(true)}
          onReset={() => setPhotoFiles([])}
        />
        {!nothing && (
          <div ref={chosenRef} tabIndex={-1} className="focus:outline-none">
            <ChosenDrink
              choice={fields}
              drink={drink}
              onBottle={pickBottle}
              onChange={() => setChoosing(!choosing)}
            >
              {fields.newName && (
                <NewDrinkCategory
                  categories={categories.data?.items ?? []}
                  value={fields.newCategoryId}
                  onChange={(newCategoryId) => update({ newCategoryId })}
                />
              )}
            </ChosenDrink>
            {drink.error && !drink.ready ? (
              <p role="alert" className="mt-2 flex flex-wrap items-center gap-2 text-sm">
                술 정보를 불러오지 못했습니다.
                <Button size="sm" onClick={drink.retry}>
                  다시 시도
                </Button>
              </p>
            ) : (
              bottleGone &&
              !draft.pending && (
                <p role="alert" className="mt-2 text-sm text-[var(--warn)]">
                  고른 병은 이제 시음을 적을 수 없습니다. 다른 병이나 술을 골라 주세요.
                </p>
              )
            )}
          </div>
        )}
        {picking && (
          <DrinkPicker
            onPick={(choice) => {
              setChoosing(false);
              setAskPlace(choice.mode === "bar");
              update({
                ...choice,
                ...(finishing && choice.mode === "bottle"
                  ? emptying
                  : { pouredMl: null, left: "" }),
              });
            }}
          />
        )}
        {showFields && (
          <TastingFields
            id="tasting"
            values={fields}
            update={update}
            categoryPath={drink.categoryPath}
            draft={draft}
            startPanel={askPlace ? "place" : null}
            lastRecord={lastRecord}
            photos={{ files: photoFiles, onChange: setPhotoFiles, disabled: busy }}
            amount={
              <PourAmount
                id="tasting"
                categoryPath={drink.categoryPath}
                abv={drink.abv}
                target={pourTarget}
                pour={pour}
                after={nothing ? null : after}
                finishing={finishing}
                onChange={update}
              />
            }
          />
        )}
        {showFields && (
          <DrawerFooter>
            {finishing && fields.mode === "bottle" && drink.bottle?.status !== "finished" ? (
              <Button
                variant="ghost"
                size="lg"
                loading={finishOnly.isPending}
                disabled={busy || !drink.bottle || Boolean(draft.pending)}
                onClick={() => (written ? setAskDrop(true) : emptyOnly())}
              >
                기록 없이 비움만 표시
              </Button>
            ) : (
              <Button variant="ghost" size="lg" onClick={close}>
                취소
              </Button>
            )}
            <Button
              type="submit"
              variant="primary"
              size="lg"
              className="flex-1"
              loading={createMutation.isPending}
              disabled={
                finishOnly.isPending ||
                draft.conflict ||
                draft.changedWhilePending ||
                draft.savedEarlier
              }
            >
              기록 저장
            </Button>
          </DrawerFooter>
        )}
      </form>
      <ConfirmDialog
        open={askDrop}
        onOpenChange={setAskDrop}
        title="적은 내용은 저장하지 않을까요?"
        description="평점과 메모, 고른 사진을 지우고 병만 다 마신 것으로 표시합니다."
        confirmLabel="저장하지 않고 비우기"
        onConfirm={() => {
          setAskDrop(false);
          emptyOnly();
        }}
      />
    </Drawer>
  );
}

async function createDrink(f: TastingDraft, key: string) {
  try {
    return await api.createProduct({ name: f.newName, category_id: f.newCategoryId || null }, key);
  } catch (error) {
    // 띄어쓰기만 다른 이름처럼 검색 결과에서 지나친 술이다. 할 일을 알려 준다.
    if (error instanceof ApiError && error.status === 409)
      throw new ApiError({
        status: 409,
        type: error.type,
        detail: "이미 술장에 있는 술입니다. ‘바꾸기’를 눌러 목록에서 골라 주세요.",
      });
    throw error;
  }
}

/** 지난 시음 한 줄. 시음이 없으면 내 총평과 메모를 보인다. */
function useLastRecord({ productId, product }: Drink): string | null {
  const last = useQuery({
    queryKey: ["tastings", "latest", productId],
    queryFn: () => api.listTastings({ product_id: productId, limit: 1 }),
    enabled: Boolean(productId),
  });
  if (!productId || last.isPending) return null;
  const tasting = last.data?.items[0];
  const line = (head: string, rating: string | number | null | undefined, words?: string | null) =>
    [head, rating != null && formatRating(rating), words?.trim()].filter(Boolean).join(" · ");
  if (tasting)
    return line(
      `지난 기록 · ${spokenDate(tasting.tasted_on)}`,
      tasting.rating,
      tasting.note || tasting.palate || tasting.nose,
    );
  if (product?.personal_rating == null && !product?.note) return null;
  return line("내 총평", product.personal_rating, product.note);
}

function NewDrinkCategory({
  categories,
  value,
  onChange,
}: {
  categories: CategoryNode[];
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <div>
      <FieldLabel htmlFor="tasting-new-category" hint="선택">
        주종
      </FieldLabel>
      <SelectField
        id="tasting-new-category"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        <option value="">고르지 않음</option>
        {categories.map((c) => (
          <option key={c.id} value={c.id}>
            {c.path.join(" › ")}
          </option>
        ))}
      </SelectField>
    </div>
  );
}
