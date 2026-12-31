import { useMutation, useQuery } from "@tanstack/react-query";
import {
  CalendarDays,
  Camera,
  ChevronDown,
  type LucideIcon,
  MapPin,
  Sparkles,
  Users,
  X,
} from "lucide-react";
import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { ApiError, api } from "@/api/client";
import {
  Button,
  Chip,
  FieldLabel,
  Input,
  Rating10Picker,
  Textarea,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { categoryAccentOf, formatVolume, todayLocal } from "@/format";
import { cn } from "@/lib/cn";
import {
  type AfterPour,
  type Pour,
  type PourTarget,
  pourChoices,
  recentValues,
  spokenDate,
  type TastingValues,
  tagsInText,
} from "./tastingForm";

const MAX_TAGS = 20;

/** 마시는 순서대로 묻는다. 맛의 세부는 접어 두고 필요할 때만 편다. */
const SENSES = [
  { key: "nose", label: "향", hint: "바닐라, 꿀", axes: ["intensity"] },
  { key: "palate", label: "맛", hint: "부드러운 오크", axes: ["sweetness", "acidity", "body"] },
  { key: "finish", label: "여운", hint: "길고 스파이시", axes: ["finish"] },
] as const;

interface FieldsProps {
  /** 한 화면에 창이 둘 떠도 겹치지 않는 id 앞말. */
  id: string;
  values: TastingValues;
  update: (changes: Partial<TastingValues>) => void;
  categoryPath: string[];
  amount: ReactNode;
  /** 평점 아래에 흐리게 보이는 지난 기록. */
  lastRecord?: string | null;
  photos?: { files: File[]; onChange: (files: File[]) => void; disabled: boolean };
  /** 추천을 기다리는 사이 입력이 바뀌었는지 가린다. */
  draft: {
    revision: string;
    isCurrent: () => boolean;
    isMounted: () => boolean;
    sameOwner: () => boolean;
  };
  /** 처음부터 펼쳐 둘 정보 칸. */
  startPanel?: Panel | null;
}

type Panel = "date" | "place" | "companions";

function useTaxonomy(enabled: boolean) {
  return useQuery({
    queryKey: ["tastings", "taxonomy"],
    queryFn: () => api.tastingTaxonomy(),
    staleTime: 3600000,
    enabled,
  }).data;
}

function useAddTags({ values, update }: Pick<FieldsProps, "values" | "update">) {
  const toast = useToast();
  return (names: string[]) => {
    const next = [...new Set([...values.flavorTags, ...names])];
    if (next.length > MAX_TAGS)
      return toast.error(`향미 태그는 최대 ${MAX_TAGS}개까지 선택할 수 있습니다.`);
    update({ flavorTags: next });
  };
}

/** 눌러서 편 칸이 저장 줄 아래에 숨지 않게 한다. 처음부터 펴진 칸은 창을 움직이지 않는다. */
function useRevealed(shown: string) {
  const ref = useRef<HTMLDivElement>(null);
  const before = useRef(shown);
  useEffect(() => {
    if (before.current === shown) return;
    before.current = shown;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (shown)
      ref.current?.scrollIntoView?.({ block: "nearest", behavior: calm ? "auto" : "smooth" });
  }, [shown]);
  return ref;
}

export function TastingFields({
  id,
  values,
  update,
  categoryPath,
  amount,
  lastRecord,
  photos,
  draft,
  startPanel = null,
}: FieldsProps) {
  const [panel, setPanel] = useState<Panel | null>(startPanel);
  useEffect(() => {
    if (startPanel) setPanel(startPanel);
  }, [startPanel]);
  const toggle = (next: Panel) => setPanel((now) => (now === next ? null : next));
  const recent = useQuery({
    queryKey: ["tastings", "recent-values"],
    queryFn: () => api.listTastings({ limit: 100 }),
    enabled: panel === "place" || panel === "companions",
  });
  const recentItems =
    panel === "place" || panel === "companions"
      ? recentValues(recent.data?.items ?? [], panel)
      : [];
  // 최근 값이 늦게 도착해 칸이 길어지면 한 번 더 맞춘다.
  const opened = useRevealed(panel ? `${panel} ${recentItems.length}` : "");

  return (
    <>
      {amount}
      <div>
        <Rating10Picker value={values.rating} onChange={(rating) => update({ rating })} />
        {lastRecord && (
          <p className="mt-1.5 line-clamp-2 text-xs text-[var(--ink-muted)]">{lastRecord}</p>
        )}
      </div>
      <div>
        <FieldLabel htmlFor={`${id}-note`}>시음 메모</FieldLabel>
        <Textarea
          id={`${id}-note`}
          rows={2}
          value={values.note}
          onChange={(e) => update({ note: e.target.value })}
          placeholder="오늘의 한 잔을 한 줄로 남겨 보세요"
        />
        <NoteTags values={values} update={update} categoryPath={categoryPath} />
      </div>

      <div className="space-y-2">
        <div className="flex flex-wrap gap-1.5">
          <InfoButton
            icon={CalendarDays}
            label="날짜"
            value={values.tastedOn ? spokenDate(values.tastedOn) : ""}
            open={panel === "date"}
            onClick={() => toggle("date")}
          />
          <InfoButton
            icon={MapPin}
            label="장소"
            value={values.place}
            open={panel === "place"}
            onClick={() => toggle("place")}
          />
          <InfoButton
            icon={Users}
            label="누구와"
            value={values.companions}
            open={panel === "companions"}
            onClick={() => toggle("companions")}
          />
          {photos && (
            <label
              className={cn(
                "inline-flex min-h-11 cursor-pointer items-center gap-1.5 rounded-xl border border-[var(--border-strong)] px-3 text-sm text-[var(--ink-muted)] focus-within:outline-2 focus-within:outline-[var(--accent)] hover:border-[var(--accent)]/60 md:min-h-9",
                photos.disabled && "opacity-50",
              )}
            >
              <Camera className="h-4 w-4" aria-hidden="true" />
              {photos.files.length ? `사진 ${photos.files.length}장` : "사진"}
              <input
                type="file"
                accept="image/*"
                multiple
                aria-label="시음 사진"
                disabled={photos.disabled}
                className="sr-only"
                onChange={(e) => {
                  photos.onChange([...photos.files, ...(e.target.files ?? [])]);
                  e.target.value = "";
                }}
              />
            </label>
          )}
        </div>

        <div ref={opened} className="scroll-mb-28 empty:hidden">
          {panel === "date" && (
            <div className="flex flex-wrap items-center gap-1.5">
              {[0, 1].map((back) => {
                const day = dayBefore(back);
                return (
                  <Chip
                    key={back}
                    pressed={values.tastedOn === day}
                    onClick={() => update({ tastedOn: day })}
                  >
                    {back ? "어제" : "오늘"}
                  </Chip>
                );
              })}
              <Input
                type="date"
                aria-label="시음 날짜"
                value={values.tastedOn}
                onChange={(e) => update({ tastedOn: e.target.value })}
                className="w-auto flex-1"
              />
            </div>
          )}
          {(panel === "place" || panel === "companions") && (
            <RecentInput
              key={panel}
              label={panel === "place" ? "장소" : "함께한 사람"}
              placeholder={panel === "place" ? "집, 단골 바" : "혼자, 친구"}
              maxLength={panel === "place" ? 200 : undefined}
              value={values[panel]}
              recent={recentItems}
              onChange={(value) => update({ [panel]: value })}
            />
          )}
        </div>
        {photos && photos.files.length > 0 && (
          <ul aria-label="붙일 사진" className="flex flex-wrap gap-2">
            {photos.files.map((file, index) => (
              <PickedPhoto
                // 같은 사진을 두 번 고를 수 있어 순서까지 함께 쓴다.
                key={`${file.name}-${file.lastModified}-${index}`}
                file={file}
                disabled={photos.disabled}
                onRemove={() => photos.onChange(photos.files.filter((_, i) => i !== index))}
              />
            ))}
          </ul>
        )}
      </div>

      <SenseDetails
        id={id}
        values={values}
        update={update}
        categoryPath={categoryPath}
        draft={draft}
      />
    </>
  );
}

/** 메모에 적은 말에 맞는 향미 태그. 저절로 붙이지 않고 눌러서 고르게 한다. */
function NoteTags({
  values,
  update,
  categoryPath,
}: Pick<FieldsProps, "values" | "update" | "categoryPath">) {
  const taxonomy = useTaxonomy(values.note.trim() !== "");
  const known = taxonomy?.flavors[categoryAccentOf(categoryPath)] ?? [];
  const found = tagsInText(values.note, known, taxonomy?.tag_patterns ?? {}).slice(0, 6);
  if (found.length === 0) return null;
  return (
    <fieldset className="mt-1.5 flex min-w-0 flex-wrap items-center gap-1.5">
      <legend className="float-left mr-1 text-xs text-[var(--ink-muted)]">메모에 맞는 태그</legend>
      <TagChips tags={found} values={values} update={update} />
    </fieldset>
  );
}

function TagChips({
  tags,
  values,
  update,
}: Pick<FieldsProps, "values" | "update"> & { tags: string[] }) {
  const addTags = useAddTags({ values, update });
  return tags.map((tag) => {
    const pressed = values.flavorTags.includes(tag);
    return (
      <Chip
        key={tag}
        pressed={pressed}
        onClick={() =>
          pressed
            ? update({ flavorTags: values.flavorTags.filter((chosen) => chosen !== tag) })
            : addTags([tag])
        }
      >
        #{tag}
      </Chip>
    );
  });
}

function dayBefore(days: number) {
  const now = new Date();
  return todayLocal(new Date(now.getFullYear(), now.getMonth(), now.getDate() - days));
}

function InfoButton({
  icon: Icon,
  label,
  value,
  open,
  onClick,
}: {
  icon: LucideIcon;
  label: string;
  value: string;
  open: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-label={value ? `${label} ${value}` : label}
      onClick={onClick}
      className={cn(
        "inline-flex min-h-11 max-w-full items-center gap-1.5 rounded-xl border px-3 text-sm transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)] md:min-h-9",
        open
          ? "border-[var(--accent)]"
          : "border-[var(--border-strong)] hover:border-[var(--accent)]/60",
        value ? "text-[var(--ink)]" : "text-[var(--ink-muted)]",
      )}
    >
      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
      <span className="truncate">{value || label}</span>
    </button>
  );
}

function RecentInput({
  label,
  value,
  recent,
  onChange,
  ...input
}: {
  label: string;
  value: string;
  recent: string[];
  onChange: (value: string) => void;
  placeholder: string;
  maxLength?: number | undefined;
}) {
  return (
    <div className="space-y-1.5">
      <Input
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        {...input}
      />
      {recent.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {recent.map((item) => (
            <Chip
              key={item}
              pressed={item === value}
              onClick={() => onChange(item === value ? "" : item)}
              className="max-w-full"
            >
              <span className="truncate">{item}</span>
            </Chip>
          ))}
        </div>
      )}
    </div>
  );
}

