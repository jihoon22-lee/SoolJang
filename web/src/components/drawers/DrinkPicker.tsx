import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Search } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { ApiError, api, type DrinkableBottleItem, type ProductItem } from "@/api/client";
import { BottleVisual, Button, Input, SelectField, Skeleton } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatCategoryPath, formatVolume, spokenDate } from "@/format";
import type { TastingDraft } from "./tastingForm";

const PAGE_SIZE = 100;
/** 골랐던 병이 사라졌을 때 ‘병 없이’를 고른 것처럼 보이지 않게 하는 빈 자리. */
const MISSING = "missing";
/** 검색하기 전에 묶음마다 먼저 보이는 줄 수. */
const FOLDED = 5;

type Choice = Pick<TastingDraft, "mode" | "bottleId" | "productId" | "newName" | "newCategoryId">;
type Bottle = Pick<
  DrinkableBottleItem,
  | "id"
  | "purchase_id"
  | "label_no"
  | "status"
  | "volume_ml"
  | "remaining_ml"
  | "updated_at"
  | "purchased_on"
  | "vendor_name"
  | "storage_location_name"
>;

/** 고른 술과, 그 술에서 지금 마실 수 있는 병. */
export interface Drink {
  name: string;
  productId: string;
  categoryPath: string[];
  abv: string | null;
  coverId: string | null;
  product: ProductItem | undefined;
  bottles: Bottle[];
  bottle: Bottle | undefined;
  /** 양과 병 상태를 정할 만큼 읽었다. */
  ready: boolean;
  loading: boolean;
  error: unknown;
  retry: () => void;
}

function productBottles(productId: string) {
  return {
    queryKey: ["bottles", "drinkable", "product", productId],
    queryFn: () => api.listDrinkableBottles({ product_id: productId, limit: PAGE_SIZE }),
  };
}

/** 초안에는 고른 병과 제품의 id만 둔다. 이름과 잔량은 늘 지금 값을 읽는다. */
export function useDrink(choice: Choice, newCategoryPath: string[]): Drink {
  const wantsBottle = choice.mode === "bottle" && Boolean(choice.bottleId);
  const siblings = useQuery({
    ...productBottles(choice.productId),
    enabled: Boolean(choice.productId),
  });
  const listed = siblings.data?.find((b) => b.id === choice.bottleId);
  // 제품을 모르고 열었거나 병이 첫 쪽 밖에 있으면 그 병만 따로 읽는다.
  const single = useQuery({
    queryKey: ["bottles", "drinkable", "selected", choice.bottleId],
    queryFn: () => api.listDrinkableBottles({ bottle_id: choice.bottleId, limit: 1 }),
    enabled: wantsBottle && !listed && (!choice.productId || !siblings.isPending),
  });
  const found = listed ?? single.data?.find((b) => b.id === choice.bottleId);
  const productId = choice.productId || found?.product_id || "";
  const others = useQuery({
    ...productBottles(productId),
    enabled: Boolean(productId) && !choice.productId,
  });
  // 그사이 다 마셨거나 상세에서 다 마신 병을 고른 경우에도 시음은 남길 수 있다.
  const ended = useQuery({
    queryKey: ["bottles", "single", choice.bottleId],
    queryFn: () => api.getBottle(choice.bottleId),
    enabled: wantsBottle && !found && single.isSuccess,
  });
  const finished = ended.data?.status === "finished" ? ended.data : undefined;
  const product = useQuery({
    queryKey: ["products", productId],
    queryFn: () => api.getProduct(productId),
    enabled: Boolean(productId),
  });
  const bottle: Bottle | undefined = wantsBottle ? (found ?? finished) : undefined;
  const bottles = (choice.productId ? siblings.data : others.data) ?? [];
  const sources = [siblings, single, others, ended, product];
  const waiting = sources.some((query) => query.isLoading);
  return {
    name: choice.newName || product.data?.name || found?.product_name || "",
    productId,
    categoryPath: choice.newName
      ? newCategoryPath
      : (product.data?.category_path ?? found?.category_path ?? []),
    abv: choice.newName ? null : (product.data?.abv ?? found?.abv ?? null),
    coverId: product.data?.cover_attachment_id ?? found?.cover_attachment_id ?? null,
    product: product.data,
    bottles: bottle && !bottles.some((b) => b.id === bottle.id) ? [bottle, ...bottles] : bottles,
    bottle,
    ready: Boolean(
      choice.newName || (wantsBottle ? found || (finished && product.data) : product.data),
    ),
    loading: waiting,
    error: sources.find((query) => query.isError)?.error,
    retry: () => {
      for (const query of sources) if (query.isError) void query.refetch();
    },
  };
}

