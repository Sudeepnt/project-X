/** Experts and partners: asking a licensed person, and the other businesses (and their AIs) you deal with. */
import { useEffect } from "react";
import { HubPage, Loaded, useParam } from "@/components/kit";
import { EmptyState } from "@/components/ui";
import { useParams } from "@/lib/nav";
import { bpath, useApi, useBid } from "@/lib/queries";
import { BusinessesTab } from "./businesses";
import { IncomingPage, OutgoingPage } from "./conversation";
import { FeesTab } from "./fees";
import { LimitsTab } from "./limits";
import { MessagesTab } from "./messages";
import { hub } from "./meta";
import { Back, hubTab, useGo } from "./parts";
import { RequestPage } from "./request";
import { RequestsTab } from "./requests";
import { RulesTab } from "./rules";
import type { Connection, ExpertRequest, Incoming, Meeting, Outgoing } from "./types";

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  return id ? <RecordPage key={id} bid={bid} id={id} /> : <Hub bid={bid} />;
}

function Hub({ bid }: { bid: string }) {
  // What an expert is waiting for the founder to answer: a price, or something they need.
  const waiting = useApi<{ items: ExpertRequest[] }>(
    bpath(bid, `/desk/requests?status=${encodeURIComponent("quoted,returned")}`),
  );
  const meetings = useApi<{ items: Meeting[] }>(bpath(bid, "/network/handshake/meetings"));
  const asked = meetings.data?.items.filter((m) => m.status === "proposed" && m.role === "invited").length;
  const label = (id: string) => hub.tabs.find((t) => t.id === id)?.label ?? id;
  return (
    <HubPage
      title={hub.title}
      subtitle="Ask a licensed person when you need one, and look after the businesses you work with."
      tabs={[
        {
          id: "ask",
          label: label("ask"),
          count: waiting.data?.items.length,
          render: () => <RequestsTab bid={bid} />,
        },
        { id: "rules", label: label("rules"), render: () => <RulesTab bid={bid} /> },
        { id: "fees", label: label("fees"), render: () => <FeesTab bid={bid} /> },
        { id: "businesses", label: label("businesses"), count: asked, render: () => <BusinessesTab bid={bid} /> },
        { id: "limits", label: label("limits"), render: () => <LimitsTab bid={bid} /> },
        { id: "messages", label: label("messages"), render: () => <MessagesTab bid={bid} /> },
      ]}
    />
  );
}

/** A link carries only an id. Links from this hub also say which kind it is; for the others, look for it. */
function RecordPage({ bid, id }: { bid: string; id: string }) {
  const [of] = useParam("of");
  const talk = of === "in" || of === "out";
  const request = useApi<ExpertRequest>(talk ? null : bpath(bid, `/desk/requests/${id}`));
  if (!talk && !request.error) {
    return <Loaded query={request}>{(r) => <RequestPage bid={bid} r={r} />}</Loaded>;
  }
  return <Other bid={bid} id={id} />;
}

function Other({ bid, id }: { bid: string; id: string }) {
  const incoming = useApi<{ items: Incoming[] }>(bpath(bid, "/network/a2a/inbox"), { refetchInterval: 60_000 });
  const outgoing = useApi<{ items: Outgoing[] }>(bpath(bid, "/network/a2a/outbound"), { refetchInterval: 30_000 });
  const links = useApi<{ items: Connection[] }>(bpath(bid, "/network/handshake/links"));
  const one = incoming.data?.items.find((t) => t.id === id);
  if (one) return <IncomingPage bid={bid} t={one} />;
  const sent = outgoing.data?.items.find((o) => o.id === id);
  if (sent) return <OutgoingPage bid={bid} o={sent} />;
  if (links.data?.items.some((l) => l.id === id)) return <ToTab bid={bid} tab="businesses" />;
  return (
    <Loaded query={incoming}>
      {() => (
        <Loaded query={outgoing}>
          {() => (
            <div>
              <Back to={hubTab(bid, "ask")}>{hub.title}</Back>
              <EmptyState
                title="This is no longer here"
                body="The link may be old, or it belongs to another business. Everything else is where you left it."
              />
            </div>
          )}
        </Loaded>
      )}
    </Loaded>
  );
}

function ToTab({ bid, tab }: { bid: string; tab: string }) {
  const go = useGo();
  // biome-ignore lint/correctness/useExhaustiveDependencies: go once
  useEffect(() => {
    go(hubTab(bid, tab), true);
  }, [bid, tab]);
  return null;
}
