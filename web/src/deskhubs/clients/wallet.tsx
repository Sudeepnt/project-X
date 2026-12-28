/** What pays for help from our people: the checks in their plan, then the money they paid in. Staff can correct it. */
import { useState } from "react";
import { Facts, FormSheet, MoneyInput, Section } from "@/components/kit";
import { Badge, Button, Field, Segmented, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { checksLeft } from "@/lib/checks";
import { formatDateTime, formatMoney, formatNumber, sentence } from "@/lib/format";
import { useAction } from "@/lib/queries";
import type { Client } from "./types";
import { CLIENTS, entrySign, entryWord } from "./words";

const STATE: Record<string, { word: string; tone: "good" | "warning" | "critical"; says: string }> = {
  enough: { word: "Enough", tone: "good", says: "It can pay for work they send us." },
  low: { word: "Running low", tone: "warning", says: "It covers only a few more pieces of work." },
  empty: {
    word: "Can't pay for work",
    tone: "critical",
    says: "Work they send us stays with the owner until they add money or their plan's new checks come.",
  },
};

export function WalletCard({ c }: { c: Client }) {
  const [open, setOpen] = useState(false);
  const w = c.wallet;
  const state = STATE[w.state] ?? { word: sentence(w.state), tone: "warning" as const, says: "" };
  const cur = w.currency ?? "USD";
  return (
    <Section
      title="Help wallet"
      subtitle="What pays for our people: the checks in their plan first, then money they paid in ahead."
      action={
        c.staff ? (
          <Button size="sm" onClick={() => setOpen(true)}>
            Correct it
          </Button>
        ) : null
      }
    >
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge tone={state.tone}>{state.word}</Badge>
        <span className="text-foreground/80">{state.says}</span>
      </div>
      {c.staff ? (
        <>
          <div className="mt-3">
            <Facts
              rows={[
                ["Checks in their plan", w.included ? checksLeft(w.included) : null],
                ["In the wallet", formatMoney(w.balance_minor, cur)],
                ["Set aside for open work", formatMoney(w.held_minor, cur)],
                ["Free to use", formatMoney(w.available_minor, cur)],
                ["Price of one piece of work", formatMoney(w.touch_price_minor, cur)],
                ["Pieces of work they can send now", formatNumber(w.touches_left)],
              ]}
            />
          </div>
          <h3 className="mt-4 mb-1 text-[13px] font-semibold text-foreground/80">Lately</h3>
          {w.entries?.length ? (
            <ul className="divide-y divide-border text-sm">
              {w.entries.map((e) => (
                <li key={e.id} className="flex items-baseline justify-between gap-4 py-2">
                  <span className="min-w-0">
                    <span className="block">{entryWord(e.kind)}</span>
                    {e.note ? <span className="block text-[13px] break-words text-foreground/80">{e.note}</span> : null}
                    <span className="block text-xs text-muted-foreground">{formatDateTime(e.at)}</span>
                  </span>
                  <span className="tabular whitespace-nowrap">
                    {entrySign(e.kind)}
                    {formatMoney(e.amount_minor, cur)}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">Nothing has moved yet.</p>
          )}
          <Correct c={c} currency={cur} open={open} onClose={() => setOpen(false)} />
        </>
      ) : null}
    </Section>
  );
}

function Correct({ c, currency, open, onClose }: { c: Client; currency: string; open: boolean; onClose: () => void }) {
  const [way, setWay] = useState<"add" | "take">("add");
  const [amount, setAmount] = useState<number | null>(null);
  const [why, setWhy] = useState("");
  const close = () => {
    setWay("add");
    setAmount(null);
    setWhy("");
    onClose();
  };
  const save = useAction(
    () =>
      api.post(`/api/v1/bench/wallets/${c.business_id}/adjust`, {
        amount_minor: way === "add" ? amount : -(amount ?? 0),
        note: why.trim(),
      }),
    { invalidate: [CLIENTS], success: "The wallet is corrected", onSuccess: close },
  );
  const submit = async () => {
    const money = formatMoney(amount, currency);
    const after = formatMoney((c.wallet.balance_minor ?? 0) + (way === "add" ? 1 : -1) * (amount ?? 0), currency);
    const sure = await ask({
      title: way === "add" ? `Add ${money} to ${c.name}'s wallet?` : `Take ${money} out of ${c.name}'s wallet?`,
      body: `The wallet will hold ${after}. The owner can see this and the reason you gave, and it stays on the record with your name.`,
      confirmLabel: way === "add" ? "Add it" : "Take it out",
      destructive: way === "take",
    });
    if (sure) save.mutate();
  };
  return (
    <FormSheet
      open={open}
      onClose={close}
      title="Correct the help wallet"
      subtitle="To pay for a mistake of ours, or to put a wrong amount right. Nobody's card is charged."
      submit={way === "add" ? "Add money" : "Take money out"}
      pending={save.isPending}
      disabled={!amount || why.trim().length < 3}
      onSubmit={submit}
    >
      <Segmented
        value={way}
        onChange={setWay}
        options={[
          { value: "add", label: "Add money" },
          { value: "take", label: "Take money out" },
        ]}
      />
      <Field label="How much">
        {(id) => <MoneyInput id={id} value={amount} onChange={setAmount} currency={currency} required />}
      </Field>
      <Field label="Why" hint="The owner reads this beside the amount.">
        {(id) => (
          <Textarea
            id={id}
            required
            minLength={3}
            maxLength={300}
            value={why}
            onChange={(e) => setWhy(e.target.value)}
          />
        )}
      </Field>
    </FormSheet>
  );
}
