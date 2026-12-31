import { useState } from "react";
import { Link } from "react-router";
import type { Schemas, Story } from "@/api/client";
import { Columns } from "@/components/Columns";
import { BottleVisual, Card } from "@/components/ui/primitives";
import { formatMoney, formatPoints } from "@/format";
import { Fold, MoreButton, NotYet, PickRow, Points, Section } from "./parts";

/** 내 취향을 문장으로 먼저 말하고, 종류·맛·값의 근거를 그 아래에 둔다. */
export function Taste({ story }: { story: Story }) {
  const { types, words, prices, rated_count: rated } = story;
  return (
    <Section title="내 취향">
      {story.taste.length > 0 ? (
        <p className="font-display max-w-3xl text-[1.375rem] leading-[1.75] break-keep sm:text-[1.75rem] sm:leading-[1.65]">
          {/* "피트·훈연" 같은 이름은 가운뎃점에서 줄을 나누지 않는다. */}
          {story.taste.join(" ").replaceAll("·", "\u2060·\u2060")}
        </p>
      ) : (
        <NotYet>
          {types.length === 0
            ? "같은 종류의 술 다섯 가지에 점수를 남기면, 어떤 종류와 맛에 후했는지 여기에 적습니다."
            : "아직 견줄 다른 종류가 없습니다. 다른 종류의 술 다섯 가지에도 점수를 남기면, 어디에 후했는지 여기에 적습니다."}{" "}
          메모에 맛을 적어 두면 맛도 함께 견줍니다.
        </NotYet>
      )}
      {rated > 0 && (
        <p className="tabular-nums text-xs break-keep text-[var(--ink-muted)]">
          점수를 남긴 술 {rated}종 · 술마다 준 점수의 평균 {formatPoints(story.mean)} · 8점 이상{" "}
          {story.liked_count}종
        </p>
      )}
      <div className="grid items-start gap-4 lg:grid-cols-[3fr_2fr]">
        {types.length > 0 && <Types types={types} />}
        <div className="grid min-w-0 gap-4">
          {words.length > 0 && <Words words={words} />}
          {prices.length > 0 && <Prices prices={prices} />}
        </div>
      </div>
    </Section>
  );
}

const CHART_WIDTH = "w-20 shrink-0 min-[360px]:w-28";
const MEAN_WIDTH = "w-10 shrink-0 text-right";

function Types({ types }: { types: Schemas["StoryTypeOut"][] }) {
  const [open, setOpen] = useState(false);
  // 문장에 나온 종류만 먼저 보이고, 점수가 갈리지 않은 종류는 눌러서 편다.
  const clear = types.filter((type) => type.stance !== "even");
  const brief = clear.length > 0 ? clear : types.slice(0, 6);
  return (
    <Card className="min-w-0 p-4">
      <div className="flex items-end gap-3 text-[11px] text-[var(--ink-muted)]">
        <h3 className="font-display min-w-0 flex-1 text-base font-bold text-[var(--ink)]">
          종류마다 준 점수
        </h3>
        <span className={`flex justify-between ${CHART_WIDTH}`}>
          <span>0점</span>
          <span>10점</span>
        </span>
        <span className={MEAN_WIDTH}>평균</span>
        <span className="w-4 shrink-0" />
      </div>
      <ul className="mt-1 divide-y divide-[var(--border)]">
        {(open ? types : brief).map((type) => (
          <li key={type.path.join("/")}>
            <TypeRow type={type} />
          </li>
        ))}
      </ul>
      <MoreButton
        open={open}
        rest={types.length - brief.length}
        unit="종류"
        onToggle={() => setOpen(!open)}
      />
    </Card>
  );
}

function TypeRow({ type }: { type: Schemas["StoryTypeOut"] }) {
  // 점수와 술의 수가 다른 줄로 갈리지 않게 붙여 둔다.
  const given = type.scores.flatMap((count, score) =>
    count > 0 ? [`${score}점\u00a0${count}종`] : [],
  );
  return (
    <Fold
      summary={
        <>
          <span className="min-w-0 flex-1">
            <span className="block font-semibold break-keep wrap-anywhere">{type.name}</span>
            <span className="tabular-nums block text-xs text-[var(--ink-muted)]">
              {type.count}종
            </span>
          </span>
          <span className="flex shrink-0 gap-1 max-sm:hidden">
            {type.favorites.map((drink) => (
              <BottleVisual
                key={drink.id}
                coverId={drink.cover_id}
                categoryPath={drink.path}
                alt=""
                size="sm"
                className="h-10 w-10 rounded-lg"
              />
            ))}
          </span>
          <span className={CHART_WIDTH}>
            <Columns
              className="h-8"
              items={type.scores.map((count, score) => ({
                key: `${score}`,
                value: count,
                tip: `${score}점 ${count}종`,
              }))}
            />
          </span>
          <span className={`tabular-nums text-base font-bold ${MEAN_WIDTH}`}>
            <span className="sr-only">평균 </span>
            {Number(type.mean)}
          </span>
        </>
      }
    >
      <div className="space-y-2 pb-3">
        <p className="tabular-nums text-xs leading-relaxed break-keep text-[var(--ink-muted)]">
          {given.reverse().join(" · ")}
        </p>
        {type.words.length > 0 && (
          <p className="text-xs">다른 종류보다 자주 적은 맛은 {type.words.join(", ")}입니다.</p>
        )}
        <ul aria-label={`${type.name} 가운데 점수가 높은 술`} className="-mx-3">
          {type.favorites.map((drink) => (
            <PickRow key={drink.id} drink={drink} trailing={<Points value={drink.rating} />} />
          ))}
        </ul>
        {type.category_id && (
          <Link
            to={`/cellar?category_id=${type.category_id}&sort=personal_rating&order=desc`}
            className="inline-flex min-h-11 items-center text-xs font-medium underline underline-offset-4 hover:text-[var(--accent)]"
          >
            {type.name} 모두 보기
          </Link>
        )}
      </div>
    </Fold>
  );
}

