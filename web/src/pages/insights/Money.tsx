import { Link } from "react-router";
import type { Schemas, Story } from "@/api/client";
import { Fold } from "@/components/ui/Fold";
import { Card } from "@/components/ui/primitives";
import { formatMoney, formatPercent } from "@/format";
import { NotYet, PickList, Points, Section } from "./parts";

const rating = ({ drink }: Schemas["StoryPickOut"]) => <Points value={drink.rating} />;

/** 비슷한 값의 술과 견줘 점수가 높았던 술. 못 미친 술은 눌러서 편다. */
export function Worth({ story }: { story: Story }) {
  const { compared_count: compared, worth, unworth } = story;
  return (
    <Section
      title="돈값을 한 술"
      basis={
        compared > 0 &&
        `값이 비슷한 같은 주종의 술과 견줄 수 있었던 ${compared}종 가운데 ${worth.total}종`
      }
    >
      {worth.total > 0 ? (
        <PickList label="돈값을 한 술" picks={worth} trailing={rating} />
      ) : (
        <NotYet>
          {compared > 0
            ? "값이 비슷한 술보다 점수가 뚜렷하게 높은 술은 아직 없습니다."
            : "산 값을 적은 술에 점수를 남기면, 값이 비슷한 같은 주종의 술과 견줘 골라 줍니다."}
        </NotYet>
      )}
      {unworth.total > 0 && (
        <Fold summary={<span>값에 못 미친 술 {unworth.total}종</span>} className="inline-flex">
          <PickList label="값에 못 미친 술" picks={unworth} trailing={rating} />
        </Fold>
      )}
    </Section>
  );
}

/** 다시 살 만한 술과, 같은 돈으로 고를 때 견줄 것. */
export function NextBuys({ story }: { story: Story }) {
  const { rebuy, same_money: sameMoney } = story;
  return (
    <Section
      title="다음에 살 술"
      basis={rebuy.total > 0 && `8점 이상을 주고 다 마셔서 지금은 없는 술 ${rebuy.total}종`}
    >
      {rebuy.total > 0 ? (
        <PickList label="다시 살 만한 술" picks={rebuy} trailing={rating} />
      ) : (
        <NotYet>8점 이상을 주고 다 마신 술이 생기면 다시 살 만한 술로 모아 둡니다.</NotYet>
      )}
      {sameMoney.length > 0 && (
        <Card className="p-4">
          <h3 className="font-display text-base font-bold">같은 돈이면</h3>
          <ul className="mt-2 space-y-2 text-sm leading-relaxed">
            {sameMoney.map((sentence) => (
              <li key={sentence}>{sentence}</li>
            ))}
          </ul>
        </Card>
      )}
    </Section>
  );
}

/** 주종마다 산 값 가운데 아직 술로 남아 있는 몫. */
export function Spending({ story }: { story: Story }) {
  const { spending, spending_note: note } = story;
  const most = Math.max(...spending.map((row) => Number(row.paid)));
  return (
    <Section title="쓴 돈과 남은 술" basis={note}>
      {spending.length === 0 ? (
        <NotYet>산 값을 적으면 주종마다 얼마를 썼고 얼마가 술로 남아 있는지 보여 줍니다.</NotYet>
      ) : (
        <Card className="p-4">
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-[var(--ink-muted)]">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-[var(--data)]" />
              남은 병의 산 값
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-[var(--data)]/35" />
              마셨거나 보낸 병
            </span>
          </p>
          <ul className="mt-3 space-y-4">
            {spending.map((row) => {
              const share = Number(row.left_share);
              return (
                // 묶은 "기타"와 이름이 "기타"인 주종은 다른 줄이다.
                <li key={row.category_id ?? row.name} className="space-y-1.5">
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="text-sm font-semibold">
                      {row.category_id ? (
                        <Link
                          to={`/cellar?category_id=${row.category_id}&in_stock=true`}
                          className="-my-3.5 inline-flex min-h-11 items-center hover:text-[var(--accent)]"
                        >
                          {row.name}
                        </Link>
                      ) : (
                        row.name
                      )}
                    </span>
                    <span className="tabular-nums text-right text-xs text-[var(--ink-muted)]">
                      {formatMoney(row.paid)} 가운데{" "}
                      <span className="whitespace-nowrap text-[var(--ink)]">
                        {formatMoney(row.left)} 남음 ({formatPercent(share)})
                      </span>
                    </span>
                  </div>
                  <div
                    aria-hidden="true"
                    className="flex h-2 gap-0.5 overflow-hidden rounded-r"
                    style={{ width: `${(Number(row.paid) / most) * 100}%` }}
                  >
                    {share > 0 && <span className="bg-[var(--data)]" style={{ flexGrow: share }} />}
                    {share < 1 && (
                      <span className="bg-[var(--data)]/35" style={{ flexGrow: 1 - share }} />
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </Card>
      )}
    </Section>
  );
}
