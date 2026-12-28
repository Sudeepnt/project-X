/** What every record on the map shows the same way: what is linked to it, what happened, and who looks after it. */

import { ChevronRight } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { areaPath } from "@/hubs/registry";
import { cn } from "@/lib/cn";
import { formatDateTime, sentence } from "@/lib/format";
import { decisionPath, Go, hubPath, MoreButton, Status, ThingLink, useWords } from "./parts";
import type { LinkedGroup, LinkOut, ObjectView, Trace } from "./types";
import { manyCalled, oneCalled } from "./words";

/** A card with the records of one kind that belong here; each opens. */
export function Group({
  title,
  children,
  all,
}: {
  title: string;
  children: ReactNode;
  all?: { to: string; search: Record<string, string> };
}) {
  return (
    <Section title={title} flush className="mb-0">
      <ul className="divide-y divide-border border-t border-border">{children}</ul>
      {all ? (
        <p className="border-t border-border px-5 py-2.5 text-sm">
          <Go {...all}>See all of them</Go>
        </p>
      ) : null}
    </Section>
  );
}

export function LinkRow({
  bid,
  kind,
  id,
  name,
  status,
  right,
}: {
  bid: string;
  kind: string;
  id: string;
  name: string;
  status?: string | null;
  right?: ReactNode;
}) {
  return (
    <li>
      <ThingLink bid={bid} kind={kind} id={id} className="flex items-center gap-3 px-5 py-2.5 hover:bg-muted">
        <span className="min-w-0 flex-1 text-sm font-medium break-words">{name}</span>
        {right ? <span className="text-end text-[13px] text-foreground/80 tabular">{right}</span> : null}
        <Status value={status} />
        <ChevronRight className="size-4 shrink-0 text-muted-foreground rtl:rotate-180" aria-hidden />
      </ThingLink>
    </li>
  );
}

/** Everything that points at this record, one card per kind (two ways of pointing are one kind to a person). */
export function LinkedIn({
  bid,
  of,
  groups,
}: {
  bid: string;
  of: { kind: string; id: string };
  groups: LinkedGroup[];
}) {
  const words = useWords(bid);
  const kinds = [...new Set(groups.map((g) => g.kind))];
  return kinds.map((kind) => {
    const mine = groups.filter((g) => g.kind === kind);
    const items = mine.flatMap((g) => g.items).filter((x, i, all) => all.findIndex((y) => y.id === x.id) === i);
    return (
      <Group
        key={kind}
        title={manyCalled(kind, words.kind(kind))}
        all={
          mine.some((g) => g.more)
            ? { to: hubPath(bid), search: { tab: "things", kind, of_kind: of.kind, of_id: of.id } }
            : undefined
        }
      >
        {items.map((x) => (
          <LinkRow key={x.id} bid={bid} kind={kind} id={x.id} name={x.name} status={x.status} />
        ))}
      </Group>
    );
  });
}

export function LinkedOut({ bid, links }: { bid: string; links: LinkOut[] }) {
  const words = useWords(bid);
  const seen = links.filter((l, i) => links.findIndex((x) => x.id === l.id) === i);
  if (!seen.length) return null;
  return (
    <Group title="Belongs to">
      {seen.map((l) => (
        <LinkRow
          key={l.id}
          bid={bid}
          kind={l.kind}
          id={l.id}
          name={l.name ?? oneCalled(l.kind, words.kind(l.kind))}
          right={oneCalled(l.kind, words.kind(l.kind))}
        />
      ))}
    </Group>
  );
}

/** From a customer to money in the bank, with this record's place on the way. */
export function MoneyPath({ bid, view }: { bid: string; view: ObjectView }) {
  const loop = view.cash_loop;
  const words = useWords(bid);
  if (!loop) return null;
  const near = (kind: string) => (loop.before?.kind === kind ? loop.before : loop.after.find((a) => a.kind === kind));
  return (
    <Section title="On the way from customer to money">
      <ol className="flex flex-wrap items-center gap-x-1.5 gap-y-2 text-[13px]">
        {loop.path.map((kind, i) => {
          const here = i + 1 === loop.step;
          const link = near(kind);
          const name = oneCalled(kind, words.kind(kind));
          return (
            <li key={kind} className="flex items-center gap-1.5">
              {i ? <ChevronRight className="size-3.5 text-muted-foreground rtl:rotate-180" aria-hidden /> : null}
              <span
                aria-current={here ? "step" : undefined}
                className={cn(
                  "rounded-full px-3 py-1",
                  here ? "bg-accent font-medium text-link" : "bg-muted text-foreground/80",
                )}
              >
                {link ? (
                  <ThingLink bid={bid} kind={kind} id={link.id} className="font-medium text-foreground hover:underline">
                    {name}
                  </ThingLink>
                ) : (
                  name
                )}
              </span>
            </li>
          );
        })}
      </ol>
    </Section>
  );
}

