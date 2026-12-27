/** One question from a customer: what they wrote, the drafted answer, and closing it. */
import { useEffect, useState } from "react";
import { Facts, Loaded, Section } from "@/components/kit";
import { Badge, Button, PageHeader } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { refresh } from "./data";
import { contactPath, productItemPath, workPath, workRecord } from "./links";
import { isLate } from "./questions";
import type { Article, Card, Ticket } from "./types";
import { Back, channelWord, Go, kindWord, Note, PriorityBadge, TicketBadge, WaitingForYes } from "./words";

export function QuestionPage({ bid, id }: { bid: string; id: string }) {
  // A new question is sorted within a few seconds: keep looking until its one-line summary is there.
  const [watch, setWatch] = useState(true);
  const ticket = useApi<Ticket>(bpath(bid, `/ops/tickets/${id}`), { refetchInterval: watch ? 2500 : undefined });
  const sorted = !!ticket.data && (ticket.data.summary !== "" || ticket.data.status !== "open");
  useEffect(() => {
    if (sorted || ticket.error) setWatch(false);
    const stop = setTimeout(() => setWatch(false), 20_000);
    return () => clearTimeout(stop);
  }, [sorted, ticket.error]);
  return (
    <div>
      <Back bid={bid} tab="questions">
        Questions
      </Back>
      <Loaded query={ticket}>{(t) => <QuestionView bid={bid} t={t} sorting={!sorted && watch} />}</Loaded>
    </div>
  );
}

function QuestionView({ bid, t, sorting }: { bid: string; t: Ticket; sorting: boolean }) {
  const again = refresh(bid, "/ops/tickets", "/decisions");
  const solve = useAction(() => api.post(bpath(bid, `/ops/tickets/${t.id}/solve`)), {
    invalidate: again,
    success: "Marked solved",
  });
  const rate = useAction((score: number) => api.post(bpath(bid, `/ops/tickets/${t.id}/csat`), { score }), {
    invalidate: again,
    success: "Saved",
  });
  const card = useApi<Card>(t.decision_id ? bpath(bid, `/decisions/${t.decision_id}`) : null);
  const articles = useList<Article>(t.article_id ? bpath(bid, "/ops/articles") : null);
  const article = articles.rows?.find((a) => a.id === t.article_id);
  const item = t.product_item_id ? productItemPath(bid, t.product_item_id) : null;
  const solved = t.status === "solved";
  return (
    <>
      <PageHeader
        title={t.subject}
        subtitle={
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <TicketBadge value={t.status} />
            <PriorityBadge value={t.priority} />
            {t.sentiment === "negative" ? <Badge tone="warning">Unhappy</Badge> : null}
            {isLate(t) ? <Badge tone="critical">Reply is late</Badge> : null}
          </span>
        }
        actions={
          !solved ? (
            <Button
              variant="primary"
              loading={solve.isPending}
              onClick={async () => {
                const sure = await ask({
                  title: "Mark this question solved?",
                  body: t.first_response_at
                    ? "It leaves your list of things to answer."
                    : "It leaves your list of things to answer. A drafted answer that was not sent yet is withdrawn.",
                  confirmLabel: "Mark solved",
                });
                if (sure) solve.mutate();
              }}
            >
              Mark solved
            </Button>
          ) : null
        }
      />
      {sorting ? <Note className="mb-5">Sorting this question: what it is about and how urgent it is.</Note> : null}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="min-w-0">
          <Section title="What they wrote" subtitle={t.summary ? `In one line: ${t.summary}` : undefined}>
            <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">{t.body}</p>
          </Section>

          <Section
            title="The answer"
            subtitle={t.reply_draft ? "Drafted by the AI, using only what your help articles say." : undefined}
          >
            {t.reply_draft ? (
              <div className="space-y-3">
                <p className="whitespace-pre-wrap break-words rounded-xl bg-muted px-4 py-3 text-sm leading-relaxed">
                  {t.reply_draft}
                </p>
                {article ? (
                  <p className="text-[13px] text-muted-foreground">
                    From your article <Go to={workRecord(bid, article.id)}>{article.title}</Go>
                  </p>
                ) : null}
                {t.first_response_at ? (
                  <Note>
                    {t.contact_id
                      ? `Sent to the customer on ${formatDateTime(t.first_response_at)}.`
                      : `Approved on ${formatDateTime(t.first_response_at)}. No customer is attached, so nothing was emailed.`}
                  </Note>
                ) : card.data?.status === "pending" && t.decision_id ? (
                  <WaitingForYes bid={bid} decisionId={t.decision_id}>
                    {t.contact_id
                      ? "Nothing has been sent. You can change the words before you approve."
                      : "No customer is attached, so approving it emails nobody."}
                  </WaitingForYes>
                ) : card.data && !solved ? (
                  <Note>
                    This drafted answer was not sent. Answer the customer yourself, then mark the question solved.
                  </Note>
                ) : null}
              </div>
            ) : solved ? (
              <p className="text-sm text-muted-foreground">This question was answered by hand.</p>
            ) : (
              <div className="space-y-3">
                <p className="text-sm text-foreground/80">
                  No help article answers this, so nothing was drafted. Answer the customer yourself, then mark the
                  question solved.
                </p>
                <p className="text-[13px] text-muted-foreground">
                  If this keeps being asked, <Go to={workPath(bid, "articles")}>write a help article</Go> and the next
                  one is drafted for you.
                </p>
              </div>
            )}
          </Section>

          {solved ? (
            <Section title="How happy were they?" subtitle="From 1, not at all, to 5, very happy.">
              <fieldset className="flex flex-wrap gap-2">
                <legend className="sr-only">How happy the customer was, from 1 to 5</legend>
                {[1, 2, 3, 4, 5].map((n) => (
                  <Button
                    key={n}
                    variant={t.csat === n ? "primary" : "secondary"}
                    aria-pressed={t.csat === n}
                    aria-label={`${n} out of 5`}
                    disabled={rate.isPending}
                    onClick={() => rate.mutate(n)}
                  >
                    {n}
                  </Button>
                ))}
              </fieldset>
              <p className="mt-3 text-[13px] text-muted-foreground">
                {t.csat ? `Recorded: ${t.csat} out of 5. Choose another number to change it.` : "Nothing recorded yet."}
              </p>
            </Section>
          ) : null}
        </div>

        <div className="min-w-0">
          <Section title="About this question">
            <Facts
              rows={[
                [
                  "Customer",
                  t.customer_name && t.contact_id ? (
                    <Go key="c" to={contactPath(bid, t.contact_id)}>
                      {t.customer_name}
                    </Go>
                  ) : (
                    (t.customer_name ?? "None attached")
                  ),
                ],
                ["About", kindWord(t.kind)],
                ["Came in by", channelWord(t.channel)],
                ["Arrived", t.created_at ? formatDateTime(t.created_at) : null],
                ["Reply by", t.status === "open" && t.sla_due_at ? formatDateTime(t.sla_due_at) : null],
                ["Answered", t.first_response_at ? formatDateTime(t.first_response_at) : null],
                ["Solved", t.solved_at ? formatDateTime(t.solved_at) : null],
                [
                  "Passed on",
                  t.product_item_id ? (
                    item ? (
                      <Go key="p" to={item}>
                        To Product, as a request
                      </Go>
                    ) : (
                      "To Product, as a request"
                    )
                  ) : null,
                ],
              ]}
            />
          </Section>
        </div>
      </div>
    </>
  );
}
