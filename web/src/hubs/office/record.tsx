/** One thing the office keeps track of, opened over its list, with everything you can do to it. */
import { useState } from "react";
import { Facts, Loaded, useParam } from "@/components/kit";
import { Badge, Button, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { areaPath, recordPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { formatDate, formatDay, formatMoney } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { QuoteForm } from "./buying";
import { DocForm, useDeleteDoc } from "./documents";
import { decisionPath, Go, GoPath, Notice, Out, officePath, officePaths, Pill, WaitingNote } from "./parts";
import { ThingForm } from "./things";
import type { Asset, Doc, Purchase, Trip } from "./types";
import { assetKind, buyKind, fileSize, folderWord, perWord, purchaseWord, said, tripWord, waits } from "./words";

export interface Found {
  kind: string;
  record: unknown;
}
/** Which tab shows each kind of record. */
export const TAB_OF: Record<string, string> = {
  asset: "things",
  access: "access",
  purchase_request: "buying",
  trip: "trips",
  document: "documents",
  backup: "backups",
};

const NAMES: Record<string, string> = {
  asset: "On your list",
  purchase_request: "Asked to buy",
  trip: "A work trip",
  document: "A document",
};

export function RecordSheet({ bid, currency }: { bid: string; currency: string }) {
  const [id, setId] = useParam("open");
  const found = useApi<Found>(id ? bpath(bid, `/admin/records/${id}`) : null);
  const close = () => setId(null);
  const kind = found.data?.kind;
  // Access and backups are shown in their own lists, not over them.
  if (!id || kind === "access" || kind === "backup") return null;
  const r = found.data?.record as { name?: string; item?: string; destination?: string; title?: string } | undefined;
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && close()}
      title={r?.name ?? r?.item ?? r?.destination ?? r?.title ?? "One moment"}
      subtitle={kind ? NAMES[kind] : undefined}
    >
      <Loaded query={found} rows={3}>
        {(d) => {
          if (d.kind === "asset") return <Thing bid={bid} currency={currency} a={d.record as Asset} />;
          if (d.kind === "purchase_request") return <Buy bid={bid} p={d.record as Purchase} />;
          if (d.kind === "trip") return <TripView bid={bid} t={d.record as Trip} />;
          if (d.kind === "document") return <Document bid={bid} d={d.record as Doc} onGone={close} />;
          return <p className="text-sm text-muted-foreground">This kind of record can't be shown here yet.</p>;
        }}
      </Loaded>
    </Sheet>
  );
}

