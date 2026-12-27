/** Another business's house: what it does, whether it's open, how it has done here, and how to reach it. */
import { ArrowRight, Star } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Badge, Button, Field, Input, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Chips, Heading, Line, Panel } from "./panel";
import type { Deal, MapDeal, Member, Reputation, SearchResult } from "./types";
import { DEAL } from "./words";

export function HousePanel({
  bid,
  member,
  members,
  deals,
  search,
  myNeeds,
  mySells,
  verified,
  onClose,
  onFind,
  onDeal,
}: {
  bid: string;
  member: Member;
  members: Member[];
  deals: MapDeal[];
  search: SearchResult | null;
  myNeeds: string[];
  mySells: string[];
  verified: boolean;
  onClose: () => void;
  onFind: (mode: "buy" | "sell", tag: string) => void;
  onDeal: (id: string) => void;
}) {
  const { data: rep } = useApi<Reputation>(bpath(bid, `/network/village/members/${member.id}/reputation`));
  const option = search?.options.find((o) => o.member_id === member.id);
  const [title, setTitle] = useState("");
  const [introducing, setIntroducing] = useState(false);
  const [to, setTo] = useState("");
  const [note, setNote] = useState("");
  const open = useAction(
    (t: string) =>
      api.post<Deal>(bpath(bid, "/network/village/deals"), { search_id: search?.id, member_id: member.id, title: t }),
    { invalidate: [bpath(bid, "/network/village")], onSuccess: (d) => onDeal(d.id) },
  );
  const introduce = useAction(
    () =>
      api.post(bpath(bid, "/network/village/referrals"), {
        to_member_id: to,
        introduced_member_id: member.id,
        note,
      }),
    {
      invalidate: [bpath(bid, "/network/village/referrals")],
      success: "Introduction sent. They decide whether to talk.",
      onSuccess: () => setIntroducing(false),
    },
  );
  const start = (e: FormEvent) => {
    e.preventDefault();
    open.mutate(title.trim() || search?.need || member.name);
  };
  const others = members.filter((m) => !m.you && m.id !== member.id);

  return (
    <Panel
      side="right"
      title={member.name}
      subtitle={member.summary}
      onClose={onClose}
      footer={
        option && verified ? (
          <form onSubmit={start} className="space-y-2.5">
            <Input
              aria-label="What the deal is about"
              placeholder="What is it about?"
              value={title}
              minLength={3}
              maxLength={200}
              onChange={(e) => setTitle(e.target.value)}
            />
            <Button type="submit" variant="primary" className="w-full justify-center" loading={open.isPending}>
              Open a deal room
            </Button>
            <p className="text-xs text-muted-foreground">Free, and nothing binds until you have both signed.</p>
          </form>
        ) : null
      }
    >
      <div className="flex flex-wrap gap-1.5">
        <Badge tone={member.open_now ? "good" : "neutral"}>{member.open_now ? "Open now" : "Closed now"}</Badge>
        <Badge>Checked business</Badge>
        {option?.introduced ? <Badge tone="accent">Introduced to you</Badge> : null}
      </div>
      {deals.length ? (
        <>
          <Heading>Between you</Heading>
          <ul className="-mx-2">
            {deals.map((d) => (
              <li key={d.id}>
                <button
                  type="button"
                  onClick={() => onDeal(d.id)}
                  className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left hover:bg-muted"
                >
                  <span className="min-w-0 flex-1 truncate text-sm">{d.title}</span>
                  <Badge tone={DEAL[d.status].badge}>{DEAL[d.status].label}</Badge>
                  <ArrowRight className="size-3.5 text-muted-foreground" />
                </button>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      <Heading>They sell</Heading>
      <Chips items={member.sells} active={myNeeds} onPick={verified ? (t) => onFind("buy", t) : undefined} />
      <Heading>They need</Heading>
      <Chips items={member.needs} active={mySells} onPick={verified ? (t) => onFind("sell", t) : undefined} />
      {!option && verified ? (
        <p className="mt-3 text-xs text-muted-foreground">
          Choose one of these to compare everyone who does it. You can write to any business on that shortlist.
        </p>
      ) : null}
      <Heading>In the village</Heading>
      <Line label="Paid deals">{member.paid_deals || "None yet"}</Line>
      <Line label="Rating">
        {member.rating ? (
          <span className="inline-flex items-center gap-1">
            <Star className="size-3.5 fill-star text-star" />
            {member.rating.toFixed(1)}
            {rep?.ratings ? <span className="text-muted-foreground">from {rep.ratings}</span> : null}
          </span>
        ) : (
          "Not rated yet"
        )}
      </Line>
      {rep ? <Line label="Open disputes">{rep.disputes || "None"}</Line> : null}
      <Line label="Open hours">
        {member.market_hours.start === member.market_hours.end
          ? "Any time"
          : `${member.market_hours.start} to ${member.market_hours.end}, ${member.market_hours.timezone}`}
      </Line>
      {verified && others.length ? (
        introducing ? (
          <form
            className="mt-4 space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              introduce.mutate();
            }}
          >
            <Field label={`Introduce ${member.name} to`}>
              {(id) => (
                <Select id={id} required value={to} onChange={(e) => setTo(e.target.value)}>
                  <option value="">Choose a business</option>
                  {others.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label="Why they should talk">
              {(id) => <Input id={id} value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} />}
            </Field>
            <div className="flex gap-2">
              <Button type="submit" variant="primary" size="sm" loading={introduce.isPending}>
                Introduce them
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setIntroducing(false)}>
                Not now
              </Button>
            </div>
          </form>
        ) : (
          <Button variant="plain" size="sm" className="mt-3 px-0" onClick={() => setIntroducing(true)}>
            Introduce them to someone you know
          </Button>
        )
      ) : null}
    </Panel>
  );
}
