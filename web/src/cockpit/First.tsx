/**
 * The first card that waits, already open: what would go out, word for word, and a yes that says what it does. Only a
 * card a yes alone answers has it here. One that pays money, asks to choose or can't be taken back is opened first.
 */
import { Check } from "lucide-react";
import { DecisionMark } from "@/components/decision";
import { Button, platformLabel } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime, formatMoney, timeAgo } from "@/lib/format";
import { bpath, useAction } from "@/lib/queries";
import type { Decision } from "@/lib/types";

const said = (v: unknown): string => (typeof v === "string" ? v.trim() : "");

/** The words that would go out, and what they answer. */
export function wordsOf(d: Pick<Decision, "preview" | "payload">): { asked: string; words: string; where: string } {
  const p = d.preview ?? {};
  const post = (p.variants as { platform: string; text: string }[] | undefined)?.[0];
  const words = post?.text ?? [p.reply, p.text, p.body, d.payload?.text].map(said).find(Boolean) ?? "";
  return { asked: said(p.incoming), words: words.trim(), where: post ? platformLabel(post.platform) : "" };
}

export function FirstCard({ bid, d, onOpen }: { bid: string; d: Decision; onOpen: () => void }) {
  const yes = useAction(() => api.post(bpath(bid, `/decisions/${d.id}/approve`), {}), {
    invalidate: [bpath(bid, "/decisions"), bpath(bid, "/cockpit"), bpath(bid, "/floor"), bpath(bid, "/notifications")],
    success: `Yes given: ${d.title}`,
  });
  const { asked, words, where } = wordsOf(d);
  // The reason is often the customer's own words, which stand below already.
  const why = [d.why_now, d.summary].find((w) => w && w.trim() !== asked && w.trim() !== words);
  return (
    <section
      aria-label={`First: ${d.title}`}
      className="mx-3 mb-2 animate-in rounded-xl bg-muted/50 p-4 ring-1 ring-border"
    >
      <div className="flex items-start gap-3.5">
        <DecisionMark d={d} />
        <div className="min-w-0 flex-1">
          <h3 className="text-[15px] leading-snug font-semibold [overflow-wrap:anywhere]">{d.title}</h3>
          {why ? <p className="mt-0.5 line-clamp-2 text-[13px] text-muted-foreground">{why}</p> : null}
        </div>
        <span className="shrink-0 text-end text-[13px] text-muted-foreground">
          {d.cost_minor ? (
            <span className="block text-sm font-semibold text-foreground tabular">
              {formatMoney(d.cost_minor, d.currency ?? "USD")}
            </span>
          ) : null}
          <span className="whitespace-nowrap max-sm:hidden">{timeAgo(d.created_at)}</span>
        </span>
      </div>
      {asked || words ? (
        <div className="mt-3 space-y-2 rounded-lg bg-card px-4 py-3 ring-1 ring-border">
          {asked ? <p className="line-clamp-3 text-[13px] text-muted-foreground">“{asked}”</p> : null}
          {where ? <p className="text-xs font-medium text-muted-foreground">On {where}</p> : null}
          {words ? (
            <p dir="auto" className="line-clamp-6 text-sm leading-relaxed whitespace-pre-line [overflow-wrap:anywhere]">
              {words}
            </p>
          ) : null}
        </div>
      ) : null}
      <div className="mt-3.5 flex flex-wrap items-center gap-2">
        {d.plain ? (
          <Button
            variant="primary"
            icon={<Check className="size-4" aria-hidden />}
            loading={yes.isPending}
            onClick={() => yes.mutate()}
          >
            {d.yes ?? "Approve"}
          </Button>
        ) : null}
        <Button variant={d.plain ? "secondary" : "primary"} onClick={onOpen}>
          {d.plain ? "Look closer" : "Open and answer"}
        </Button>
        {d.wanted_by ? (
          <span className="ms-auto text-[13px] text-muted-foreground">Wanted by {formatDateTime(d.wanted_by)}</span>
        ) : null}
      </div>
    </section>
  );
}
