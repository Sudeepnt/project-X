/** A deadline of the business's own: something the starter calendar does not know, that comes round on a pattern. */
import { Plus, X } from "lucide-react";
import { useState } from "react";
import { FormSheet } from "@/components/kit";
import { Button, Field, Input, Segmented, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction } from "@/lib/queries";
import { inRange, legalPaths, NumberInput } from "./parts";
import { AREAS, daysIn, monthWord, RULE_KINDS } from "./words";

type Often = "monthly" | "quarterly" | "yearly";
interface YearDay {
  key: number;
  month: number;
  day: number;
}
let dateNo = 0;
const MONTHS = Array.from({ length: 12 }, (_, i) => i + 1);

/** The server's short name for a rule: made from the title, with an ending so two rules never share one. */
function shortName(title: string): string {
  const base = title
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 32);
  return `${base || "deadline"}-${Math.random().toString(36).slice(2, 7)}`;
}

const BLANK = { title: "", authority: "", area: "tax", kind: "filing", monthly: "", quarterly: "", lead: "14" };

export function AddRule({ bid, open, onClose }: { bid: string; open: boolean; onClose: () => void }) {
  const [f, setF] = useState(BLANK);
  const [often, setOften] = useState<Often>("monthly");
  const [dates, setDates] = useState<YearDay[]>(() => [{ key: ++dateNo, month: 1, day: 31 }]);
  const set = (patch: Partial<typeof BLANK>) => setF((old) => ({ ...old, ...patch }));
  const setDate = (key: number, patch: Partial<YearDay>) =>
    setDates((old) =>
      old.map((d) => {
        if (d.key !== key) return d;
        const next = { ...d, ...patch };
        return { ...next, day: Math.min(next.day, daysIn(next.month)) };
      }),
    );
  const whenOk =
    often === "monthly"
      ? inRange(f.monthly, 1, 28)
      : often === "quarterly"
        ? inRange(f.quarterly, 0, 365)
        : dates.length > 0;
  const ready = f.title.trim().length >= 2 && whenOk && inRange(f.lead, 1, 120);
  const save = useAction(
    () =>
      api.post(bpath(bid, "/compliance/rules"), {
        key: shortName(f.title),
        title: f.title.trim(),
        authority: f.authority.trim(),
        area: f.area,
        kind: f.kind,
        lead_days: Number(f.lead),
        ...(often === "monthly" ? { monthly_day: Number(f.monthly) } : {}),
        ...(often === "quarterly" ? { quarterly_offset_days: Number(f.quarterly) } : {}),
        ...(often === "yearly" ? { yearly: dates.map((d) => [d.month, d.day]) } : {}),
      }),
    {
      invalidate: legalPaths(bid),
      success: "Deadline added. Its next dates are on your list.",
      onSuccess: () => {
        setF(BLANK);
        setDates([{ key: ++dateNo, month: 1, day: 31 }]);
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add your own deadline"
      subtitle="For a filing, payment or renewal that comes round again and again. A licence with one expiry date goes under Licences."
      submit="Add deadline"
      pending={save.isPending}
      disabled={!ready}
      onSubmit={() => save.mutate()}
    >
      <Field label="What is due">
        {(id) => (
          <Input
            id={id}
            required
            maxLength={200}
            placeholder="Local business tax return"
            value={f.title}
            onChange={(e) => set({ title: e.target.value })}
          />
        )}
      </Field>
      <Field label="Who it goes to" hint="The office or body you file with or pay. You can leave this empty.">
        {(id) => (
          <Input id={id} maxLength={200} value={f.authority} onChange={(e) => set({ authority: e.target.value })} />
        )}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="What it is about">
          {(id) => (
            <Select id={id} value={f.area} onChange={(e) => set({ area: e.target.value })}>
              {AREAS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="What it is">
          {(id) => (
            <Select id={id} value={f.kind} onChange={(e) => set({ kind: e.target.value })}>
              {RULE_KINDS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      <div>
        <p className="mb-1.5 text-[13px] font-medium text-foreground/80">How often</p>
        <Segmented
          value={often}
          onChange={setOften}
          options={[
            { value: "monthly", label: "Every month" },
            { value: "quarterly", label: "Every quarter" },
            { value: "yearly", label: "Fixed dates each year" },
          ]}
        />
      </div>
      {often === "monthly" ? (
        <Field
          label="Day of the following month"
          hint="Each month's is due on this day of the month after. Days 1 to 28, so it exists in every month."
          error={f.monthly !== "" && !inRange(f.monthly, 1, 28) ? "A day from 1 to 28." : null}
        >
          {(id) => <NumberInput id={id} min={1} max={28} value={f.monthly} onChange={(v) => set({ monthly: v })} />}
        </Field>
      ) : often === "quarterly" ? (
        <Field
          label="Days after each quarter ends"
          hint="Quarters end on the last day of March, June, September and December. 0 means that very day."
          error={f.quarterly !== "" && !inRange(f.quarterly, 0, 365) ? "Between 0 and 365 days." : null}
        >
          {(id) => (
            <NumberInput id={id} min={0} max={365} value={f.quarterly} onChange={(v) => set({ quarterly: v })} />
          )}
        </Field>
      ) : (
        <fieldset className="space-y-2">
          <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">The dates, every year</legend>
          {dates.map((d, i) => (
            <div key={d.key} className="flex items-center gap-2">
              <Select
                aria-label={`Day of date ${i + 1}`}
                className="w-24"
                value={d.day}
                onChange={(e) => setDate(d.key, { day: Number(e.target.value) })}
              >
                {Array.from({ length: daysIn(d.month) }, (_, n) => n + 1).map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </Select>
              <Select
                aria-label={`Month of date ${i + 1}`}
                className="min-w-0 flex-1"
                value={d.month}
                onChange={(e) => setDate(d.key, { month: Number(e.target.value) })}
              >
                {MONTHS.map((m) => (
                  <option key={m} value={m}>
                    {monthWord(m)}
                  </option>
                ))}
              </Select>
              {dates.length > 1 ? (
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label={`Remove date ${i + 1}`}
                  onClick={() => setDates((old) => old.filter((x) => x.key !== d.key))}
                >
                  <X className="size-4" aria-hidden />
                </Button>
              ) : null}
            </div>
          ))}
          {dates.length < 12 ? (
            <Button
              size="sm"
              icon={<Plus className="size-4" aria-hidden />}
              onClick={() => setDates((old) => [...old, { key: ++dateNo, month: 1, day: 31 }])}
            >
              Add another date
            </Button>
          ) : null}
        </fieldset>
      )}
      <Field
        label="Remind me this many days before"
        hint="From then on it is a task waiting for you."
        error={f.lead !== "" && !inRange(f.lead, 1, 120) ? "Between 1 and 120 days." : null}
      >
        {(id) => <NumberInput id={id} min={1} max={120} value={f.lead} onChange={(v) => set({ lead: v })} />}
      </Field>
    </FormSheet>
  );
}
