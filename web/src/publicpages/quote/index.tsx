/** A quote, as the customer sees it: what is offered, the total, and two answers. No sign-in. */

import { useState } from "react";
import { Loaded } from "@/components/kit";
import { Message, PublicFrame } from "@/components/public";
import { Button, Field, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { ApiError, api } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { formatDate, formatDateTime, formatMoney, sentence } from "@/lib/format";
import { useParams } from "@/lib/nav";
import { useAction, useApi } from "@/lib/queries";

interface PublicQuote {
  from: string;
  number: string;
  currency: string;
  lines: { description: string; quantity: number; unit_minor: number; amount_minor: number }[];
  subtotal_minor: number;
  tax_minor: number;
  total_minor: number;
  valid_until: string;
  status: string;
  answered_at: string | null;
}

const FULL_DATE = { day: "numeric", month: "long", year: "numeric" } as const;

function Answered({ q }: { q: PublicQuote }) {
  const when = q.answered_at ? formatDateTime(q.answered_at) : null;
  if (q.status === "accepted")
    return (
      <Message mood="good" title="You accepted this quote">
        {when ? `Accepted on ${when}. ` : ""}
        {q.from} will send you the invoice for {formatMoney(q.total_minor, q.currency)}.
      </Message>
    );
  if (q.status === "declined")
    return (
      <Message mood="stopped" title="You declined this quote">
        {when ? `Declined on ${when}. ` : ""}
        {q.from} has been told. If you change your mind, ask them for a new quote.
      </Message>
    );
  if (q.status === "expired")
    return (
      <Message mood="stopped" title="This quote has expired">
        It was good until {formatDate(q.valid_until, FULL_DATE)}. Ask {q.from} for a new one.
      </Message>
    );
  if (q.status === "withdrawn")
    return (
      <Message mood="stopped" title="This quote was taken back">
        {q.from} withdrew it, so it can no longer be accepted. Ask them for a new one.
      </Message>
    );
  return (
    <Message mood="stopped" title="This quote can't be answered">
      {sentence(q.status)}. Ask {q.from} about it.
    </Message>
  );
}

function Offer({ q, token }: { q: PublicQuote; token: string }) {
  const [declining, setDeclining] = useState(false);
  const [reason, setReason] = useState("");
  const path = `/api/v1/public/quotes/${token}`;
  const answer = useAction(
    (accept: boolean) =>
      api.post(`${path}/answer`, { accept, reason: accept ? undefined : reason.trim() || undefined }),
    { invalidate: [path] },
  );
  const accept = async () => {
    const yes = await ask({
      title: "Accept this quote?",
      body: `${q.from} will send you an invoice for ${formatMoney(q.total_minor, q.currency)}.`,
      confirmLabel: "Accept quote",
    });
    if (yes) answer.mutate(true);
  };
  return (
    <>
      <div className="px-6 pt-7 pb-5">
        <p className="text-[13px] font-medium text-muted-foreground">Quote {q.number}</p>
        <h1 className="mt-1 font-display text-[28px] leading-tight font-semibold tracking-[-0.02em] break-words">
          From {q.from}
        </h1>
        <p className="mt-1 text-sm text-foreground/80">Good until {formatDate(q.valid_until, FULL_DATE)}</p>
      </div>
      <ul className="divide-y divide-border border-y border-border">
        {q.lines.map((l, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: the lines of a sent quote never move
          <li key={i} className="flex items-start justify-between gap-4 px-6 py-3 text-sm">
            <div className="min-w-0">
              <p className="break-words">{l.description}</p>
              <p className="mt-0.5 text-[13px] text-muted-foreground tabular">
                {l.quantity} × {formatMoney(l.unit_minor, q.currency)}
              </p>
            </div>
            <p className="shrink-0 font-medium tabular">{formatMoney(l.amount_minor, q.currency)}</p>
          </li>
        ))}
      </ul>
      <dl className="space-y-1 px-6 py-4 text-sm">
        <div className="flex justify-between gap-4 text-foreground/80">
          <dt>Before tax</dt>
          <dd className="tabular">{formatMoney(q.subtotal_minor, q.currency)}</dd>
        </div>
        {q.tax_minor > 0 ? (
          <div className="flex justify-between gap-4 text-foreground/80">
            <dt>Tax</dt>
            <dd className="tabular">{formatMoney(q.tax_minor, q.currency)}</dd>
          </div>
        ) : null}
        <div className="flex justify-between gap-4 pt-1 text-[18px] font-semibold">
          <dt>Total</dt>
          <dd className="tabular">{formatMoney(q.total_minor, q.currency)}</dd>
        </div>
      </dl>
      <div className="border-t border-border bg-muted px-6 py-5">
        {declining ? (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              answer.mutate(false);
            }}
          >
            <Field label="Would you say why?" hint={`You can leave this empty. ${q.from} sees what you write.`}>
              {(id) => (
                <Textarea
                  id={id}
                  maxLength={500}
                  className="min-h-20"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              )}
            </Field>
            <div className="flex flex-wrap justify-end gap-2">
              <Button type="button" variant="ghost" size="lg" onClick={() => setDeclining(false)}>
                Go back
              </Button>
              <Button type="submit" size="lg" variant="danger" loading={answer.isPending}>
                Decline quote
              </Button>
            </div>
          </form>
        ) : (
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Button size="lg" className="justify-center" onClick={() => setDeclining(true)}>
              Decline
            </Button>
            <Button size="lg" variant="primary" className="justify-center" loading={answer.isPending} onClick={accept}>
              Accept quote
            </Button>
          </div>
        )}
      </div>
    </>
  );
}

export function Page() {
  const { token } = useParams({ strict: false }) as { token?: string };
  const query = useApi<PublicQuote>(token ? `/api/v1/public/quotes/${encodeURIComponent(token)}` : null);
  const missing = query.error instanceof ApiError && query.error.status === 404;
  return (
    <PublicFrame note={`Sent with ${BRAND.name}`}>
      {missing || !token ? (
        <Message mood="problem" title="This quote can't be found">
          The link may be incomplete, or the quote is not ready yet. Open it again from the email, or ask the sender for
          a new link.
        </Message>
      ) : (
        <div className={query.data ? undefined : "p-6"}>
          <Loaded query={query} rows={3}>
            {(q) => (q.status === "sent" ? <Offer q={q} token={token} /> : <Answered q={q} />)}
          </Loaded>
        </div>
      )}
    </PublicFrame>
  );
}