const SHOWN = 8;
export function Happened({
  bid,
  id,
  kind,
  trace,
  person,
}: {
  bid: string;
  id: string;
  kind: string;
  trace: Trace | null;
  person?: boolean;
}) {
  const words = useWords(bid);
  const [all, setAll] = useState(false);
  if (!trace || (!trace.events.length && !trace.decisions.length)) return null;
  const events = all ? trace.events : trace.events.slice(0, SHOWN);
  return (
    <>
      {trace.decisions.length ? (
        <Section title={person ? "Decisions about them" : "Decisions about it"} flush>
          <ul className="divide-y divide-border border-t border-border">
            {trace.decisions.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3">
                <div className="min-w-0 flex-1 basis-56">
                  <Go to={decisionPath(bid, d.id)} className="text-sm font-medium break-words hover:underline">
                    {d.title}
                  </Go>
                  <p className="text-[13px] text-muted-foreground">{formatDateTime(d.at)}</p>
                </div>
                <Status value={d.status} />
                {d.status === "pending" ? <CardHere bid={bid} id={d.id} className="basis-full" /> : null}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
      {trace.events.length ? (
        <Section title={person ? "What happened" : "What happened to it"} subtitle="Newest first" flush>
          <ol className="divide-y divide-border border-t border-border">
            {events.map((e, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: two events of one kind can share a moment
              <li key={`${e.type}${e.at}${i}`} className="px-5 py-2.5 text-sm">
                {words.event(e.type)}
                <span className="block text-[13px] text-muted-foreground">
                  {formatDateTime(e.at)}
                  {e.actor === "agent" ? ", by the AI" : ""}
                </span>
              </li>
            ))}
          </ol>
          {trace.events.length > events.length ? <MoreButton onMore={() => setAll(true)} /> : null}
          {trace.events_total > trace.events.length || all ? (
            <p className="border-t border-border px-5 py-2.5 text-sm">
              <Go to={hubPath(bid)} search={{ tab: "record", about: kind, about_id: id }}>
                See all of it in the permanent record
              </Go>
            </p>
          ) : null}
        </Section>
      ) : null}
    </>
  );
}

/** Who does this work, and how much of it the AI may do alone: skills that work the same way are said once. */
export function LooksAfter({ bid, view, person }: { bid: string; view: ObjectView; person?: boolean }) {
  if (!view.owner_and_rules.length) return null;
  const says = [...new Set(view.owner_and_rules.map((o) => o.says))];
  return (
    <Section title={person ? "Who looks after them" : "Who looks after it"} className="mb-0">
      <ul className="space-y-3 text-sm">
        {says.map((text) => (
          <li key={text}>
            <span className="block text-foreground/80">{text}</span>
            <span className="mt-0.5 flex flex-wrap gap-x-4 gap-y-1">
              {view.owner_and_rules
                .filter((o) => o.says === text)
                .map((o) => (
                  <Go key={o.pack} to={`${areaPath(bid, "ai-team")}/${encodeURIComponent(o.pack)}`}>
                    {o.title}
                  </Go>
                ))}
            </span>
          </li>
        ))}
      </ul>
      {view.actions.length ? (
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer font-medium text-link">
            {person ? "What can be done" : "What can be done with it"}
          </summary>
          <ul className="mt-2 divide-y divide-border">
            {view.actions.map((a) => (
              <li key={a.key} className="flex flex-wrap items-baseline justify-between gap-x-4 py-2">
                <span>{a.title}</span>
                {a.level ? (
                  <span className="text-[13px] text-muted-foreground">
                    {AI[a.level.slug] ?? sentence(a.level.label)}
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </Section>
  );
}
const AI: Record<string, string> = {
  never: "The AI never does this",
  draft: "The AI only prepares it",
  ask_first: "The AI asks you first",
  run_and_tell: "The AI does it and tells you",
  run: "The AI does it alone",
};