function Words({ words }: { words: Schemas["StoryWordOut"][] }) {
  const gaps = words.map((word) => Number(word.gap));
  const low = Math.min(0, ...gaps);
  const span = Math.max(0, ...gaps) - low;
  const at = (value: number) => ((value - low) / span) * 100;
  return (
    <Card className="min-w-0 p-4">
      <h3 className="font-display text-base font-bold">점수가 갈린 맛</h3>
      <p className="mt-0.5 text-xs break-keep text-[var(--ink-muted)]">
        그 맛을 적은 술을 같은 종류의 다른 술과 견준 평균 차이
      </p>
      <ul className="mt-1 divide-y divide-[var(--border)]">
        {words.map((word) => {
          const gap = Number(word.gap);
          return (
            <li key={word.word}>
              <Fold
                summary={
                  <>
                    <span className="min-w-0 flex-1">
                      <span className="block font-semibold break-keep wrap-anywhere">
                        {word.word}
                      </span>
                      <span className="tabular-nums block text-xs text-[var(--ink-muted)]">
                        {word.count}종
                      </span>
                    </span>
                    <span
                      aria-hidden="true"
                      className="relative block h-6 w-16 shrink-0 min-[360px]:w-24"
                    >
                      <span
                        className="absolute inset-y-0 w-px bg-[var(--border-strong)]"
                        style={{ left: `${at(0)}%` }}
                      />
                      <span
                        className={
                          gap < 0
                            ? "absolute top-2 h-2 rounded-l bg-[var(--ink-muted)]"
                            : "absolute top-2 h-2 rounded-r bg-[var(--data)]"
                        }
                        style={{
                          left: `${at(Math.min(0, gap))}%`,
                          width: `${(Math.abs(gap) / span) * 100}%`,
                        }}
                      />
                    </span>
                    <span className="tabular-nums w-14 shrink-0 text-right font-bold">
                      {gap < 0 ? "−" : "+"}
                      {formatPoints(Math.abs(gap))}
                    </span>
                  </>
                }
              >
                <ul aria-label={`적은 맛이 ${word.word}인 술`} className="-mx-3 pb-2">
                  {word.picks.map((pick) => (
                    <PickRow
                      key={pick.drink.id}
                      drink={pick.drink}
                      meta={pick.reason && <q className="text-[var(--ink)]">{pick.reason}</q>}
                      trailing={<Points value={pick.drink.rating} />}
                    />
                  ))}
                </ul>
              </Fold>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

function Prices({ prices }: { prices: Schemas["StoryPriceOut"][] }) {
  return (
    <Card className="min-w-0 space-y-4 p-4">
      <div>
        <h3 className="font-display text-base font-bold">값과 점수</h3>
        <p className="mt-0.5 text-xs text-[var(--ink-muted)]">100ml 값으로 나눈 평균 점수</p>
      </div>
      {prices.map((price) => (
        <table key={price.path.join("/")} className="tabular-nums w-full text-xs">
          <caption className="pb-1 text-left text-sm break-keep">{price.sentence}</caption>
          <thead className="sr-only">
            <tr>
              <th scope="col">100ml 값</th>
              <th scope="col">평균 점수</th>
              <th scope="col">술</th>
            </tr>
          </thead>
          <tbody>
            {price.steps.map((step) => (
              <tr key={step.low ?? "first"}>
                <th scope="row" className="w-32 py-1.5 pr-3 text-left font-normal">
                  {stepName(step)}
                </th>
                <td className="py-1.5">
                  <span className="flex items-center gap-2">
                    <span
                      aria-hidden="true"
                      className="h-2 min-w-0 flex-1 rounded-r bg-[var(--surface-raised)]"
                    >
                      <span
                        className="block h-full rounded-r bg-[var(--data)]"
                        style={{ width: `${Number(step.mean) * 10}%` }}
                      />
                    </span>
                    <span className="w-10 text-right font-bold">{formatPoints(step.mean)}</span>
                  </span>
                </td>
                <td className="w-12 py-1.5 text-right text-[var(--ink-muted)]">{step.count}종</td>
              </tr>
            ))}
          </tbody>
        </table>
      ))}
    </Card>
  );
}

function stepName({ low, high }: Schemas["StoryPriceStepOut"]): string {
  if (low === null) return `${formatMoney(high)}까지`;
  return high === null ? `${formatMoney(low)} 넘게` : `${formatMoney(high)}까지`;
}