function Thing({ bid, currency, a }: { bid: string; currency: string; a: Asset }) {
  const [editing, setEditing] = useState(false);
  const mark = useAction((status: string) => api.patch(bpath(bid, `/admin/assets/${a.id}`), { status }), {
    invalidate: officePaths(bid),
    success: (r) => ((r as Asset).status === "active" ? "Back in use" : "Marked as no longer used"),
  });
  const active = a.status === "active";
  return (
    <div className="space-y-5">
      {active ? null : <Notice>You no longer use this. You won't hear about its renewal.</Notice>}
      {a.owner_left ? (
        <Notice tone="warning">
          {a.owner_name} looks after this and has left or is leaving. Choose someone else under Change.
        </Notice>
      ) : null}
      <Facts
        rows={[
          ["Kind", assetKind(a.kind)],
          ["Bought from", a.vendor],
          [
            "Cost",
            a.cost_minor ? (
              <span key="cost" className="tabular">
                {formatMoney(a.cost_minor, a.currency)} {perWord(a.billing)}
              </span>
            ) : null,
          ],
          [a.billing === "once" ? "Runs out" : "Renews", a.renews_on ? formatDay(a.renews_on) : null],
          ["Seats paid for", a.seats],
          ["Looked after by", a.owner_name ?? "Nobody yet"],
        ]}
      />
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" onClick={() => setEditing(true)}>
          Change
        </Button>
        {active ? (
          <Button
            loading={mark.isPending}
            onClick={async () => {
              const sure = await ask({
                title: `Is ${a.name} no longer used?`,
                body: "It moves off your list and you stop hearing about its renewal. This cancels nothing with the seller: do that yourself first.",
                confirmLabel: "No longer used",
              });
              if (sure) mark.mutate("cancelled");
            }}
          >
            No longer used
          </Button>
        ) : (
          <Button loading={mark.isPending} onClick={() => mark.mutate("active")}>
            Use it again
          </Button>
        )}
      </div>
      {editing ? <ThingForm bid={bid} currency={currency} thing={a} onClose={() => setEditing(false)} /> : null}
    </div>
  );
}

/** A request that got a no, or couldn't be carried out, says so with the way to the card. */
function Answered({ bid, r, no }: { bid: string; r: Purchase | Trip; no: string }) {
  const answer = said(r);
  if (r.status !== "asked" || !r.decision_id) return null;
  if (waits(r)) return null;
  if (answer === "no")
    return (
      <Notice>
        {no} <Go to={decisionPath(bid, r.decision_id)}>See the answer</Go>
      </Notice>
    );
  if (answer === "failed")
    return (
      <Notice tone="critical">
        You said yes, but it couldn't be carried out. <Go to={decisionPath(bid, r.decision_id)}>See what went wrong</Go>
      </Notice>
    );
  if (answer === "yes") return <Notice tone="good">You said yes. It is being carried out now.</Notice>;
  return null;
}

function Buy({ bid, p }: { bid: string; p: Purchase }) {
  const bill = p.bill_id ? recordPath(bid, "bill", p.bill_id) : null;
  return (
    <div className="space-y-5">
      {p.status === "asked" && waits(p) && p.decision_id ? (
        <WaitingNote bid={bid} id={p.decision_id}>
          Nothing is bought yet.
        </WaitingNote>
      ) : null}
      <Answered bid={bid} r={p} no="It was turned down, so it isn't bought." />
      <Facts
        rows={[
          ["Where it stands", <Pill key="s" word={purchaseWord(p)} />],
          ["Why", p.reason],
          ["Kind", buyKind(p.kind)],
          ["Asked by", p.requested_by],
          ["Asked on", formatDate(p.created_at)],
          [
            "Bill",
            bill ? (
              <GoPath key="bill" path={bill}>
                Open the bill
              </GoPath>
            ) : null,
          ],
          [
            "On your list",
            p.asset_id ? (
              <Go key="list" to={officePath(bid)} search={{ tab: "things", open: p.asset_id }}>
                See it there
              </Go>
            ) : null,
          ],
        ]}
      />
      {p.quotes.length ? (
        <div>
          <h3 className="mb-2 text-[13px] font-semibold text-foreground/80">What sellers want for it</h3>
          <ul className="divide-y divide-border rounded-xl ring-1 ring-border">
            {p.quotes.map((q, i) => (
              <li
                // Two sellers can have the same name and price; their place in the list tells them apart.
                // biome-ignore lint/suspicious/noArrayIndexKey: prices are only ever added at the end
                key={i}
                className="flex items-center justify-between gap-3 px-4 py-3 text-sm"
              >
                <span className="min-w-0">
                  <span className="font-medium break-words">{q.vendor}</span>{" "}
                  {p.chosen && p.chosen.vendor === q.vendor && p.chosen.amount_minor === q.amount_minor ? (
                    <Badge tone="good">Cheapest, chosen</Badge>
                  ) : null}
                  {q.note ? <span className="block text-[13px] text-muted-foreground">{q.note}</span> : null}
                </span>
                <span className="tabular">{formatMoney(q.amount_minor, p.currency)}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {p.status === "quoting" ? (
        <>
          <p className="text-sm text-foreground/80">
            {p.quotes.length
              ? "At this price a second seller has to be asked first. Then the cheapest goes to whoever says yes."
              : "Add what a seller wants for it, and it goes to whoever says yes."}
          </p>
          <QuoteForm bid={bid} p={p} />
        </>
      ) : null}
    </div>
  );
}

function TripView({ bid, t }: { bid: string; t: Trip }) {
  const over = t.spent_minor != null && t.spent_minor > t.budget_minor;
  return (
    <div className="space-y-5">
      {t.status === "asked" && waits(t) && t.decision_id ? (
        <WaitingNote bid={bid} id={t.decision_id}>
          Don't book anything yet.
        </WaitingNote>
      ) : null}
      <Answered bid={bid} r={t} no="The trip was turned down." />
      <Facts
        rows={[
          ["Where it stands", <Pill key="s" word={tripWord(t)} />],
          ["Who", t.employee_name ?? "Someone no longer listed"],
          ["What for", t.purpose],
          ["First day", formatDay(t.start_date)],
          ["Last day", formatDay(t.end_date)],
          [
            "May cost",
            <span key="b" className="tabular">
              {formatMoney(t.budget_minor, t.currency)}
            </span>,
          ],
          [
            "Really cost",
            t.spent_minor == null ? null : (
              <span key="p" className={over ? "text-destructive tabular" : "tabular"}>
                {formatMoney(t.spent_minor, t.currency)}
              </span>
            ),
          ],
        ]}
      />
      {t.status === "closed" ? (
        <p className="text-sm text-foreground/80">
          {over ? "It cost more than was agreed." : "It stayed within what was agreed."}
        </p>
      ) : t.status === "approved" ? (
        <p className="text-sm text-foreground/80">
          A week after the last day, the approved travel expenses of those days are added up here. Hand them in under{" "}
          <GoPath path={areaPath(bid, "people", "expenses")}>People, Expenses</GoPath>.
        </p>
      ) : null}
    </div>
  );
}

function Document({ bid, d, onGone }: { bid: string; d: Doc; onGone: () => void }) {
  const [editing, setEditing] = useState(false);
  const drop = useDeleteDoc(bid, d, onGone);
  const past = d.status === "review";
  return (
    <div className="space-y-5">
      {past ? (
        <Notice tone="warning">
          This no longer has to be kept. Delete it, or change the date if you want to keep it longer.
        </Notice>
      ) : null}
      <Facts
        rows={[
          ["Folder", folderWord(d.folder)],
          ["Date on it", formatDay(d.date)],
          ["Keep until", d.keep_until ? formatDay(d.keep_until) : "For good"],
          ["Size", fileSize(d.size)],
          [
            "File",
            <Out key="f" href={d.download}>
              Open the file
            </Out>,
          ],
        ]}
      />
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" onClick={() => setEditing(true)}>
          Change
        </Button>
        <Button variant="ghost" loading={drop.pending} onClick={drop.go}>
          Delete
        </Button>
      </div>
      {editing ? <DocForm bid={bid} doc={d} onClose={() => setEditing(false)} /> : null}
    </div>
  );
}
