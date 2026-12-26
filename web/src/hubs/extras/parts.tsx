/** Pieces the tabs of this hub share. */
import { Check, Copy } from "lucide-react";
import { type ReactNode, useState } from "react";
import { toast } from "sonner";
import { Badge, Button } from "@/components/ui";
import { cn } from "@/lib/cn";
import { Link } from "@/lib/nav";
import { bpath, useMe } from "@/lib/queries";
import type { Word } from "./words";

export function Go({ to, search, children }: { to: string; search?: Record<string, string>; children: ReactNode }) {
  return (
    <Link
      to={to as string}
      search={(search ?? {}) as never}
      className="font-medium text-accent underline-offset-4 hover:underline"
    >
      {children}
    </Link>
  );
}
/** A link the registry wrote ("/b/x/website?tab=campaigns"), split so the router keeps what follows the question mark. */
export function GoPath({ path, children }: { path: string; children: ReactNode }) {
  const [to, query] = path.split("?");
  return (
    <Go to={to ?? path} search={Object.fromEntries(new URLSearchParams(query ?? ""))}>
      {children}
    </Go>
  );
}
export function Out({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="font-medium text-accent underline-offset-4 hover:underline"
    >
      {children}
    </a>
  );
}

export const extrasPath = (bid: string) => `/b/${bid}/extras`;
export const decisionPath = (bid: string, id: string) => `/b/${bid}/decisions/${id}`;

export function Pill({ word }: { word: Word }) {
  return (
    <Badge tone={word.tone} className="tracking-normal">
      {word.label}
    </Badge>
  );
}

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
      className={cn(
        "mb-4 rounded-[14px] px-4 py-3 text-[14px]",
        tone === "neutral" && "bg-fill-2 text-text-2",
        tone === "warning" && "bg-[var(--warning-soft)] text-text",
        tone === "critical" && "bg-[var(--critical-soft)] text-text",
        tone === "good" && "bg-[var(--good-soft)] text-text",
        className,
      )}
    >
      {children}
    </div>
  );
}

/** What something may see and do, always shown before the person says yes to it. */
export function Reach({ sees, does, never }: { sees: ReactNode[]; does: ReactNode[]; never?: ReactNode }) {
  const list = (title: string, items: ReactNode[]) => (
    <div>
      <h3 className="mb-1.5 text-[13px] font-semibold text-text-2">{title}</h3>
      <ul className="list-disc space-y-1.5 ps-5 text-[14px]">
        {items.map((x, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: a fixed list that is only read
          <li key={i}>{x}</li>
        ))}
      </ul>
    </div>
  );
  return (
    <div className="space-y-4 rounded-[14px] p-4 ring-1 ring-hairline">
      {list("What it may see", sees)}
      {list("What it may do", does)}
      {never ? <p className="text-[14px] text-text-2">{never}</p> : null}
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

/** Most of what is here can only be changed by the owner: others see it, with a line that says so. */
export function useIsOwner(bid: string): boolean {
  const me = useMe();
  return me.data?.businesses.find((b) => b.id === bid)?.role === "owner";
}
export const OwnerOnly = () => (
  <p className="text-[13px] text-muted">Only the owner can change this. You can look at everything here.</p>
);

/** What a change here can touch. */
export const extrasPaths = (bid: string, own: string): string[] => [
  bpath(bid, own),
  bpath(bid, "/decisions"),
  bpath(bid, "/cockpit"),
];
