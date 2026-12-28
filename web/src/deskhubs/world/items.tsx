/** What was found, once each: is it right, and which of our clients does it touch? */
import { ExternalLink, Globe, Search } from "lucide-react";
import { useState } from "react";
import { Section } from "@/components/kit";
import { Badge, Button, Card, EmptyState, Input, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDay, formatNumber } from "@/lib/format";
import { Link } from "@/lib/nav";
import { useAction, useApi } from "@/lib/queries";
import { LoadError } from "@/pages/system";
import { newsWord } from "@/sim/words";
import type { Open } from "./sheet";
import { type Item, type Items, WORLD } from "./types";

type Show = "new" | "checked" | "dropped";

const HEAD: Record<Show, { title: string; sub: string; none: string; body: string }> = {
  new: {
    title: "To check",
    sub: "Plain ones went to the clients at once, marked as not checked. The others wait here until one of us says they are right.",
    none: "Nothing to check",
    body: "We look outside several times a day. What we find about the work our clients sell shows up here.",
  },
  checked: {
    title: "Checked by us",
    sub: "Clients read these as checked by our team",
    none: "Nothing checked yet",
    body: "When you say something is right, or add it yourself, it is kept here.",
  },
  dropped: {
    title: "Left out",
    sub: "Not useful or not true. No client sees them.",
    none: "Nothing left out",
    body: "What you leave out is kept here, in case it turns out to matter after all.",
  },
};

function Row({ i, show, busy, onOpen, onDrop }: RowProps) {
  const kind = newsWord(i.kind);
  const seen = [
    i.source === "Added by our team" ? i.source : `Found on ${i.source}`,
    i.sites.length > 1 ? `told by ${i.sites.length} sites` : i.sites[0],
    i.votes ? `${formatNumber(i.votes)} votes` : "",
    formatDay(i.published_on ?? i.seen_at.slice(0, 10)),
  ].filter(Boolean);
  return (
    <li className="px-4 sm:px-5 py-4">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone={kind.tone}>{kind.label}</Badge>
        {show === "new" ? (
          i.strength === "strong" ? (
            <Badge tone="good">Clients were told</Badge>
          ) : (
            <Badge tone="warning">Waits for one of us</Badge>
          )
        ) : null}
        {i.work.map((w) => (
          <Badge key={w.key}>{w.name}</Badge>
        ))}
        {i.countries.length ? <Badge>Only {i.countries.join(", ")}</Badge> : null}
      </div>
      <h3 className="mt-2 break-words text-[15px] font-medium leading-snug">
        {i.url ? (
          <a href={i.url} target="_blank" rel="noopener noreferrer nofollow" className="hover:underline">
            {i.title} <ExternalLink className="inline size-3.5 text-muted-foreground" aria-label="(opens their page)" />
          </a>
        ) : (
          i.title
        )}
      </h3>
      <p className="mt-0.5 break-words text-[13px] text-muted-foreground">
        {seen.join(", ")}
        {i.price_text ? `. Its price: ${i.price_text}` : ""}
      </p>
      {i.summary ? (
        <p className="mt-1.5 line-clamp-3 max-w-[72ch] break-words text-sm text-foreground/80">{i.summary}</p>
      ) : null}
      {i.note ? (
        <p className="mt-1.5 max-w-[72ch] break-words text-sm">
          <span className="font-medium">We said: </span>
          {i.note}
        </p>
      ) : null}
      <p className="mt-2 text-[13px]">
        <span className="text-muted-foreground">{i.touches.length ? "Touches " : ""}</span>
        {i.touches.length ? (
          i.touches.slice(0, 12).map((t, n) => (
            <span key={t.id}>
              {n ? ", " : ""}
              <Link
                to={"/desk/ask" as string}
                search={{ business: t.id } as never}
                className="font-medium text-link hover:underline"
              >
                {t.name}
              </Link>
            </span>
          ))
        ) : (
          <span className="text-muted-foreground">Touches none of the clients you look after</span>
        )}
        {i.touches.length > 12 ? ` and ${i.touches.length - 12} more` : ""}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" disabled={busy} onClick={onOpen}>
          {show === "new" ? "Check it" : show === "checked" ? "Correct it" : "It matters after all"}
        </Button>
        {show === "dropped" ? null : (
          <Button size="sm" variant="ghost" disabled={busy} onClick={onDrop}>
            Leave it out
          </Button>
        )}
      </div>
    </li>
  );
}
interface RowProps {
  i: Item;
  show: Show;
  busy: boolean;
  onOpen: () => void;
  onDrop: () => void;
}

export function ItemList({ show, onOpen }: { show: Show; onOpen: (o: Open) => void }) {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const q = new URLSearchParams({ show, ...(search.trim() ? { search: search.trim() } : {}) });
  if (page) q.set("offset", String(page * 60));
  const list = useApi<Items>(`${WORLD}?${q}`);
  const drop = useAction((id: string) => api.post(`${WORLD}/items/${id}/drop`), {
    invalidate: [WORLD],
    success: "Left out. No client sees it any more.",
  });
  const head = HEAD[show];
  if (list.error && !list.data) return <LoadError error={list.error} retry={() => list.refetch()} />;
  return (
    <Section title={head.title} subtitle={head.sub} flush>
      <div className="relative mx-4 sm:mx-5 mb-4 max-w-sm">
        <Search
          className="pointer-events-none absolute top-1/2 start-3 size-4 -translate-y-1/2 text-muted-foreground"
          aria-hidden
        />
        <Input
          className="ps-9"
          aria-label="Find by a word"
          placeholder="Find by a word"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(0);
          }}
        />
      </div>
      {!list.data ? (
        <div className="px-4 sm:px-5 pb-5">
          <Skeleton className="h-24 w-full" />
        </div>
      ) : list.data.items.length ? (
        <ul className="divide-y divide-border border-t border-border">
          {list.data.items.map((i) => (
            <Row
              key={i.id}
              i={i}
              show={show}
              busy={drop.isPending}
              onOpen={() => onOpen({ item: i })}
              onDrop={() => drop.mutate(i.id)}
            />
          ))}
        </ul>
      ) : (
        <Card className="m-5 mt-0 border-0 shadow-none ring-0">
          <EmptyState
            icon={<Globe className="size-6" />}
            title={search ? "Nothing with that word" : head.none}
            body={search ? undefined : head.body}
          />
        </Card>
      )}
      {page || list.data?.more ? (
        <div className="flex justify-between border-t border-border px-4 sm:px-5 py-2.5">
          <Button size="sm" variant="ghost" disabled={!page} onClick={() => setPage(page - 1)}>
            Newer
          </Button>
          <Button size="sm" variant="ghost" disabled={!list.data?.more} onClick={() => setPage(page + 1)}>
            Older
          </Button>
        </div>
      ) : null}
    </Section>
  );
}
