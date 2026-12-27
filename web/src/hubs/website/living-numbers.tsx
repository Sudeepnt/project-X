/** What visitors did: counts only, never a list of people. */
import { useState } from "react";
import { DataTable, Loaded, Section } from "@/components/kit";
import { Button, EmptyState, Segmented } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatDate, formatNumber, formatPercent } from "@/lib/format";
import { useApi } from "@/lib/queries";
import { sitePath } from "./data";
import { Fold } from "./parts";
import type { LineCount, LiveState, Numbers, Site } from "./types";

const RANGES = ["7", "30", "90"] as const;

export function NumbersView({
  bid,
  site,
  state,
  onPrivacy,
}: {
  bid: string;
  site: Site;
  state: LiveState;
  onPrivacy: () => void;
}) {
  const [days, setDays] = useState<(typeof RANGES)[number]>("30");
  const q = useApi<Numbers>(sitePath(bid, site.id, `/live/numbers?days=${days}`));
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-[17px] font-semibold tracking-[-0.02em]">What visitors did</h2>
        <Segmented
          size="sm"
          value={days}
          onChange={setDays}
          options={[
            { value: "7", label: "7 days" },
            { value: "30", label: "30 days" },
            { value: "90", label: "90 days" },
          ]}
        />
      </div>
      <Loaded query={q} rows={4}>
        {(n) =>
          n.totals.views || n.totals.visitors || n.totals.enquiries ? (
            <>
              <Days n={n} />
              <div className="grid gap-x-5 lg:grid-cols-2">
                <Interests n={n} />
                <Compare n={n} state={state} onPrivacy={onPrivacy} />
              </div>
              <Lines n={n} />
              <Small n={n} />
            </>
          ) : (
            <EmptyState
              title="No visits yet"
              body="Numbers appear here once people open your website. Machines such as search crawlers are never counted."
            />
          )
        }
      </Loaded>
    </>
  );
}

/* ------------------------------------------------------------------ day by day */

const dayLabel = (iso: string) => formatDate(iso, { day: "numeric", month: "short" });

function Days({ n }: { n: Numbers }) {
  const top = Math.max(1, ...n.by_day.map((d) => d.visitors));
  const t = n.totals;
  const dense = n.by_day.length > 45;
  return (
    <Section
      title="New visitors, day by day"
      subtitle={`${dayLabel(n.since)} to ${dayLabel(n.until)}. ${formatNumber(t.views)} pages opened in all.`}
    >
      <div
        role="img"
        aria-label={`New visitors each day. ${formatNumber(t.visitors)} in all, at most ${formatNumber(top)} in one day. The table below has every day.`}
      >
        <div className="flex items-end gap-2">
          <span className="w-7 shrink-0 self-start text-end text-xs text-muted-foreground tabular">
            {formatNumber(top)}
          </span>
          <div className={cn("flex h-28 flex-1 items-end border-b border-border", dense ? "gap-px" : "gap-[2px]")}>
            {n.by_day.map((d) => (
              <div
                key={d.day}
                className="flex h-full min-w-0 flex-1 items-end"
                title={`${dayLabel(d.day)}: ${formatNumber(d.visitors)} new visitors, ${formatNumber(d.returning)} came back, ${formatNumber(d.enquiries)} wrote`}
              >
                <div
                  className="w-full rounded-t-[4px] bg-[var(--chart-1)]"
                  style={{ height: d.visitors ? `${Math.max(3, (d.visitors / top) * 100)}%` : 0 }}
                />
              </div>
            ))}
          </div>
        </div>
        <div className="mt-1 flex justify-between ps-9 text-xs text-muted-foreground">
          <span>{dayLabel(n.since)}</span>
          <span>{dayLabel(n.until)}</span>
        </div>
      </div>
      <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
        <Total label="New visitors" value={t.visitors} />
        <Total label="Visits in all" value={t.visits} />
        <Total label="Come-back visits" value={t.returning} />
        <Total label="Wrote to you" value={t.enquiries} />
      </dl>
      {t.enquiries ? (
        <p className="mt-2 text-[13px] text-muted-foreground">
          Of the {formatNumber(t.enquiries)} who wrote, {formatNumber(t.enquiries_from_remembered)} were visitors the
          site remembered, and {formatNumber(t.enquiries_from_returning)} wrote on a second or later visit.
        </p>
      ) : null}
      <div className="mt-4">
        <Fold title="Every day as a table">
          <DataTable
            label="Visits day by day"
            rows={[...n.by_day].reverse().filter((d) => d.views || d.visitors || d.enquiries)}
            rowKey={(d) => d.day}
            columns={[
              { header: "Day", cell: (d) => formatDate(d.day, { weekday: "short", day: "numeric", month: "short" }) },
              { header: "Pages opened", cell: (d) => formatNumber(d.views), align: "right" },
              { header: "New visitors", cell: (d) => formatNumber(d.visitors), align: "right" },
              { header: "Came back", cell: (d) => formatNumber(d.returning), align: "right" },
              { header: "Wrote", cell: (d) => formatNumber(d.enquiries), align: "right" },
            ]}
            empty={<p className="py-3 text-sm text-muted-foreground">No day with a visit in this time.</p>}
          />
        </Fold>
      </div>
    </Section>
  );
}

