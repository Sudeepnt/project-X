/**
 * What a card would send, publish or change, word for word: nobody should say yes to something they can't read.
 * Reads whatever the server put in the card. The shapes it knows get their own layout; anything a later kind of
 * work adds still shows, as a plain label with its value. Ids and codes for machines are left out.
 */
import { AlertTriangle, ExternalLink } from "lucide-react";
import type { ReactNode } from "react";
import { formatDateTime, formatMoney, sentence } from "@/lib/format";
import type { PostFile } from "@/lib/types";
import { PostFiles } from "./posts/look";

type Bag = Record<string, unknown>;

/** Shown elsewhere on the card, or only for machines. */
const SKIP = new Set([
  ...["variants", "incoming", "checks", "forecast", "intent", "pillar", "category", "method", "status", "format"],
  ...["id", "key", "sha256", "version", "action", "tool", "destructive", "handler", "thread_id", "special_category"],
]);
const LABEL: Record<string, string> = {
  url: "Where it shows",
  landing_url: "Where the ad leads",
  do: "Always",
  dont: "Never",
  who_sees_it: "Who sees it",
  always_says: "It also says, on every page",
  quotes: "Prices from sellers",
  steps: "Step by step",
  pages: "Pages",
  creatives: "The posts it uses",
  changes: "What changes",
  tested_on: "Checked against this many past decisions",
  target_cpl_minor: "The most a new lead should cost",
  params: "What is sent",
  arguments: "What is sent",
  article: "Based on your article",
  quote: "The line it is based on",
};
const label = (k: string) => LABEL[k] ?? sentence(k.replace(/_minor$/, "").replace(/_at$/, ""));
const isBag = (v: unknown): v is Bag => !!v && typeof v === "object" && !Array.isArray(v);
const isId = (k: string, v: unknown) =>
  SKIP.has(k) || k.endsWith("_id") || k.endsWith("_ids") || (typeof v === "string" && /^[0-9a-f-]{36}$/i.test(v));
const empty = (v: unknown) =>
  v == null || v === "" || v === false || (Array.isArray(v) && !v.length) || (isBag(v) && !Object.keys(v).length);

export function CardPreview({
  preview,
  payload,
  currency,
  replyShown,
}: {
  preview: Bag | null;
  payload?: Bag;
  currency: string | null;
  /** The reply is already in an edit box above. */
  replyShown?: boolean;
}) {
  const p: Bag = { ...(preview ?? {}) };
  // Some work keeps its words only in what will be done with them.
  if (typeof payload?.text === "string" && !p.text && !p.reply && !p.body) p.text = payload.text;
  if (replyShown) delete p.reply;
  if (Array.isArray(p.variants) && p.variants.length) return null; // posts have their own boxes, one per channel
  const parts: ReactNode[] = [];
  const take = (k: string) => {
    const v = p[k];
    delete p[k];
    return v;
  };

  const warnings = take("warnings");
  if (Array.isArray(warnings) && warnings.length)
    parts.push(
      <ul key="warnings" className="space-y-1 rounded-[14px] bg-[var(--warning-soft)] px-4 py-3 text-[13.5px]">
        {warnings.map((w) => (
          <li key={String(w)} className="flex gap-2">
            <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
            {String(w)}
          </li>
        ))}
      </ul>,
    );

  const subject = take("subject");
  const title = subject ? null : take("title");
  const words = ["body", "text", "letter", "reply", "notes"].map((k) => [k, take(k)] as const).filter(([, v]) => v);
  const sections = take("sections");
  if (subject || words.length || Array.isArray(sections))
    parts.push(
      <Letter key="letter" heading={subject ? `Subject: ${subject}` : title ? String(title) : null}>
        {words.map(([, v]) => String(v)).join("\n\n")}
        {Array.isArray(sections) ? sections.map((s) => sectionText(s)).join("\n\n") : null}
      </Letter>,
    );
  const media = take("media");
  if (Array.isArray(media) && media.some((m) => isBag(m) && (m.url || m.kind)))
    parts.push(<PostFiles key="media" media={media.filter(isBag) as PostFile[]} rounded />);

  const thread = take("thread");
  if (Array.isArray(thread) && thread.length)
    parts.push(
      <Letter key="thread">{thread.map((t) => (isBag(t) ? String(t.text ?? "") : String(t))).join("\n\n")}</Letter>,
    );

  for (const k of ["invoice", "quote"]) {
    if (isBag(p[k])) parts.push(<Bill key={k} doc={take(k) as Bag} />);
  }
  if (isBag(p.event)) parts.push(<EventLines key="event" e={take("event") as Bag} />);
  if (Array.isArray(p.lines)) parts.push(<SiteLines key="lines" lines={take("lines") as Bag[]} />);
  const params = [take("params"), take("arguments")].find(isBag);

  const rest = Object.entries({ ...p, ...(params ?? {}) }).filter(([k, v]) => !isId(k, v) && !empty(v));
  if (rest.length)
    parts.push(
      <dl key="rest" className="space-y-3 rounded-[14px] p-4 text-[13.5px] ring-1 ring-hairline">
        {rest.map(([k, v]) => (
          <div key={k}>
            <dt className="text-muted">{label(k)}</dt>
            <dd className="mt-0.5 min-w-0 break-words">
              <Value k={k} v={v} currency={currency} />
            </dd>
          </div>
        ))}
      </dl>,
    );
  if (!parts.length) return null;
  return (
    <section aria-label="What you are saying yes to" className="space-y-3">
      {parts}
    </section>
  );
}

