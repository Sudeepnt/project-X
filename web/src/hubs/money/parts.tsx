/** Pieces the tabs of this hub share. */

import { ArrowLeft, Check, Copy, Plus, Search, X } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { MoneyInput } from "@/components/kit";
import { WhoseYes } from "@/components/review";
import { Badge, Button, Field, Input, Skeleton } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { nameFor } from "@/lib/contact";
import { formatMoney } from "@/lib/format";
import { Link } from "@/lib/nav";
import { gpath, useAction, useApi } from "@/lib/queries";
import type { Contact } from "./types";
import type { Word } from "./words";

/* ------------------------------------------------------------------ links */

/** A link to a page of the app, with what goes after the question mark kept apart. */
export function Go({
  to,
  search,
  className,
  children,
}: {
  to: string;
  search?: Record<string, string>;
  className?: string;
  children: ReactNode;
}) {
  return (
    <Link
      to={to as string}
      search={(search ?? {}) as never}
      className={className ?? "font-medium text-link underline-offset-4 hover:underline"}
    >
      {children}
    </Link>
  );
}

export const decisionPath = (bid: string, id: string) => `/b/${bid}/decisions/${id}`;
export const hubPath = (bid: string, id?: string) => `/b/${bid}/money${id ? `/${id}` : ""}`;

export function BackLink({ bid, tab, label }: { bid: string; tab: string; label: string }) {
  return (
    <p className="mb-3">
      <Go
        to={hubPath(bid)}
        search={{ tab }}
        className="inline-flex items-center gap-1.5 text-sm font-medium text-foreground/80 hover:text-foreground"
      >
        <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
        {label}
      </Go>
    </p>
  );
}

export function Pill({ word }: { word: Word }) {
  // Inside a page title the letters would otherwise be pulled together like the heading's.
  return (
    <Badge tone={word.tone} className="tracking-normal">
      {word.label}
    </Badge>
  );
}

/** A calm line above a list: something to know, with one way forward. */
export function Notice({ tone = "neutral", children }: { tone?: "neutral" | "warning"; children: ReactNode }) {
  return (
    <div
      className={
        tone === "warning"
          ? "mb-4 rounded-xl bg-warning/12 px-4 py-3 text-sm text-foreground"
          : "mb-4 rounded-xl bg-muted px-4 py-3 text-sm text-foreground/80"
      }
    >
      {children}
    </div>
  );
}

/** "Waiting for your yes", with the way to the card. Nothing has happened yet, and the screen says so. */
export function WaitingNote({ bid, id, children }: { bid: string; id: string; children: ReactNode }) {
  return (
    <Notice tone="warning">
      <WhoseYes bid={bid} id={id} /> {children} <Go to={decisionPath(bid, id)}>Open the card</Go>
    </Notice>
  );
}

/* ------------------------------------------------------------------ lists */

interface ListLike<T> {
  rows: T[] | undefined;
  error: unknown;
  refetch: () => unknown;
}

/** Loading rows, then "try again", then the rows: for a list read with useList. */
export function ListLoaded<T>({ list, children }: { list: ListLike<T>; children: (rows: T[]) => ReactNode }) {
  if (list.error)
    return (
      <div className="m-5 rounded-xl bg-destructive/10 px-4 py-3 text-sm text-destructive">
        {errorMessage(list.error)}{" "}
        <button type="button" className="font-medium underline" onClick={() => list.refetch()}>
          Try again
        </button>
      </div>
    );
  if (list.rows === undefined)
    return (
      <div className="space-y-2 p-5" aria-busy>
        <Skeleton className="h-10" />
        <Skeleton className="h-10" />
        <Skeleton className="h-10" />
      </div>
    );
  return <>{children(list.rows)}</>;
}

/**
 * Much of this area is done in the background after a yes or a payment (booking, matching to an invoice).
 * Read again a little later so the screen catches up by itself.
 */
export function useLater(fn: () => unknown) {
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  const latest = useRef(fn);
  latest.current = fn;
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  return () => {
    for (const ms of [1500, 4000, 9000]) timers.current.push(setTimeout(() => latest.current(), ms));
  };
}

/* ------------------------------------------------------------------ copy */

export function CopyButton({ text, label, done }: { text: string; label: string; done: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      size="sm"
      icon={copied ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          toast.success(done);
          setTimeout(() => setCopied(false), 2000);
        } catch {
          toast.error("Your browser didn't allow copying. Select the link and copy it yourself.");
        }
      }}
    >
      {label}
    </Button>
  );
}

/* ------------------------------------------------------------------ choosing a customer */

export const customerName = (c: Contact) => nameFor(c, "Customer without a name");