function PickedPhoto({
  file,
  disabled,
  onRemove,
}: {
  file: File;
  disabled: boolean;
  onRemove: () => void;
}) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const created = URL.createObjectURL(file);
    setUrl(created);
    return () => URL.revokeObjectURL(created);
  }, [file]);
  return (
    <li className="relative h-16 w-16 overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--surface-raised)]">
      {url && <img src={url} alt={file.name} className="h-full w-full object-cover" />}
      <button
        type="button"
        aria-label={`${file.name} 빼기`}
        disabled={disabled}
        onClick={onRemove}
        className="absolute inset-0 flex items-start justify-end p-1 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-[var(--accent)]"
      >
        <span className="rounded-full bg-black/65 p-0.5 text-white">
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </span>
      </button>
    </li>
  );
}

/** 얼마나 마셨는지 눌러서 고른다. 저장하면 병이 어떻게 되는지 한 줄로 알려 준다. */
export function PourAmount({
  id,
  categoryPath,
  abv,
  target,
  pour,
  after,
  finishing,
  onChange,
}: {
  id: string;
  categoryPath: string[];
  abv: string | number | null | undefined;
  target: PourTarget | null;
  pour: Pour;
  after: AfterPour | null;
  finishing: boolean;
  onChange: (next: Pour) => void;
}) {
  const choices = pourChoices(categoryPath, abv, target);
  const whole = target ? choices.at(-1)?.pouredMl : undefined;
  const open = target?.status === "open";
  const unknown = open && target.remainingMl === null;
  const poured = Number(pour.pouredMl);
  // 병을 비운다고 한 뒤 잔을 다시 고르면 그 말은 거둔다. 직접 적은 남은 양은 그대로 둔다.
  const keptLeft = pour.left === "0" ? "" : pour.left;
  const fractions = unknown
    ? [
        { label: "3/4", ml: Math.round(target.volumeMl * 0.75) },
        { label: "절반", ml: Math.round(target.volumeMl * 0.5) },
        { label: "1/4", ml: Math.round(target.volumeMl * 0.25) },
      ].filter(({ ml }) => poured + ml <= target.volumeMl)
    : [];
  // 여럿이 나눠 마셔 내 잔은 한두 잔이어도 병은 비었을 수 있다.
  const canEmpty = target && target.status !== "finished" && (unknown || pour.pouredMl !== whole);
  const emptied = canEmpty && (
    <Chip
      pressed={pour.left === "0"}
      onClick={() => onChange({ ...pour, left: pour.left === "0" ? "" : "0" })}
    >
      병을 비웠음
    </Chip>
  );

  return (
    <fieldset className="min-w-0 space-y-2">
      <legend className="mb-1.5 text-xs font-medium text-[var(--ink-muted)]">마신 양</legend>
      <div className="flex flex-wrap gap-1.5">
        {choices.map((choice) => {
          const pressed =
            choice.pouredMl === ""
              ? pour.pouredMl === "" && pour.left === "0"
              : choice.pouredMl === pour.pouredMl;
          return (
            <Chip
              key={choice.label}
              pressed={pressed}
              onClick={() => onChange({ pouredMl: choice.pouredMl, left: choice.left || keptLeft })}
            >
              {choice.label}
              {choice.pouredMl && (
                <span className={cn("text-xs", !pressed && "text-[var(--ink-muted)]")}>
                  {formatVolume(Number(choice.pouredMl))}
                </span>
              )}
            </Chip>
          );
        })}
        <span className="flex items-center gap-1.5 text-sm text-[var(--ink-muted)]">
          <Input
            id={`${id}-ml`}
            type="number"
            inputMode="numeric"
            min={1}
            max={100000}
            step={1}
            aria-label="마신 양 (ml)"
            aria-describedby={after ? `${id}-after` : undefined}
            value={pour.pouredMl}
            onChange={(e) =>
              onChange({
                pouredMl: e.target.value,
                // ‘한 병 다’에서 숫자를 고치면 병을 비운다는 말도 함께 거둔다.
                left: !finishing && pour.pouredMl === whole ? keptLeft : pour.left,
              })
            }
            placeholder="직접"
            className="tabular-nums w-20 md:h-9"
          />
          ml
        </span>
        {!unknown && emptied}
      </div>
      {unknown && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-[var(--ink-muted)]">병에 남은 양</span>
          {fractions.map(({ label, ml }) => (
            <Chip
              key={label}
              pressed={pour.left === String(ml)}
              onClick={() =>
                onChange({ ...pour, left: pour.left === String(ml) ? "" : String(ml) })
              }
            >
              {label}
            </Chip>
          ))}
          {emptied}
        </div>
      )}
      {after && (
        <p
          id={`${id}-after`}
          role={after.blocked ? "alert" : undefined}
          className={cn(
            "text-xs",
            after.blocked ? "text-[var(--warn)]" : "text-[var(--ink-muted)]",
          )}
        >
          {after.text}
        </p>
      )}
    </fieldset>
  );
}

