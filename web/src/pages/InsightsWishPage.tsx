import * as Tabs from "@radix-ui/react-tabs";
import { useQuery } from "@tanstack/react-query";
import { Wine } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, type Story } from "@/api/client";
import type { PourBottle } from "@/components/drawers/tastingForm";
import { Fold } from "@/components/ui/Fold";
import { EmptyState, Skeleton } from "@/components/ui/primitives";
import { DrinkNow } from "./insights/DrinkNow";
import { NextBuys, Spending, Worth } from "./insights/Money";
import { Period, type PeriodKey } from "./insights/Period";
import { Loaded } from "./insights/parts";
import { Rankings } from "./insights/Rankings";
import { Taste } from "./insights/Taste";
import { WishlistSection } from "./WishlistSection";

const TAB_CLASS =
  "min-h-11 border-b-2 border-transparent px-4 py-2.5 text-sm font-medium text-[var(--ink-muted)] data-[state=active]:border-[var(--accent)] data-[state=active]:text-[var(--accent)]";

export function InsightsWishPage({ onPourBottle }: { onPourBottle: PourBottle }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = searchParams.get("tab") === "wishlist" ? "wishlist" : "insights";
  // 위시리스트를 보고 와도 고른 기간을 그대로 둔다.
  const [period, setPeriod] = useState<PeriodKey>("all");

  return (
    <div className="space-y-6">
      <h1 className="font-display text-2xl font-bold">인사이트 & 위시리스트</h1>
      <Tabs.Root
        value={tab}
        onValueChange={(value) => {
          const next = new URLSearchParams(searchParams);
          if (value === "wishlist") next.set("tab", value);
          else next.delete("tab");
          setSearchParams(next, { replace: true });
        }}
        className="space-y-6"
      >
        <Tabs.List className="flex gap-1 border-b border-[var(--border)]">
          <Tabs.Trigger value="insights" className={TAB_CLASS}>
            인사이트 · 취향
          </Tabs.Trigger>
          <Tabs.Trigger value="wishlist" className={TAB_CLASS}>
            위시리스트
          </Tabs.Trigger>
        </Tabs.List>

        <Tabs.Content value="insights" className="space-y-12">
          <StoryPart onPourBottle={onPourBottle} />
          <Period period={period} onChange={setPeriod} />
          <Fold summary={<h2 className="text-xl font-bold">순위</h2>} className="inline-flex">
            <Rankings />
          </Fold>
        </Tabs.Content>

        <Tabs.Content value="wishlist">
          <WishlistSection />
        </Tabs.Content>
      </Tabs.Root>
    </div>
  );
}

function StoryPart({ onPourBottle }: { onPourBottle: PourBottle }) {
  const query = useQuery({ queryKey: ["stats", "story"], queryFn: () => api.statsStory() });
  return (
    <Loaded
      query={query}
      what="취향과 술 이야기를"
      waiting={
        <div className="space-y-4" aria-busy="true">
          <Skeleton className="h-32 max-w-3xl" />
          <Skeleton className="h-72" />
        </div>
      }
    >
      {(story) => <Told story={story} onPourBottle={onPourBottle} />}
    </Loaded>
  );
}

function Told({ story, onPourBottle }: { story: Story; onPourBottle: PourBottle }) {
  if (story.rated_count + story.now.length + story.spending.length === 0)
    return (
      <EmptyState
        icon={<Wine className="h-8 w-8" />}
        title="아직 들려줄 이야기가 없습니다"
        description="산 술을 등록하고 점수를 남기면 내 취향과 돈값을 한 술, 지금 마시면 좋은 술을 여기에서 골라 줍니다."
        action={
          <Link
            to="/cellar"
            className="inline-flex min-h-11 items-center text-sm underline underline-offset-4"
          >
            내 셀러로 가기
          </Link>
        }
      />
    );
  return (
    <>
      <Taste story={story} />
      <div className="grid items-start gap-x-4 gap-y-12 lg:grid-cols-2">
        <Worth story={story} />
        <NextBuys story={story} />
      </div>
      <DrinkNow story={story} onPourBottle={onPourBottle} />
      <Spending story={story} />
    </>
  );
}
