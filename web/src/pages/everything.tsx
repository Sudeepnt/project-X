/**
 * Everything: every area of the product on one page, in the few plain groups a founder thinks in. The
 * list is the registry (hubs found by folder, and the older pages), so a new area appears here by itself.
 * A person pins the few they use; those then sit in the menu.
 */
import { Search, Star } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { MAX_PINS, usePins } from "@/cockpit/pins";
import { findPlaces, type Place, visibleAreas } from "@/cockpit/places";
import { EmptyState, PageHeader } from "@/components/ui";
import { AREAS, areaPath, GROUPS } from "@/hubs/registry";
import type { HubMeta } from "@/hubs/types";
import { cn } from "@/lib/cn";
import { Link } from "@/lib/nav";
import { useBid, useMe } from "@/lib/queries";

function PinButton({ area }: { area: HubMeta }) {
  const { isPinned, toggle } = usePins();
  const pinned = isPinned(area.id);
  return (
    <button
      type="button"
      aria-pressed={pinned}
      aria-label={pinned ? `Unpin ${area.title}` : `Pin ${area.title} to the menu`}
      title={pinned ? "Unpin from the menu" : "Pin to the menu"}
      onClick={() => {
        const result = toggle(area.id);
        if (result === "full") toast.error(`You can pin ${MAX_PINS} areas. Unpin one first.`);
      }}
      className={cn(
        "relative z-10 shrink-0 rounded-full p-2 hover:bg-fill-2",
        pinned ? "text-accent" : "text-faint hover:text-text-2",
      )}
    >
      <Star className="size-[18px]" fill={pinned ? "currentColor" : "none"} aria-hidden />
    </button>
  );
}

function AreaCard({ bid, area, tabs }: { bid: string; area: HubMeta; tabs?: Place[] }) {
  const Icon = area.icon;
  return (
    <li className="relative flex min-w-0 flex-col rounded-[18px] bg-surface p-4 shadow-[var(--shadow-sm)] ring-1 ring-hairline transition-shadow hover:shadow-[var(--shadow-md)]">
      <div className="flex items-start gap-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-[12px] bg-accent-soft text-accent">
          <Icon className="size-5" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="text-[15.5px] font-semibold tracking-[-0.01em]">
            {/* The whole card opens the area; the star and the tab links sit above it. */}
            <Link
              to={areaPath(bid, area.id) as string}
              className="after:absolute after:inset-0 after:rounded-[18px] focus-visible:outline-none focus-visible:after:outline-3 focus-visible:after:outline-[color-mix(in_srgb,var(--accent)_45%,transparent)]"
            >
              {area.title}
            </Link>
          </h3>
          <p className="mt-0.5 text-[13.5px] leading-snug text-muted">{area.blurb}</p>
        </div>
        <PinButton area={area} />
      </div>
      {tabs?.length ? (
        <p className="relative z-10 mt-3 flex flex-wrap gap-1.5">
          {tabs.map((p) => {
            const [to, query] = p.path(bid).split("?");
            return (
              <Link
                key={p.key}
                to={to as string}
                search={Object.fromEntries(new URLSearchParams(query ?? "")) as never}
                className="rounded-full bg-accent-soft px-2.5 py-0.5 text-[12.5px] font-medium text-accent hover:brightness-95"
              >
                {p.tab?.label}
              </Link>
            );
          })}
        </p>
      ) : area.tabs.length ? (
        <p className="mt-3 truncate text-[12.5px] text-faint">{area.tabs.map((t) => t.label).join(" · ")}</p>
      ) : null}
    </li>
  );
}

const GRID = "grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3";

export function Everything() {
  const bid = useBid();
  const { data: me } = useMe();
  const { pins } = usePins();
  const [query, setQuery] = useState("");
  const areas = useMemo(
    () =>
      visibleAreas(
        me?.businesses.find((b) => b.id === bid),
        AREAS,
      ),
    [me, bid],
  );
  const found = useMemo(() => (query.trim() ? findPlaces(query, areas, 60) : null), [query, areas]);
  const pinned = pins.map((id) => areas.find((a) => a.id === id)).filter((a): a is HubMeta => !!a);

  // While searching: the areas that match, each with the tabs that match inside it.
  const hits = found
    ? [...new Set(found.map((p) => p.area))].map((area) => ({
        area,
        tabs: found.filter((p) => p.area === area && p.tab),
      }))
    : null;

  return (
    <div>
      <PageHeader
        title="Everything"
        subtitle="Every part of your business in one place. Star the few you use to keep them close."
      />
      <div className="relative mb-6 max-w-xl">
        <Search
          className="pointer-events-none absolute top-1/2 start-3.5 size-4 -translate-y-1/2 text-faint"
          aria-hidden
        />
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          aria-label="Find an area or a tab"
          placeholder="Find an area or a tab"
          className="h-11 w-full rounded-[14px] border border-hairline bg-surface ps-10 pe-3 text-[16px] outline-none placeholder:text-faint focus:border-accent focus:shadow-[0_0_0_4px_var(--accent-soft)]"
        />
      </div>

      {hits ? (
        hits.length ? (
          <ul className={GRID} aria-label="What was found">
            {hits.map((h) => (
              <AreaCard key={h.area.id} bid={bid} area={h.area} tabs={h.tabs} />
            ))}
          </ul>
        ) : (
          <EmptyState
            icon={<Search className="size-6" />}
            title="Nothing by that name"
            body="Try another word, or ask for it in plain words from the Ask box."
          />
        )
      ) : (
        <>
          {pinned.length ? (
            <section aria-labelledby="group-pinned" className="mb-7">
              <h2 id="group-pinned" className="mb-2.5 px-1 text-[13px] font-semibold text-muted">
                Pinned
              </h2>
              <ul className={GRID}>
                {pinned.map((a) => (
                  <AreaCard key={a.id} bid={bid} area={a} />
                ))}
              </ul>
            </section>
          ) : null}
          {GROUPS.map((g) => {
            const inGroup = areas.filter((a) => a.group === g.id);
            if (!inGroup.length) return null;
            return (
              <section key={g.id} aria-labelledby={`group-${g.id}`} className="mb-7">
                <h2 id={`group-${g.id}`} className="mb-2.5 px-1 text-[13px] font-semibold text-muted">
                  {g.title}
                </h2>
                <ul className={GRID}>
                  {inGroup.map((a) => (
                    <AreaCard key={a.id} bid={bid} area={a} />
                  ))}
                </ul>
              </section>
            );
          })}
          {/* An area whose group this page does not know yet still shows. */}
          {areas.some((a) => !GROUPS.some((g) => g.id === a.group)) ? (
            <section aria-label="More" className="mb-7">
              <h2 className="mb-2.5 px-1 text-[13px] font-semibold text-muted">More</h2>
              <ul className={GRID}>
                {areas
                  .filter((a) => !GROUPS.some((g) => g.id === a.group))
                  .map((a) => (
                    <AreaCard key={a.id} bid={bid} area={a} />
                  ))}
              </ul>
            </section>
          ) : null}
        </>
      )}
    </div>
  );
}
