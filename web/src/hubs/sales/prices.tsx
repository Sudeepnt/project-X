/** What you charge: the price list, trying another price, and what your own deals say about it. */

import { Plus, Tags } from "lucide-react";
import { useEffect, useState } from "react";
import { FormSheet, Loaded, MoneyInput, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Badge, Button, EmptyState, Field, Input } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { bpath, useAction, useSees } from "@/lib/queries";
import { spath, touched, useSettings } from "./data";
import { PriceSays } from "./price-says";
import { PriceTests, StartTest } from "./price-tests";
import type { Overview, PriceLine, SalesSettings } from "./types";
import { share, toShare } from "./words";

export function PricesTab({ bid, info }: { bid: string; info: Overview }) {
  const settings = useSettings(bid);
  const [testing, setTesting] = useState<string | null>(null);
  // Price tests and what deals say about prices are kept with the plans.
  const plans = useSees(bid, "strategy");
  return (
    <>
      <Loaded query={settings} rows={4}>
        {(s) => (
          <>
            <PriceList bid={bid} s={s} onTest={setTesting} />
            <Limits bid={bid} s={s} />
            <StartTest
              bid={bid}
              lines={s.price_list}
              currency={s.currency}
              line={testing}
              onClose={() => setTesting(null)}
            />
          </>
        )}
      </Loaded>
      {plans ? (
        <>
          <PriceTests
            bid={bid}
            currency={info.currency}
            canStart={!!settings.data?.price_list.some((l) => !l.testing)}
            onStart={() => setTesting(settings.data?.price_list.find((l) => !l.testing)?.line ?? null)}
          />
          <PriceSays bid={bid} currency={info.currency} />
        </>
      ) : null}
    </>
  );
}

/* ------------------------------------------------------------------ the list */