function SenseDetails({
  id,
  values,
  update,
  categoryPath,
  draft,
}: Pick<FieldsProps, "id" | "values" | "update" | "categoryPath" | "draft">) {
  const toast = useToast();
  const written =
    SENSES.filter(({ key }) => values[key].trim()).length +
    Object.keys(values.sensory).length +
    values.flavorTags.length;
  const [open, setOpen] = useState(written > 0);
  const revealed = useRevealed(open ? "open" : "");
  const [typed, setTyped] = useState("");
  const taxonomy = useTaxonomy(open);
  const addTags = useAddTags({ values, update });
  const group = categoryAccentOf(categoryPath);
  const suggested = taxonomy?.flavors[group] ?? [];
  const words = [values.nose, values.palate, values.finish, values.note].filter(Boolean).join(" ");
  // 위스키와 증류주에서는 산미를 거의 재지 않는다. 이미 적은 값은 숨기지 않는다.
  const skips = (axis: string) =>
    axis === "acidity" &&
    (group === "whisky" || group === "spirits") &&
    values.sensory[axis] === undefined;

  const suggest = useMutation({
    mutationFn: async (revision: string) => ({
      revision,
      result: await api.aiSuggestFlavors({ note: words, category_path: categoryPath }),
    }),
    onSuccess: ({ result, revision }) => {
      if (!draft.isMounted() || !draft.sameOwner()) return;
      if (draft.revision !== revision || !draft.isCurrent()) {
        toast.push("입력이 바뀌어 이전 추천을 적용하지 않았습니다.", "info");
        return;
      }
      update({
        flavorTags: [...new Set([...values.flavorTags, ...result.flavor_tags])].slice(0, MAX_TAGS),
        sensory: { ...values.sensory, ...result.sensory_profile },
      });
      toast.success(
        `AI(${result.provider})가 향미 태그 ${result.flavor_tags.length}개를 추천했습니다`,
      );
    },
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.detail : "AI 향미 추천에 실패했습니다"),
  });

  function commitTyped() {
    const names = typed
      .split(",")
      .map((tag) => tag.trim().replace(/^#/, ""))
      .filter(Boolean);
    if (names.length) addTags(names);
    setTyped("");
  }

  return (
    <div
      ref={revealed}
      className="scroll-mt-4 scroll-mb-28 rounded-xl border border-[var(--border)]"
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls={`${id}-senses`}
        onClick={() => setOpen(!open)}
        className="flex min-h-11 w-full items-center justify-between gap-2 rounded-xl px-3 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]"
      >
        <span>향·맛·여운 자세히</span>
        <span className="flex items-center gap-1.5 text-xs text-[var(--ink-muted)]">
          {written > 0 && `${written}개 적음`}
          <ChevronDown
            className={cn("h-4 w-4 transition-transform", open && "rotate-180")}
            aria-hidden="true"
          />
        </span>
      </button>
      {open && (
        <div id={`${id}-senses`} className="space-y-4 px-3 pt-1 pb-3">
          {SENSES.map((sense) => (
            <div key={sense.key} className="space-y-2">
              <div>
                <FieldLabel htmlFor={`${id}-${sense.key}`}>{sense.label}</FieldLabel>
                <Input
                  id={`${id}-${sense.key}`}
                  value={values[sense.key]}
                  onChange={(e) => update({ [sense.key]: e.target.value })}
                  placeholder={sense.hint}
                />
              </div>
              {sense.axes.map((key) => {
                const axis = taxonomy?.sensory_axes.find((row) => row.key === key);
                if (!axis || skips(key)) return null;
                return (
                  <SenseScale
                    key={key}
                    label={axis.label ?? key}
                    low={axis.low ?? "1"}
                    high={axis.high ?? "5"}
                    value={values.sensory[key]}
                    onChange={(score) => {
                      const { [key]: _removed, ...rest } = values.sensory;
                      update({ sensory: score === undefined ? rest : { ...rest, [key]: score } });
                    }}
                  />
                );
              })}
            </div>
          ))}
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <FieldLabel htmlFor={`${id}-tag`}>향미 태그</FieldLabel>
              <Button
                size="sm"
                variant="ghost"
                disabled={words.trim().length < 3}
                loading={suggest.isPending}
                onClick={() => suggest.mutate(draft.revision)}
              >
                <Sparkles className="h-3.5 w-3.5" />
                AI 향미 추천
              </Button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <TagChips
                tags={[...new Set([...suggested, ...values.flavorTags])]}
                values={values}
                update={update}
              />
            </div>
            <Input
              id={`${id}-tag`}
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              onBlur={commitTyped}
              onKeyDown={(e: KeyboardEvent) => {
                if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
                e.preventDefault();
                commitTyped();
              }}
              placeholder="목록에 없는 말은 직접 적어 더하기"
            />
          </div>
        </div>
      )}
    </div>
  );
}

/** 양끝에 뜻을 적은 다섯 칸. 고른 칸을 다시 누르면 비운다. */
function SenseScale({
  label,
  low,
  high,
  value,
  onChange,
}: {
  label: string;
  low: string;
  high: string;
  value: number | undefined;
  onChange: (next: number | undefined) => void;
}) {
  return (
    <fieldset className="flex items-center gap-2 border-0 p-0">
      <legend className="float-left w-16 text-xs text-[var(--ink-muted)]">{label}</legend>
      <div className="grid min-w-0 flex-1 grid-cols-5 gap-1">
        {[1, 2, 3, 4, 5].map((score) => {
          const word = score === 1 ? low : score === 5 ? high : "";
          const pressed = value === score;
          return (
            <button
              key={score}
              type="button"
              aria-pressed={pressed}
              aria-label={`${label} ${score}${word ? ` ${word}` : ""}`}
              onClick={() => onChange(pressed ? undefined : score)}
              className={cn(
                "flex min-h-11 items-center justify-center rounded-lg px-0.5 text-center text-[11px] leading-tight break-keep focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--accent)] md:min-h-9",
                pressed
                  ? "bg-[var(--accent)] font-semibold text-[var(--accent-ink)]"
                  : "bg-[var(--surface-raised)] text-[var(--ink-muted)] hover:text-[var(--ink)]",
              )}
            >
              {word || <span className="h-1 w-1 rounded-full bg-current" />}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}