/** Find a customer by typing, or add one without leaving the form. */
export function CustomerPicker({
  bid,
  value,
  onChange,
  hint,
}: {
  bid: string;
  value: Contact | null;
  onChange: (c: Contact | null) => void;
  hint?: ReactNode;
}) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const [fresh, setFresh] = useState({ name: "", company: "", email: "" });
  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), 250);
    return () => clearTimeout(t);
  }, [text]);
  const found = useApi<{ items: Contact[] }>(
    value || adding ? null : gpath(bid, `/contacts?limit=6${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  );
  const add = useAction(
    () =>
      api.post<Contact>(gpath(bid, "/contacts"), {
        name: fresh.name.trim() || undefined,
        company: fresh.company.trim() || undefined,
        email: fresh.email.trim() || undefined,
        stage: "lead",
      }),
    {
      invalidate: [gpath(bid, "/contacts")],
      success: "Customer added",
      onSuccess: (c) => {
        onChange(c);
        setAdding(false);
        setFresh({ name: "", company: "", email: "" });
      },
    },
  );
  const canAdd = !!(fresh.name.trim() || fresh.company.trim()) && !!fresh.email.trim();
  const onEnter = (e: KeyboardEvent) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    if (canAdd && !add.isPending) add.mutate();
  };

  if (value)
    return (
      <Field label="Customer" hint={hint}>
        {(id) => (
          <div id={id} className="flex items-center justify-between gap-3 rounded-lg bg-muted px-3 py-2">
            <div className="min-w-0">
              <p className="truncate text-sm font-medium">{customerName(value)}</p>
              {value.email ? <p className="truncate text-[13px] text-muted-foreground">{value.email}</p> : null}
            </div>
            <Button size="sm" variant="ghost" onClick={() => onChange(null)}>
              Change
            </Button>
          </div>
        )}
      </Field>
    );

  if (adding)
    return (
      <div className="space-y-3 rounded-xl bg-muted p-4">
        <p className="text-sm font-medium">New customer</p>
        <Field label="Business name">
          {(id) => (
            <Input
              id={id}
              maxLength={200}
              value={fresh.company}
              onKeyDown={onEnter}
              onChange={(e) => setFresh({ ...fresh, company: e.target.value })}
            />
          )}
        </Field>
        <Field label="Person's name">
          {(id) => (
            <Input
              id={id}
              maxLength={200}
              value={fresh.name}
              onKeyDown={onEnter}
              onChange={(e) => setFresh({ ...fresh, name: e.target.value })}
            />
          )}
        </Field>
        <Field label="Email" hint="Quotes and invoices are sent here.">
          {(id) => (
            <Input
              id={id}
              type="email"
              maxLength={200}
              value={fresh.email}
              onKeyDown={onEnter}
              onChange={(e) => setFresh({ ...fresh, email: e.target.value })}
            />
          )}
        </Field>
        <div className="flex justify-end gap-2">
          <Button size="sm" variant="ghost" onClick={() => setAdding(false)}>
            Back to search
          </Button>
          <Button size="sm" variant="primary" disabled={!canAdd} loading={add.isPending} onClick={() => add.mutate()}>
            Add customer
          </Button>
        </div>
      </div>
    );

  return (
    <Field label="Customer" hint={hint}>
      {(id) => (
        <div>
          <div className="relative">
            <Search
              className="pointer-events-none absolute top-1/2 start-3 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden
            />
            <Input
              id={id}
              className="ps-9"
              placeholder="Type a name or an email"
              autoComplete="off"
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") e.preventDefault();
              }}
            />
          </div>
          <ul className="mt-2 divide-y divide-border overflow-hidden rounded-lg ring-1 ring-border">
            {(found.data?.items ?? []).map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  className="block w-full px-3 py-2 text-start hover:bg-muted focus-visible:bg-muted"
                  onClick={() => onChange(c)}
                >
                  <span className="block truncate text-sm font-medium">{customerName(c)}</span>
                  {c.email && c.email !== customerName(c) ? (
                    <span className="block truncate text-xs text-muted-foreground">{c.email}</span>
                  ) : null}
                </button>
              </li>
            ))}
            {found.data && found.data.items.length === 0 ? (
              <li className="px-3 py-2 text-[13px] text-muted-foreground">Nobody by that name yet.</li>
            ) : null}
            {found.error ? (
              <li className="px-3 py-2 text-[13px] text-destructive">{errorMessage(found.error)}</li>
            ) : null}
            <li>
              <button
                type="button"
                className="flex w-full items-center gap-2 px-3 py-2 text-start text-sm font-medium text-link hover:bg-muted"
                onClick={() => {
                  setFresh({
                    name: "",
                    company: text.includes("@") ? "" : text,
                    email: text.includes("@") ? text : "",
                  });
                  setAdding(true);
                }}
              >
                <Plus className="size-4" aria-hidden />
                Add a new customer
              </button>
            </li>
          </ul>
        </div>
      )}
    </Field>
  );
}

/* ------------------------------------------------------------------ the lines of an invoice or a quote */

export interface DraftLine {
  key: string;
  description: string;
  quantity: string;
  unit_minor: number | null;
}

let lineNo = 0;
export const blankLine = (): DraftLine => ({
  key: `line-${++lineNo}`,
  description: "",
  quantity: "1",
  unit_minor: null,
});

const qty = (l: DraftLine) => (/^\d+$/.test(l.quantity.trim()) ? Number(l.quantity) : 0);

/** The lines ready to send, or null while something is missing. Lines left wholly empty are dropped. */
export function cleanLines(lines: DraftLine[]) {
  const used = lines.filter((l) => l.description.trim() || l.unit_minor !== null);
  if (!used.length) return null;
  if (used.some((l) => !l.description.trim() || l.unit_minor === null || qty(l) < 1)) return null;
  return used.map((l) => ({ description: l.description.trim(), quantity: qty(l), unit_minor: l.unit_minor as number }));
}
export const linesTotal = (lines: DraftLine[]) => lines.reduce((sum, l) => sum + qty(l) * (l.unit_minor ?? 0), 0);

export function LinesEditor({
  lines,
  onChange,
  currency,
}: {
  lines: DraftLine[];
  onChange: (lines: DraftLine[]) => void;
  currency: string;
}) {
  const set = (key: string, patch: Partial<DraftLine>) =>
    onChange(lines.map((l) => (l.key === key ? { ...l, ...patch } : l)));
  return (
    <fieldset className="space-y-3">
      <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">What it is for</legend>
      {lines.map((l, i) => (
        <div key={l.key} className="rounded-xl bg-muted p-3">
          <Input
            aria-label={`Description of line ${i + 1}`}
            placeholder="What you sold or did"
            maxLength={300}
            value={l.description}
            onChange={(e) => set(l.key, { description: e.target.value })}
          />
          <div className="mt-2 flex items-end gap-2">
            <div className="w-20 shrink-0">
              <label htmlFor={`${l.key}-qty`} className="mb-1 block text-xs text-muted-foreground">
                How many
              </label>
              <Input
                id={`${l.key}-qty`}
                inputMode="numeric"
                className="tabular"
                value={l.quantity}
                onChange={(e) => set(l.key, { quantity: e.target.value.replace(/[^\d]/g, "").slice(0, 6) })}
              />
            </div>
            <div className="min-w-0 flex-1">
              <label htmlFor={`${l.key}-price`} className="mb-1 block text-xs text-muted-foreground">
                Price for one, before tax
              </label>
              <MoneyInput
                id={`${l.key}-price`}
                value={l.unit_minor}
                onChange={(v) => set(l.key, { unit_minor: v })}
                currency={currency}
              />
            </div>
            {lines.length > 1 ? (
              <Button
                size="icon"
                variant="ghost"
                aria-label={`Remove line ${i + 1}`}
                onClick={() => onChange(lines.filter((x) => x.key !== l.key))}
              >
                <X className="size-4" aria-hidden />
              </Button>
            ) : null}
          </div>
        </div>
      ))}
      <Button
        size="sm"
        icon={<Plus className="size-4" aria-hidden />}
        onClick={() => onChange([...lines, blankLine()])}
      >
        Add a line
      </Button>
    </fieldset>
  );
}

/* ------------------------------------------------------------------ the lines of a saved invoice or quote */

export function LinesTable({
  lines,
  currency,
}: {
  lines: { description: string; quantity: number; unit_minor: number; amount_minor: number }[];
  currency: string;
}) {
  return (
    <ul className="divide-y divide-border border-t border-border">
      {lines.map((l, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: the lines of a saved record never move
        <li key={i} className="flex items-start justify-between gap-4 px-5 py-3 text-sm">
          <div className="min-w-0">
            <p className="break-words">{l.description}</p>
            <p className="mt-0.5 text-[13px] text-muted-foreground tabular">
              {l.quantity} × {formatMoney(l.unit_minor, currency)}
            </p>
          </div>
          <p className="shrink-0 font-medium tabular">{formatMoney(l.amount_minor, currency)}</p>
        </li>
      ))}
    </ul>
  );
}

/** Label and amount, right-aligned: the sums under the lines. */
export function SumRow({ label, value, strong }: { label: ReactNode; value: ReactNode; strong?: boolean }) {
  return (
    <div className={`flex items-baseline justify-between gap-4 py-1 text-sm ${strong ? "font-semibold" : ""}`}>
      <span className={strong ? undefined : "text-muted-foreground"}>{label}</span>
      <span className="tabular">{value}</span>
    </div>
  );
}