function remainingText(bottle: Bottle) {
  return bottle.remaining_ml == null ? "잔량 미기록" : `${formatVolume(bottle.remaining_ml)} 남음`;
}

function joined(parts: (string | null | undefined | false)[]) {
  return parts.filter(Boolean).join(" · ");
}

/** 고른 술. 어느 병에서 마셨는지도 여기서 바꾼다. */
export function ChosenDrink({
  choice,
  drink,
  onBottle,
  onChange,
  children,
}: {
  choice: Choice;
  drink: Drink;
  onBottle: (bottleId: string) => void;
  onChange: () => void;
  children?: ReactNode;
}) {
  const { bottle, bottles } = drink;
  const opened = bottles.filter((b) => b.status === "open");
  // 안 딴 병은 같은 구매끼리 구별할 필요가 없다. 고른 병이 있으면 그 병이 묶음을 대표한다.
  const groups = new Map<string, Bottle[]>();
  for (const row of bottles)
    if (row.status === "unopened") {
      const key = `${row.purchase_id}-${row.volume_ml}`;
      groups.set(key, [...(groups.get(key) ?? []), row]);
    }
  const meta = choice.newName
    ? "술장에 없는 술로 새로 적습니다"
    : joined([
        formatCategoryPath(drink.categoryPath.slice(-1)),
        drink.abv && `${Number(drink.abv)}%`,
      ]);
  return (
    <div className="flex gap-3 rounded-2xl border border-[var(--border)] bg-[var(--surface-raised)]/50 p-3">
      <BottleVisual
        coverId={drink.coverId}
        categoryPath={drink.categoryPath}
        fillRatio={
          bottle?.status === "open" && bottle.remaining_ml != null
            ? bottle.remaining_ml / bottle.volume_ml
            : null
        }
        alt=""
        size="sm"
      />
      <div className="min-w-0 flex-1 space-y-2">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="text-sm font-semibold wrap-anywhere">
              {drink.name || "술 정보를 불러오는 중"}
            </p>
            <p className="mt-0.5 text-xs text-[var(--ink-muted)]">{meta}</p>
          </div>
          <Button size="sm" variant="ghost" onClick={onChange} className="-mt-1 shrink-0">
            바꾸기
          </Button>
        </div>
        {bottles.length > 0 && (
          <SelectField
            aria-label="어느 병"
            value={choice.mode === "bar" ? "" : (bottle?.id ?? MISSING)}
            onChange={(e) => onBottle(e.target.value)}
          >
            {choice.mode === "bottle" && !bottle && (
              <option value={MISSING} disabled>
                병을 골라 주세요
              </option>
            )}
            {bottles
              .filter((b) => b.status === "finished")
              .map((b) => (
                <option key={b.id} value={b.id}>
                  다 마신 병 #{b.label_no}
                </option>
              ))}
            {opened.map((b) => (
              <option key={b.id} value={b.id}>
                {joined([`열린 병 #${b.label_no}`, remainingText(b), b.storage_location_name])}
              </option>
            ))}
            {[...groups.values()].map((rows) => {
              const row = rows.find((b) => b.id === bottle?.id) ?? rows[0];
              return (
                row && (
                  <option key={row.id} value={row.id}>
                    {joined([
                      `새 병 ${formatVolume(row.volume_ml)}`,
                      row.purchased_on && `${spokenDate(row.purchased_on)} 구매`,
                      row.vendor_name,
                      rows.length > 1 && `${rows.length}병`,
                    ])}
                  </option>
                )
              );
            })}
            <option value="">병 없이 (바·식당 등)</option>
          </SelectField>
        )}
        {children}
      </div>
    </div>
  );
}

