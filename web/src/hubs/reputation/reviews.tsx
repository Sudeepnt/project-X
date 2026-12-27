/** The first tab: how people feel about the business, and what to do about it now. */
import { MessageSquarePlus, Plus, Send } from "lucide-react";
import { useState } from "react";
import { DataTable, LoadedList, Section, Stat, Stats } from "@/components/kit";
import { Button, EmptyState, platformLabel, Segmented } from "@/components/ui";
import { formatDate, formatNumber } from "@/lib/format";
import { gpath, useApi, useList } from "@/lib/queries";
import { AnswerBox } from "./answer";
import { CardSheet } from "./card";
import { useSettings } from "./data";
import { inboxPath, ownRecord } from "./links";
import { Go, Out, Pill, Stars, useGo } from "./parts";
import { AddReview, AskForReview, ReviewPage } from "./review-forms";
import { SpikeNow, Spikes } from "./spikes";
import type { Asked, Review, ReviewNumbers, Spike } from "./types";
import { answerWord, cardWord } from "./words";

type Shown = "all" | "unhappy";

function Top({ n }: { n: ReviewNumbers }) {
  const none = !n.count;
  return (
    <Stats>
      <Stat
        label="Your stars"
        value={n.average == null ? "None yet" : `${n.average.toFixed(1)} of 5`}
        tone={n.average == null ? undefined : n.average >= 4 ? "good" : n.average < 3 ? "critical" : "warning"}
        hint={`Average of the last ${formatNumber(n.days)} days`}
      />
      <Stat
        label="Reviews"
        value={formatNumber(n.count)}
        hint={none ? "None in this time" : `In the last ${formatNumber(n.days)} days`}
      />
      <Stat
        label="Unhappy"
        value={formatNumber(n.unhappy)}
        tone={n.unhappy ? "warning" : undefined}
        hint={n.unhappy ? "One or two stars" : "Nobody gave one or two stars"}
      />
      <Stat
        label="Waiting for you"
        value={formatNumber(n.need_you)}
        tone={n.need_you ? "warning" : undefined}
        hint={n.need_you ? "Answers to say yes to or paste" : "Every answer is dealt with"}
      />
    </Stats>
  );
}

/** One review with its answer, ready to be approved where it stands. */
function ToDo({ bid, r }: { bid: string; r: Review }) {
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted-foreground">
        <Stars n={r.rating} />
        <span className="font-medium text-foreground">{r.author || "Someone"}</span>
        <span>{platformLabel(r.platform)}</span>
        <span>{formatDate(r.reviewed_at)}</span>
        <Go to={ownRecord(bid, r.id)}>Open</Go>
      </div>
      <p className="mt-1.5 text-sm break-words">{r.text || "They left no words, only stars."}</p>
      <AnswerBox bid={bid} r={r} />
    </li>
  );
}

