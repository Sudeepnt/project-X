/** Small pieces the tabs of this hub share. */
import { ArrowLeft, Check, Copy, Plus, Search, X } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useEffect, useState } from "react";
import { toast } from "sonner";
import { Badge, Button, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { Link, useNavigate } from "@/lib/nav";
import { gpath, useAction, useApi } from "@/lib/queries";
import { touched } from "./data";
import { decisionPath, tabPath } from "./links";
import type { MeetingNote, Person } from "./types";
import type { Word } from "./words";

/* ------------------------------------------------------------------ links */

const split = (to: string) => {
  const [path, query] = to.split("?");
  return { path: path as string, search: query ? Object.fromEntries(new URLSearchParams(query)) : {} };
};

/** A link inside the app. The address may carry its own "?tab=…". */
export function Go({ to, className, children }: { to: string; className?: string; children: ReactNode }) {
  const { path, search } = split(to);
  return (
    <Link
      to={path}
      search={search as never}
      className={cn("font-medium text-accent underline-offset-4 hover:underline", className)}
    >
      {children}
    </Link>
  );
}

export function useGo(): (to: string, replace?: boolean) => void {
  const navigate = useNavigate();
  return (to, replace = false) => {
    const { path, search } = split(to);
    navigate({ to: path, search: search as never, replace });
  };
}

export function Back({ bid, tab, children }: { bid: string; tab: string; children: ReactNode }) {
  return (
    <Go to={tabPath(bid, tab)} className="mb-3 inline-flex items-center gap-1.5 text-[14px]">
      <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
      {children}
    </Go>
  );
}

/* ------------------------------------------------------------------ states */

export function Pill({ word }: { word: Word }) {
  return (
    <Badge tone={word.tone} className="tracking-normal">
      {word.label}
    </Badge>
  );
}

export function Note({ tone, children, className }: { tone?: "warning"; children: ReactNode; className?: string }) {
  return (
    <div
      className={cn(
        "rounded-[12px] px-3.5 py-2.5 text-[14px]",
        tone === "warning" ? "bg-[var(--warning-soft)] text-text" : "bg-fill-2 text-text-2",
        className,
      )}
    >
      {children}
    </div>
  );
}

/** Something that has not happened yet because it waits for the founder, with the way to the card. */
export function WaitingForYes({
  bid,
  decisionId,
  children,
  className,
}: {
  bid: string;
  decisionId: string;
  children?: ReactNode;
  className?: string;
}) {
  return (
    <Note tone="warning" className={className}>
      <span className="font-medium">Waiting for your yes.</span> {children}{" "}
      <Go to={decisionPath(bid, decisionId)}>Open the decision</Go>
    </Note>
  );
}

/** A thin bar: how much of something, beside the words that say the same. */
export function Bar({ share }: { share: number }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-fill" aria-hidden>
      <div
        className="h-full rounded-full bg-accent-fill"
        style={{ width: `${Math.round(Math.min(1, Math.max(0, share)) * 100)}%` }}
      />
    </div>
  );
}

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
          toast.error("Your browser didn't allow copying. Select the text and copy it yourself.");
        }
      }}
    >
      {label}
    </Button>
  );
}

/** Search that waits until the typing stops. */
export function SearchBox({ label, onSearch }: { label: string; onSearch: (q: string) => void }) {
  const [text, setText] = useState("");
  // biome-ignore lint/correctness/useExhaustiveDependencies: only the typing starts a search
  useEffect(() => {
    const t = setTimeout(() => onSearch(text.trim()), 250);
    return () => clearTimeout(t);
  }, [text]);
  return (
    <div className="relative w-full sm:w-64">
      <Search className="pointer-events-none absolute top-1/2 start-3 size-4 -translate-y-1/2 text-muted" aria-hidden />
      <Input
        type="search"
        className="ps-9"
        aria-label={label}
        placeholder={label}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
    </div>
  );
}

/* ------------------------------------------------------------------ notes taken in meetings */

