/** Sudden complaints: what happened, what is held back, and saying it is over. */
import { TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { DataTable, Facts, Loaded, LoadedList, Section } from "@/components/kit";
import { Button, EmptyState, platformLabel } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { gpath, useAction, useApi, useList } from "@/lib/queries";
import { touched } from "./data";
import { channelsPath, inboxPath, ownRecord, questionsPath } from "./links";
import { Back, Go, Note, RecordHead, Stars, useGo } from "./parts";
import type { Account, Platform, Review, Spike } from "./types";
import { signalLine, usualDay } from "./words";

const lines = (s: Spike) =>
  Object.entries(s.signals)
    .filter(([, n]) => n > 0)
    .map(([kind, n]) => signalLine(kind, n));

export function SpikeNow({ bid, spike }: { bid: string; spike: Spike }) {
  const go = useGo();
  return (
    <div
      role="status"
      className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-destructive/10 px-5 py-4"
    >
      <div className="flex min-w-0 items-start gap-3">
        <TriangleAlert className="mt-0.5 size-5 shrink-0 text-destructive" aria-hidden />
        <div className="min-w-0 text-sm">
          <p className="text-sm font-semibold">More complaints than usual</p>
          <p className="text-foreground/80">
            {lines(spike).join(", ")} in one day. On a usual day: {usualDay(spike.baseline).toLowerCase()}. Noticed{" "}
            {formatDateTime(spike.detected_at)}.
          </p>
        </div>
      </div>
      <Button size="sm" onClick={() => go(ownRecord(bid, spike.id))}>
        See what happened
      </Button>
    </div>
  );
}

export function Spikes({ bid, spikes }: { bid: string; spikes: ReturnType<typeof useApi<{ items: Spike[] }>> }) {
  const go = useGo();
  return (
    <Section
      title="Sudden complaints"
      subtitle="Every hour we compare the last day with a usual one. If complaints jump, we tell you and hold back scheduled posts."
      flush
    >
      <Loaded query={spikes} rows={1}>
        {(d) =>
          d.items.length ? (
            <DataTable
              label="Sudden complaints"
              rows={d.items}
              rowKey={(s) => s.id}
              onRowClick={(s) => go(ownRecord(bid, s.id))}
              columns={[
                { header: "Noticed", cell: (s) => formatDateTime(s.detected_at) },
                { header: "What came in", cell: (s) => lines(s).join(", ") || "Not recorded" },
                { header: "Usual day", cell: (s) => usualDay(s.baseline), wide: true },
                {
                  header: "Now",
                  cell: (s) =>
                    s.status === "open" ? <span className="text-destructive">Still going on</span> : "Over",
                },
              ]}
            />
          ) : (
            <p className="px-5 pb-5 text-sm text-muted-foreground">None so far.</p>
          )
        }
      </Loaded>
    </Section>
  );
}

const held = (platforms: Platform[]): Account[] =>
  platforms.flatMap((p) => p.accounts.filter((a) => a.settings?.paused === true && a.status !== "revoked"));

/** What is held back, account by account, with a way to start each again. */
function Posting({ bid, open }: { bid: string; open: boolean }) {
  const path = gpath(bid, "/channels");
  const channels = useApi<{ platforms: Platform[] }>(path);
  const start = useAction(
    (a: Account) => api.patch(gpath(bid, `/channels/accounts/${a.id}`), { settings: { paused: false } }),
    { invalidate: [path, gpath(bid, "/posts")], success: "Posting has started again" },
  );
  return (
    <Section title="What is held back" subtitle="Scheduled posts do not go out from a stopped account.">
      <Loaded query={channels} rows={1}>
        {(d) => {
          const stopped = held(d.platforms);
          const any = d.platforms.some((p) => p.accounts.some((a) => a.status !== "revoked"));
          if (!any)
            return (
              <p className="text-sm text-foreground/80">
                You have no accounts connected, so there was nothing to hold back.
              </p>
            );
          if (!stopped.length)
            return <p className="text-sm text-foreground/80">Nothing. All your accounts are posting.</p>;
          return (
            <>
              {!open ? (
                <Note tone="warning" className="mb-3">
                  The complaints are over, but these accounts are still stopped. Start them when you are ready.
                </Note>
              ) : null}
              <ul className="divide-y divide-border">
                {stopped.map((a) => (
                  <li key={a.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5 text-sm">
                    <span className="min-w-0 break-words">
                      <span className="font-medium">{platformLabel(a.platform)}</span>
                      {a.name ? <span className="text-muted-foreground"> {a.name}</span> : null}
                    </span>
                    <Button
                      size="sm"
                      loading={start.isPending && start.variables?.id === a.id}
                      onClick={() => start.mutate(a)}
                    >
                      Start posting again
                    </Button>
                  </li>
                ))}
              </ul>
            </>
          );
        }}
      </Loaded>
      <p className="mt-3 text-[13px] text-muted-foreground">
        <Go to={channelsPath(bid)}>All your accounts</Go>
      </p>
    </Section>
  );
}

function Unhappy({ bid, since, until }: { bid: string; since: string; until: string | null }) {
  const go = useGo();
  const list = useList<Review>(gpath(bid, "/reviews?show=unhappy&limit=50"));
  const from = new Date(since).getTime() - 864e5;
  const to = until ? new Date(until).getTime() : Number.POSITIVE_INFINITY;
  return (
    <Section title="The unhappy reviews" subtitle="From the day before we noticed." flush>
      <LoadedList list={list}>
        {(rows) => (
          <DataTable
            label="Unhappy reviews"
            rows={rows.filter((r) => {
              const at = new Date(r.reviewed_at ?? 0).getTime();
              return at >= from && at <= to;
            })}
            rowKey={(r) => r.id}
            onRowClick={(r) => go(ownRecord(bid, r.id))}
            hasMore={list.hasMore}
            onMore={list.more}
            loadingMore={list.loadingMore}
            empty={<EmptyState title="No unhappy reviews then" body="The complaints came from another place." />}
            columns={[
              { header: "What they said", cell: (r) => r.text || "Only stars, no words" },
              { header: "Stars", cell: (r) => <Stars n={r.rating} /> },
              { header: "Where", cell: (r) => platformLabel(r.platform) },
              { header: "Who", cell: (r) => r.author || "Not named" },
            ]}
          />
        )}
      </LoadedList>
    </Section>
  );
}

export function SpikePage({ bid, id }: { bid: string; id: string }) {
  const list = useApi<{ items: Spike[] }>(gpath(bid, "/crises"));
  const over = useAction(() => api.post(gpath(bid, `/crises/${id}/resolve`)), {
    invalidate: touched(bid),
    success: "Marked as over",
  });
  const places: ReactNode[] = [];
  const questions = questionsPath(bid);
  if (questions)
    places.push(
      <Go key="q" to={questions}>
        Customer questions
      </Go>,
    );
  places.push(
    <Go key="i" to={inboxPath(bid)}>
      Comments and messages
    </Go>,
  );
  return (
    <div>
      <Back bid={bid} tab="reviews">
        What people say
      </Back>
      <Loaded query={list}>
        {(d) => {
          const s = d.items.find((x) => x.id === id);
          if (!s) return <EmptyState title="This is no longer here" body="The record may have been removed." />;
          const open = s.status === "open";
          return (
            <>
              <RecordHead
                title="More complaints than usual"
                under={open ? <span className="font-medium text-destructive">Still going on</span> : "Over"}
                actions={
                  open ? (
                    <Button
                      variant="primary"
                      loading={over.isPending}
                      onClick={async () =>
                        (await ask({
                          title: "Is it over?",
                          body: "We start watching for new complaints from now. Accounts that were stopped stay stopped until you start them again.",
                          confirmLabel: "Yes, it is over",
                          cancelLabel: "Not yet",
                        })) && over.mutate()
                      }
                    >
                      It is over
                    </Button>
                  ) : null
                }
              />
              {open ? (
                <Note className="mb-5">
                  Answer the unhappy people first, one by one. Once it is quiet again, say it is over.
                </Note>
              ) : null}
              <div className="grid items-start gap-x-5 lg:grid-cols-2">
                <Section title="What happened">
                  <Facts
                    rows={[
                      ["Noticed", formatDateTime(s.detected_at)],
                      ...lines(s).map((l, i): [string, ReactNode] => [i ? "Also" : "In one day", l]),
                      ["On a usual day", usualDay(s.baseline)],
                      ["Over since", s.resolved_at ? formatDateTime(s.resolved_at) : null],
                    ]}
                  />
                  <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-muted-foreground">
                    <span>Read what people wrote:</span>
                    {places}
                  </p>
                </Section>
                <Posting bid={bid} open={open} />
              </div>
              <Unhappy bid={bid} since={s.detected_at} until={s.resolved_at} />
            </>
          );
        }}
      </Loaded>
    </div>
  );
}
