/** Small pieces several tabs share. */

import { ArrowLeft, Plus, X } from "lucide-react";
import type { ReactNode } from "react";
import { WhoseYes } from "@/components/review";
import { Badge, Button, Input } from "@/components/ui";
import { areaPath, recordPath } from "@/hubs/registry";
import { cn } from "@/lib/cn";
import { formatDay, formatMoney } from "@/lib/format";
import { Link, useNavigate } from "@/lib/nav";
import { bpath, useApi } from "@/lib/queries";
import type { Doc, Offer } from "./types";
import type { Word } from "./words";

export const hubTab = (bid: string, tab: string) => areaPath(bid, "experts", tab);
export const ownRecord = (bid: string, id: string) => `/b/${bid}/experts/${id}`;
export const decisionPath = (bid: string, id: string) => recordPath(bid, "decision", id) ?? areaPath(bid, "decisions");

/** The business's own currency; every amount typed here is in it. Undefined until known: never guess one. */
export function useCurrency(bid: string): string | undefined {
  return useApi<{ business: { currency: string } }>(bpath(bid, "/cockpit")).data?.business.currency;
}

/** Split "/path?tab=x" the way the router wants it. */
const parts = (to: string) => {
  const [path, query] = to.split("?");
  return { to: path as string, search: (query ? Object.fromEntries(new URLSearchParams(query)) : {}) as never };
};

export function Go({ to, className, children }: { to: string; className?: string; children: ReactNode }) {
  return (
    <Link {...parts(to)} className={cn("font-medium text-link underline-offset-4 hover:underline", className)}>
      {children}
    </Link>
  );
}

export function useGo(): (to: string, replace?: boolean) => void {
  const navigate = useNavigate();
  return (to, replace = false) => navigate({ ...parts(to), replace });
}

export function Back({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Go to={to} className="mb-3 inline-flex items-center gap-1.5 text-sm">
      <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
      {children}
    </Go>
  );
}

export function Pill({ word }: { word: Word }) {
  return <Badge tone={word[1]}>{word[0]}</Badge>;
}

export function Note({ children, className }: { children: ReactNode; className?: string }) {
  return <p className={cn("rounded-xl bg-muted px-3.5 py-2.5 text-sm text-foreground/80", className)}>{children}</p>;
}

/** Something that has not happened yet because it waits for the founder. */
export function WaitingForYes({ bid, decisionId, children }: { bid: string; decisionId: string; children: ReactNode }) {
  return (
    <p className="rounded-xl bg-warning/12 px-3.5 py-2.5 text-sm">
      <WhoseYes bid={bid} id={decisionId} /> {children} <Go to={decisionPath(bid, decisionId)}>Open the decision</Go>
    </p>
  );
}

/** Text somebody wrote, kept as they wrote it. */
export function Written({ label, children }: { label: string; children: string }) {
  return (
    <div className="mb-4 last:mb-0">
      <p className="text-[13px] font-medium text-foreground/80">{label}</p>
      <p className="mt-1 text-sm leading-relaxed break-words whitespace-pre-wrap">{children}</p>
    </div>
  );
}

export function OfferCard({ offer }: { offer: Offer }) {
  return (
    <div className="rounded-xl bg-card p-3.5 text-sm ring-1 ring-border">
      <p className="flex flex-wrap items-baseline justify-between gap-x-3">
        <span className="font-medium">{offer.title}</span>
        <span className="tabular text-[16px] font-semibold">{formatMoney(offer.price_minor, offer.currency)}</span>
      </p>
      <p className="mt-1 break-words whitespace-pre-wrap text-foreground/80">{offer.scope}</p>
      <p className="mt-1 text-[13px] text-muted-foreground">
        {formatDay(offer.start)} to {formatDay(offer.end)}
      </p>
    </div>
  );
}

/* ------------------------------------------------------------------ papers */

/** Only a web address is ever made into a link, whatever was typed. */
export const webAddress = (url: string | undefined) => (url && /^https?:\/\//i.test(url) ? url : null);

export function Docs({ docs }: { docs: Doc[] }) {
  return (
    <div className="mb-4 last:mb-0">
      <p className="text-[13px] font-medium text-foreground/80">Papers</p>
      <ul className="mt-1 space-y-1 text-sm">
        {docs.map((d, i) => {
          const url = webAddress(d.url);
          const name = d.name || d.url || "A paper";
          return (
            // biome-ignore lint/suspicious/noArrayIndexKey: papers have no id and are never reordered
            <li key={i} className="break-words">
              {url ? (
                <a
                  href={url}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="font-medium text-link underline-offset-4 hover:underline"
                >
                  {name}
                </a>
              ) : (
                name
              )}
              {d.note ? <span className="text-[13px] text-muted-foreground"> ({d.note})</span> : null}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** Papers are given as links to where they already are. */
export function DocsInput({ value, onChange }: { value: Doc[]; onChange: (docs: Doc[]) => void }) {
  const set = (i: number, d: Partial<Doc>) => onChange(value.map((x, j) => (j === i ? { ...x, ...d } : x)));
  return (
    <fieldset className="space-y-2">
      <legend className="text-[13px] font-medium text-foreground/80">Papers they should read</legend>
      {value.map((d, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: rows are only added at the end or removed
        <div key={i} className="flex items-start gap-2">
          <div className="grid min-w-0 flex-1 gap-2 sm:grid-cols-2">
            <Input
              aria-label={`Name of paper ${i + 1}`}
              placeholder="Name"
              maxLength={200}
              value={d.name ?? ""}
              onChange={(e) => set(i, { name: e.target.value })}
            />
            <Input
              aria-label={`Link to paper ${i + 1}`}
              placeholder="https://"
              maxLength={1000}
              value={d.url ?? ""}
              onChange={(e) => set(i, { url: e.target.value })}
            />
          </div>
          <Button
            variant="ghost"
            size="icon"
            aria-label={`Remove paper ${i + 1}`}
            onClick={() => onChange(value.filter((_, j) => j !== i))}
          >
            <X className="size-4" aria-hidden />
          </Button>
        </div>
      ))}
      <Button
        size="sm"
        disabled={value.length >= 10}
        icon={<Plus className="size-4" aria-hidden />}
        onClick={() => onChange([...value, {}])}
      >
        Add a paper
      </Button>
      <p className="text-[13px] text-muted-foreground">A link to a shared file they can open.</p>
    </fieldset>
  );
}
/** Rows somebody left empty are not sent. */
export const filled = (docs: Doc[]) =>
  docs
    .map((d) => ({ name: d.name?.trim() || d.url?.trim() || "", ...(d.url?.trim() ? { url: d.url.trim() } : {}) }))
    .filter((d) => d.name);
/** A link that will not open is worth saying before it is sent. */
export const badLink = (docs: Doc[]) => docs.some((d) => d.url?.trim() && !webAddress(d.url.trim()));
