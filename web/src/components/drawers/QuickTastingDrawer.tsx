import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Sparkles } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { ApiError, api, type DrinkableBottleItem } from "@/api/client";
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
import { categoryAccentOf, formatVolume, todayLocal } from "@/format";
import { isOffline, OFFLINE_MESSAGE, type Submission, useRecordDraft } from "@/lib/recordDraft";
import { type FailedPhoto, PhotoRecovery, uploadPhotos } from "./PhotoRecovery";
import { RecordNotice } from "./RecordNotice";

const POUR_PRESETS = [15, 30, 45, 60, 150];
const PAGE_SIZE = 100;

interface DraftState {
  mode: "bottle" | "bar";
  bottleId: string;
  productId: string;
  tastedOn: string;
  pouredMl: string;
  rating: number | null;
  place: string;
  companions: string;
  nose: string;
  palate: string;
  finish: string;
  note: string;
  flavorTags: string[];
  sensory: Record<string, number>;
}

interface TastingProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialBottleId?: string | null;
  initialProductId?: string | null;
}

export function QuickTastingDrawer(props: TastingProps) {
  if (!props.open) return null;
  const scope = props.initialBottleId
    ? `bottle.${props.initialBottleId}`
    : props.initialProductId
      ? `product.${props.initialProductId}`
      : "quick";
  return <TastingForm key={scope} {...props} scope={scope} />;
}

function bottleLabel(b: DrinkableBottleItem) {
  const volume =
    b.status === "open" && b.remaining_ml == null
      ? "잔량 미기록"
      : formatVolume(b.remaining_ml ?? b.volume_ml);
  return [
    b.status === "open" ? "[개봉]" : "[미개봉]",
    b.product_name,
    `#${b.label_no} (${volume})`,
    b.purchased_on,
    b.vendor_name,
    b.storage_location_name,
  ]
    .filter(Boolean)
    .join(" ");
}

