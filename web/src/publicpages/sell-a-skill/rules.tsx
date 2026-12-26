/** The dates a country's skill puts in the calendar. */
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button, Field, Input, Select } from "@/components/ui";
import type { Rule } from "./types";

type Every = "month" | "quarter" | "year";
const every = (r: Rule): Every => (r.quarterly_offset_days != null ? "quarter" : r.yearly?.length ? "year" : "month");
const START: Record<Every, Partial<Rule>> = {
  month: { monthly_day: 15, quarterly_offset_days: null, yearly: [] },
  quarter: { monthly_day: null, quarterly_offset_days: 30, yearly: [] },
  year: { monthly_day: null, quarterly_offset_days: null, yearly: [[3, 31]] },
};
const KINDS = [
  ["filing", "A return to send"],
  ["payment", "A payment"],
  ["year_end", "A year-end form"],
  ["registration", "A registration or licence"],
];
const AREAS = [
  ["tax", "Tax"],
  ["payroll", "Payroll"],
  ["legal", "Legal"],
  ["admin", "Office"],
];
const MONTHS = Array.from({ length: 12 }, (_, i) =>
  new Date(Date.UTC(2001, i, 1)).toLocaleDateString(undefined, { month: "long", timeZone: "UTC" }),
);
/** A short name for the rule, which the server needs and nobody has to read. */
const keyOf = (title: string, i: number) =>
  `${title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 34)}_${i + 1}`.replace(/^_/, "rule_");

export function Rules({ rules, onChange }: { rules: Rule[]; onChange: (r: Rule[]) => void }) {
  const put = (i: number, part: Partial<Rule>) => onChange(rules.map((r, n) => (n === i ? { ...r, ...part } : r)));
  return (
    <div className="mt-5">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-[14px] font-semibold">Dates</h3>
        <Button
          size="sm"
          icon={<Plus className="size-4" aria-hidden />}
          onClick={() =>
            onChange([
              ...rules,
              { key: keyOf("", rules.length), title: "", authority: "", area: "tax", kind: "filing", ...START.month },
            ])
          }
        >
          Add a date
        </Button>
      </div>
      <ul className="mt-3 space-y-4">
        {rules.map((r, i) => {
          const how = every(r);
          const [month, day] = r.yearly?.[0] ?? [3, 31];
          return (
            // biome-ignore lint/suspicious/noArrayIndexKey: every field is held above, so a row carries nothing of its own
            <li key={i} className="grid gap-3 rounded-[14px] bg-fill-2 p-4 sm:grid-cols-2">
              <Field label="What is due">
                {(id) => (
                  <Input
                    id={id}
                    maxLength={200}
                    value={r.title}
                    onChange={(e) => put(i, { title: e.target.value, key: keyOf(e.target.value, i) })}
                  />
                )}
              </Field>
              <Field label="To whom">
                {(id) => (
                  <Input
                    id={id}
                    maxLength={200}
                    value={r.authority ?? ""}
                    onChange={(e) => put(i, { authority: e.target.value })}
                  />
                )}
              </Field>
              <Pick label="Kind" value={r.kind ?? "filing"} options={KINDS} onChange={(kind) => put(i, { kind })} />
              <Pick label="Area" value={r.area ?? "tax"} options={AREAS} onChange={(area) => put(i, { area })} />
              <Pick
                label="It comes every"
                value={how}
                options={[
                  ["month", "Month"],
                  ["quarter", "Quarter"],
                  ["year", "Year"],
                ]}
                onChange={(v) => put(i, START[v as Every])}
              />
              {how === "year" ? (
                <div className="grid grid-cols-2 gap-3">
                  <Pick
                    label="Month"
                    value={String(month)}
                    options={MONTHS.map((name, n) => [String(n + 1), name])}
                    onChange={(v) => put(i, { yearly: [[Number(v), day], ...(r.yearly ?? []).slice(1)] })}
                  />
                  <Num
                    label="Day"
                    value={day}
                    most={31}
                    onChange={(v) => put(i, { yearly: [[month, v], ...(r.yearly ?? []).slice(1)] })}
                  />
                </div>
              ) : how === "quarter" ? (
                <Num
                  label="Days after the quarter ends"
                  value={r.quarterly_offset_days ?? 30}
                  most={120}
                  onChange={(v) => put(i, { quarterly_offset_days: v })}
                />
              ) : (
                <Num
                  label="By this day of the month"
                  value={r.monthly_day ?? 15}
                  most={28}
                  onChange={(v) => put(i, { monthly_day: v })}
                />
              )}
              <div className="sm:col-span-2">
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Take out ${r.title || `date ${i + 1}`}`}
                  icon={<Trash2 className="size-4" aria-hidden />}
                  onClick={() => onChange(rules.filter((_, n) => n !== i))}
                >
                  Take out
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Pick({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: string[][];
  onChange: (v: string) => void;
}) {
  return (
    <Field label={label}>
      {(id) => (
        <Select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
          {options.map(([v, word]) => (
            <option key={v} value={v}>
              {word}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}

function Num({
  label,
  value,
  most,
  onChange,
}: {
  label: string;
  value: number;
  most: number;
  onChange: (v: number) => void;
}) {
  const [text, setText] = useState(String(value));
  const n = /^\d+$/.test(text) ? Number(text) : 0;
  const ok = n >= 1 && n <= most;
  return (
    <Field label={label} error={ok ? null : `From 1 to ${most}`}>
      {(id) => (
        <Input
          id={id}
          type="number"
          min={1}
          max={most}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            const v = Number(e.target.value);
            if (Number.isInteger(v) && v >= 1 && v <= most) onChange(v);
          }}
          onBlur={() => setText(String(value))}
        />
      )}
    </Field>
  );
}