const LONG = 4000; // the server sends the beginning of a long document, not all of it

function Letter({ heading, children }: { heading?: string | null; children: ReactNode }) {
  const long = typeof children === "string" ? children.length : [children].flat().join("").length;
  return (
    <div className="overflow-hidden rounded-[14px] bg-surface ring-1 ring-hairline">
      {heading ? <p className="px-4 py-2.5 text-[14px] font-medium hairline-b">{heading}</p> : null}
      {/* biome-ignore lint/a11y/noNoninteractiveTabindex: a long letter scrolls, also with the keyboard */}
      <div tabIndex={0} className="max-h-96 overflow-y-auto px-4 py-3 text-[14px] leading-relaxed whitespace-pre-wrap">
        {children}
      </div>
      {long >= LONG ? (
        <p className="px-4 py-2 text-[12.5px] text-muted hairline-t">
          This is the beginning. Open the document itself to read the rest.
        </p>
      ) : null}
    </div>
  );
}

function sectionText(s: unknown): string {
  if (!isBag(s)) return String(s ?? "");
  return ["title", "headline", "heading", "text", "body", "summary", "blurb"]
    .map((k) => s[k])
    .filter((v): v is string => typeof v === "string" && !!v)
    .join("\n");
}

function Bill({ doc }: { doc: Bag }) {
  const money = (v: unknown) => (typeof v === "number" ? formatMoney(v, String(doc.currency ?? "USD")) : "");
  const lines = Array.isArray(doc.lines) ? (doc.lines as Bag[]) : [];
  return (
    <div className="overflow-x-auto rounded-[14px] bg-surface ring-1 ring-hairline">
      <table className="w-full text-[13.5px]">
        <caption className="px-4 py-2.5 text-start text-[14px] font-medium">{String(doc.number ?? "")}</caption>
        <tbody>
          {lines.map((l, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: two lines of a bill can be the same
            <tr key={i} className="hairline-t">
              <td className="px-4 py-2">{String(l.description ?? "")}</td>
              <td className="px-2 py-2 whitespace-nowrap text-muted">
                {Number(l.quantity ?? 1) !== 1 ? `${l.quantity} × ${money(l.unit_minor)}` : ""}
              </td>
              <td className="tabular px-4 py-2 text-end whitespace-nowrap">{money(l.amount_minor)}</td>
            </tr>
          ))}
          {doc.tax_minor ? (
            <tr className="hairline-t">
              <td className="px-4 py-2 text-muted" colSpan={2}>
                Tax
              </td>
              <td className="tabular px-4 py-2 text-end">{money(doc.tax_minor)}</td>
            </tr>
          ) : null}
          {typeof doc.total_minor === "number" ? (
            <tr className="font-medium hairline-t">
              <td className="px-4 py-2" colSpan={2}>
                Total
              </td>
              <td className="tabular px-4 py-2 text-end">{money(doc.total_minor)}</td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}

function EventLines({ e }: { e: Bag }) {
  const people = Array.isArray(e.attendees) ? (e.attendees as Bag[]) : [];
  return (
    <div className="rounded-[14px] bg-surface p-4 text-[14px] ring-1 ring-hairline">
      <p className="font-medium">{String(e.title ?? "")}</p>
      <p className="text-text-2">
        {typeof e.starts_at === "string" ? formatDateTime(e.starts_at) : ""}
        {e.location ? `, ${e.location}` : ""}
      </p>
      {people.length ? (
        <p className="mt-1 text-[13px] text-muted">
          Goes to {people.map((a) => [a.name, a.email].filter(Boolean).join(", ")).join("; ")}
        </p>
      ) : null}
    </div>
  );
}

/** Words with a gap the website fills in: say what goes there. */
const GAPS: Record<string, string> = { offer: "what they looked at", reply_time: "your usual reply time" };
const plainly = (v: unknown) =>
  String(v).replace(/\{(\w+)\}/g, (_, k: string) => `[${GAPS[k] ?? k.replace(/_/g, " ")}]`);

/** What a website may say to a returning visitor, each line with who sees it. */
function SiteLines({ lines }: { lines: Bag[] }) {
  return (
    <ul className="divide-y divide-[var(--hairline)] rounded-[14px] bg-surface ring-1 ring-hairline">
      {lines.map((l) => (
        <li key={String(l.key ?? l.title)} className="px-4 py-3">
          <p className="text-[13px] text-muted">
            {String(l.who_sees_it ?? l.title ?? "")}
            {l.status === "same" ? " (you approved this before)" : ""}
          </p>
          {(Array.isArray(l.wordings) ? (l.wordings as Bag[]) : []).map((w) => (
            <p key={`${w.text}${w.button}`} className="mt-1 text-[14px]">
              {w.text ? `“${plainly(w.text)}”` : null}
              {w.text && w.button ? " " : null}
              {w.button ? (
                <span className="rounded-full bg-fill px-2 py-0.5 text-[12.5px] font-medium">{plainly(w.button)}</span>
              ) : null}
            </p>
          ))}
        </li>
      ))}
    </ul>
  );
}

function Value({ k, v, currency }: { k: string; v: unknown; currency: string | null }): ReactNode {
  if (typeof v === "number") return k.endsWith("_minor") ? formatMoney(v, currency ?? "USD") : String(v);
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "string") {
    if (/^https?:\/\//.test(v))
      return (
        <a href={v} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent">
          {v.replace(/^https?:\/\//, "")}
          <ExternalLink className="size-3.5" aria-hidden />
        </a>
      );
    return /^\d{4}-\d\d-\d\dT/.test(v) ? formatDateTime(v) : <span className="whitespace-pre-wrap">{v}</span>;
  }
  if (Array.isArray(v)) {
    const List = k === "steps" ? "ol" : "ul";
    return (
      <List className={k === "steps" ? "list-decimal space-y-1 ps-5" : "list-disc space-y-1 ps-5"}>
        {v.map((x, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: a list of words can repeat itself
          <li key={i}>
            <Value k="" v={x} currency={currency} />
          </li>
        ))}
      </List>
    );
  }
  if (isBag(v)) {
    const rows = Object.entries(v).filter(([kk, x]) => !isId(kk, x) && !empty(x));
    const short = rows.every(([, x]) => typeof x !== "object");
    return short ? (
      <span>
        {rows.map(([kk, x], i) => (
          <span key={kk}>
            {i ? ", " : ""}
            <Value k={kk} v={x} currency={currency} />
          </span>
        ))}
      </span>
    ) : (
      <dl className="space-y-2">
        {rows.map(([kk, x]) => (
          <div key={kk}>
            <dt className="text-[12.5px] text-muted">{label(kk)}</dt>
            <dd>
              <Value k={kk} v={x} currency={currency} />
            </dd>
          </div>
        ))}
      </dl>
    );
  }
  return null;
}
