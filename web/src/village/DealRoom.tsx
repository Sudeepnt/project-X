/** A deal room: what both sides said, the offer on the table, and the one next step that is yours. */
import { Link } from "@tanstack/react-router";
import { Bot, Send, Star } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { HandHere } from "@/components/review";
import { Badge, Button, Field, Input, Skeleton, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate, formatMoney, timeAgo, toMinor } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Panel } from "./panel";
import type { Deal, Offer } from "./types";
import { DEAL, listOf } from "./words";

const inDays = (n: number) => new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10);

function OfferCard({ offer, mine }: { offer: Offer; mine: boolean }) {
  return (
    <div className="rounded-xl bg-card p-3.5 ring-1 ring-input">
      <div className="flex items-baseline justify-between gap-3">
        <span className="tabular text-[18px] font-semibold tracking-[-0.02em]">
          {formatMoney(offer.price_minor, offer.currency)}
        </span>
        <span className="text-xs text-muted-foreground">
          {offer.status === "accepted"
            ? "Agreed"
            : offer.status === "countered"
              ? "Replaced by a later offer"
              : mine
                ? "Your offer, waiting for them"
                : `Open until ${formatDate(offer.expires_at)}`}
        </span>
      </div>
      <p className="mt-1.5 text-[13px]">{offer.scope}</p>
      {offer.deliverables.length ? (
        <ul className="mt-1.5 list-disc pl-4 text-[13px] text-foreground/80">
          {offer.deliverables.map((d) => (
            <li key={d}>{d}</li>
          ))}
        </ul>
      ) : null}
      <p className="mt-1.5 text-xs text-muted-foreground">
        {formatDate(offer.start)} to {formatDate(offer.end)}
      </p>
    </div>
  );
}

function OfferForm({ currency, busy, onSend }: { currency: string; busy: boolean; onSend: (o: object) => void }) {
  const [price, setPrice] = useState("");
  const [scope, setScope] = useState("");
  const [gets, setGets] = useState("");
  const [start, setStart] = useState(inDays(3));
  const [end, setEnd] = useState(inDays(17));
  const send = (e: FormEvent) => {
    e.preventDefault();
    onSend({ price_minor: toMinor(price, currency) ?? 0, currency, scope, deliverables: listOf(gets), start, end });
  };
  return (
    <form onSubmit={send} className="space-y-3">
      <Field label={`Price in ${currency}`}>
        {(id) => (
          <Input
            id={id}
            type="number"
            min="0.01"
            step="0.01"
            required
            value={price}
            onChange={(e) => setPrice(e.target.value)}
          />
        )}
      </Field>
      <Field label="What the work covers">
        {(id) => (
          <Textarea
            id={id}
            required
            minLength={3}
            className="min-h-16"
            value={scope}
            onChange={(e) => setScope(e.target.value)}
          />
        )}
      </Field>
      <Field label="What gets handed over" hint="Separate with commas">
        {(id) => <Input id={id} value={gets} onChange={(e) => setGets(e.target.value)} />}
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Starts">
          {(id) => <Input id={id} type="date" required value={start} onChange={(e) => setStart(e.target.value)} />}
        </Field>
        <Field label="Ends">
          {(id) => (
            <Input id={id} type="date" required min={start} value={end} onChange={(e) => setEnd(e.target.value)} />
          )}
        </Field>
      </div>
      <Button type="submit" variant="primary" className="w-full justify-center" loading={busy}>
        Send offer
      </Button>
    </form>
  );
}

