/** Asking to buy something: what, why, what sellers quoted, and the yes. */

import { Plus, ShoppingBag, X } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, FormSheet, Loaded, MoneyInput, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState, Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { officePaths, Pill, useOfficeSettings } from "./parts";
import type { Purchase, Purchases } from "./types";
import { BUY_KINDS, buyKind, purchaseWord, waits } from "./words";

export function BuyingTab({ bid, currency, onOpen }: { bid: string; currency: string; onOpen: (id: string) => void }) {
  const list = useApi<Purchases>(bpath(bid, "/admin/purchases"));
  const [adding, setAdding] = useState(false);
  const [rule, setRule] = useState(false);
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      Ask to buy something
    </Button>
  );
  const columns: Column<Purchase>[] = [
    {
      header: "What",
      cell: (p) => (
        <span>
          <span className="block font-medium break-words">{p.item}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">{buyKind(p.kind)}</span>
        </span>
      ),
    },
    { header: "Asked by", cell: (p) => p.requested_by ?? "—" },
    { header: "Asked on", cell: (p) => formatDate(p.created_at), wide: true },
    {
      header: "Best price",
      cell: (p) =>
        p.chosen ? (
          <span className="tabular">{formatMoney(p.chosen.amount_minor, p.currency)}</span>
        ) : p.quotes.length ? (
          <span className="tabular">{formatMoney(Math.min(...p.quotes.map((q) => q.amount_minor)), p.currency)}</span>
        ) : (
          "—"
        ),
    },
    { header: "Where it stands", cell: (p) => <Pill word={purchaseWord(p)} /> },
  ];
  return (
    <>
      <Section
        title="Asking to buy"
        subtitle="Anyone on the team can ask. Nothing is bought until you say yes; then the bill is added to your books."
        action={add}
        flush
      >
        <Loaded query={list} rows={3}>
          {(d) => (
            <>
              <p className="flex flex-wrap items-center gap-x-2 px-5 pb-3 text-sm text-foreground/80">
                {d.two_quotes_above_minor > 0
                  ? `Anything above ${formatMoney(d.two_quotes_above_minor, d.currency)} needs prices from two sellers.`
                  : "Everything needs prices from two sellers."}
                <Button variant="plain" size="sm" onClick={() => setRule(true)}>
                  Change this amount
                </Button>
              </p>
              <DataTable
                label="Requests to buy"
                rows={d.items}
                columns={columns}
                rowKey={(p) => p.id}
                under={(p) => (waits(p) && p.decision_id ? <CardHere bid={bid} id={p.decision_id} /> : null)}
                onRowClick={(p) => onOpen(p.id)}
                empty={
                  <EmptyState
                    icon={<ShoppingBag className="size-5" aria-hidden />}
                    title="Nobody has asked for anything"
                    body="Write down what is needed and what sellers want for it. The cheapest is picked and you say yes or no."
                    action={add}
                  />
                }
              />
              {rule ? (
                <RuleForm
                  bid={bid}
                  now={d.two_quotes_above_minor}
                  currency={d.currency}
                  onClose={() => setRule(false)}
                />
              ) : null}
            </>
          )}
        </Loaded>
      </Section>
      {adding ? <AskForm bid={bid} currency={currency} onClose={() => setAdding(false)} onMade={onOpen} /> : null}
    </>
  );
}

function RuleForm({
  bid,
  now,
  currency,
  onClose,
}: {
  bid: string;
  now: number;
  currency: string;
  onClose: () => void;
}) {
  const [amount, setAmount] = useState<number | null>(now);
  const { save, ready } = useOfficeSettings(bid);
  return (
    <FormSheet
      open
      onClose={onClose}
      title="When are two prices needed?"
      subtitle="Up to this amount, one price is enough. Above it, a second seller must be asked before the request reaches you."
      submit="Save"
      pending={save.isPending}
      disabled={amount === null || !ready}
      onSubmit={() => save.mutate({ two_quotes_above_minor: amount }, { onSuccess: onClose })}
    >
      <Field label="Amount" hint="Write 0 to always ask for two prices. It counts for new requests.">
        {(id) => <MoneyInput id={id} currency={currency} value={amount} onChange={setAmount} />}
      </Field>
    </FormSheet>
  );
}

interface QuoteText {
  key: number;
  vendor: string;
  amount: number | null;
  note: string;
}
const blankQuote = (key: number): QuoteText => ({ key, vendor: "", amount: null, note: "" });
const filled = (q: QuoteText) => !!q.vendor.trim() && !!q.amount;
const half = (q: QuoteText) => !filled(q) && (!!q.vendor.trim() || q.amount !== null || !!q.note.trim());