export function ReviewsTab({ bid }: { bid: string }) {
  const go = useGo();
  const [shown, setShown] = useState<Shown>("all");
  const [adding, setAdding] = useState(false);
  const [asking, setAsking] = useState(false);
  const [linking, setLinking] = useState(false);
  const [card, setCard] = useState<string | null>(null);
  const need = useList<Review>(gpath(bid, "/reviews?show=need_you&limit=3"));
  const all = useList<Review>(gpath(bid, `/reviews?show=${shown}&limit=20`));
  const asks = useList<Asked>(gpath(bid, "/reviews/asks?limit=4"));
  const spikes = useApi<{ items: Spike[] }>(gpath(bid, "/crises"), { refetchInterval: 60_000 });
  const settings = useSettings(bid);
  const numbers = need.first?.numbers as ReviewNumbers | undefined;
  const link = settings.data?.review_link;
  const ask = () => (link ? setAsking(true) : setLinking(true));
  const open = spikes.data?.items.find((s) => s.status === "open");

  return (
    <>
      {open ? <SpikeNow bid={bid} spike={open} /> : null}
      {numbers ? <Top n={numbers} /> : null}

      <Section
        title="What to do now"
        subtitle="We draft an answer to every review. Nothing is posted until you say yes."
        action={
          <Button
            variant="primary"
            size="sm"
            icon={<Plus className="size-4" aria-hidden />}
            onClick={() => setAdding(true)}
          >
            Add a review
          </Button>
        }
        flush
      >
        <LoadedList list={need} rows={2}>
          {(rows) =>
            rows.length ? (
              <>
                <ul className="divide-y divide-border border-t border-border">
                  {rows.map((r) => (
                    <ToDo key={r.id} bid={bid} r={r} />
                  ))}
                </ul>
                {need.hasMore ? (
                  <div className="border-t border-border px-5 py-3 text-center">
                    <Button variant="ghost" size="sm" loading={need.loadingMore} onClick={() => need.more()}>
                      Show more
                    </Button>
                  </div>
                ) : null}
              </>
            ) : numbers?.all ? (
              <EmptyState
                title="No review needs you"
                body="A good moment to ask a happy customer to write one."
                action={<Button onClick={ask}>Ask a customer</Button>}
              />
            ) : (
              <EmptyState
                title="No reviews yet"
                body="Add the reviews people wrote about you on other sites. We draft an answer to each one for you to approve."
                action={<Button onClick={() => setAdding(true)}>Add a review</Button>}
              />
            )
          }
        </LoadedList>
      </Section>

      {numbers?.all ? (
        <Section
          title="Everything people said"
          action={
            <Segmented<Shown>
              size="sm"
              value={shown}
              onChange={setShown}
              options={[
                { value: "all", label: "All" },
                { value: "unhappy", label: "Unhappy" },
              ]}
            />
          }
          flush
        >
          <LoadedList list={all}>
            {(rows) => (
              <DataTable
                label="Reviews"
                rows={rows}
                rowKey={(r) => r.id}
                onRowClick={(r) => go(ownRecord(bid, r.id))}
                hasMore={all.hasMore}
                onMore={all.more}
                loadingMore={all.loadingMore}
                empty={<EmptyState title="Nobody is unhappy" body="Reviews with one or two stars show here." />}
                columns={[
                  {
                    header: "What they said",
                    cell: (r) => (
                      <span className="line-clamp-2 max-w-xl break-words">{r.text || "Only stars, no words"}</span>
                    ),
                  },
                  { header: "Stars", cell: (r) => <Stars n={r.rating} /> },
                  { header: "Who", cell: (r) => r.author || "Not named" },
                  { header: "Where", cell: (r) => platformLabel(r.platform) },
                  {
                    header: "When",
                    cell: (r) => <span className="whitespace-nowrap">{formatDate(r.reviewed_at)}</span>,
                  },
                  { header: "Your answer", cell: (r) => <Pill word={answerWord(r.answer)} /> },
                ]}
              />
            )}
          </LoadedList>
        </Section>
      ) : null}

      <Section
        title="Ask happy customers for a review"
        subtitle="A short email with the link to your review page. Each one waits for your yes, and nobody is asked more than once in three months."
        action={
          <div className="flex flex-wrap gap-2">
            <Button size="sm" icon={<Send className="size-4" aria-hidden />} onClick={ask}>
              Ask a customer
            </Button>
          </div>
        }
        flush
      >
        <p className="px-5 pb-4 text-sm break-words text-foreground/80">
          {link ? (
            <>
              They are sent to <Out href={link}>{link}</Out>.{" "}
            </>
          ) : (
            "Add the link to your review page first, so there is somewhere to send them. "
          )}
          <button type="button" className="font-medium text-link hover:underline" onClick={() => setLinking(true)}>
            {link ? "Change the link" : "Add the link"}
          </button>
        </p>
        <LoadedList list={asks} rows={1}>
          {(rows) =>
            rows.length ? (
              <DataTable
                label="Customers you asked"
                rows={rows}
                rowKey={(a) => a.id}
                hasMore={asks.hasMore}
                onMore={asks.more}
                loadingMore={asks.loadingMore}
                columns={[
                  { header: "Customer", cell: (a) => a.name ?? "No longer in your records" },
                  { header: "After", cell: (a) => a.reason },
                  { header: "When", cell: (a) => formatDate(a.asked_at) },
                  {
                    header: "Where it stands",
                    cell: (a) => (
                      <span className="inline-flex flex-wrap items-center gap-2">
                        <Pill word={cardWord(a.status)} />
                        {a.status === "pending" && a.decision_id ? (
                          <button
                            type="button"
                            className="font-medium text-link hover:underline"
                            onClick={() => setCard(a.decision_id)}
                          >
                            Read and decide
                          </button>
                        ) : null}
                      </span>
                    ),
                  },
                ]}
              />
            ) : null
          }
        </LoadedList>
      </Section>

      <Spikes bid={bid} spikes={spikes} />

      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-muted-foreground">
        <MessageSquarePlus className="size-4" aria-hidden />
        <span>Comments and private messages from your accounts are answered in your inbox.</span>
        <Go to={inboxPath(bid)}>Open the inbox</Go>
      </p>

      <CardSheet bid={bid} id={card} onClose={() => setCard(null)} />
      <AddReview bid={bid} open={adding} onClose={() => setAdding(false)} />
      <AskForReview bid={bid} open={asking} onClose={() => setAsking(false)} />
      <ReviewPage bid={bid} open={linking} onClose={() => setLinking(false)} />
    </>
  );
}
