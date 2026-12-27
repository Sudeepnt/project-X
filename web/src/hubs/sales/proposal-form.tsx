/** Writing a proposal for a deal: what, how many, at what price. Prices come from the price list unless typed. */
import { Plus, X } from "lucide-react";
import { useEffect, useState } from "react";
import { FormSheet, MoneyInput } from "@/components/kit";
import { Button, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { useAction, useApi, useList } from "@/lib/queries";
import { spath, touched, useSettings } from "./data";
import { Note, SearchBox } from "./parts";
import { ProposalSheet } from "./proposal-sheet";
import type { Deal, Overview, PriceGuide, PriceLine, Proposal } from "./types";
import { share, toShare } from "./words";

interface Line {
  key: string;
  description: string;
  quantity: string;
  /** Typed by the person. Null: the price list decides. */
  price: number | null;
}
let made = 0;
const blank = (description = ""): Line => ({ key: `p${++made}`, description, quantity: "1", price: null });
const count = (l: Line) => (/^\d+$/.test(l.quantity) ? Number(l.quantity) : 0);

/** Pick which open deal the proposal is for, then write it. */
export function WriteProposal({
  bid,
  info,
  deal,
  open,
  onClose,
  onNewDeal,
}: {
  bid: string;
  info: Overview;
  deal: Deal | null;
  open: boolean;
  onClose: () => void;
  onNewDeal?: () => void;
}) {
  const [picked, setPicked] = useState<Deal | null>(null);
  const [done, setDone] = useState<Proposal | null>(null);
  useEffect(() => {
    if (open) {
      setPicked(null);
      setDone(null);
    }
  }, [open]);
  if (!open) return null;
  const on = deal ?? picked;
  if (done) return <ProposalSheet bid={bid} proposal={done} fresh onClose={onClose} />;
  if (!on) return <PickDeal bid={bid} onPick={setPicked} onClose={onClose} onNewDeal={onNewDeal} />;
  return <Form bid={bid} info={info} deal={on} onClose={onClose} onDone={setDone} />;
}

function PickDeal({
  bid,
  onPick,
  onClose,
  onNewDeal,
}: {
  bid: string;
  onPick: (d: Deal) => void;
  onClose: () => void;
  onNewDeal?: () => void;
}) {
  const [q, setQ] = useState("");
  const [chosen, setChosen] = useState<Deal | null>(null);
  const list = useList<Deal>(spath(bid, `/deals?status=open&limit=20${q ? `&q=${encodeURIComponent(q)}` : ""}`));
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Which deal is it for?"
      subtitle="A proposal belongs to a deal, so you can see how it went."
      submit="Next"
      disabled={!chosen}
      onSubmit={() => chosen && onPick(chosen)}
    >
      <SearchBox label="Find a deal or a customer" onSearch={setQ} />
      <fieldset>
        <legend className="sr-only">Open deals</legend>
        <div className="divide-y divide-border overflow-hidden rounded-xl ring-1 ring-border">
          {(list.rows ?? []).map((d) => (
            <label key={d.id} className="flex cursor-pointer items-center gap-3 px-4 py-3 hover:bg-muted">
              <input
                type="radio"
                name="deal"
                className="size-4 accent-primary"
                checked={chosen?.id === d.id}
                onChange={() => setChosen(d)}
              />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{d.title}</span>
                <span className="block truncate text-[13px] text-muted-foreground">
                  {d.customer_name ?? "No customer on it yet"}
                </span>
              </span>
              <span className="shrink-0 text-sm tabular">
                {d.value_minor ? formatMoney(d.value_minor, d.currency) : ""}
              </span>
            </label>
          ))}
          {list.rows && !list.rows.length ? (
            <p className="px-4 py-3 text-sm text-muted-foreground">No open deal matches.</p>
          ) : null}
        </div>
      </fieldset>
      {list.hasMore ? (
        <Button size="sm" variant="ghost" loading={list.loadingMore} onClick={list.more}>
          Show more
        </Button>
      ) : null}
      {onNewDeal ? (
        <Button size="sm" icon={<Plus className="size-4" aria-hidden />} onClick={onNewDeal}>
          Add a new deal first
        </Button>
      ) : null}
    </FormSheet>
  );
}