function QuoteFields({
  q,
  currency,
  set,
  onRemove,
  title,
}: {
  q: QuoteText;
  currency: string;
  set: (patch: Partial<QuoteText>) => void;
  onRemove?: () => void;
  title: string;
}) {
  return (
    <fieldset className="rounded-xl bg-muted p-4">
      <legend className="sr-only">{title}</legend>
      <div className="mb-3 flex items-center justify-between">
        <span className="text-sm font-medium">{title}</span>
        {onRemove ? (
          <Button variant="ghost" size="sm" aria-label={`Remove ${title.toLowerCase()}`} onClick={onRemove}>
            <X className="size-4" aria-hidden />
          </Button>
        ) : null}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Seller">
          {(id) => <Input id={id} maxLength={200} value={q.vendor} onChange={(e) => set({ vendor: e.target.value })} />}
        </Field>
        <Field label="Price">
          {(id) => <MoneyInput id={id} currency={currency} value={q.amount} onChange={(amount) => set({ amount })} />}
        </Field>
      </div>
      <Field label="Worth knowing" className="mt-3">
        {(id) => (
          <Input
            id={id}
            maxLength={300}
            placeholder="Delivered in two weeks"
            value={q.note}
            onChange={(e) => set({ note: e.target.value })}
          />
        )}
      </Field>
    </fieldset>
  );
}

const saidWhat = (p: Purchase): string =>
  p.status === "asked"
    ? "Asked. It waits for a yes."
    : p.quotes.length
      ? "Written down. It needs one more seller's price."
      : "Written down. Add what sellers want for it.";

function AskForm({
  bid,
  currency,
  onClose,
  onMade,
}: {
  bid: string;
  currency: string;
  onClose: () => void;
  onMade: (id: string) => void;
}) {
  const [item, setItem] = useState("");
  const [reason, setReason] = useState("");
  const [kind, setKind] = useState("device");
  const [quotes, setQuotes] = useState<QuoteText[]>([blankQuote(1)]);
  const change = (key: number, patch: Partial<QuoteText>) =>
    setQuotes((all) => all.map((q) => (q.key === key ? { ...q, ...patch } : q)));
  const save = useAction(
    () =>
      api.post<Purchase>(bpath(bid, "/admin/purchases"), {
        item: item.trim(),
        reason: reason.trim(),
        kind,
        quotes: quotes
          .filter(filled)
          .map((q) => ({ vendor: q.vendor.trim(), amount_minor: q.amount, note: q.note.trim() })),
      }),
    {
      invalidate: officePaths(bid),
      success: saidWhat,
      onSuccess: (p) => {
        onClose();
        onMade(p.id);
      },
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Ask to buy something"
      subtitle="With a price it goes straight to whoever says yes. Without one it is kept until you have it."
      submit="Ask"
      pending={save.isPending}
      disabled={item.trim().length < 2 || reason.trim().length < 2 || quotes.some(half)}
      onSubmit={() => save.mutate()}
    >
      <Field label="What do you need?">
        {(id) => (
          <Input
            id={id}
            required
            maxLength={200}
            placeholder="A second oven"
            value={item}
            onChange={(e) => setItem(e.target.value)}
          />
        )}
      </Field>
      <Field label="Why?">
        {(id) => (
          <Textarea
            id={id}
            required
            maxLength={1000}
            rows={3}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        )}
      </Field>
      <Field
        label="What kind of thing is it?"
        hint="Equipment and software go on your equipment list once it is approved."
      >
        {(id) => (
          <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
            {BUY_KINDS.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </Select>
        )}
      </Field>
      {quotes.map((q, i) => (
        <QuoteFields
          key={q.key}
          q={q}
          currency={currency}
          title={`Price ${i + 1}`}
          set={(patch) => change(q.key, patch)}
          onRemove={quotes.length > 1 ? () => setQuotes(quotes.filter((x) => x.key !== q.key)) : undefined}
        />
      ))}
      {quotes.some(half) ? (
        <p className="text-[13px] text-muted-foreground">
          A price needs both the seller and the amount. Clear it if you don't have them yet.
        </p>
      ) : null}
      {quotes.length < 5 ? (
        <Button
          icon={<Plus className="size-4" aria-hidden />}
          onClick={() => setQuotes([...quotes, blankQuote(Math.max(...quotes.map((q) => q.key)) + 1)])}
        >
          Add another seller's price
        </Button>
      ) : null}
    </FormSheet>
  );
}

/** One more price for a request that still needs it. */
export function QuoteForm({ bid, p }: { bid: string; p: Purchase }) {
  const [q, setQ] = useState(blankQuote(1));
  const save = useAction(
    () =>
      api.post<Purchase>(bpath(bid, `/admin/purchases/${p.id}/quotes`), {
        vendor: q.vendor.trim(),
        amount_minor: q.amount,
        note: q.note.trim(),
      }),
    {
      invalidate: officePaths(bid),
      success: (r) => (r.status === "asked" ? "Added. It now waits for a yes." : "Added. One more price is needed."),
      onSuccess: () => setQ(blankQuote(1)),
    },
  );
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (filled(q)) save.mutate();
      }}
    >
      <QuoteFields
        q={q}
        currency={p.currency}
        title={p.quotes.length ? "Another seller's price" : "A seller's price"}
        set={(patch) => setQ((old) => ({ ...old, ...patch }))}
      />
      <div className="flex justify-end">
        <Button type="submit" variant="primary" disabled={!filled(q)} loading={save.isPending}>
          Add this price
        </Button>
      </div>
    </form>
  );
}