/** 사진을 보며 고르는 목록. 열린 병은 병마다, 나머지는 술마다 한 줄이다. */
export function DrinkPicker({ onPick }: { onPick: (choice: Choice) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  // 휴대폰에서는 자판이 목록을 가리므로 마우스를 쓰는 화면에서만 바로 적게 한다.
  const [typing] = useState(() => window.matchMedia("(pointer: fine)").matches);
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [expanded, setExpanded] = useState({ open: false, stock: false });
  useEffect(() => {
    const timer = window.setTimeout(() => setQ(search.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [search]);

  const open = useInfiniteQuery({
    queryKey: ["bottles", "drinkable", "picker", q],
    queryFn: ({ pageParam }) =>
      api.listDrinkableBottles({
        status: "open",
        limit: PAGE_SIZE,
        q: q || undefined,
        after_id: pageParam,
      }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => (page.length === PAGE_SIZE ? page.at(-1)?.id : undefined),
  });
  // 자주 쟁여 두는 술이 먼저 오게 보유 병이 많은 순으로 본다. 검색하면 일치도 순이다.
  const products = useInfiniteQuery({
    queryKey: ["products", "tasting-picker", q],
    queryFn: ({ pageParam }) =>
      api.listProducts({
        ...(q ? { q } : { in_stock: true, sort: "in_stock_count", order: "desc" }),
        limit: 30,
        cursor: pageParam,
      }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.next_cursor ?? undefined,
  });
  const found = products.data?.pages.flatMap((page) => page.items) ?? [];
  const openRows = open.data?.pages.flat() ?? [];
  const stocked = found.filter((p) => (p.metrics?.unopened_count ?? 0) > 0);
  const absent = q ? found.filter((p) => !p.metrics?.in_stock_count) : [];
  const exact = found.some((p) => p.name.trim().toLowerCase() === q.toLowerCase());
  // 초성만 적었거나 아직 적는 중인 글자는 술 이름이 아니다.
  const nameable = q !== "" && !/[ㄱ-ㅣ]/.test(q);

  const lookup = useMutation({
    mutationFn: (product: ProductItem) => qc.fetchQuery({ ...productBottles(product.id) }),
  });
  // 찾는 동안 다른 술을 골랐다면 이 목록은 닫혔고, 여기 적은 콜백은 불리지 않는다.
  const pickStocked = (product: ProductItem) =>
    lookup.mutate(product, {
      onSuccess: (bottles) => {
        const next = bottles.find((b) => b.status === "unopened") ?? bottles[0];
        choose(
          next
            ? { mode: "bottle", bottleId: next.id, productId: product.id }
            : { mode: "bar", bottleId: "", productId: product.id },
        );
      },
      onError: (error) =>
        toast.error(error instanceof ApiError ? error.detail : "마실 병을 찾지 못했습니다"),
    });
  const choose = (choice: Omit<Choice, "newName" | "newCategoryId">, newName = "") =>
    onPick({ ...choice, newName, newCategoryId: "" });

  const failed = [open, products].filter((query) => query.isError);
  const loading = open.isPending || products.isPending;
  return (
    // 결과가 줄어도 창 높이가 바뀌지 않아야 적는 동안 찾기 칸이 움직이지 않는다.
    <section className="min-h-[calc(92vh-7.75rem)] space-y-4 md:min-h-0">
      <div>
        <h3 className="mb-1.5 text-sm font-semibold">무엇을 마셨나요?</h3>
        <div className="relative">
          <Search
            className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[var(--ink-muted)]"
            aria-hidden="true"
          />
          <Input
            type="search"
            data-autofocus={typing || undefined}
            aria-label="술 찾기"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") e.preventDefault();
            }}
            placeholder="이름, 초성, 영문명"
            className="pl-9"
          />
        </div>
      </div>
      {failed.length > 0 && (
        <p role="alert" className="flex flex-wrap items-center gap-2 text-sm">
          목록을 불러오지 못했습니다.
          <Button
            size="sm"
            onClick={() => {
              for (const query of failed) void query.refetch();
            }}
          >
            다시 시도
          </Button>
        </p>
      )}
      {loading && !openRows.length && !found.length && (
        <div className="space-y-2" aria-busy="true">
          <Skeleton className="h-16" />
          <Skeleton className="h-16" />
          <Skeleton className="h-16" />
        </div>
      )}
      <Section
        title="열린 병"
        rows={openRows}
        folded={!q && !expanded.open}
        more={open.hasNextPage}
        loading={open.isFetchingNextPage}
        onMore={() =>
          q || expanded.open ? void open.fetchNextPage() : setExpanded({ ...expanded, open: true })
        }
      >
        {(bottle) => (
          <PickRow
            key={bottle.id}
            name={bottle.product_name}
            meta={joined([
              remainingText(bottle),
              bottle.opened_on && `${spokenDate(bottle.opened_on)} 개봉`,
              bottle.storage_location_name,
            ])}
            coverId={bottle.cover_attachment_id}
            categoryPath={bottle.category_path}
            fillRatio={bottle.remaining_ml != null ? bottle.remaining_ml / bottle.volume_ml : null}
            onClick={() =>
              choose({ mode: "bottle", bottleId: bottle.id, productId: bottle.product_id })
            }
          />
        )}
      </Section>
      <Section
        title="안 딴 술"
        rows={stocked}
        folded={!q && !expanded.stock}
        more={products.hasNextPage}
        loading={products.isFetchingNextPage}
        onMore={() =>
          q || expanded.stock
            ? void products.fetchNextPage()
            : setExpanded({ ...expanded, stock: true })
        }
      >
        {(product) => (
          <PickRow
            key={product.id}
            name={product.name}
            meta={joined([
              `안 딴 병 ${product.metrics?.unopened_count}`,
              formatCategoryPath(product.category_path?.slice(-1)),
              product.vintage ? String(product.vintage) : null,
            ])}
            coverId={product.cover_attachment_id}
            categoryPath={product.category_path}
            busy={lookup.isPending && lookup.variables?.id === product.id}
            disabled={lookup.isPending}
            onClick={() => pickStocked(product)}
          />
        )}
      </Section>
      <Section title="지금 없는 술" rows={absent} folded={false}>
        {(product) => (
          <PickRow
            key={product.id}
            name={product.name}
            meta={joined([
              "병 없이 기록",
              formatCategoryPath(product.category_path?.slice(-1)),
              product.vintage ? String(product.vintage) : null,
            ])}
            coverId={product.cover_attachment_id}
            categoryPath={product.category_path}
            onClick={() => choose({ mode: "bar", bottleId: "", productId: product.id })}
          />
        )}
      </Section>
      {nameable && !loading && !exact && (
        <Button
          className="w-full justify-start"
          onClick={() => choose({ mode: "bar", bottleId: "", productId: "" }, q)}
        >
          <Plus className="h-4 w-4 shrink-0" />
          <span className="truncate">‘{q}’ 새 술로 적기</span>
        </Button>
      )}
      {q && !nameable && !loading && !failed.length && !openRows.length && !found.length && (
        <p className="text-sm text-[var(--ink-muted)]">
          찾는 술이 없습니다. 이름을 끝까지 적으면 새 술로 적을 수 있습니다.
        </p>
      )}
      {!q && !loading && !failed.length && !openRows.length && !stocked.length && (
        <p className="text-sm text-[var(--ink-muted)]">
          보유한 병이 없습니다. 바나 식당에서 마신 술은 이름으로 찾거나 새로 적을 수 있습니다.
        </p>
      )}
    </section>
  );
}

function Section<T>({
  title,
  rows,
  folded,
  more = false,
  loading = false,
  onMore,
  children,
}: {
  title: string;
  rows: T[];
  folded: boolean;
  more?: boolean;
  loading?: boolean;
  onMore?: () => void;
  children: (row: T) => ReactNode;
}) {
  if (!rows.length) return null;
  const shown = folded ? rows.slice(0, FOLDED) : rows;
  const hidden = rows.length - shown.length;
  return (
    <div>
      <h4 className="mb-1.5 text-xs font-medium text-[var(--ink-muted)]">{title}</h4>
      <ul
        aria-label={title}
        className="divide-y divide-[var(--border)] overflow-hidden rounded-2xl border border-[var(--border)]"
      >
        {shown.map((row) => children(row))}
      </ul>
      {(hidden > 0 || more) && (
        <Button size="sm" variant="ghost" loading={loading} onClick={onMore} className="mt-1">
          {hidden > 0 && !more ? `${title} ${hidden} 더 보기` : `${title} 더 보기`}
        </Button>
      )}
    </div>
  );
}

function PickRow({
  name,
  meta,
  coverId,
  categoryPath,
  fillRatio = null,
  busy = false,
  disabled = false,
  onClick,
}: {
  name: string;
  meta: string;
  coverId: string | null | undefined;
  categoryPath: string[] | undefined;
  fillRatio?: number | null;
  busy?: boolean;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <li>
      <button
        type="button"
        disabled={disabled}
        aria-busy={busy}
        onClick={onClick}
        className="flex w-full items-center gap-3 px-3 py-2 text-left transition-colors hover:bg-[var(--surface-raised)] focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-[var(--accent)] disabled:opacity-60"
      >
        <BottleVisual
          coverId={coverId}
          categoryPath={categoryPath}
          fillRatio={fillRatio}
          alt=""
          size="sm"
        />
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold wrap-anywhere">{name}</span>
          <span className="tabular-nums mt-0.5 block truncate text-xs text-[var(--ink-muted)]">
            {meta}
          </span>
        </span>
      </button>
    </li>
  );
}
