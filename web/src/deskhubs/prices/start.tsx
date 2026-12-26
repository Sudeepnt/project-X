/** Start a test: today's price against one to three others. */
import { Plus, X } from "lucide-react";
import { useEffect, useState } from "react";
import { FormSheet } from "@/components/kit";
import { Button, Field, Input } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { useAction } from "@/lib/queries";
import type { Plan } from "./types";
import { TESTS, usd } from "./words";

interface Row {
  id: number;
  price: string;
  product: string;
}
const blank = (id: number): Row => ({ id, price: "", product: "" });
const whole = (text: string): number | null => (/^\d{1,6}$/.test(text.trim()) ? Number(text.trim()) : null);

export function StartSheet({ plan, onClose }: { plan: Plan | undefined; onClose: () => void }) {
  const [rows, setRows] = useState<Row[]>([blank(1)]);
  const [least, setLeast] = useState("100");
  const key = plan?.key;
  useEffect(() => {
    if (!key) return;
    setRows([blank(1)]);
    setLeast("100");
  }, [key]);
  const prices = rows.map((r) => whole(r.price));
  const bad = (i: number): string | null => {
    const p = prices[i];
    if (!rows[i]?.price.trim()) return null;
    if (p == null || p < 1 || p > 100_000) return "A whole number of dollars, from 1 to 100,000";
    if (p === plan?.price_usd_month) return "This is today's price, which is in the test already";
    if (prices.indexOf(p) !== i) return "This price is in the test already";
    return null;
  };
  const enough = whole(least);
  const ok = rows.every((r, i) => r.price.trim() && !bad(i)) && enough != null && enough >= 20 && enough <= 100_000;
  const start = useAction(
    () =>
      api.post(TESTS, {
        plan: plan?.key,
        min_per_arm: enough,
        arms: [
          { name: "Today's price", price_usd_month: plan?.price_usd_month },
          ...rows.map((r, i) => ({
            name: usd(prices[i] ?? 0),
            price_usd_month: prices[i],
            product_id: r.product.trim() || null,
          })),
        ],
      }),
    { invalidate: [TESTS], success: "The test is running", onSuccess: onClose },
  );
  const submit = async () => {
    const unpaid = rows.some((r) => !r.product.trim());
    const sure = await ask({
      title: `Start testing the ${plan?.name} plan?`,
      body: `From now on, a business that looks at this plan for the first time sees ${rows.length === 1 ? "one of two prices" : `one of ${rows.length + 1} prices`} and keeps it. Businesses that already pay see no change.${unpaid ? " A price without a product at the payments company is only shown: people would still be charged the plan's usual price." : ""}`,
      confirmLabel: "Start the test",
    });
    if (sure) start.mutate();
  };
  const change = (id: number, part: Partial<Row>) => setRows(rows.map((r) => (r.id === id ? { ...r, ...part } : r)));
  return (
    <FormSheet
      open={!!plan}
      onClose={onClose}
      title={`Test the ${plan?.name ?? ""} plan's price`}
      subtitle={`Today's price, ${usd(plan?.price_usd_month ?? 0)} a month, is always one of the prices.`}
      submit="Start the test"
      pending={start.isPending}
      disabled={!ok}
      onSubmit={submit}
    >
      {rows.map((r, i) => (
        <fieldset key={r.id} className="rounded-[14px] bg-fill-2 p-4">
          <legend className="sr-only">Other price {i + 1}</legend>
          <div className="flex items-start justify-between gap-2">
            <Field label="Other price, in US dollars a month" error={bad(i)} className="flex-1">
              {(id) => (
                <Input
                  id={id}
                  inputMode="numeric"
                  className="tabular"
                  value={r.price}
                  onChange={(e) => change(r.id, { price: e.target.value })}
                />
              )}
            </Field>
            {rows.length > 1 ? (
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Leave out price ${i + 1}`}
                icon={<X className="size-4" />}
                onClick={() => setRows(rows.filter((x) => x.id !== r.id))}
              />
            ) : null}
          </div>
          <Field
            label="Its product at the payments company"
            hint="The product's id there, so people are really charged this price. Without it the price is only shown and can't be used later."
            className="mt-3"
          >
            {(id) => (
              <Input
                id={id}
                maxLength={200}
                autoComplete="off"
                value={r.product}
                onChange={(e) => change(r.id, { product: e.target.value })}
              />
            )}
          </Field>
        </fieldset>
      ))}
      {rows.length < 3 ? (
        <Button
          size="sm"
          variant="ghost"
          icon={<Plus className="size-4" />}
          onClick={() => setRows([...rows, blank(Math.max(...rows.map((r) => r.id)) + 1)])}
        >
          Add another price
        </Button>
      ) : null}
      <Field
        label="Businesses to wait for, at each price"
        hint="At least 20. With fewer, a good week can look like a better price."
        error={enough == null || enough < 20 || enough > 100_000 ? "A whole number, 20 or more" : null}
      >
        {(id) => (
          <Input
            id={id}
            inputMode="numeric"
            className="tabular"
            value={least}
            onChange={(e) => setLeast(e.target.value)}
          />
        )}
      </Field>
    </FormSheet>
  );
}
