/** Is this signed permission real, whose is it, and what may their AI agree to? No sign-in. */
import { CircleCheck, CircleX } from "lucide-react";
import { useState } from "react";
import { Facts } from "@/components/kit";
import { Button, Card, Field, Textarea } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { formatDate, formatMoney, sentence } from "@/lib/format";
import { useAction } from "@/lib/queries";

interface Claims {
  kind: string;
  exp?: number;
  currency?: string | null;
  may_discuss?: string[];
  sell_floor_minor?: number | null;
  buy_ceiling_minor?: number | null;
  max_days?: number | null;
  action?: string;
  payee?: string | null;
  amount_minor?: number | null;
  approved_at?: string | null;
}
interface Answer {
  business: string | null;
  claims: Claims;
}

const day = (iso: string) => formatDate(iso, { day: "numeric", month: "long", year: "numeric" });

function rows(c: Claims): [string, string | null][] {
  const money = (n: number | null | undefined) => (n == null || !c.currency ? null : formatMoney(n, c.currency));
  const until: [string, string | null] = ["In force until", c.exp ? day(new Date(c.exp * 1000).toISOString()) : null];
  if (c.kind === "cart")
    return [
      ["For", c.action ? sentence(c.action.split(".").pop() ?? c.action) : null],
      ["Paid to", c.payee ?? null],
      ["Amount", money(c.amount_minor)],
      ["Approved by a person", c.approved_at ? day(c.approved_at) : null],
      until,
    ];
  return [
    ["May talk about", c.may_discuss?.length ? c.may_discuss.join(", ") : "Everything the business offers"],
    ["Never sells below", money(c.sell_floor_minor) ?? "No limit set"],
    ["Never pays above", money(c.buy_ceiling_minor) ?? "No limit set"],
    ["Longest job", c.max_days == null ? "No limit set" : c.max_days === 1 ? "1 day" : `${c.max_days} days`],
    until,
  ];
}

export function Page() {
  const [token, setToken] = useState("");
  const [good, setGood] = useState<Answer | null>(null);
  const [bad, setBad] = useState<string | null>(null);
  const check = useAction(async () => {
    setGood(null);
    setBad(null);
    try {
      setGood(await api.post<Answer>("/api/v1/public/mandates/verify", { token: token.trim() }));
    } catch (e) {
      // "Not real" is an answer to the question. Anything else is ours to say sorry for.
      if (e instanceof ApiError && e.status === 422) setBad(errorMessage(e));
      else throw e;
    }
  });
  return (
    <main className="mx-auto w-full max-w-xl px-4 py-8 sm:py-14">
      <Card className="px-6 py-7 sm:px-8">
        <h1 className="text-[24px] font-bold leading-tight tracking-[-0.02em]">Check a signed permission</h1>
        <p className="mt-2 text-[15px] text-text-2">
          An AI that speaks for a business can carry a signed permission that says how far it may go. Paste it here to
          see if it is real, whose it is, and what it allows.
        </p>
        <form
          className="mt-5 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (token.trim().length >= 10) check.mutate();
          }}
        >
          <Field label="The signed permission" hint="A long line of letters and numbers with two dots in it.">
            {(id) => (
              <Textarea
                id={id}
                spellCheck={false}
                maxLength={4000}
                className="min-h-28 font-mono text-[13px] break-all"
                value={token}
                onChange={(e) => {
                  setToken(e.target.value);
                  setGood(null);
                  setBad(null);
                }}
              />
            )}
          </Field>
          <Button type="submit" variant="primary" loading={check.isPending} disabled={token.trim().length < 10}>
            Check it
          </Button>
        </form>
        <div role="status" className="mt-6 empty:hidden">
          {bad ? (
            <div className="flex gap-3 rounded-[14px] bg-[var(--critical-soft)] px-4 py-3 text-[14.5px]">
              <CircleX className="mt-0.5 size-5 shrink-0 text-critical" aria-hidden />
              <p>
                <span className="font-semibold">Don't rely on it.</span> {bad}.
              </p>
            </div>
          ) : null}
          {good ? (
            <>
              <div className="mb-3 flex gap-3 rounded-[14px] bg-[var(--good-soft)] px-4 py-3 text-[14.5px]">
                <CircleCheck className="mt-0.5 size-5 shrink-0 text-good" aria-hidden />
                <p>
                  <span className="font-semibold">It is real and in force.</span>{" "}
                  {good.business
                    ? `Signed by ${good.business}. Make sure that is who you are dealing with.`
                    : "The business that signed it is no longer here."}
                </p>
              </div>
              <Facts rows={rows(good.claims)} />
              {good.claims.kind === "cart" ? null : (
                <p className="mt-3 text-[13.5px] text-muted">
                  It lets their AI talk within these limits. An agreement still needs a person's signature.
                </p>
              )}
            </>
          ) : null}
        </div>
      </Card>
      <p className="mt-4 text-center text-[12.5px] text-muted">Checked by {BRAND.name}</p>
    </main>
  );
}