function Form({
  bid,
  info,
  deal,
  onClose,
  onDone,
}: {
  bid: string;
  info: Overview;
  deal: Deal;
  onClose: () => void;
  onDone: (p: Proposal) => void;
}) {
  const settings = useSettings(bid);
  const guide = useApi<PriceGuide>(spath(bid, `/price-guide?deal_type=${encodeURIComponent(deal.deal_type)}`));
  const [lines, setLines] = useState<Line[]>([blank()]);
  const [discount, setDiscount] = useState("0");
  const [days, setDays] = useState("30");
  const book = settings.data?.price_list ?? [];
  // The list is in the business's own currency: a deal in another one needs its prices typed.
  const listed = (l: Line): PriceLine | undefined =>
    deal.currency === info.currency ? book.find((b) => b.line === l.description.trim()) : undefined;
  const priceOf = (l: Line) => l.price ?? listed(l)?.price_minor ?? null;
  const set = (key: string, patch: Partial<Line>) =>
    setLines(lines.map((l) => (l.key === key ? { ...l, ...patch } : l)));
  const used = lines.filter((l) => l.description.trim() || l.price !== null);
  const ready = used.length > 0 && used.every((l) => l.description.trim() && count(l) > 0 && priceOf(l) !== null);
  const bp = toShare(discount || "0", 90);
  const okDays = /^\d+$/.test(days) && Number(days) >= 1 && Number(days) <= 365;
  const limit = settings.data?.max_discount_bp;
  const overLimit = bp !== null && limit !== undefined && bp > limit;
  const full = used.reduce((sum, l) => sum + count(l) * (priceOf(l) ?? 0), 0);
  const total = used.reduce(
    (sum, l) => sum + count(l) * Math.floor(((priceOf(l) ?? 0) * (10_000 - (bp ?? 0))) / 10_000),
    0,
  );
  const testing = used.some((l) => l.price === null && listed(l)?.testing);
  const save = useAction(
    () =>
      api.post<Proposal>(spath(bid, `/deals/${deal.id}/proposal`), {
        lines: used.map((l) => ({
          description: l.description.trim(),
          quantity: count(l),
          // Left out when the price list decides, so a running price test can take part.
          ...(l.price !== null ? { unit_minor: l.price } : {}),
        })),
        discount_bp: bp ?? 0,
        valid_days: Number(days),
      }),
    { invalidate: touched(bid), onSuccess: onDone },
  );
  const addFromList = (line: string) =>
    setLines([...lines.filter((l) => l.description.trim() || l.price !== null), blank(line)]);
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Write a proposal"
      subtitle={deal.customer_name ? `${deal.title}, for ${deal.customer_name}` : deal.title}
      submit="Write the proposal"
      pending={save.isPending}
      disabled={!ready || bp === null || !okDays || (overLimit && info.role !== "owner")}
      onSubmit={() => save.mutate()}
    >
      {!deal.contact_id ? (
        <Note tone="warning">
          Nobody is on this deal yet, so the proposal can't be emailed. Close this, open the deal and pick who it is
          for.
        </Note>
      ) : null}
      {book.length && deal.currency === info.currency ? (
        <div>
          <p className="mb-1.5 text-[13px] font-medium text-foreground/80">Add from your price list</p>
          <div className="flex flex-wrap gap-1.5">
            {book.map((b) => (
              <button
                key={b.line}
                type="button"
                onClick={() => addFromList(b.line)}
                className="inline-flex max-w-full items-center gap-1.5 rounded-full bg-muted px-3 py-1.5 text-[13px] hover:bg-accent focus-visible:bg-accent"
              >
                <Plus className="size-3.5 shrink-0 text-link" aria-hidden />
                <span className="truncate">{b.line}</span>
                <span className="shrink-0 text-muted-foreground tabular">
                  {formatMoney(b.price_minor, info.currency)}
                </span>
              </button>
            ))}
          </div>
        </div>
      ) : null}
      <fieldset className="space-y-3">
        <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">What you will do, and the price</legend>
        {lines.map((l, i) => {
          const known = listed(l);
          return (
            <div key={l.key} className="rounded-xl bg-muted p-3">
              <Input
                aria-label={`What, on line ${i + 1}`}
                placeholder="What the customer gets"
                maxLength={300}
                value={l.description}
                onChange={(e) => set(l.key, { description: e.target.value })}
              />
              <div className="mt-2 flex items-end gap-2">
                <div className="w-20 shrink-0">
                  <label htmlFor={`${l.key}-n`} className="mb-1 block text-xs text-muted-foreground">
                    How many
                  </label>
                  <Input
                    id={`${l.key}-n`}
                    inputMode="numeric"
                    className="tabular"
                    value={l.quantity}
                    onChange={(e) => set(l.key, { quantity: e.target.value.replace(/[^\d]/g, "").slice(0, 5) })}
                  />
                </div>
                <div className="min-w-0 flex-1">
                  <label htmlFor={`${l.key}-p`} className="mb-1 block text-xs text-muted-foreground">
                    Price for one, before tax
                  </label>
                  <MoneyInput
                    id={`${l.key}-p`}
                    value={l.price}
                    onChange={(v) => set(l.key, { price: v })}
                    currency={deal.currency}
                    placeholder={known ? formatMoney(known.price_minor, deal.currency) : undefined}
                  />
                </div>
                {lines.length > 1 ? (
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label={`Remove line ${i + 1}`}
                    onClick={() => setLines(lines.filter((x) => x.key !== l.key))}
                  >
                    <X className="size-4" aria-hidden />
                  </Button>
                ) : null}
              </div>
              {known && l.price === null ? (
                <p className="mt-2 text-[13px] text-muted-foreground">
                  {known.testing
                    ? "A price test is running on this, so the price is the usual one or the one being tested."
                    : "The price is taken from your price list. Type another to change it here only."}
                </p>
              ) : null}
            </div>
          );
        })}
        <Button size="sm" icon={<Plus className="size-4" aria-hidden />} onClick={() => setLines([...lines, blank()])}>
          Add a line
        </Button>
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field
          label="Discount, in %"
          error={
            bp === null
              ? "A number from 0 to 90."
              : overLimit && info.role !== "owner"
                ? `Above ${share(limit)} only the owner can give it.`
                : null
          }
          hint={limit !== undefined ? `Your limit is ${share(limit)}. Above that only the owner can give it.` : null}
        >
          {(id) => (
            <Input
              id={id}
              inputMode="decimal"
              className="w-28 tabular"
              value={discount}
              onChange={(e) => setDiscount(e.target.value.replace(/[^\d.]/g, "").slice(0, 5))}
            />
          )}
        </Field>
        <Field label="Good for how many days" error={okDays ? null : "A number of days from 1 to 365."}>
          {(id) => (
            <Input
              id={id}
              inputMode="numeric"
              className="w-28 tabular"
              value={days}
              onChange={(e) => setDays(e.target.value.replace(/[^\d]/g, "").slice(0, 3))}
            />
          )}
        </Field>
      </div>
      <div className="rounded-xl bg-muted px-4 py-3 text-sm">
        {bp ? (
          <div className="flex justify-between gap-4 text-muted-foreground">
            <span>Before the discount</span>
            <span className="tabular">{formatMoney(full, deal.currency)}</span>
          </div>
        ) : null}
        <div className="flex justify-between gap-4 font-semibold">
          <span>{testing ? "About, before tax" : "Before tax"}</span>
          <span className="tabular">{formatMoney(total, deal.currency)}</span>
        </div>
        <p className="mt-1 text-[13px] text-muted-foreground">
          Tax is added when it is written, from your tax settings.
        </p>
        {guide.data?.median_won_minor && guide.data.won >= 3 && deal.currency === info.currency ? (
          <p className="mt-2 text-[13px] text-foreground/80">
            {`Your won deals of this kind in the last year were usually worth ${formatMoney(guide.data.median_won_minor, info.currency)} (${guide.data.won} deals).`}
          </p>
        ) : null}
      </div>
    </FormSheet>
  );
}