function TastingForm({
  onOpenChange,
  initialBottleId,
  initialProductId,
  scope,
}: TastingProps & { scope: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const initial: DraftState = {
    mode: initialProductId ? "bar" : "bottle",
    bottleId: initialBottleId ?? "",
    productId: initialProductId ?? "",
    tastedOn: todayLocal(),
    pouredMl: "30",
    rating: null,
    place: "",
    companions: "",
    nose: "",
    palate: "",
    finish: "",
    note: "",
    flavorTags: [],
    sensory: {},
  };
  const draft = useRecordDraft(`tasting.${scope}`, initial, {});
  const { fields, update } = draft;
  const {
    mode,
    bottleId,
    productId,
    tastedOn,
    pouredMl,
    rating,
    place,
    companions,
    nose,
    palate,
    finish,
    note,
    flavorTags,
    sensory,
  } = fields;
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [recovery, setRecovery] = useState<{ failed: FailedPhoto[]; done: boolean } | null>(null);
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const timer = window.setTimeout(() => setQ(search.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [search]);

  const drinkables = useInfiniteQuery({
    queryKey: ["bottles", "drinkable", "selection", q],
    queryFn: ({ pageParam }) =>
      api.listDrinkableBottles({ limit: PAGE_SIZE, q: q || undefined, after_id: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => (page.length === PAGE_SIZE ? page.at(-1)?.id : undefined),
    enabled: mode === "bottle",
  });
  const products = useInfiniteQuery({
    queryKey: ["products", "tasting-picker", q],
    queryFn: ({ pageParam }) =>
      api.listProducts({ q: q || undefined, limit: PAGE_SIZE, cursor: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.next_cursor ?? undefined,
    enabled: mode === "bar",
  });
  const bottles = drinkables.data?.pages.flat() ?? [];
  const choices = products.data?.pages.flatMap((page) => page.items) ?? [];
  const foundBottle = bottles.find((b) => b.id === bottleId);
  const foundProduct = choices.find((p) => p.id === productId);
  const pinnedBottle = useQuery({
    queryKey: ["bottles", "drinkable", "selected", bottleId],
    queryFn: () => api.listDrinkableBottles({ bottle_id: bottleId, limit: 1 }),
    enabled: mode === "bottle" && Boolean(bottleId) && !foundBottle && !drinkables.isPending,
  });
  const pinnedProduct = useQuery({
    queryKey: ["products", productId],
    queryFn: () => api.getProduct(productId),
    enabled: mode === "bar" && Boolean(productId) && !foundProduct && !products.isPending,
  });
  const selectedBottle = foundBottle ?? pinnedBottle.data?.find((b) => b.id === bottleId);
  const selectedProduct = foundProduct ?? pinnedProduct.data;
  const activeCategoryPath =
    (mode === "bottle" ? selectedBottle : selectedProduct)?.category_path ?? [];
  const list = mode === "bottle" ? drinkables : products;
  const taxonomy = useQuery({
    queryKey: ["tastings", "taxonomy"],
    queryFn: () => api.tastingTaxonomy(),
    staleTime: 3600000,
  });
  const suggestedChips = taxonomy.data?.flavors[categoryAccentOf(activeCategoryPath)] ?? [];
  const sensoryAxes = taxonomy.data?.sensory_axes ?? [];

  const aiSuggestMutation = useMutation({
    mutationFn: async (revision: string) => ({
      revision,
      res: await api.aiSuggestFlavors({
        note: [nose, palate, finish, note].filter(Boolean).join(" "),
        category_path: activeCategoryPath,
      }),
    }),
    onSuccess: ({ res, revision }) => {
      if (!draft.isMounted() || !draft.sameOwner()) return;
      if (draft.revision !== revision || !draft.isCurrent()) {
        toast.push("입력이 바뀌어 이전 추천을 적용하지 않았습니다.", "info");
        return;
      }
      update({
        flavorTags: Array.from(new Set([...flavorTags, ...res.flavor_tags])).slice(0, 20),
        sensory: { ...sensory, ...res.sensory_profile },
      });
      toast.success(`AI(${res.provider})가 향미 태그 ${res.flavor_tags.length}개를 추천했습니다`);
    },
    onError: (err) =>
      toast.error(err instanceof ApiError ? err.detail : "AI 향미 추천에 실패했습니다"),
  });
  const createMutation = useMutation({
    mutationFn: async ({
      submission,
      photo,
    }: {
      submission: Submission<DraftState>;
      photo: File | null;
    }) => {
      const { fields: f, key } = submission;
      draft.checkOwner();
      const created = await api.createTasting(
        {
          bottle_id: f.mode === "bottle" ? f.bottleId : null,
          product_id: f.mode === "bar" ? f.productId : null,
          tasted_on: f.tastedOn,
          poured_ml: f.pouredMl ? Number(f.pouredMl) : null,
          rating: f.rating,
          place: f.place.trim() || null,
          companions: f.companions.trim() || null,
          nose: f.nose.trim() || null,
          palate: f.palate.trim() || null,
          finish: f.finish.trim() || null,
          note: f.note.trim() || null,
          flavor_tags: f.flavorTags,
          sensory_profile: Object.keys(f.sensory).length > 0 ? f.sensory : null,
        },
        key,
      );
      return photo
        ? uploadPhotos([{ kind: "tasting", id: created.id, file: photo }], draft.checkOwner)
        : [];
    },
    onSuccess: (failed, { submission, photo }) => {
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
      ]) {
        void qc.invalidateQueries({ queryKey: [key] });
      }
      const done = draft.finish(submission);
      if (photo) setPhotoFile(null);
      if (failed.length && draft.isMounted()) {
        setRecovery({ failed, done });
        return;
      }
      if (done) {
        toast.success("시음 기록을 저장했습니다");
        onOpenChange(false);
      }
    },
    onError: (err) => {
      draft.fail(err);
      if (draft.sameOwner())
        toast.error(err instanceof ApiError ? err.detail : "시음 저장에 실패했습니다");
    },
  });

  function chooseMode(mode: DraftState["mode"]) {
    setSearch("");
    setQ("");
    update({ mode });
  }
  function toggleFlavor(tag: string) {
    if (flavorTags.includes(tag)) update({ flavorTags: flavorTags.filter((t) => t !== tag) });
    else if (flavorTags.length < 20) update({ flavorTags: [...flavorTags, tag] });
    else toast.error("향미 태그는 최대 20개까지 선택할 수 있습니다.");
  }
  function submit(replay = false) {
    if (createMutation.isPending) return;
    if (isOffline()) return toast.error(OFFLINE_MESSAGE);
    if (!replay && mode === "bottle" && !selectedBottle) return toast.error("마실 병을 선택하세요");
    if (!replay && mode === "bar" && !selectedProduct) return toast.error("제품을 선택하세요");
    const submission = draft.start(replay);
    if (submission)
      createMutation.mutate({ submission, photo: draft.changedWhilePending ? null : photoFile });
  }
  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    submit();
  };
  const combinedNoteLength = [nose, palate, finish, note].join("").trim().length;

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
  return (
    <Drawer
      open
      onOpenChange={onOpenChange}
      title="한 잔 시음 기록"
      description="선택한 병에서 잔량을 차감하거나 바·식당에서 마신 한 잔을 남깁니다."
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <RecordNotice
          draft={draft}
          busy={createMutation.isPending}
          onReplay={() => submit(true)}
          onReset={() => setPhotoFile(null)}
        />
        <div className="grid grid-cols-2 gap-2 rounded-xl bg-[var(--surface-raised)] p-1">
          {(["bottle", "bar"] as const).map((value) => (
            <button
              key={value}
              type="button"
              onClick={() => chooseMode(value)}
              aria-pressed={mode === value}
              className="min-h-11 rounded-lg py-2 text-xs font-semibold text-[var(--ink-muted)] transition-colors aria-pressed:bg-[var(--accent)] aria-pressed:text-[var(--accent-ink)]"
            >
              {value === "bottle" ? "내 술장 병에서" : "바·식당 한 잔 (비보유)"}
            </button>
          ))}
        </div>
        <div className="space-y-2">
          <div>
            <FieldLabel htmlFor="tasting-search">
              {mode === "bottle" ? "병 검색" : "제품 검색"}
            </FieldLabel>
            <Input
              id="tasting-search"
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="술 이름, 초성, 영문명으로 필터..."
            />
          </div>
          {mode === "bottle" ? (
            <div>
              <FieldLabel htmlFor="tasting-bottle">병 선택</FieldLabel>
              <SelectField
                id="tasting-bottle"
                value={bottleId}
                onChange={(e) => update({ bottleId: e.target.value })}
                required
              >
                <option value="">마실 병을 고르세요...</option>
                {!foundBottle && selectedBottle && (
                  <option value={selectedBottle.id}>{bottleLabel(selectedBottle)} · 선택됨</option>
                )}
                {bottles.map((b) => (
                  <option key={b.id} value={b.id}>
                    {bottleLabel(b)}
                  </option>
                ))}
              </SelectField>
              {bottleId && !selectedBottle && pinnedBottle.isSuccess && (
                <p role="alert">선택한 병을 사용할 수 없습니다. 다른 병을 선택해 주세요.</p>
              )}
            </div>
          ) : (
            <div>
              <FieldLabel htmlFor="tasting-product">제품 선택</FieldLabel>
              <SelectField
                id="tasting-product"
                value={productId}
                onChange={(e) => update({ productId: e.target.value })}
                required
              >
                <option value="">제품을 고르세요...</option>
                {!foundProduct && selectedProduct && (
                  <option value={selectedProduct.id}>{selectedProduct.name} · 선택됨</option>
                )}
                {choices.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} {p.vintage ? `(${p.vintage})` : ""}
                  </option>
                ))}
              </SelectField>
            </div>
          )}
          {list.isError && (
            <p role="alert">
              목록을 불러오지 못했습니다.{" "}
              <Button onClick={() => void list.refetch()}>다시 시도</Button>
            </p>
          )}
          {list.hasNextPage && (
            <Button loading={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>
              {mode === "bottle" ? "병 더 보기" : "제품 더 보기"}
            </Button>
          )}
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="tasting-date">시음 날짜</FieldLabel>
            <Input
              id="tasting-date"
              type="date"
              value={tastedOn}
              onChange={(e) => update({ tastedOn: e.target.value })}
              required
            />
          </div>
          <div>
            <FieldLabel htmlFor="tasting-ml" hint="선택">
              따른 양 (ml)
            </FieldLabel>
            <Input
              id="tasting-ml"
              type="number"
              min={1}
              max={5000}
              value={pouredMl}
              onChange={(e) => update({ pouredMl: e.target.value })}
              placeholder="30"
            />
          </div>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {POUR_PRESETS.map((ml) => (
            <button
              key={ml}
              type="button"
              onClick={() => update({ pouredMl: String(ml) })}
              className={`tabular-nums min-h-11 min-w-11 rounded-full border px-2.5 py-1 text-xs ${
                pouredMl === String(ml)
                  ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "border-[var(--border)] text-[var(--ink-muted)] hover:text-[var(--ink)]"
              }`}
            >
              {ml}ml
            </button>
          ))}
        </div>

        <Rating10Picker value={rating} onChange={(rating) => update({ rating })} />

        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <FieldLabel htmlFor="tasting-note">시음 메모</FieldLabel>
            <Button
              size="sm"
              variant="ghost"
              disabled={combinedNoteLength < 3}
              loading={aiSuggestMutation.isPending}
              onClick={() => aiSuggestMutation.mutate(draft.revision)}
            >
              <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
              AI 향미 추천
            </Button>
          </div>
          <Textarea
            id="tasting-note"
            rows={3}
            value={note}
            onChange={(e) => update({ note: e.target.value })}
            placeholder="향, 첫 모금, 여운, 오늘의 인상을 자유롭게 적어보세요..."
          />
        </div>

        <div className="grid grid-cols-3 gap-2">
          <div>
            <FieldLabel htmlFor="tasting-nose">향 (Nose)</FieldLabel>
            <Input
              id="tasting-nose"
              value={nose}
              onChange={(e) => update({ nose: e.target.value })}
              placeholder="바닐라, 꿀"
            />
          </div>
          <div>
            <FieldLabel htmlFor="tasting-palate">맛 (Palate)</FieldLabel>
            <Input
              id="tasting-palate"
              value={palate}
              onChange={(e) => update({ palate: e.target.value })}
              placeholder="부드러운 오크"
            />
          </div>
          <div>
            <FieldLabel htmlFor="tasting-finish">여운 (Finish)</FieldLabel>
            <Input
              id="tasting-finish"
              value={finish}
              onChange={(e) => update({ finish: e.target.value })}
              placeholder="길고 스파이시"
            />
          </div>
        </div>

        {suggestedChips.length > 0 && (
          <div>
            <FieldLabel hint={`${flavorTags.length}개 선택`}>향미 태그</FieldLabel>
            <div className="flex flex-wrap gap-1.5">
              {Array.from(new Set([...suggestedChips, ...flavorTags])).map((tag) => {
                const selected = flavorTags.includes(tag);
                return (
                  <button
                    key={tag}
                    type="button"
                    onClick={() => toggleFlavor(tag)}
                    className={`min-h-11 rounded-full border px-2.5 py-1 text-xs transition-colors ${
                      selected
                        ? "border-[var(--accent)] bg-[var(--accent-soft)] font-medium text-[var(--accent)]"
                        : "border-[var(--border)] bg-[var(--surface)] text-[var(--ink-muted)] hover:border-[var(--border-strong)]"
                    }`}
                  >
                    #{tag}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {sensoryAxes.length > 0 && (
          <div className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)]/50 p-3">
            <p className="text-xs font-medium text-[var(--ink-muted)]">
              5축 감각 프로필 (선택, 1~5)
            </p>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {sensoryAxes.map((axis) => {
                const key = axis.key ?? "";
                const label = axis.label ?? key;
                const val = sensory[key] ?? 0;
                return (
                  <div
                    key={key}
                    className="flex flex-wrap items-center justify-between gap-2 text-xs"
                  >
                    <span className="w-20 text-[var(--ink-muted)]">{label}</span>
                    <div className="flex gap-1">
                      {[1, 2, 3, 4, 5].map((n) => (
                        <button
                          key={n}
                          type="button"
                          onClick={() => {
                            const next = { ...sensory };
                            if (next[key] === n) delete next[key];
                            else next[key] = n;
                            update({ sensory: next });
                          }}
                          className={`tabular-nums min-h-11 min-w-11 rounded-md text-xs font-semibold ${
                            val === n
                              ? "bg-[var(--accent)] text-[var(--accent-ink)]"
                              : "bg-[var(--surface)] text-[var(--ink-muted)]"
                          }`}
                        >
                          {n}
                        </button>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="tasting-place">장소</FieldLabel>
            <Input
              id="tasting-place"
              value={place}
              onChange={(e) => update({ place: e.target.value })}
              placeholder="집, 청담 바"
            />
          </div>
          <div>
            <FieldLabel htmlFor="tasting-comp">함께한 사람</FieldLabel>
            <Input
              id="tasting-comp"
              value={companions}
              onChange={(e) => update({ companions: e.target.value })}
              placeholder="혼술, 친구"
            />
          </div>
        </div>

        <div>
          <FieldLabel htmlFor="tasting-photo" hint="선택">
            시음 사진
          </FieldLabel>
          <label
            htmlFor="tasting-photo"
            className="flex min-h-11 cursor-pointer items-center gap-2 rounded-xl border border-dashed border-[var(--border-strong)] px-3 py-2.5 text-xs text-[var(--ink-muted)] hover:border-[var(--accent)]"
          >
            <Camera className="h-4 w-4 text-[var(--accent)]" />
            {photoFile ? photoFile.name : "잔·병 사진 첨부하기 (WebP 자동 최적화)"}
            <input
              id="tasting-photo"
              disabled={createMutation.isPending}
              type="file"
              accept="image/*"
              className="hidden"
              onChange={(e) => {
                setPhotoFile(e.target.files?.[0] ?? null);
                e.target.value = "";
              }}
            />
          </label>
        </div>

        <div className="flex justify-end gap-2 border-t border-[var(--border)] pt-3">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            취소
          </Button>
          <Button
            type="submit"
            variant="primary"
            loading={createMutation.isPending}
            disabled={draft.conflict || draft.changedWhilePending || draft.savedEarlier}
          >
            시음 저장
          </Button>
        </div>
      </form>
    </Drawer>
  );
}
