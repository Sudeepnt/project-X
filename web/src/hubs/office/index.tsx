/** Office: equipment and software, who can get into what, buying, trips, papers and safe copies. */
import { useEffect } from "react";
import { HubPage, Stat, Stats, useParam } from "@/components/kit";
import { Button, EmptyState, Skeleton } from "@/components/ui";
import { formatMoney, timeAgo } from "@/lib/format";
import { useNavigate, useParams } from "@/lib/nav";
import { bpath, useApi, useBid, useMe } from "@/lib/queries";
import { AccessTab } from "./access";
import { BackupsTab } from "./backups";
import { BuyingTab } from "./buying";
import { DocumentsTab } from "./documents";
import { hub } from "./meta";
import { Go, officePath } from "./parts";
import { type Found, RecordSheet, TAB_OF } from "./record";
import { SeatsTab } from "./seats";
import { renewsSoon, ThingsTab } from "./things";
import { TripsTab } from "./trips";
import type { Asset, CockpitNumbers, Doc, Purchases, Trip } from "./types";
import { waits } from "./words";

function Top({ bid, currency }: { bid: string; currency: string }) {
  const things = useApi<{ items: Asset[] }>(bpath(bid, "/admin/assets"));
  const buys = useApi<Purchases>(bpath(bid, "/admin/purchases"));
  const trips = useApi<{ items: Trip[] }>(bpath(bid, "/admin/trips"));
  const past = useApi<{ items: Doc[]; next_cursor: string | null }>(bpath(bid, "/admin/documents?status=review"));
  const top = useApi<CockpitNumbers>(bpath(bid, "/cockpit"));
  if (!things.data || !buys.data || !trips.data || !past.data) return null;
  const soon = things.data.items.filter(renewsSoon).length;
  const asked = [...buys.data.items, ...trips.data.items].filter((r) => r.status === "asked" && waits(r)).length;
  const spare = top.data?.numbers.admin?.unused_seat_spend_minor ?? 0;
  const copy = top.data?.numbers.admin?.last_verified_backup;
  const papers = past.data.items.length;
  return (
    <Stats>
      <Stat
        label="Renewing in 30 days"
        value={soon}
        hint={
          soon ? (
            <Go to={officePath(bid)} search={{ tab: "things" }}>
              See what
            </Go>
          ) : (
            "Nothing renews soon"
          )
        }
      />
      <Stat
        label="Waiting for a yes"
        value={asked}
        tone={asked ? "warning" : undefined}
        hint={asked ? <Go to={`/b/${bid}/decisions`}>Answer them</Go> : "No purchase or trip waits"}
      />
      <Stat
        label="Unused seats"
        value={formatMoney(spare, currency)}
        tone={spare ? "warning" : undefined}
        hint={
          spare ? (
            <Go to={officePath(bid)} search={{ tab: "seats" }}>
              See which
            </Go>
          ) : (
            "Nothing to save right now"
          )
        }
      />
      <Stat
        label={papers ? "Papers past their time" : "Last safe copy"}
        value={papers ? (past.data.next_cursor ? `${papers}+` : papers) : copy ? timeAgo(copy) : "None yet"}
        hint={
          papers ? (
            <Go to={officePath(bid)} search={{ tab: "documents", show: "past" }}>
              Look at them
            </Go>
          ) : (
            <Go to={officePath(bid)} search={{ tab: "backups" }}>
              See the backups
            </Go>
          )
        }
      />
    </Stats>
  );
}

/** /b/<business>/office/<id>: find what the id is, then open it in its own tab. */
function ById({ bid, id }: { bid: string; id: string }) {
  const navigate = useNavigate();
  const found = useApi<Found>(bpath(bid, `/admin/records/${id}`));
  const tab = found.data ? (TAB_OF[found.data.kind] ?? "things") : null;
  useEffect(() => {
    if (tab) navigate({ to: officePath(bid) as string, search: { tab, open: id } as never, replace: true });
  }, [tab, bid, id, navigate]);
  if (found.error)
    return (
      <EmptyState
        title="This isn't here"
        body="It may have been deleted, or you may not be allowed to see it."
        action={
          <Button variant="primary" onClick={() => navigate({ to: officePath(bid) as string })}>
            Go to Office
          </Button>
        }
      />
    );
  return (
    <div className="space-y-3" aria-busy>
      <Skeleton className="h-10 w-64" />
      <Skeleton className="h-40" />
    </div>
  );
}

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  if (id) return <ById bid={bid} id={id} />;
  return <Hub bid={bid} />;
}

function Hub({ bid }: { bid: string }) {
  const me = useMe();
  const [open, setOpen] = useParam("open");
  const currency = me.data?.businesses.find((b) => b.id === bid)?.currency;
  if (!currency)
    return (
      <div className="space-y-3" aria-busy>
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-40" />
      </div>
    );
  return (
    <>
      <HubPage
        title={hub.title}
        subtitle="The things a small office keeps track of. Nothing is bought, booked or closed without a person's yes."
        tabs={[
          {
            id: "things",
            label: "Equipment and software",
            render: () => <ThingsTab bid={bid} currency={currency} onOpen={setOpen} />,
          },
          { id: "access", label: "Who has access", render: () => <AccessTab bid={bid} open={open} /> },
          { id: "seats", label: "Unused seats", render: () => <SeatsTab bid={bid} onOpen={setOpen} /> },
          {
            id: "buying",
            label: "Asking to buy",
            render: () => <BuyingTab bid={bid} currency={currency} onOpen={setOpen} />,
          },
          { id: "trips", label: "Trips", render: () => <TripsTab bid={bid} currency={currency} onOpen={setOpen} /> },
          { id: "documents", label: "Documents", render: () => <DocumentsTab bid={bid} onOpen={setOpen} /> },
          { id: "backups", label: "Backups", render: () => <BackupsTab bid={bid} /> },
        ]}
      >
        <Top bid={bid} currency={currency} />
      </HubPage>
      <RecordSheet bid={bid} currency={currency} />
    </>
  );
}
