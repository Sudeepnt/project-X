/**
 * A conversation, the same everywhere one is shown: what the other side wrote on the left, what we answered on the
 * right, private notes across. And the box to write in.
 */
import { Lock } from "lucide-react";
import type { ReactNode } from "react";
import { Avatar } from "@/components/ui/marks";
import { cn } from "@/lib/cn";
import { timeAgo } from "@/lib/format";

export interface Said {
  id: string;
  side: "them" | "us" | "note";
  /** Whose words: "Mira", "You", "Your AI". */
  who: string;
  body: string;
  at: string | null;
  /** After the time: "Sending", "By phone". */
  more?: ReactNode;
}

export function Conversation({ said, label, className }: { said: Said[]; label: string; className?: string }) {
  return (
    <ol aria-label={label} className={cn("space-y-4", className)}>
      {said.map((m) => (
        <li key={m.id}>
          <Bubble m={m} />
        </li>
      ))}
    </ol>
  );
}

const words = "text-sm leading-relaxed break-words whitespace-pre-wrap";

function Bubble({ m }: { m: Said }) {
  const when = (
    <>
      {m.at ? timeAgo(m.at) : null}
      {m.more ? <> · {m.more}</> : null}
    </>
  );
  if (m.side === "note")
    return (
      <div className="rounded-xl bg-warning/12 px-3.5 py-2.5">
        <p className="flex items-center gap-1.5 text-xs text-foreground/80">
          <Lock className="size-3" aria-hidden />
          <span className="font-medium">{m.who === "You" ? "Your note" : `Note from ${m.who}`}</span> {when}
        </p>
        <p dir="auto" className={cn("mt-1", words)}>
          {m.body}
        </p>
      </div>
    );
  const us = m.side === "us";
  return (
    <div className={cn("flex items-end gap-2.5", us && "justify-end")}>
      {us ? null : <Avatar name={m.who} size={28} />}
      <div className="max-w-[85%] min-w-0 sm:max-w-[78%]">
        <p className={cn("mb-1 text-xs text-muted-foreground", us && "text-end")}>
          <span className="font-medium text-foreground/80">{m.who}</span> {when}
        </p>
        <div
          dir="auto"
          className={cn(
            "w-fit max-w-full rounded-xl px-3.5 py-2.5",
            words,
            us ? "ms-auto rounded-ee-sm bg-brand-fill text-white" : "rounded-es-sm bg-muted",
          )}
        >
          {m.body}
        </div>
      </div>
    </div>
  );
}

/** The box to write in: the words, then what can be done with them. ⌘↩ sends. */
export function Composer({
  value,
  onChange,
  onSend,
  label,
  placeholder,
  note,
  rows = 4,
  maxLength = 20_000,
  children,
}: {
  value: string;
  onChange: (text: string) => void;
  onSend: () => void;
  label: string;
  placeholder?: string;
  /** Private words, not an answer: it looks like the note it becomes. */
  note?: boolean;
  rows?: number;
  maxLength?: number;
  /** The row under the words. */
  children: ReactNode;
}) {
  return (
    <div
      className={cn(
        "rounded-xl p-3 focus-within:ring-2 focus-within:ring-ring/40",
        note ? "bg-warning/12" : "bg-muted",
      )}
    >
      <textarea
        rows={rows}
        dir="auto"
        aria-label={label}
        placeholder={placeholder}
        maxLength={maxLength}
        className="block max-h-[45dvh] w-full resize-none bg-transparent px-1 text-sm leading-relaxed outline-none [field-sizing:content] placeholder:text-muted-foreground"
        style={{ minHeight: `${rows * 1.6}em` }}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) onSend();
        }}
      />
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">{children}</div>
    </div>
  );
}

/** How happy somebody was, one to five. */
export function Rating({
  value,
  onRate,
  pending,
  label,
}: {
  value: number | null;
  onRate: (n: number) => void;
  pending?: boolean;
  label: string;
}) {
  return (
    <fieldset className="flex flex-wrap gap-2">
      <legend className="sr-only">{label}</legend>
      {[1, 2, 3, 4, 5].map((n) => (
        <button
          key={n}
          type="button"
          aria-pressed={value === n}
          aria-label={`${n} out of 5`}
          disabled={pending}
          onClick={() => onRate(n)}
          className={cn(
            "flex size-11 items-center justify-center rounded-lg text-sm font-semibold tabular ring-1 transition-colors disabled:opacity-60",
            value === n ? "bg-primary text-primary-foreground ring-primary" : "bg-card ring-border hover:bg-muted",
          )}
        >
          {n}
        </button>
      ))}
    </fieldset>
  );
}
