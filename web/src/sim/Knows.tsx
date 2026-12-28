/**
 * What the simulation knows: every department with what is read from it and how fresh it is, and the public figures
 * from outside. What is missing says what to add; nothing missing is ever guessed.
 */
import { ChevronDown } from "lucide-react";
import { Facts, Loaded, Section } from "@/components/kit";
import { Badge } from "@/components/ui";
import { AREAS, areaPath } from "@/hubs/registry";
import { formatDay, formatNumber, formatPercent, timeAgo } from "@/lib/format";
import { Link } from "@/lib/nav";
import { useApi } from "@/lib/queries";
import type { Place } from "./data";
import { freshWord } from "./words";
import { type Department, type Figure, type Known, useWorld, type World } from "./world";

const day = (d: string | null) => (d ? `newest ${formatDay(d)}` : "");

function One({ f }: { f: Known }) {
  return (
    <li className="py-2.5">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <p className="text-sm font-medium">{f.what}</p>
        <p className="tabular text-[13px] text-muted-foreground">
          {f.count ? [formatNumber(f.count), day(f.latest)].filter(Boolean).join(", ") : "Nothing yet"}
        </p>
      </div>
      <p className="text-[13px] text-foreground/80">
        {f.how}.{f.use === "watched" ? " Read, and not counted in the numbers by itself." : ""}
      </p>
      {f.add ? (
        <p className="text-[13px] text-muted-foreground">
          {f.count ? "It is getting old. " : ""}To make it surer: {f.add.charAt(0).toLowerCase() + f.add.slice(1)}.
        </p>
      ) : null}
    </li>
  );
}

function DepartmentRow({ d, place }: { d: Department; place: Place }) {
  const word = freshWord(d.state);
  const has = d.facts.filter((f) => f.count);
  const hub = place.desk ? undefined : AREAS.find((a) => a.area === d.area);
  return (
    <li>
      <details className="group">
        <summary className="flex min-h-12 cursor-pointer list-none items-center gap-3 px-4 sm:px-5 py-3 [&::-webkit-details-marker]:hidden">
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium">{d.title}</p>
            <p className="break-words text-[13px] text-muted-foreground">
              {has.length
                ? has
                    .slice(0, 4)
                    .map((f) => `${f.what}: ${formatNumber(f.count)}`)
                    .join(", ")
                : "Nothing to read yet"}
            </p>
          </div>
          <Badge tone={word.tone}>{word.label}</Badge>
          <ChevronDown
            className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180"
            aria-hidden
          />
        </summary>
        <div className="px-4 sm:px-5 pb-4">
          <ul className="divide-y divide-border">
            {d.facts.map((f) => (
              <One key={f.what} f={f} />
            ))}
          </ul>
          {d.feeds.length ? (
            <p className="mt-1 text-[13px] text-muted-foreground">
              Comes in by itself from{" "}
              {d.feeds
                .map(
                  (f) =>
                    `${f.name || f.what}${f.state === "broken" ? " (stopped)" : f.latest ? `, ${day(f.latest)}` : ""}`,
                )
                .join("; ")}
              .
            </p>
          ) : null}
          {hub ? (
            <Link
              to={areaPath(place.bid, hub.id) as string}
              className="mt-2 inline-flex min-h-6 items-center text-[13px] font-medium text-link"
            >
              Open {hub.title}
            </Link>
          ) : null}
        </div>
      </details>
    </li>
  );
}

export function Departments({ items, place }: { items: Department[]; place: Place }) {
  const fresh = items.filter((d) => d.state === "current").length;
  const stopped = items.filter((d) => d.state === "broken").map((d) => d.title);
  return (
    <Section
      title="From every department"
      subtitle={
        `${fresh} of ${items.length} departments have records that are up to date.` +
        (stopped.length ? ` Something stopped coming in: ${stopped.join(", ")}.` : "") +
        " They are read again each time you ask."
      }
      flush
    >
      <ul className="divide-y divide-border border-t border-border">
        {items.map((d) => (
          <DepartmentRow key={d.area} d={d} place={place} />
        ))}
      </ul>
    </Section>
  );
}

const from = (f: Figure) => (
  <a href={f.url} target="_blank" rel="noopener noreferrer" className="text-link">
    {f.source}, {/^\d{4}$/.test(f.as_of) ? f.as_of : formatDay(f.as_of)}
  </a>
);

export function Outside({ world }: { world: World }) {
  return (
    <Section title="From the world outside" subtitle="Public figures, each with its source and its date">
      <Facts
        rows={[
          [
            "New tools, prices and rules",
            !world.sources.length
              ? "The places we read haven't answered lately. We keep trying."
              : world.looked_at
                ? `Last read ${timeAgo(world.looked_at)}, from ${world.sources.join(", ")}`
                : "Not read yet. It happens by itself, several times a day.",
          ],
          [
            "How fast prices rise",
            world.inflation ? (
              <>
                {formatPercent(world.inflation.per_year)} a year ({from(world.inflation)})
              </>
            ) : (
              "Not read yet, so costs are taken as they are"
            ),
          ],
          ...world.rates.map((r): [string, React.ReactNode] => [
            `1 ${r.currency} in ${world.currency}`,
            <>
              {r.worth.toLocaleString(undefined, { maximumFractionDigits: 4 })} ({from(r)})
            </>,
          ]),
        ]}
      />
    </Section>
  );
}

export function Knows({ place }: { place: Place }) {
  const own = useApi<{ departments: Department[] }>(place.knows);
  const world = useWorld(place);
  return (
    <>
      {place.desk ? (
        <Loaded query={world}>{(w) => <Departments items={w.departments ?? []} place={place} />}</Loaded>
      ) : (
        <Loaded query={own}>{(d) => <Departments items={d.departments} place={place} />}</Loaded>
      )}
      {world.data ? <Outside world={world.data} /> : null}
    </>
  );
}
