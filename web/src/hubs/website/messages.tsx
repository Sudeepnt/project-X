/** Messages: what people sent through the website's contact form. */
import { useState } from "react";
import { DataTable, Section } from "@/components/kit";
import { Button, EmptyState, Skeleton } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { formatDateTime, timeAgo } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { gpath, useList } from "@/lib/queries";
import { contactLink } from "./links";
import { PersonSheet } from "./living-people";
import { Notice, Out } from "./parts";
import type { Contact, Site } from "./types";

export function MessagesTab({ bid, site }: { bid: string; site?: Site }) {
  const list = useList<Contact>(gpath(bid, "/contacts?source=website&limit=30"));
  const [seen, setSeen] = useState<Contact | null>(null);
  const navigate = useNavigate();
  const openPerson = (c: Contact) => {
    const { to, search } = contactLink(bid, c.id);
    navigate({ to: to as string, search: (search ?? {}) as never });
  };
  const rows = list.rows;
  return (
    <Section
      title="Messages from your website"
      subtitle="Everyone who filled in your contact form. Each of them is also in your list of people, where you can answer."
      flush
    >
      {list.error ? (
        <div className="px-5 pb-5">
          <Notice tone="warning">{errorMessage(list.error)}</Notice>
        </div>
      ) : !rows ? (
        <div className="space-y-2 px-5 pb-5">
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
        </div>
      ) : (
        <DataTable
          label="Messages from the website"
          rows={rows}
          rowKey={(c) => c.id}
          hasMore={list.hasMore}
          onMore={list.more}
          loadingMore={list.loadingMore}
          columns={[
            {
              header: "From",
              cell: (c) => (
                <span>
                  <span className="font-medium">{c.name || c.email || "Someone"}</span>
                  {c.name && c.email ? (
                    <span className="block text-xs text-muted-foreground [overflow-wrap:anywhere]">{c.email}</span>
                  ) : null}
                </span>
              ),
            },
            {
              header: "Message",
              cell: (c) => (
                <span className="block max-w-xl">
                  {c.attributes?.website_about ? (
                    <span className="block text-xs text-muted-foreground">About: {c.attributes.website_about}</span>
                  ) : null}
                  <span className="line-clamp-3 whitespace-pre-wrap">
                    {c.attributes?.website_message || <span className="text-muted-foreground">No message text.</span>}
                  </span>
                </span>
              ),
            },
            {
              header: "When",
              className: "whitespace-nowrap",
              cell: (c) => (
                <span title={formatDateTime(c.created_at)}>{timeAgo(c.last_activity_at ?? c.created_at)}</span>
              ),
            },
            {
              header: "More",
              cell: (c) => (
                <span className="flex justify-end gap-1.5 whitespace-nowrap">
                  {site ? (
                    <Button size="sm" onClick={() => setSeen(c)}>
                      What they looked at
                    </Button>
                  ) : null}
                  <Button size="sm" variant="ghost" onClick={() => openPerson(c)}>
                    Open person
                  </Button>
                </span>
              ),
            },
          ]}
          empty={
            <EmptyState
              title="No messages yet"
              body="When someone fills in the contact form on your website, their message shows here, and you get a notification."
              action={site?.live_url ? <Out href={site.live_url}>Open your website</Out> : undefined}
            />
          }
        />
      )}
      <p className="border-t border-border px-5 py-3 text-xs text-muted-foreground">
        When a person writes again, their new message takes the place of the old one here.
      </p>
      {site ? (
        <PersonSheet
          bid={bid}
          site={site}
          id={seen?.id ?? null}
          message={seen?.attributes?.website_message}
          onClose={() => setSeen(null)}
        />
      ) : null}
    </Section>
  );
}