function PriceList({ bid, s, onTest }: { bid: string; s: SalesSettings; onTest: (line: string) => void }) {
  const [adding, setAdding] = useState(false);
  const [changing, setChanging] = useState<PriceLine | null>(null);
  const remove = useAction((line: string) => api.post(spath(bid, "/price-list/remove"), { line }), {
    invalidate: touched(bid),
    success: "Taken off the price list",
  });
  const takeOff = async (line: string) => {
    const yes = await ask({
      title: `Take “${line}” off the price list?`,
      body: "Proposals already written keep their price. New ones need it typed.",
      confirmLabel: "Take it off",
      destructive: true,
    });
    if (yes) remove.mutate(line);
  };
  return (
    <Section
      title="Price list"
      subtitle="What you sell and what one costs, before tax. Proposals take their prices from here."
      action={
        <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
          Add something
        </Button>
      }
      flush
    >
      {s.price_list.length ? (
        <ul className="divide-y divide-border border-t border-border">
          {s.price_list.map((l) => (
            <li key={l.line} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3">
              <div className="min-w-0 flex-1 basis-52">
                <p className="text-sm font-medium break-words">{l.line}</p>
                <p className="text-sm tabular">{formatMoney(l.price_minor, s.currency)}</p>
                {l.waiting ? (
                  <>
                    <p className="mt-0.5 text-[13px] text-warning">
                      {`A change to ${formatMoney(l.waiting.new_minor, s.currency)} waits for your yes.`}
                    </p>
                    <CardHere bid={bid} id={l.waiting.decision_id} read className="mt-2" />
                  </>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {l.testing ? (
                  <Badge tone="accent">Price test running</Badge>
                ) : (
                  <Button size="sm" variant="ghost" onClick={() => onTest(l.line)}>
                    Try another price
                  </Button>
                )}
                {l.waiting ? null : (
                  <Button size="sm" onClick={() => setChanging(l)}>
                    Change price
                  </Button>
                )}
                {l.testing || l.waiting ? null : (
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`Take ${l.line} off the price list`}
                    disabled={remove.isPending}
                    onClick={() => takeOff(l.line)}
                  >
                    Remove
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState
          icon={<Tags className="size-5" aria-hidden />}
          title="No price list yet"
          body="Add what you sell and what it costs. Proposals then fill in their own prices."
          action={
            <Button variant="primary" onClick={() => setAdding(true)}>
              Add something
            </Button>
          }
        />
      )}
      <AddLine bid={bid} currency={s.currency} open={adding} onClose={() => setAdding(false)} />
      <ChangePrice bid={bid} currency={s.currency} line={changing} onClose={() => setChanging(null)} />
    </Section>
  );
}

function AddLine({
  bid,
  currency,
  open,
  onClose,
}: {
  bid: string;
  currency: string;
  open: boolean;
  onClose: () => void;
}) {
  const [line, setLine] = useState("");
  const [price, setPrice] = useState<number | null>(null);
  useEffect(() => {
    if (!open) return;
    setLine("");
    setPrice(null);
  }, [open]);
  const save = useAction(() => api.post(spath(bid, "/price-list"), { line: line.trim(), price_minor: price }), {
    invalidate: touched(bid),
    success: "Added to your price list",
    onSuccess: onClose,
  });
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add to your price list"
      submit="Add it"
      pending={save.isPending}
      disabled={!line.trim() || !price}
      onSubmit={() => save.mutate()}
    >
      <Field label="What it is" hint="As the customer should read it, with how much of it: “House blend, 1 kg bag”.">
        {(id) => <Input id={id} maxLength={300} value={line} onChange={(e) => setLine(e.target.value)} />}
      </Field>
      <Field label="Price for one, before tax">
        {(id) => <MoneyInput id={id} value={price} onChange={setPrice} currency={currency} />}
      </Field>
    </FormSheet>
  );
}

function ChangePrice({
  bid,
  currency,
  line,
  onClose,
}: {
  bid: string;
  currency: string;
  line: PriceLine | null;
  onClose: () => void;
}) {
  const [price, setPrice] = useState<number | null>(null);
  const [why, setWhy] = useState("");
  // biome-ignore lint/correctness/useExhaustiveDependencies: an empty form for each thing whose price changes
  useEffect(() => {
    setPrice(null);
    setWhy("");
  }, [line?.line]);
  const save = useAction(
    () =>
      api.post<{ decision_id: string }>(bpath(bid, "/strategy/pricing/changes"), {
        line: line?.line,
        new_minor: price,
        why: why.trim() || undefined,
      }),
    {
      invalidate: touched(bid),
      success: "Waiting for your yes. The price stays as it is until then.",
      onSuccess: onClose,
    },
  );
  return (
    <FormSheet
      open={!!line}
      onClose={onClose}
      title="Change the price"
      subtitle={line ? `${line.line}, now ${formatMoney(line.price_minor, currency)}` : undefined}
      submit="Ask for a yes"
      pending={save.isPending}
      disabled={!price || price === line?.price_minor}
      onSubmit={() => save.mutate()}
    >
      <Field label="New price for one, before tax">
        {(id) => <MoneyInput id={id} value={price} onChange={setPrice} currency={currency} />}
      </Field>
      <Field label="Why" hint="Shown with the question. You can leave it empty.">
        {(id) => (
          <Input
            id={id}
            maxLength={300}
            placeholder="Beans cost more this season"
            value={why}
            onChange={(e) => setWhy(e.target.value)}
          />
        )}
      </Field>
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ two limits */

function Limits({ bid, s }: { bid: string; s: SalesSettings }) {
  const [open, setOpen] = useState(false);
  const [discount, setDiscount] = useState("");
  const [days, setDays] = useState("");
  // biome-ignore lint/correctness/useExhaustiveDependencies: start from what is saved each time the sheet opens
  useEffect(() => {
    if (!open) return;
    setDiscount(String(s.max_discount_bp / 100));
    setDays(String(s.stale_days));
  }, [open]);
  const bp = toShare(discount, 90);
  const n = /^\d+$/.test(days) && Number(days) >= 1 && Number(days) <= 365 ? Number(days) : null;
  const save = useAction(() => api.patch(spath(bid, "/settings"), { max_discount_bp: bp, stale_days: n }), {
    invalidate: touched(bid),
    success: "Saved",
    onSuccess: () => setOpen(false),
  });
  return (
    <Section
      title="Your rules"
      action={
        <Button size="sm" onClick={() => setOpen(true)}>
          Change
        </Button>
      }
    >
      <ul className="space-y-1.5 text-sm text-foreground/80">
        <li>{`Anyone on your team can give up to ${share(s.max_discount_bp)} off. Above that only the owner can.`}</li>
        <li>
          {s.stale_days === 1
            ? "A deal counts as stuck after 1 day at the same stage."
            : `A deal counts as stuck after ${s.stale_days} days at the same stage.`}
        </li>
      </ul>
      <FormSheet
        open={open}
        onClose={() => setOpen(false)}
        title="Your rules"
        submit="Save"
        pending={save.isPending}
        disabled={bp === null || n === null}
        onSubmit={() => save.mutate()}
      >
        <Field label="Largest discount without the owner, in %" error={bp === null ? "A number from 0 to 90." : null}>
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
        <Field
          label="A deal is stuck after how many days"
          hint="Days at the same stage before it shows as slipping."
          error={n === null ? "A number of days from 1 to 365." : null}
        >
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
      </FormSheet>
    </Section>
  );
}
