/** One detail of an own thing: read as a person reads it, and filled in with the field that fits its type. */
import { ExternalLink } from "lucide-react";
import type { ReactNode } from "react";
import { MoneyInput } from "@/components/kit";
import { Badge, Field, Input, Select, Textarea } from "@/components/ui";
import { formatDateTime, formatDay, formatMoney } from "@/lib/format";
import { currencies } from "@/lib/world";
import type { Detail, Money, OwnMap, Value, Values } from "./types";

type People = OwnMap["people"];
const isMoney = (v: unknown): v is Money => typeof v === "object" && v !== null && "minor" in v;

/** In words, for a list, a card or a sentence. */
export function inWords(d: Detail, value: Value | undefined, people: People): string {
  if (value === null || value === undefined || value === "") return "";
  if (d.type === "money") return isMoney(value) ? formatMoney(value.minor, value.currency) : "";
  if (d.type === "date") return formatDay(String(value));
  if (d.type === "datetime") return formatDateTime(String(value));
  if (d.type === "yes_no") return value ? "Yes" : "No";
  if (d.type === "choice") return d.choices.find((c) => c.key === value)?.title ?? String(value);
  if (d.type === "member") return people.find((p) => p.id === value)?.name ?? "Someone who left the team";
  if (d.type === "number") return Number(value).toLocaleString();
  return String(value);
}

/** The same with what can be pressed: a link, an address, a number to call; and a badge for a choice. */
export function Shown({ detail: d, value, people }: { detail: Detail; value: Value | undefined; people: People }) {
  const text = inWords(d, value, people);
  if (!text) return null;
  const link = "font-medium break-all text-link underline-offset-4 hover:underline";
  if (d.type === "choice") return <Badge tone={d.stands ? "accent" : "neutral"}>{text}</Badge>;
  if (d.type === "email")
    return (
      <a className={link} href={`mailto:${text}`}>
        {text}
      </a>
    );
  if (d.type === "phone")
    return (
      <a className={link} href={`tel:${text.replace(/[^+\d]/g, "")}`}>
        {text}
      </a>
    );
  if (d.type === "link" && /^https?:\/\//i.test(text))
    return (
      <a className={link} href={text} target="_blank" rel="noreferrer noopener">
        {text.replace(/^https?:\/\//i, "").slice(0, 60)}
        <ExternalLink className="ms-1 inline size-3.5" aria-label="opens in a new tab" />
      </a>
    );
  return text;
}

/** What a date-and-time field holds: the moment, on this person's own clock. */
function onClock(value: Value | undefined): string {
  if (!value) return "";
  const at = new Date(String(value));
  if (Number.isNaN(at.getTime())) return "";
  return new Date(at.getTime() - at.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

export function ValueField({
  detail: d,
  value,
  onChange,
  people,
  currency,
  error,
  required = d.required,
}: {
  detail: Detail;
  value: Value | undefined;
  onChange: (v: Value) => void;
  people: People;
  /** The money the business counts in: what a new amount starts with. */
  currency: string;
  error?: string | null;
  required?: boolean;
}) {
  const input = (id: string): ReactNode => {
    const text = typeof value === "string" || typeof value === "number" ? String(value) : "";
    const typed = (type: string, more?: object) => (
      <Input
        id={id}
        type={type}
        required={required}
        value={text}
        onChange={(e) => onChange(e.target.value)}
        {...more}
      />
    );
    switch (d.type) {
      case "long_text":
        return (
          <Textarea
            id={id}
            required={required}
            value={text}
            maxLength={20_000}
            onChange={(e) => onChange(e.target.value)}
          />
        );
      case "number":
        return typed("text", { inputMode: "decimal" });
      case "money": {
        const held = isMoney(value) ? value : null;
        const inUse = held?.currency ?? currency;
        const { common, others } = currencies();
        return (
          <div className="flex gap-2">
            <div className="min-w-0 flex-1">
              <MoneyInput
                id={id}
                required={required}
                currency={inUse}
                value={held?.minor ?? null}
                onChange={(minor) => onChange(minor === null ? null : { minor, currency: inUse })}
              />
            </div>
            <Select
              aria-label={`${d.title}: currency`}
              className="w-28 shrink-0"
              value={inUse}
              onChange={(e) => onChange({ minor: held?.minor ?? 0, currency: e.target.value })}
            >
              {[...common, ...others].map((c) => (
                <option key={c.code} value={c.code}>
                  {c.code}
                </option>
              ))}
            </Select>
          </div>
        );
      }
      case "date":
        return typed("date");
      case "datetime":
        return (
          <Input
            id={id}
            type="datetime-local"
            required={required}
            value={onClock(value)}
            onChange={(e) => onChange(e.target.value ? new Date(e.target.value).toISOString() : null)}
          />
        );
      case "yes_no":
        return (
          <Select
            id={id}
            required={required}
            value={value === true ? "yes" : value === false ? "no" : ""}
            onChange={(e) => onChange(e.target.value === "" ? null : e.target.value === "yes")}
          >
            <option value="">Not said</option>
            <option value="yes">Yes</option>
            <option value="no">No</option>
          </Select>
        );
      case "choice":
        return (
          <Select id={id} required={required} value={text} onChange={(e) => onChange(e.target.value || null)}>
            <option value="">Choose one</option>
            {d.choices
              .filter((c) => !c.hidden || c.key === value)
              .map((c) => (
                <option key={c.key} value={c.key} disabled={c.hidden}>
                  {c.title}
                </option>
              ))}
          </Select>
        );
      case "member":
        return (
          <Select id={id} required={required} value={text} onChange={(e) => onChange(e.target.value || null)}>
            <option value="">Nobody yet</option>
            {people.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </Select>
        );
      case "email":
        return typed("email", { maxLength: 500 });
      case "phone":
        return typed("tel", { maxLength: 40 });
      case "link":
        return typed("url", { placeholder: "https://", maxLength: 500 });
      default:
        return typed("text", { maxLength: 500 });
    }
  };
  return (
    <Field label={required ? d.title : `${d.title} (optional)`} hint={d.hint || undefined} error={error}>
      {input}
    </Field>
  );
}

/** What changed, and nothing else: a field emptied is sent as empty, one left alone isn't sent. */
export function changed(before: Values, now: Values): Values {
  const out: Values = {};
  for (const [k, v] of Object.entries(now)) {
    const was = before[k] ?? null;
    const is = v === "" || v === undefined ? null : v;
    if (JSON.stringify(was) !== JSON.stringify(is)) out[k] = is;
  }
  return out;
}
