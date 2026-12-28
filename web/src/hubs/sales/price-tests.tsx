/** Trying another price: half of the new proposals get it, and the one that earns more wins. */

import { useEffect, useState } from "react";
import { FormSheet, Loaded, MoneyInput, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState, Field, Input, Select } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { LARGEST_TEST_PRICE, touched } from "./data";
import { decisionPath } from "./links";
import { Go, Pill } from "./parts";
import type { PriceLine, PriceTest } from "./types";
import { testWord } from "./words";

const needed = (n: number) =>
  n === 1 ? "Ends when 1 deal has closed at each price." : `Ends when ${n} deals have closed at each price.`;

function outcome(t: PriceTest, currency: string): string {
  const per = t.result?.revenue_per_closed_minor;
  if (per?.current === undefined || per.test === undefined) return "It is finished.";
  const now = formatMoney(per.current, currency);
  const tried = formatMoney(per.test, currency);
  return t.result?.winner === "test"
    ? `The new price earned more: ${tried} for each closed deal, against ${now}.`
    : `The usual price holds: ${now} for each closed deal, against ${tried} at the new price.`;
}

export function PriceTests({
  bid,
  currency,
  canStart,
  onStart,
}: {
  bid: string;
  currency: string;
  canStart: boolean;
  onStart: () => void;
}) {
  const tests = useApi<{ items: PriceTest[] }>(bpath(bid, "/strategy/pricing/tests"));
  const stop = useAction((id: string) => api.post(bpath(bid, `/strategy/pricing/tests/${id}/stop`)), {
    invalidate: touched(bid),
    success: "Test stopped",
  });
  const end = async (t: PriceTest) => {
    const yes = await ask({
      title: `Stop the test on “${t.line}”?`,
      body: "New proposals go back to the usual price, and the test gives no answer.",
      confirmLabel: "Stop the test",
      destructive: true,
    });
    if (yes) stop.mutate(t.id);
  };
  return (
    <Section
      title="Price tests"
      subtitle="Half of your new proposals get the other price. One deal always sees one price."
      action={
        canStart ? (
          <Button size="sm" onClick={onStart}>
            Start a test
          </Button>
        ) : null
      }
      flush
    >
      <Loaded query={tests} rows={2}>
        {({ items }) =>
          items.length ? (
            <ul className="divide-y divide-border border-t border-border">
              {items.map((t) => (
                <li key={t.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3">
                  <div className="min-w-0 flex-1 basis-56 text-sm">
                    <p className="font-medium break-words">{t.line}</p>
                    <p className="tabular">
                      {`${formatMoney(t.current_minor, currency)} against ${formatMoney(t.test_minor, currency)}`}
                    </p>
                    <p className="text-[13px] text-muted-foreground">
                      {t.status === "running"
                        ? needed(t.min_deals)
                        : t.status === "done"
                          ? outcome(t, currency)
                          : "It ended without an answer."}
                    </p>
                    {t.decision_id ? (
                      <CardHere
                        bid={bid}
                        id={t.decision_id}
                        className="mt-2"
                        otherwise={
                          <Go to={decisionPath(bid, t.decision_id)} className="text-[13px]">
                            See the price change it led to
                          </Go>
                        }
                      />
                    ) : null}
                  </div>
                  <div className="flex items-center gap-2">
                    <Pill word={testWord(t.status)} />
                    {t.status === "running" ? (
                      <Button size="sm" variant="ghost" disabled={stop.isPending} onClick={() => end(t)}>
                        Stop
                      </Button>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              title="No price tests yet"
              body={
                canStart
                  ? "Not sure what to charge? Try another price on half of your new proposals and see which earns more."
                  : "Put something on your price list first, then try another price for it."
              }
            />
          )
        }
      </Loaded>
    </Section>
  );
}

export function StartTest({
  bid,
  lines,
  currency,
  line,
  onClose,
}: {
  bid: string;
  lines: PriceLine[];
  currency: string;
  /** The line the test starts from; null keeps the sheet closed. */
  line: string | null;
  onClose: () => void;
}) {
  const [picked, setPicked] = useState("");
  const [price, setPrice] = useState<number | null>(null);
  const [deals, setDeals] = useState("20");
  useEffect(() => {
    setPicked(line ?? "");
    setPrice(null);
    setDeals("20");
  }, [line]);
  const now = lines.find((l) => l.line === picked);
  const n = /^\d+$/.test(deals) && Number(deals) >= 1 && Number(deals) <= 1000 ? Number(deals) : null;
  const tooLarge = price !== null && price > LARGEST_TEST_PRICE;
  const same = price !== null && price === now?.price_minor;
  const save = useAction(
    () => api.post(bpath(bid, "/strategy/pricing/tests"), { line: picked, test_minor: price, min_deals: n }),
    { invalidate: touched(bid), success: "The test is running", onSuccess: onClose },
  );
  return (
    <FormSheet
      open={line !== null}
      onClose={onClose}
      title="Try another price"
      subtitle="It starts with the next proposal. Prices already sent don't change."
      submit="Start the test"
      pending={save.isPending}
      disabled={!now || !price || tooLarge || same || n === null}
      onSubmit={() => save.mutate()}
    >
      <Field label="What" hint={now ? `Now ${formatMoney(now.price_minor, currency)}` : null}>
        {(id) => (
          <Select id={id} value={picked} onChange={(e) => setPicked(e.target.value)}>
            {lines
              .filter((l) => !l.testing)
              .map((l) => (
                <option key={l.line} value={l.line}>
                  {l.line}
                </option>
              ))}
          </Select>
        )}
      </Field>
      <Field
        label="The other price, before tax"
        error={tooLarge ? "That is more than a test can hold." : same ? "That is the price it has now." : null}
      >
        {(id) => <MoneyInput id={id} value={price} onChange={setPrice} currency={currency} />}
      </Field>
      <Field
        label="Closed deals needed at each price"
        hint="More deals give a surer answer and take longer."
        error={n === null ? "A number from 1 to 1000." : null}
      >
        {(id) => (
          <Input
            id={id}
            inputMode="numeric"
            className="w-28 tabular"
            value={deals}
            onChange={(e) => setDeals(e.target.value.replace(/[^\d]/g, "").slice(0, 4))}
          />
        )}
      </Field>
    </FormSheet>
  );
}
