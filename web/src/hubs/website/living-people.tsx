/** People who wrote, and what the website remembers of their visits. A person appears only after they sent the form. */
import { DataTable, Facts, Section, useParam } from "@/components/kit";
import { Badge, EmptyState, Sheet, Skeleton } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime, formatNumber, sentence, timeAgo } from "@/lib/format";
import { useApi, useList } from "@/lib/queries";
import { sitePath } from "./data";
import { contactLink } from "./links";
import { Go, Notice } from "./parts";
import type { Remembered, Site, Writer } from "./types";

export function PeopleWhoWrote({ bid, site }: { bid: string; site: Site }) {
  const list = useList<Writer>(sitePath(bid, site.id, "/live/contacts?limit=20"));
  const [person, setPerson] = useParam("person");
  const rows = list.rows;
  return (
    <Section
      title="People who wrote"
      subtitle="Visitors who sent your contact form, with what they looked at before. Nobody is listed until they give their details."
      flush
    >
      {list.error ? (
        <p className="px-5 pb-5 text-sm text-muted-foreground">{errorMessage(list.error)}</p>
      ) : !rows ? (
        <div className="space-y-2 px-5 pb-5">
          <Skeleton className="h-10" />
          <Skeleton className="h-10" />
        </div>
      ) : (
        <DataTable
          label="People who wrote through the website"
          rows={rows}
          rowKey={(w) => w.contact_id}
          onRowClick={(w) => setPerson(w.contact_id)}
          hasMore={list.hasMore}
          onMore={list.more}
          loadingMore={list.loadingMore}
          columns={[
            {
              header: "Who",
              cell: (w) => (
                <span>
                  <span className="font-medium">{w.name || w.email || "Someone"}</span>
                  {w.name && w.email ? <span className="block text-xs text-muted-foreground">{w.email}</span> : null}
                </span>
              ),
            },
            {
              header: "Looked at",
              cell: (w) =>
                w.looked_at.length ? (
                  w.looked_at.join(", ")
                ) : (
                  <span className="text-muted-foreground">Nothing closely</span>
                ),
            },
            { header: "Visits", cell: (w) => formatNumber(w.visits), align: "right" },
            { header: "Last seen", cell: (w) => timeAgo(w.last_seen_at), align: "right" },
          ]}
          empty={<EmptyState title="Nobody yet" body="A visitor appears here after they send your contact form." />}
        />
      )}
      <PersonSheet bid={bid} site={site} id={person ?? null} onClose={() => setPerson(null)} />
    </Section>
  );
}

const CAME: Record<string, string> = {
  utm_source: "From",
  utm_medium: "Through",
  utm_campaign: "Campaign",
  utm_content: "Which post",
  utm_term: "Search words",
  ref: "From the site",
};

/** What the website remembers about one person. Also used from Messages. */
export function PersonSheet({
  bid,
  site,
  id,
  message,
  onClose,
}: {
  bid: string;
  site: Site;
  id: string | null;
  message?: string | null;
  onClose: () => void;
}) {
  const q = useApi<Remembered>(id ? sitePath(bid, site.id, `/live/contacts/${id}`) : null);
  const r = q.data;
  const close = r?.offers.filter((o) => o.closely) ?? [];
  const glance = r?.offers.filter((o) => !o.closely) ?? [];
  return (
    <Sheet
      open={!!id}
      onOpenChange={(o) => !o && onClose()}
      title="On your website"
      subtitle="What the website remembers about this person's visits. Never anything they typed, except the message they sent you."
      footer={id ? <Go {...contactLink(bid, id)}>Open this person</Go> : undefined}
    >
      {message ? (
        <div className="mb-5 rounded-xl bg-muted px-4 py-3">
          <p className="text-xs font-medium text-foreground/80">Their message</p>
          <p className="mt-1 text-sm whitespace-pre-wrap">{message}</p>
        </div>
      ) : null}
      {q.error ? (
        <Notice tone="warning">{errorMessage(q.error)}</Notice>
      ) : !r ? (
        <Skeleton className="h-48" />
      ) : !r.remembered ? (
        <Notice>{r.say ?? "The website remembers nothing about this person."}</Notice>
      ) : (
        <div className="space-y-5">
          <Facts
            rows={[
              ["Visits", formatNumber(r.visits)],
              ["Pages opened", formatNumber(r.views)],
              ["First visit", r.first_seen_at ? formatDateTime(r.first_seen_at) : null],
              ["Last visit", r.last_seen_at ? formatDateTime(r.last_seen_at) : null],
              ["Wrote to you", r.enquired_at ? formatDateTime(r.enquired_at) : null],
              ...Object.entries(r.came_from ?? {}).map(
                ([k, v]) => [CAME[k] ?? sentence(k.replace(/^utm_/, "")), sentence(String(v))] as [string, string],
              ),
            ]}
          />
          <Part title="Looked closely at">
            {close.length ? (
              <Chips items={close.map((o) => o.name)} tone="accent" />
            ) : (
              <p className="text-sm text-muted-foreground">Nothing stood out.</p>
            )}
            {glance.length ? (
              <p className="mt-2 text-[13px] text-muted-foreground">
                Also on their screen: {glance.map((o) => o.name).join(", ")}.
              </p>
            ) : null}
          </Part>
          {r.pages.length ? (
            <Part title="Pages they opened">
              <Chips items={r.pages.map((p) => `${p.title} (${formatNumber(p.views)})`)} />
            </Part>
          ) : null}
          {r.lines_seen.length ? (
            <Part title="What the website did for them">
              <ul className="list-disc space-y-1 ps-5 text-sm text-foreground/80">
                {r.lines_seen.map((l) => (
                  <li key={l.key}>{l.title}</li>
                ))}
              </ul>
            </Part>
          ) : null}
        </div>
      )}
    </Sheet>
  );
}

function Part({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <h3 className="mb-1.5 text-[13px] font-medium text-foreground/80">{title}</h3>
      {children}
    </div>
  );
}

function Chips({ items, tone = "neutral" }: { items: string[]; tone?: "neutral" | "accent" }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((i) => (
        <Badge key={i} tone={tone}>
          {i}
        </Badge>
      ))}
    </div>
  );
}
