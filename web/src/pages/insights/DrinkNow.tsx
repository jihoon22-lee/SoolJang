import type { Story } from "@/api/client";
import type { PourBottle } from "@/components/drawers/tastingForm";
import { PourButton } from "@/components/PourButton";
import { formatPoints } from "@/format";
import { NotYet, PickList, Section } from "./parts";

/** 가진 병에서 고른 술. 고른 까닭마다 묶고, 그 자리에서 한 잔 기록한다. */
export function DrinkNow({ story, onPourBottle }: { story: Story; onPourBottle: PourBottle }) {
  return (
    <Section title="지금 마시면 좋은 술">
      {story.now.length === 0 ? (
        <NotYet>
          지금 권할 병이 없습니다. 병을 열어 두거나 두 병 넘게 가진 술에 점수를 남기면 여기에서 골라
          줍니다.
        </NotYet>
      ) : (
        <div className="grid items-start gap-x-4 gap-y-6 lg:grid-cols-2">
          {story.now.map((group) => (
            <div key={group.key} className="min-w-0 space-y-2">
              <div>
                <h3 className="text-sm font-semibold">
                  {group.title}{" "}
                  <span className="tabular-nums font-normal text-[var(--ink-muted)]">
                    {group.picks.total}종
                  </span>
                </h3>
                {group.note && (
                  <p className="tabular-nums text-xs break-keep text-[var(--ink-muted)]">
                    {group.note}
                  </p>
                )}
              </div>
              <PickList
                label={group.title}
                picks={group.picks}
                first={3}
                meta={({ drink, reason }) => (
                  <>
                    {drink.rating !== null && (
                      <>
                        <strong className="text-[var(--ink)]">{formatPoints(drink.rating)}</strong>
                        {" · "}
                      </>
                    )}
                    {reason}
                  </>
                )}
                trailing={({ drink, bottle_id: bottleId }) =>
                  bottleId && (
                    <PourButton onClick={() => onPourBottle(bottleId, { productId: drink.id })} />
                  )
                }
              />
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}