export function NoteList({ notes, zone }: { notes: MeetingNote[]; zone?: string }) {
  return (
    <ul className="space-y-3">
      {notes.map((n) => (
        <li key={n.id} className="rounded-[14px] bg-fill-2 px-4 py-3">
          <p className="text-[12.5px] text-muted">
            {formatDate(n.created_at, { day: "numeric", month: "short", year: "numeric", timeZone: zone })}
          </p>
          <p className="mt-1 whitespace-pre-wrap break-words text-[14px]">{n.text}</p>
          {n.actions.length ? (
            <p className="mt-2 text-[13px] text-text-2">
              {n.actions.length === 1
                ? "1 reminder was made from this."
                : `${n.actions.length} reminders were made from this.`}
            </p>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

/* ------------------------------------------------------------------ choosing a person */

export const personName = (p: Pick<Person, "company" | "name" | "email">) =>
  p.company || p.name || p.email || "Person without a name";
const under = (p: Person) => [p.company ? p.name : null, p.job_title, p.email].filter(Boolean).join(", ");

/** The fields for a new person, and the call that adds them. Used inside a form and on its own. */
export function NewPerson({
  bid,
  onDone,
  onCancel,
  cancel,
}: {
  bid: string;
  onDone: (p: Person) => void;
  onCancel: () => void;
  cancel: string;
}) {
  const [f, setF] = useState({ name: "", company: "", job_title: "", email: "" });
  const add = useAction(
    () =>
      api.post<Person>(gpath(bid, "/contacts"), {
        name: f.name.trim() || undefined,
        company: f.company.trim() || undefined,
        job_title: f.job_title.trim() || undefined,
        email: f.email.trim(),
        stage: "lead",
      }),
    { invalidate: touched(bid), success: "Person added", onSuccess: onDone },
  );
  const ok = !!(f.name.trim() || f.company.trim()) && !!f.email.trim();
  const onEnter = (e: KeyboardEvent) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    if (ok && !add.isPending) add.mutate();
  };
  const field = (key: keyof typeof f, label: string, hint?: string) => (
    <Field label={label} hint={hint}>
      {(id) => (
        <Input
          id={id}
          type={key === "email" ? "email" : "text"}
          maxLength={200}
          value={f[key]}
          onKeyDown={onEnter}
          onChange={(e) => setF({ ...f, [key]: e.target.value })}
        />
      )}
    </Field>
  );
  return (
    <div className="space-y-3 rounded-[14px] bg-fill-2 p-4">
      {field("name", "Their name")}
      {field("company", "Business")}
      {field("job_title", "Job")}
      {field("email", "Email", "A work email lets us look up their business.")}
      <div className="flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onCancel}>
          {cancel}
        </Button>
        <Button size="sm" variant="primary" disabled={!ok} loading={add.isPending} onClick={() => add.mutate()}>
          Add this person
        </Button>
      </div>
    </div>
  );
}

/** Find someone by typing, or add them without leaving the form. */
export function PersonPicker({
  bid,
  value,
  onChange,
  label = "Who it is for",
  hint,
}: {
  bid: string;
  value: Person | null;
  onChange: (p: Person | null) => void;
  label?: string;
  hint?: ReactNode;
}) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), 250);
    return () => clearTimeout(t);
  }, [text]);
  const found = useApi<{ items: Person[] }>(
    value || adding ? null : gpath(bid, `/contacts?limit=5${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  );
  if (value)
    return (
      <Field label={label} hint={hint}>
        {(id) => (
          <div id={id} className="flex items-center justify-between gap-3 rounded-[10px] bg-fill-2 px-3 py-2">
            <div className="min-w-0">
              <p className="truncate text-[15px] font-medium">{personName(value)}</p>
              <p className="truncate text-[13px] text-muted">{under(value)}</p>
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
      <div className="space-y-1.5">
        <p className="text-[13px] font-medium text-text-2">{label}</p>
        <NewPerson
          bid={bid}
          cancel="Back to search"
          onCancel={() => setAdding(false)}
          onDone={(p) => {
            setAdding(false);
            onChange(p);
          }}
        />
      </div>
    );
  return (
    <Field label={label} hint={hint}>
      {(id) => (
        <div>
          <Input
            id={id}
            placeholder="Type a name, a business or an email"
            autoComplete="off"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") e.preventDefault();
            }}
          />
          <ul className="mt-2 divide-y divide-hairline overflow-hidden rounded-[10px] ring-1 ring-hairline">
            {(found.data?.items ?? []).map((p) => (
              <li key={p.id}>
                <button
                  type="button"
                  className="block w-full px-3 py-2 text-start hover:bg-fill-2 focus-visible:bg-fill-2"
                  onClick={() => {
                    setText("");
                    onChange(p);
                  }}
                >
                  <span className="block truncate text-[14px] font-medium">{personName(p)}</span>
                  <span className="block truncate text-[12.5px] text-muted">{under(p)}</span>
                </button>
              </li>
            ))}
            {found.data && !found.data.items.length ? (
              <li className="px-3 py-2 text-[13px] text-muted">Nobody by that name yet.</li>
            ) : null}
            <li>
              <button
                type="button"
                className="flex w-full items-center gap-2 px-3 py-2 text-start text-[14px] font-medium text-accent hover:bg-fill-2 focus-visible:bg-fill-2"
                onClick={() => setAdding(true)}
              >
                <Plus className="size-4" aria-hidden />
                Add someone new
              </button>
            </li>
          </ul>
        </div>
      )}
    </Field>
  );
}

/* ------------------------------------------------------------------ a short list of words */

export function WordsInput({
  label,
  hint,
  value,
  onChange,
  placeholder,
}: {
  label: string;
  hint?: string;
  value: string[];
  onChange: (v: string[]) => void;
  placeholder?: string;
}) {
  const [text, setText] = useState("");
  const add = () => {
    const fresh = text
      .split(",")
      .map((t) => t.trim())
      .filter((t) => t && !value.includes(t));
    if (fresh.length) onChange([...value, ...fresh]);
    setText("");
  };
  return (
    <Field label={label} hint={hint}>
      {(id) => (
        <div>
          <Input
            id={id}
            value={text}
            maxLength={80}
            placeholder={placeholder}
            onChange={(e) => setText(e.target.value)}
            onBlur={add}
            onKeyDown={(e) => {
              if (e.key !== "Enter" && e.key !== ",") return;
              e.preventDefault();
              add();
            }}
          />
          {value.length ? (
            <ul className="mt-2 flex flex-wrap gap-1.5">
              {value.map((v) => (
                <li
                  key={v}
                  className="inline-flex max-w-full items-center gap-1 rounded-full bg-fill-2 py-1 ps-3 pe-1 text-[13px]"
                >
                  <span className="truncate">{v}</span>
                  <button
                    type="button"
                    className="rounded-full p-1 text-muted hover:bg-fill hover:text-text"
                    aria-label={`Remove ${v}`}
                    onClick={() => onChange(value.filter((x) => x !== v))}
                  >
                    <X className="size-3.5" aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      )}
    </Field>
  );
}