function Total({ label, value }: { label: string; value: number }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-[17px] font-semibold tabular">{formatNumber(value)}</dd>
    </div>
  );
}

/* ------------------------------------------------------------------ what interests them */

function Interests({ n }: { n: Numbers }) {
  const top = Math.max(1, ...n.interests.map((i) => i.visitors));
  return (
    <Section
      title="What interests them"
      subtitle="How many visitors looked closely at each thing you sell, and how many of them wrote."
    >
      {n.interests.length ? (
        <ul className="space-y-3.5">
          {n.interests.map((i) => (
            <li key={i.offer}>
              <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                <span className="text-sm font-medium">{i.name}</span>
                <span className="text-[13px] text-foreground/80 tabular">
                  {formatNumber(i.visitors)} looked closely, {formatNumber(i.enquiries)} wrote
                </span>
              </div>
              <div className="mt-1.5 h-2 rounded-full bg-muted" aria-hidden>
                <div
                  className="h-2 rounded-full bg-[var(--chart-1)]"
                  style={{ width: `${Math.max(2, (i.visitors / top) * 100)}%` }}
                />
              </div>
              {i.asked_about ? (
                <p className="mt-1 text-xs text-muted-foreground">
                  {formatNumber(i.asked_about)} messages were sent about it by name.
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">
          Nobody has looked closely at one thing yet. A service counts once a visitor reads it on its own, rests on it,
          or presses it.
        </p>
      )}
    </Section>
  );
}

/* ------------------------------------------------------------------ living against plain */

function Compare({ n, state, onPrivacy }: { n: Numbers; state: LiveState; onPrivacy: () => void }) {
  const c = n.compare;
  const noPlain = state.settings.holdout_percent === 0 && !c.plain.visitors;
  return (
    <Section
      title="Living against plain"
      subtitle="The only fair test: the same days, the same website, with and without it."
    >
      {c.enough ? (
        <div className="grid grid-cols-2 gap-3">
          <SideBox
            title="Saw the living site"
            rate={c.living.rate}
            visitors={c.living.visitors}
            wrote={c.living.enquiries}
          />
          <SideBox
            title="Saw the plain site"
            rate={c.plain.rate}
            visitors={c.plain.visitors}
            wrote={c.plain.enquiries}
          />
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3">
            <SideBox title="Saw the living site" visitors={c.living.visitors} wrote={c.living.enquiries} />
            <SideBox title="Saw the plain site" visitors={c.plain.visitors} wrote={c.plain.enquiries} />
          </div>
          {c.say ? <p className="mt-3 text-[13px] text-foreground/80">{c.say}</p> : null}
        </>
      )}
      {noPlain ? (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <p className="min-w-0 flex-1 basis-52 text-[13px] text-muted-foreground">
            Every visitor gets the living site now. Keep a small share on the plain site to see the difference.
          </p>
          <Button size="sm" onClick={onPrivacy}>
            Choose a share
          </Button>
        </div>
      ) : null}
    </Section>
  );
}

function SideBox({
  title,
  rate,
  visitors,
  wrote,
}: {
  title: string;
  rate?: number | null;
  visitors: number;
  wrote: number;
}) {
  return (
    <div className="rounded-xl px-4 py-3 ring-1 ring-border">
      <p className="text-xs text-muted-foreground">{title}</p>
      {rate !== undefined ? (
        <p className="mt-0.5 text-[22px] font-semibold tabular">
          {formatPercent(rate)}
          <span className="ms-1.5 text-xs font-normal text-muted-foreground">wrote</span>
        </p>
      ) : null}
      <p className={cn("text-[13px] text-foreground/80 tabular", rate === undefined && "mt-1")}>
        {formatNumber(visitors)} visitors, {formatNumber(wrote)} wrote
      </p>
    </div>
  );
}

/* ------------------------------------------------------------------ line by line */

function Lines({ n }: { n: Numbers }) {
  const many = (key: string) => n.lines.filter((l) => l.key === key).length > 1;
  const name = (l: LineCount) =>
    many(l.key) && l.variant ? `${l.title} (wording ${l.variant.toUpperCase()})` : l.title;
  return (
    <Section
      title="Which line was followed by an enquiry"
      subtitle="For each thing the website did: how many visitors saw it, and how many of them wrote to you afterwards."
      flush
    >
      <DataTable
        label="Lines and what followed"
        rows={n.lines}
        rowKey={(l) => `${l.key}-${l.variant}`}
        columns={[
          { header: "What the website did", cell: (l) => <span className="font-medium">{name(l)}</span> },
          { header: "Seen by", cell: (l) => formatNumber(l.shown), align: "right" },
          { header: "Pressed", cell: (l) => formatNumber(l.clicks), align: "right" },
          { header: "Hidden", cell: (l) => formatNumber(l.hidden), align: "right", wide: true },
          {
            header: "Wrote after seeing it",
            align: "right",
            cell: (l) =>
              l.rate == null ? (
                <span className="text-muted-foreground">Does not apply</span>
              ) : (
                <span>
                  {formatNumber(l.enquiries_after_seeing)}
                  <span className="ms-1.5 text-muted-foreground">({formatPercent(l.rate)})</span>
                </span>
              ),
          },
          {
            header: "Wrote after pressing",
            cell: (l) => formatNumber(l.enquiries_after_click),
            align: "right",
            wide: true,
          },
        ]}
        empty={<p className="px-5 pb-5 text-sm text-muted-foreground">No line has been shown yet.</p>}
      />
      <p className="border-t border-border px-5 py-3 text-xs text-muted-foreground">
        "Wrote after seeing it" counts visitors who saw the line and sent your form later. It does not prove the line
        was the reason: only "Living against plain" is a fair test.
      </p>
    </Section>
  );
}

/* ------------------------------------------------------------------ the rest, in a few lines */

function Small({ n }: { n: Numbers }) {
  const c = n.consent;
  return (
    <Section title="Also worth knowing">
      <ul className="space-y-2 text-sm text-foreground/80">
        {n.pages.length ? (
          <li>
            <span className="font-medium text-foreground">Most opened pages: </span>
            {n.pages
              .slice(0, 5)
              .map((p) => `${p.title} (${formatNumber(p.views)})`)
              .join(", ")}
            .
          </li>
        ) : null}
        <li>
          <span className="font-medium text-foreground">Remembered right now: </span>
          {formatNumber(n.remembered_now)} browsers, {formatNumber(n.known_now)} of them people who wrote to you.
        </li>
        {c.asked ? (
          <li>
            <span className="font-medium text-foreground">Asked before remembering: </span>
            the question was shown {formatNumber(c.asked)} times; {formatNumber(c.yes)} said yes and{" "}
            {formatNumber(c.no)} said no.
          </li>
        ) : null}
        {c.forgot ? (
          <li>
            <span className="font-medium text-foreground">Asked to be forgotten: </span>
            {formatNumber(c.forgot)} visitors. The site forgot them at once.
          </li>
        ) : null}
      </ul>
    </Section>
  );
}
