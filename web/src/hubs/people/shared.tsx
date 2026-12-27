/** Small pieces every tab of People uses, and the one place it says what to read again after a change. */
import { ArrowLeft, X } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useState } from "react";
import { Badge, Button, Input, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Link } from "@/lib/nav";
import { bpath, useAction, useApi } from "@/lib/queries";
import { decisionPath } from "./links";
import type { Card, Cockpit } from "./types";
import type { Word } from "./words";

export const useCockpit = (bid: string) => useApi<Cockpit>(bpath(bid, "/cockpit"));
/** The business's own currency, for the amounts a form asks for. */
export const useCurrency = (bid: string): string | undefined => useCockpit(bid).data?.business.currency;

/** Path prefixes to read again after a change: this area, the cards, and the numbers at the top. */
export const refresh = (bid: string): string[] => [
  bpath(bid, "/people"),
  bpath(bid, "/decisions"),
  bpath(bid, "/cockpit"),
];

/**
 * A yes on a card is carried out a moment later, so the lists are read again a few times afterwards.
 * Returns the function to call once the yes (or the undo) has been given.
 */
export function useRefreshSoon(bid: string): () => void {
  const poke = useAction(async () => undefined, { invalidate: refresh(bid) });
  return () => {
    for (const ms of [1500, 4000, 9000]) window.setTimeout(() => poke.mutate(), ms);
  };
}

/** One decision card, read so a screen can say where it stands. */
export const useCard = (bid: string, id: string | null | undefined) =>
  useApi<Card>(id ? bpath(bid, `/decisions/${id}`) : null);

/** Say yes on a card, or take a carried-out yes back (the server checks who may). */
export function useCardAction(bid: string, what: "approve" | "undo", success: string, onDone?: () => void) {
  const soon = useRefreshSoon(bid);
  return useAction((id: string) => api.post(bpath(bid, `/decisions/${id}/${what}`), {}), {
    invalidate: refresh(bid),
    success,
    onSuccess: () => {
      soon();
      onDone?.();
    },
  });
}

export function Pill({ word }: { word: Word }) {
  return <Badge tone={word.tone}>{word.label}</Badge>;
}

export function Note({
  tone = "neutral",
  children,
  className,
}: {
  tone?: "neutral" | "warning" | "critical" | "good";
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "rounded-xl px-4 py-3 text-sm",
        tone === "neutral" && "bg-muted text-foreground/80",
        tone === "warning" && "bg-warning/12 text-warning",
        tone === "critical" && "bg-destructive/10 text-destructive",
        tone === "good" && "bg-success/10 text-success",
        className,
      )}
    >
      {children}
    </div>
  );
}

/** A link inside the app, in the accent colour. The address may carry its own "?tab=…". */
export function Go({ to, className, children }: { to: string; className?: string; children: ReactNode }) {
  const [path, query] = to.split("?");
  const search = query ? Object.fromEntries(new URLSearchParams(query)) : undefined;
  return (
    <Link
      to={path as string}
      search={search as never}
      className={cn("font-medium text-link underline-offset-4 hover:underline", className)}
    >
      {children}
    </Link>
  );
}

/** "This waits for a yes", with the way to the card. Never shown as done. */
export function Waiting({ bid, id, children }: { bid: string; id: string; children: ReactNode }) {
  return (
    <Note tone="warning" className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
      <span>{children}</span>
      <Link to={decisionPath(bid, id) as never} className="font-medium underline underline-offset-4">
        Open the card
      </Link>
    </Note>
  );
}

/** A line of help under a section's heading, full width. */
export function Help({ children, flush }: { children: ReactNode; flush?: boolean }) {
  return <p className={cn("-mt-1 mb-3 text-[13px] text-muted-foreground", flush && "px-5")}>{children}</p>;
}

/** A small heading inside a sheet. */
export function Sub({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
      <h3 className="text-sm font-semibold">{children}</h3>
      {action}
    </div>
  );
}

export function Back({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="mb-4 inline-flex items-center gap-1.5 text-sm font-medium text-foreground/80 hover:text-foreground"
    >
      <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
      {children}
    </button>
  );
}

/** Pick one person from a list of names. */
export function PersonSelect({
  id,
  people,
  value,
  onChange,
  empty,
  required,
}: {
  id?: string;
  people: { id: string; name: string; role?: string }[];
  value: string;
  onChange: (id: string) => void;
  /** The words of the first, empty choice. */
  empty: string;
  required?: boolean;
}) {
  return (
    <Select id={id} value={value} onChange={(e) => onChange(e.target.value)} required={required}>
      <option value="">{empty}</option>
      {people.map((p) => (
        <option key={p.id} value={p.id}>
          {p.role ? `${p.name}, ${p.role}` : p.name}
        </option>
      ))}
    </Select>
  );
}

/** A short list of words typed one at a time (must-haves, skills, goals): Enter or a comma adds one. */
export function ChipsInput({
  id,
  value,
  onChange,
  placeholder,
  max = 30,
  lower,
}: {
  id?: string;
  value: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  max?: number;
  /** The server keeps these in lower case; show them as they will be kept. */
  lower?: boolean;
}) {
  const [text, setText] = useState("");
  const add = () => {
    const clean = (lower ? text.toLowerCase() : text).trim().replace(/\s+/g, " ");
    if (clean && !value.includes(clean) && value.length < max) onChange([...value, clean]);
    setText("");
  };
  const key = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" || e.key === ",") {
      if (text.trim()) e.preventDefault();
      if (e.key === ",") e.preventDefault();
      add();
    } else if (e.key === "Backspace" && !text && value.length) {
      onChange(value.slice(0, -1));
    }
  };
  return (
    <div>
      {value.length ? (
        <ul className="mb-2 flex flex-wrap gap-1.5">
          {value.map((v) => (
            <li
              key={v}
              className="inline-flex items-center gap-1 rounded-full bg-muted py-0.5 ps-2.5 pe-1 text-[13px] text-foreground/80"
            >
              {v}
              <button
                type="button"
                className="rounded-full p-0.5 text-muted-foreground hover:bg-accent hover:text-foreground"
                aria-label={`Remove ${v}`}
                onClick={() => onChange(value.filter((x) => x !== v))}
              >
                <X className="size-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="flex gap-2">
        <Input
          id={id}
          value={text}
          placeholder={placeholder}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={key}
          onBlur={add}
          maxLength={60}
        />
        <Button type="button" onClick={add} disabled={!text.trim()}>
          Add
        </Button>
      </div>
    </div>
  );
}

/** Small tags, read only. */
export function Chips({ items, tone }: { items: string[]; tone?: "good" | "muted" }) {
  if (!items.length) return null;
  return (
    <span className="inline-flex flex-wrap gap-1.5">
      {items.map((v) => (
        <span
          key={v}
          className={cn(
            "rounded-full px-2 py-0.5 text-xs",
            tone === "good" ? "bg-success/10 text-success" : "bg-muted text-foreground/80",
          )}
        >
          {v}
        </span>
      ))}
    </span>
  );
}

/** The frame a list sits in while it is read: the rows, or a way to try again, or the list. */
export function ListError({ retry, what }: { retry: () => unknown; what: string }) {
  return (
    <div className="px-5 pb-5">
      <Note tone="critical">
        {what}{" "}
        <button type="button" className="font-medium underline" onClick={() => retry()}>
          Try again
        </button>
      </Note>
    </div>
  );
}
