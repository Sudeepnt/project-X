/** Set-up: what is printed on invoices, how tax is counted, when reminders go, and the accountant's app. */
import { X } from "lucide-react";
import { useEffect, useState } from "react";
import { Loaded, Section } from "@/components/kit";
import { Button, Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatNumber, sentence } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { AccountantApp } from "./accountant";
import type { Settings } from "./types";

type Draft = {
  legal_name: string;
  address: string;
  tax_number: string;
  service_code: string;
  payment_details: string;
  invoice_prefix: string;
  payment_terms_days: string;
  tax_name: string;
  tax_percent: string;
  tax_period: string;
  tax_due_day: string;
  dunning_days: number[];
  escalate_after_days: string;
};

const toDraft = (s: Settings): Draft => ({
  legal_name: s.legal_name ?? "",
  address: s.address ?? "",
  tax_number: s.tax_number ?? "",
  service_code: s.service_code ?? "",
  payment_details: s.payment_details ?? "",
  invoice_prefix: s.invoice_prefix ?? "",
  payment_terms_days: String(s.payment_terms_days ?? ""),
  tax_name: s.tax_name ?? "",
  tax_percent: String((s.tax_rate_bp ?? 0) / 100),
  tax_period: s.tax_period ?? "monthly",
  tax_due_day: String(s.tax_due_day ?? ""),
  dunning_days: s.dunning_days ?? [],
  escalate_after_days: String(s.escalate_after_days ?? ""),
});

/** Only what was changed goes to the server, in the server's own shape. */
function changes(d: Draft, s: Settings): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  const text = (key: "legal_name" | "address" | "payment_details" | "invoice_prefix" | "tax_name") => {
    if (d[key].trim() !== (s[key] ?? "")) out[key] = d[key].trim();
  };
  for (const k of ["legal_name", "address", "payment_details", "invoice_prefix", "tax_name"] as const) text(k);
  if (d.tax_number.trim() !== (s.tax_number ?? "")) out.tax_number = d.tax_number.trim() || null;
  if (d.service_code.trim() !== (s.service_code ?? "")) out.service_code = d.service_code.trim() || null;
  const whole = (key: "payment_terms_days" | "tax_due_day" | "escalate_after_days") => {
    const n = Number(d[key]);
    if (d[key] !== "" && Number.isFinite(n) && n !== s[key]) out[key] = Math.round(n);
  };
  for (const k of ["payment_terms_days", "tax_due_day", "escalate_after_days"] as const) whole(k);
  const bp = Math.round(Number(d.tax_percent) * 100);
  if (d.tax_percent !== "" && Number.isFinite(bp) && bp !== s.tax_rate_bp) out.tax_rate_bp = bp;
  if (d.tax_period !== s.tax_period) out.tax_period = d.tax_period;
  if (d.dunning_days.join(",") !== (s.dunning_days ?? []).join(",")) out.dunning_days = d.dunning_days;
  return out;
}

const PERIODS: Record<string, string> = { monthly: "Every month", quarterly: "Every three months" };

