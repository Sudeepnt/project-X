/** One record opened by its address: a review, a sudden rise in complaints, a story, a talk, an episode or an event. */
import { useEffect } from "react";
import { Loaded, Section } from "@/components/kit";
import { EmptyState, platformLabel, Skeleton } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { gpath, useApi } from "@/lib/queries";
import { AnswerBox } from "./answer";
import { EpisodePage } from "./episode";
import { EventPage } from "./event";
import { ownRecord, tabPath } from "./links";
import { Back, Go, Out, Pill, RecordHead, Stars, useGo } from "./parts";
import { SpikePage } from "./spikes";
import { StoryPage } from "./story";
import { TalkPage } from "./talks";
import type { Review } from "./types";
import { answerWord } from "./words";

function Waiting() {
  return (
    <div className="space-y-3" aria-busy>
      <Skeleton className="h-16" />
      <Skeleton className="h-32" />
    </div>
  );
}

function Moved({ to }: { to: string }) {
  const go = useGo();
  // biome-ignore lint/correctness/useExhaustiveDependencies: go once, to where it lives
  useEffect(() => go(to), [to]);
  return <Waiting />;
}

export function RecordPage({ bid, id }: { bid: string; id: string }) {
  const found = useApi<{ kind: string; id: string }>(gpath(bid, `/reputation/find/${encodeURIComponent(id)}`));
  if (found.error instanceof ApiError && found.error.status < 500)
    return (
      <EmptyState
        title="This isn't here"
        body="It may have been removed, or the link is incomplete."
        action={
          <p className="text-[14px]">
            <Go to={tabPath(bid, "reviews")}>See what people say</Go>
          </p>
        }
      />
    );
  return (
    <Loaded query={found} rows={3}>
      {(f) => {
        if (f.kind === "review") return <ReviewPage bid={bid} id={f.id} />;
        if (f.kind === "crisis") return <SpikePage bid={bid} id={f.id} />;
        if (f.kind === "talk") return <TalkPage bid={bid} id={f.id} />;
        if (f.kind === "episode") return <EpisodePage bid={bid} id={f.id} />;
        if (f.kind === "marketing_event") return <EventPage bid={bid} id={f.id} />;
        if (f.kind === "story")
          return f.id === id ? <StoryPage bid={bid} id={f.id} /> : <Moved to={ownRecord(bid, f.id)} />;
        return <Moved to={tabPath(bid, "press")} />;
      }}
    </Loaded>
  );
}

function ReviewPage({ bid, id }: { bid: string; id: string }) {
  const one = useApi<Review>(gpath(bid, `/reviews/${id}`));
  return (
    <div className="max-w-3xl">
      <Back bid={bid} tab="reviews">
        What people say
      </Back>
      <Loaded query={one}>
        {(r) => (
          <>
            <RecordHead
              title={r.author ? `${r.author}'s review` : "A review"}
              under={
                <>
                  <Stars n={r.rating} />
                  <span>{platformLabel(r.platform)}</span>
                  <span>{formatDate(r.reviewed_at)}</span>
                  <Pill word={answerWord(r.answer)} />
                </>
              }
            />
            <Section title="What they said" action={r.url ? <Out href={r.url}>Open the review</Out> : null}>
              <p className="text-[16px] leading-relaxed break-words whitespace-pre-wrap">
                {r.text || "They left no words, only stars."}
              </p>
            </Section>
            <Section title="Your answer" subtitle="Nothing is posted until you say yes.">
              <div className="-mt-3">
                <AnswerBox bid={bid} r={r} />
              </div>
            </Section>
          </>
        )}
      </Loaded>
    </div>
  );
}