export function DealRoom({
  bid,
  id,
  currency,
  onClose,
}: {
  bid: string;
  id: string;
  currency: string;
  onClose: () => void;
}) {
  const path = bpath(bid, `/network/village/deals/${id}`);
  const { data: deal, error } = useApi<Deal>(path, { refetchInterval: 8_000 });
  const again = { invalidate: [bpath(bid, "/network/village"), bpath(bid, "/decisions")] };
  const [text, setText] = useState("");
  const [form, setForm] = useState<"offer" | "dispute" | null>(null);
  const [reason, setReason] = useState("");
  const [stars, setStars] = useState(0);
  const say = useAction((body: string) => api.post(`${path}/messages`, { body }), {
    ...again,
    onSuccess: () => setText(""),
  });
  const offer = useAction((o: object) => api.post(`${path}/offers`, o), {
    ...again,
    success: "Offer sent",
    onSuccess: () => setForm(null),
  });
  const accept = useAction((o: string) => api.post(`${path}/offers/${o}/accept`), {
    ...again,
    success: "Agreed. It binds when both of you have signed.",
  });
  const act = useAction((what: "cancel" | "paid") => api.post(`${path}/${what}`), again);
  const rate = useAction((n: number) => api.post(`${path}/rate`, { stars: n }), {
    ...again,
    success: "Rated. Thank you.",
  });
  const dispute = useAction((r: string) => api.post(`${path}/dispute`, { reason: r }), {
    ...again,
    success: "A mediator will read both records",
    onSuccess: () => setForm(null),
  });

  const end = useRef<HTMLDivElement>(null);
  const count = deal?.messages.length ?? 0;
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new message scrolls into view
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [count, form]);

  if (error)
    return (
      <Panel side="right" title="Deal room" onClose={onClose}>
        <p className="text-sm text-muted-foreground">{error.message}</p>
      </Panel>
    );
  if (!deal)
    return (
      <Panel side="right" title="Deal room" onClose={onClose}>
        <div className="space-y-3">
          <Skeleton className="h-16" />
          <Skeleton className="h-28" />
        </div>
      </Panel>
    );

  const theirs = [...deal.messages].reverse().find((m) => m.offer?.status === "open" && m.direction === "in")?.offer;
  const canTalk = !["cancelled", "closed"].includes(deal.status);
  const canOffer = deal.status === "talking" || deal.status === "offered";
  const busy = act.isPending;

  const next = (() => {
    if (form === "offer") return <OfferForm currency={currency} busy={offer.isPending} onSend={offer.mutate} />;
    if (form === "dispute")
      return (
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            dispute.mutate(reason);
          }}
        >
          <Field label="What went wrong?" hint="A Project X mediator reads this with both sides' records.">
            {(fid) => (
              <Textarea
                id={fid}
                required
                minLength={5}
                className="min-h-20"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            )}
          </Field>
          <Button type="submit" variant="danger" className="w-full justify-center" loading={dispute.isPending}>
            Ask for a mediator
          </Button>
        </form>
      );
    if (theirs)
      return (
        <Button
          variant="primary"
          className="w-full justify-center"
          loading={accept.isPending}
          onClick={() => accept.mutate(theirs.id)}
        >
          Accept {formatMoney(theirs.price_minor, theirs.currency)}
        </Button>
      );
    if (deal.status === "agreed")
      return (
        <div className="space-y-2">
          <Link
            to={`/b/${bid}/decisions${deal.decision_id ? `/${deal.decision_id}` : ""}` as string}
            className="flex h-9 items-center justify-center rounded-lg bg-primary text-sm font-medium text-primary-foreground hover:brightness-110"
          >
            Read and sign
          </Link>
          <HandHere bid={bid} id={deal.decision_id} />
        </div>
      );
    if (deal.status === "signed" && deal.role === "seller")
      return (
        <Button variant="primary" className="w-full justify-center" loading={busy} onClick={() => act.mutate("paid")}>
          The money has arrived
        </Button>
      );
    if (deal.status === "signed")
      return (
        <p className="text-[13px] text-muted-foreground">
          Pay {deal.peer} as agreed. They confirm here when it arrives.
        </p>
      );
    if (deal.status === "paid")
      return (
        <div>
          <p className="mb-1.5 text-[13px] text-foreground/80">How was it working with {deal.peer}?</p>
          <div className="flex items-center gap-1" onPointerLeave={() => setStars(0)}>
            {[1, 2, 3, 4, 5].map((n) => (
              <button
                key={n}
                type="button"
                aria-label={`${n} star${n > 1 ? "s" : ""}`}
                disabled={rate.isPending}
                onPointerEnter={() => setStars(n)}
                onFocus={() => setStars(n)}
                onClick={() => rate.mutate(n)}
                className="p-0.5"
              >
                <Star className={cn("size-6", n <= stars ? "fill-star text-star" : "text-muted-foreground")} />
              </button>
            ))}
          </div>
        </div>
      );
    return null;
  })();

  return (
    <Panel
      side="right"
      title={deal.title}
      subtitle={
        <span className="mt-1 flex flex-wrap items-center gap-2">
          <Badge tone={DEAL[deal.status].badge}>{DEAL[deal.status].label}</Badge>
          {deal.role === "buyer" ? "You're buying from" : "You're selling to"} {deal.peer}
        </span>
      }
      onClose={onClose}
      footer={
        <div className="space-y-2.5">
          {next}
          {canTalk && !form ? (
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (text.trim()) say.mutate(text);
              }}
            >
              <Input
                aria-label={`Message ${deal.peer}`}
                placeholder={`Message ${deal.peer}`}
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
              <Button type="submit" size="icon" aria-label="Send" loading={say.isPending} disabled={!text.trim()}>
                {say.isPending ? null : <Send className="size-4" />}
              </Button>
            </form>
          ) : null}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            {canOffer ? (
              <Button
                variant="plain"
                size="sm"
                className="px-0"
                onClick={() => setForm(form === "offer" ? null : "offer")}
              >
                {form === "offer" ? "Back" : theirs ? "Make a different offer" : "Make an offer"}
              </Button>
            ) : null}
            {["signed", "paid"].includes(deal.status) ? (
              <Button
                variant="plain"
                size="sm"
                className="px-0"
                onClick={() => setForm(form === "dispute" ? null : "dispute")}
              >
                {form === "dispute" ? "Back" : "Something went wrong"}
              </Button>
            ) : null}
            {["talking", "offered", "agreed"].includes(deal.status) && !form ? (
              <Button
                variant="plain"
                size="sm"
                className="px-0 text-destructive"
                loading={busy}
                onClick={async () => {
                  const sure = await ask({
                    title: "Cancel this deal?",
                    body: `${deal.peer} is told, and the deal room closes for both of you.`,
                    confirmLabel: "Cancel the deal",
                    destructive: true,
                  });
                  if (sure) act.mutate("cancel");
                }}
              >
                Cancel deal
              </Button>
            ) : null}
          </div>
        </div>
      }
    >
      {deal.dispute ? (
        <div className="mb-3 rounded-xl bg-destructive/10 p-3 text-[13px]">
          <p className="font-medium">
            {deal.dispute.resolution
              ? `The mediator decided: ${deal.dispute.resolution === "continue" ? "the deal stands" : "cancelled"}`
              : `The ${deal.dispute.opened_by} asked for a mediator`}
          </p>
          <p className="mt-0.5 text-foreground/80">{deal.dispute.note ?? deal.dispute.reason}</p>
        </div>
      ) : null}
      <ul className="space-y-3">
        {deal.messages.map((m) =>
          m.kind === "system" ? (
            <li key={m.id} className="text-center text-xs text-muted-foreground">
              {m.body}
            </li>
          ) : (
            <li key={m.id} className={m.direction === "out" ? "pl-8" : "pr-8"}>
              {m.offer ? (
                <OfferCard offer={m.offer} mine={m.direction === "out"} />
              ) : (
                <p
                  className={cn(
                    "rounded-xl px-3.5 py-2 text-sm whitespace-pre-wrap",
                    m.direction === "out" ? "bg-accent" : "bg-muted",
                  )}
                >
                  {m.body}
                </p>
              )}
              <p className="mt-1 flex items-center gap-1 text-xs text-muted-foreground">
                {m.from_agent ? <Bot className="size-3" /> : null}
                {m.label}, {timeAgo(m.at)}
              </p>
            </li>
          ),
        )}
      </ul>
      <div ref={end} />
    </Panel>
  );
}
