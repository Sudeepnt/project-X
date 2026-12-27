/** Small pieces the tabs of this hub share. */
import { ArrowLeft, Check, Copy, Star } from "lucide-react";
import { type ReactNode, useState } from "react";
import { toast } from "sonner";
import { Badge, Button } from "@/components/ui";
import { cn } from "@/lib/cn";
import { Link, useNavigate } from "@/lib/nav";
import { tabPath } from "./links";
import type { Word } from "./words";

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
export function useGo(): (to: string) => void {
  const navigate = useNavigate();
  return (to) => {
    const { path, search } = split(to);
    navigate({ to: path, search: search as never });
  };
}
/** A link that leaves the app. */
export function Out({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="font-medium break-words text-accent underline-offset-4 hover:underline"
    >
      {children}
    </a>
  );
}
export function Back({ bid, tab, children }: { bid: string; tab: string; children: ReactNode }) {
  return (
    <p className="mb-3">
      <Go to={tabPath(bid, tab)} className="inline-flex items-center gap-1.5 text-[14px]">
        <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
        {children}
      </Go>
    </p>
  );
}

export function Pill({ word }: { word: Word }) {
  return (
    <Badge tone={word.tone} className="tracking-normal">
      {word.label}
    </Badge>
  );
}

export function Note({
  tone,
  children,
  className,
}: {
  tone?: "warning" | "critical" | "good";
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "rounded-[12px] px-3.5 py-2.5 text-[14px]",
        !tone && "bg-fill-2 text-text-2",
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

/** Stars as a picture, with the number said in words for people who can't see them. */
export function Stars({ n }: { n: number }) {
  return (
    <span
      role="img"
      aria-label={n === 1 ? "1 star out of 5" : `${n} stars out of 5`}
      className="inline-flex items-center gap-0.5 align-middle"
    >
      {[1, 2, 3, 4, 5].map((i) => (
        <Star
          key={i}
          aria-hidden
          className={cn("size-4", i <= n ? "fill-current text-warning" : "text-faint")}
          strokeWidth={1.8}
        />
      ))}
    </span>
  );
}

/** Words to read as they were written: line breaks kept, long lines wrapped. */
export function Reading({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div
      className={cn(
        "rounded-[14px] bg-fill-2 px-4 py-3 text-[14px] leading-relaxed break-words whitespace-pre-wrap",
        className,
      )}
    >
      {children}
    </div>
  );
}

export function CopyButton({
  text,
  label,
  done,
  primary,
}: {
  text: string;
  label: string;
  done: string;
  primary?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      size="sm"
      variant={primary ? "primary" : "secondary"}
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

/** Hand the person a file made here. */
export function save(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** A record's own page: the way back, its name, what it is, and what can be done with it. */
export function RecordHead({ title, under, actions }: { title: ReactNode; under?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-[26px] font-semibold leading-tight tracking-[-0.032em] break-words">{title}</h1>
        {under ? (
          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[14px] text-muted">{under}</div>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}
