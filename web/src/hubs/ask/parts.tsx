/** Pieces and plain words the tabs of this hub share. */
import type { ReactNode } from "react";
import { Badge } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatDate, sentence } from "@/lib/format";
import { Link, useNavigate } from "@/lib/nav";
import { bpath, useMe } from "@/lib/queries";

/* ------------------------------------------------------------------ addresses */

export const hubPath = (bid: string, tab?: string) => `/b/${bid}/ask${tab ? `?tab=${tab}` : ""}`;
export const mailPath = (bid: string, id: string) => `/b/${bid}/ask/${id}`;
export const decisionPath = (bid: string, id: string) => `/b/${bid}/decisions/${id}`;
export const paths = (bid: string) => ({
  turns: bpath(bid, "/assistant/turns"),
  settings: bpath(bid, "/assistant/settings"),
  wakeups: bpath(bid, "/assistant/wakeups"),
  notes: bpath(bid, "/context"),
  mailboxes: bpath(bid, "/mailboxes"),
  mail: bpath(bid, "/mail"),
  channels: bpath(bid, "/founder-channels"),
  bell: bpath(bid, "/notifications"),
});

const split = (to: string) => {
  const [path, query] = to.split("?");
  return { path: path as string, search: query ? Object.fromEntries(new URLSearchParams(query)) : {} };
};
/** A link inside the app, in the accent colour. The address may carry its own "?tab=…". */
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
export function useGo(): (to: string) => void {
  const navigate = useNavigate();
  return (to) => {
    const { path, search } = split(to);
    navigate({ to: path, search: search as never });
  };
}

/* ------------------------------------------------------------------ times, on the business's own clock */

/** The business's time zone; undefined (this device's own) until known, or when the browser does not know it. */
export function useZone(bid: string): string | undefined {
  const zone = useMe().data?.businesses.find((b) => b.id === bid)?.timezone;
  if (!zone) return undefined;
  try {
    new Intl.DateTimeFormat(undefined, { timeZone: zone });
    return zone;
  } catch {
    return undefined;
  }
}
export const clock = (iso: string, zone?: string) =>
  formatDate(iso, { timeZone: zone, hour: "numeric", minute: "2-digit" });
export const dayTime = (iso: string, zone?: string) =>
  formatDate(iso, {
    timeZone: zone,
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
export const dayOnly = (iso: string, zone?: string) =>
  formatDate(iso, { timeZone: zone, day: "numeric", month: "short", year: "numeric" });
/** "Today", "Yesterday", or the day written out. */
export function dayName(iso: string, zone?: string): string {
  const day = (at: string) =>
    formatDate(at, { timeZone: zone, weekday: "long", day: "numeric", month: "long", year: "numeric" });
  if (day(iso) === day(new Date().toISOString())) return "Today";
  if (day(iso) === day(new Date(Date.now() - 86_400_000).toISOString())) return "Yesterday";
  return day(iso);
}
/** A moment as "2026-12-28" and "14:30" on the business's clock, for a sentence the server reads back. */
export function plainMoment(iso: string, zone?: string): { day: string; time: string } {
  const [day = "", time = ""] = new Intl.DateTimeFormat("sv-SE", {
    timeZone: zone,
    dateStyle: "short",
    timeStyle: "short",
  })
    .format(new Date(iso))
    .split(" ");
  return { day, time };
}

/* ------------------------------------------------------------------ words for what the server sends */

type Tone = "neutral" | "accent" | "good" | "warning" | "critical";

export const NOTE_KINDS: { id: string; label: string; many: string; hint: string }[] = [
  {
    id: "preference",
    label: "How you like things",
    many: "How you like things",
    hint: "For example: “No meetings before 10 in the morning”.",
  },
  {
    id: "person",
    label: "A person",
    many: "People",
    hint: "For example: “Asha runs the community desk and decides on new suppliers”.",
  },
  {
    id: "fact",
    label: "A fact",
    many: "Facts",
    hint: "For example: “We are closed on the first Monday of the month”.",
  },
  {
    id: "routine",
    label: "A habit",
    many: "Habits",
    hint: "For example: “Counts the stock every Friday afternoon”.",
  },
  {
    id: "commitment",
    label: "A promise you made",
    many: "Promises",
    hint: "For example: “Send Asha the price list”.",
  },
];
export const noteKind = (kind: string) => NOTE_KINDS.find((k) => k.id === kind)?.label ?? sentence(kind);

const MAIL_KIND: Record<string, [string, Tone]> = {
  person: ["From a person", "accent"],
  automated: ["Automatic", "neutral"],
  bounce: ["Didn't arrive", "warning"],
  own: ["From you", "neutral"],
  sent: ["Sent", "good"],
};
export function MailKind({ kind }: { kind: string }) {
  const [label, tone] = MAIL_KIND[kind] ?? [sentence(kind), "neutral" as Tone];
  return <Badge tone={tone}>{label}</Badge>;
}

const WAY: Record<string, string> = { app: "the app", email: "email", whatsapp: "WhatsApp", push: "browser notices" };
export const wayWord = (channel: string) => WAY[channel] ?? sentence(channel);

/* ------------------------------------------------------------------ small pieces */

/** A calm line: something to know, with one way forward. */
export function Notice({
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
      role={tone === "critical" ? "alert" : undefined}
      className={cn(
        "rounded-[14px] px-4 py-3 text-[14px]",
        tone === "neutral" && "bg-fill-2 text-text-2",
        tone === "warning" && "bg-[var(--warning-soft)] text-text",
        tone === "critical" && "bg-[var(--critical-soft)] text-critical",
        tone === "good" && "bg-[var(--good-soft)] text-text",
        className,
      )}
    >
      {children}
    </div>
  );
}

/** A row of choices that scrolls inside itself on a phone. */
export function Chips<T extends string>({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string }[];
}) {
  return (
    <fieldset className="-mx-1 flex min-w-0 gap-1.5 overflow-x-auto px-1 py-1 [scrollbar-width:none]">
      <legend className="sr-only">{label}</legend>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
          className={cn(
            "rounded-full px-3 py-1 text-[13px] font-medium whitespace-nowrap transition-colors",
            o.value === value ? "bg-accent-soft text-accent" : "bg-fill-2 text-text-2 hover:bg-fill",
          )}
        >
          {o.label}
        </button>
      ))}
    </fieldset>
  );
}

/** One line of a list: what it is on the start side, what you can do on the end side; stacks on a phone. */
export function Row({ title, detail, children }: { title: ReactNode; detail?: ReactNode; children?: ReactNode }) {
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
      <div className="min-w-0 flex-1 basis-56">
        <div className="text-[15px] font-medium break-words">{title}</div>
        {detail ? <div className="mt-0.5 text-[13px] text-muted break-words">{detail}</div> : null}
      </div>
      {children ? <div className="flex flex-wrap items-center gap-2">{children}</div> : null}
    </li>
  );
}
export const Rows = ({ label, children }: { label: string; children: ReactNode }) => (
  <ul aria-label={label} className="divide-y divide-hairline border-t border-hairline">
    {children}
  </ul>
);