function SettingsForm({ bid, saved }: { bid: string; saved: Settings }) {
  const [d, setD] = useState<Draft>(() => toDraft(saved));
  const [addDay, setAddDay] = useState("");
  // biome-ignore lint/correctness/useExhaustiveDependencies: follow what the server saved, not every render
  useEffect(() => setD(toDraft(saved)), [JSON.stringify(saved)]);
  const set = (key: keyof Draft) => (e: { target: { value: string } }) => setD({ ...d, [key]: e.target.value });
  const changed = changes(d, saved);
  const dirty = Object.keys(changed).length > 0;
  const save = useAction(() => api.put<Settings>(bpath(bid, "/finance/settings"), changed), {
    invalidate: [bpath(bid, "/finance/settings")],
    success: "Saved",
  });
  const day = Number(addDay);
  const canAddDay =
    addDay !== "" && day >= 1 && day <= 120 && d.dunning_days.length < 6 && !d.dunning_days.includes(day);
  const periods = Object.keys(PERIODS).includes(d.tax_period)
    ? Object.keys(PERIODS)
    : [...Object.keys(PERIODS), d.tax_period];
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (Object.keys(changed).length) save.mutate();
      }}
    >
      <Section
        title="On your invoices"
        subtitle="Who the invoice is from and how a customer pays it, as printed on every invoice."
      >
        <div className="grid gap-4 md:grid-cols-2">
          <Field label="The business's legal name">
            {(id) => <Input id={id} value={d.legal_name} onChange={set("legal_name")} maxLength={200} />}
          </Field>
          <Field
            label="Tax number"
            hint={
              saved.state
                ? `Your registration number with the tax office. Registered under area code ${saved.state}, taken from the number.`
                : "Your registration number with the tax office, if you have one."
            }
          >
            {(id) => (
              <Input id={id} value={d.tax_number} onChange={set("tax_number")} maxLength={30} className="uppercase" />
            )}
          </Field>
          <Field label="Address" className="md:col-span-2">
            {(id) => (
              <Textarea id={id} value={d.address} onChange={set("address")} maxLength={1000} className="min-h-20" />
            )}
          </Field>
          <Field
            label="How to pay by transfer"
            hint="The bank, the account number and anything else a customer needs to send the money."
            className="md:col-span-2"
          >
            {(id) => (
              <Textarea
                id={id}
                value={d.payment_details}
                onChange={set("payment_details")}
                maxLength={1000}
                className="min-h-20"
              />
            )}
          </Field>
          <Field label="Invoice numbers start with" hint="For example INV- gives INV-00001.">
            {(id) => (
              <Input
                id={id}
                value={d.invoice_prefix}
                onChange={set("invoice_prefix")}
                maxLength={12}
                className="w-40"
              />
            )}
          </Field>
          <Field label="Days a customer has to pay" hint="From 0 to 180.">
            {(id) => (
              <Input
                id={id}
                inputMode="numeric"
                value={d.payment_terms_days}
                onChange={set("payment_terms_days")}
                className="w-24"
              />
            )}
          </Field>
          <Field
            label="Service code"
            hint="A 4 to 8 digit code some tax offices want on every invoice line. Leave empty if yours does not."
          >
            {(id) => (
              <Input
                id={id}
                inputMode="numeric"
                value={d.service_code}
                onChange={set("service_code")}
                maxLength={8}
                className="w-40"
              />
            )}
          </Field>
        </div>
      </Section>

      <Section title="Tax" subtitle="The tax added to your invoices, and when its return is due.">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="What the tax is called">
            {(id) => <Input id={id} value={d.tax_name} onChange={set("tax_name")} maxLength={20} />}
          </Field>
          <Field label="Rate, in percent" hint="From 0 to 50.">
            {(id) => (
              <Input id={id} inputMode="decimal" value={d.tax_percent} onChange={set("tax_percent")} className="w-24" />
            )}
          </Field>
          <Field label="A return is due">
            {(id) => (
              <Select id={id} value={d.tax_period} onChange={set("tax_period")}>
                {periods.map((p) => (
                  <option key={p} value={p}>
                    {PERIODS[p] ?? sentence(p)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="On this day of the next month" hint="From 1 to 28.">
            {(id) => (
              <Input id={id} inputMode="numeric" value={d.tax_due_day} onChange={set("tax_due_day")} className="w-24" />
            )}
          </Field>
        </div>
      </Section>

      <Section
        title="Reminders for late invoices"
        subtitle="When a customer has not paid, a reminder is sent on these days after the due date."
      >
        <div className="grid gap-5 md:grid-cols-2">
          <div>
            <p className="mb-1.5 text-[13px] font-medium text-foreground/80">Days late on which a reminder goes</p>
            <ul className="mb-3 flex flex-wrap gap-2">
              {d.dunning_days.length ? (
                d.dunning_days.map((n) => (
                  <li
                    key={n}
                    className="inline-flex items-center gap-1 rounded-full bg-muted py-1 ps-3 pe-1 text-[13px]"
                  >
                    {n === 1 ? "1 day" : `${formatNumber(n)} days`}
                    <button
                      type="button"
                      aria-label={n === 1 ? "Remove the reminder at 1 day" : `Remove the reminder at ${n} days`}
                      className="rounded-full p-1 text-muted-foreground hover:bg-accent hover:text-foreground"
                      onClick={() => setD({ ...d, dunning_days: d.dunning_days.filter((x) => x !== n) })}
                    >
                      <X className="size-3.5" aria-hidden />
                    </button>
                  </li>
                ))
              ) : (
                <li className="text-sm text-muted-foreground">No reminders are sent.</li>
              )}
            </ul>
            <Field label="Add a day" hint="From 1 to 120 days late. Up to six reminders.">
              {(id) => (
                <span className="flex items-center gap-2">
                  <Input
                    id={id}
                    inputMode="numeric"
                    value={addDay}
                    onChange={(e) => setAddDay(e.target.value.replace(/\D/g, ""))}
                    className="w-24"
                  />
                  <Button
                    disabled={!canAddDay}
                    onClick={() => {
                      setD({ ...d, dunning_days: [...d.dunning_days, day].sort((a, b) => a - b) });
                      setAddDay("");
                    }}
                  >
                    Add
                  </Button>
                </span>
              )}
            </Field>
          </div>
          <Field
            label="Days late before it is raised to you"
            hint="After this many days a late invoice is put in front of you instead of another reminder. From 7 to 365."
          >
            {(id) => (
              <Input
                id={id}
                inputMode="numeric"
                value={d.escalate_after_days}
                onChange={set("escalate_after_days")}
                className="w-24"
              />
            )}
          </Field>
        </div>
      </Section>

      <div
        className={cn(
          "mb-5 flex flex-wrap items-center justify-end gap-3 rounded-xl px-4 py-3",
          dirty ? "sticky bottom-3 z-10 bg-popover shadow-md ring-1 ring-border" : "bg-muted",
        )}
      >
        <span className="text-[13px] text-muted-foreground">
          {Object.keys(changed).length
            ? "You have changes that are not saved."
            : "Everything is saved. Only the owner can change these."}
        </span>
        <Button
          type="button"
          variant="ghost"
          disabled={!Object.keys(changed).length}
          onClick={() => setD(toDraft(saved))}
        >
          Undo changes
        </Button>
        <Button type="submit" variant="primary" loading={save.isPending} disabled={!Object.keys(changed).length}>
          Save
        </Button>
      </div>
    </form>
  );
}

export function SetupTab({ bid }: { bid: string }) {
  const settings = useApi<Settings>(bpath(bid, "/finance/settings"));
  return (
    <>
      <Loaded query={settings} rows={3}>
        {(s) => <SettingsForm bid={bid} saved={s} />}
      </Loaded>
      <AccountantApp bid={bid} />
    </>
  );
}
