/** The client's side of the village: find other businesses, compare them, and make deals. */
import { useNavigate, useSearch } from "@tanstack/react-router";
import { ArrowRight, Search, Star } from "lucide-react";
import { type FormEvent, useMemo, useState } from "react";
import { Badge, Button, Input, Segmented, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { timeAgo } from "@/lib/format";
import { bpath, useAction, useApi, useBid, useMe } from "@/lib/queries";
import { DealRoom } from "@/village/DealRoom";
import { HousePanel } from "@/village/HousePanel";
import { MyHouse } from "@/village/MyHouse";
import { Chips, Heading, Panel, useSmall } from "@/village/panel";
import type { Road } from "@/village/scene";
import type { MapDeal, Member, Referral, SearchResult, VillageMap } from "@/village/types";
import { type Mark, type Place, VillageView } from "@/village/VillageView";
import { DEAL, listOf, storeys } from "@/village/words";
import { LoadError } from "./system";

type Tab = "find" | "deals" | "house";
type Mode = "buy" | "sell";
const MARKS: Mark[] = [
  { id: "help", kind: "hall", name: "People who help" },
  { id: "what-if", kind: "tower", name: "What if" },
];

const count = (members: Member[], key: "sells" | "needs") => {
  const n = new Map<string, number>();
  for (const m of members) if (!m.you) for (const t of m[key]) n.set(t, (n.get(t) ?? 0) + 1);
  return [...n.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([t]) => t);
};

function Finder({
  village,
  result,
  searching,
  selected,
  onSearch,
  onClear,
  onPick,
}: {
  village: VillageMap;
  result: SearchResult | null;
  searching: boolean;
  selected: string | null;
  onSearch: (mode: Mode, tags: string[], need: string) => void;
  onClear: () => void;
  onPick: (id: string) => void;
}) {
  const [mode, setMode] = useState<Mode>("buy");
  const [text, setText] = useState("");
  const words = useMemo(() => count(village.members, mode === "buy" ? "sells" : "needs"), [village.members, mode]);
  const typed = text.trim().toLowerCase();
  const near = words.filter((w) => !typed || w.includes(typed));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (listOf(text).length) onSearch(mode, listOf(text).slice(0, 10), text);
  };
  if (result)
    return (
      <>
        <div className="flex items-start justify-between gap-3">
          <p className="text-[14px]">
            {result.options.length
              ? `${result.options.length} ${result.mode === "buy" ? "who can do" : "who need"} `
              : `Nobody ${result.mode === "buy" ? "offers" : "needs"} `}
            <strong className="font-semibold">{result.tags.join(", ") || result.need}</strong>
            {result.options.length ? "" : " here yet."}
          </p>
          <Button variant="plain" size="sm" className="px-0" onClick={onClear}>
            New search
          </Button>
        </div>
        <ul className="mt-3 space-y-2">
          {result.options.map((o) => (
            <li key={o.member_id}>
              <button
                type="button"
                onClick={() => onPick(o.member_id)}
                aria-current={selected === o.member_id}
                className={cn(
                  "w-full rounded-[14px] p-3.5 text-left ring-1 transition-colors",
                  selected === o.member_id ? "bg-accent-soft ring-accent" : "ring-hairline hover:bg-fill-2",
                )}
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="truncate text-[15px] font-medium">{o.name}</span>
                  <span className="flex shrink-0 items-center gap-1 text-[12.5px] text-muted">
                    {o.rating ? (
                      <>
                        <Star className="size-3 fill-[#eb9a22] text-[#eb9a22]" /> {o.rating.toFixed(1)},{" "}
                      </>
                    ) : null}
                    {o.paid_deals ? `${o.paid_deals} paid` : "new here"}
                  </span>
                </span>
                <span className="mt-0.5 line-clamp-2 block text-[13px] text-text-2">{o.summary}</span>
              </button>
            </li>
          ))}
        </ul>
        {result.recommendation && result.options.length ? (
          <div className="mt-4 text-[13px] text-text-2">
            {result.recommended ? <Badge tone="accent">Our suggestion</Badge> : null}
            <p className="mt-1.5">{result.recommendation}</p>
          </div>
        ) : null}
      </>
    );
  return (
    <>
      <Segmented
        value={mode}
        onChange={setMode}
        className="w-full [&>button]:flex-1"
        options={[
          { value: "buy", label: "I need something" },
          { value: "sell", label: "I'm selling" },
        ]}
      />
      <form onSubmit={submit} className="mt-3 flex gap-2">
        <Input
          aria-label={mode === "buy" ? "What do you need?" : "What do you sell?"}
          placeholder={mode === "buy" ? "Logo design, bookkeeping…" : "What do you sell?"}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <Button type="submit" variant="primary" size="icon" className="size-10" aria-label="Search" loading={searching}>
          {searching ? null : <Search className="size-4" />}
        </Button>
      </form>
      <Heading>{mode === "buy" ? "What people here sell" : "What people here need"}</Heading>
      <Chips items={near.slice(0, 18)} onPick={(t) => onSearch(mode, [t], t)} />
    </>
  );
}

function Deals({
  bid,
  deals,
  onOpen,
  onSearch,
}: {
  bid: string;
  deals: MapDeal[];
  onOpen: (id: string) => void;
  onSearch: (id: string) => void;
}) {
  const { data } = useApi<{ items: Referral[] }>(bpath(bid, "/network/village/referrals"));
  const answer = useAction(
    (v: { id: string; accept: boolean }) =>
      api.post<{ search_id: string | null }>(bpath(bid, `/network/village/referrals/${v.id}/answer`), {
        accept: v.accept,
      }),
    {
      invalidate: [bpath(bid, "/network/village/referrals")],
      onSuccess: (r) => r.search_id && onSearch(r.search_id),
    },
  );
  const intros = data?.items.filter((r) => r.role === "to" && r.status === "sent") ?? [];
  const now = deals.filter((d) => !["closed", "cancelled"].includes(d.status));
  const before = deals.filter((d) => ["closed", "cancelled"].includes(d.status));
  const row = (d: MapDeal) => (
    <li key={d.id}>
      <button
        type="button"
        onClick={() => onOpen(d.id)}
        className="flex w-full items-center gap-3 rounded-[12px] px-2 py-2.5 text-left hover:bg-fill-2"
      >
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[14px] font-medium">{d.title}</span>
          <span className="block truncate text-[12.5px] text-muted">
            {d.peer}, {timeAgo(d.updated_at)}
          </span>
        </span>
        <Badge tone={DEAL[d.status].badge}>{DEAL[d.status].label}</Badge>
      </button>
    </li>
  );
  return (
    <>
      {intros.map((r) => (
        <div key={r.id} className="mb-3 rounded-[14px] bg-accent-soft p-3.5">
          <p className="text-[14px]">
            {r.referrer} would like you to meet <strong className="font-semibold">{r.introduced}</strong>
          </p>
          {r.note ? <p className="mt-1 text-[13px] text-text-2">“{r.note}”</p> : null}
          <div className="mt-2.5 flex gap-2">
            <Button
              size="sm"
              variant="primary"
              loading={answer.isPending}
              onClick={() => answer.mutate({ id: r.id, accept: true })}
            >
              Meet them
            </Button>
            <Button size="sm" variant="ghost" onClick={() => answer.mutate({ id: r.id, accept: false })}>
              No, thanks
            </Button>
          </div>
        </div>
      ))}
      {now.length ? <ul className="-mx-2">{now.map(row)}</ul> : null}
      {!deals.length && !intros.length ? (
        <p className="py-6 text-center text-[14px] text-muted">
          No deals yet. Find a business, compare a few, and open a deal room.
        </p>
      ) : null}
      {before.length ? (
        <>
          <Heading>Finished</Heading>
          <ul className="-mx-2">{before.map(row)}</ul>
        </>
      ) : null}
    </>
  );
}

export function Village() {
  const bid = useBid();
  const navigate = useNavigate();
  const small = useSmall();
  const { data: me } = useMe();
  const business = me?.businesses.find((b) => b.id === bid);
  const { deal, house, tab: asked } = useSearch({ strict: false }) as { deal?: string; house?: string; tab?: Tab };
  const go = (search: { deal?: string; house?: string; tab?: Tab }) =>
    navigate({ to: `/b/${bid}/village` as string, search: search as never });
  const { data, error, refetch } = useApi<VillageMap>(bpath(bid, "/network/village/map"), { refetchInterval: 30_000 });
  const [result, setResult] = useState<SearchResult | null>(null);
  const verified = data?.you?.verification === "verified";
  const tab: Tab = asked ?? (data && !verified ? "house" : "find");

  const search = useAction(
    (v: { mode: Mode; tags: string[]; need: string }) =>
      api.post<SearchResult>(bpath(bid, "/network/village/searches"), {
        ...v,
        need: v.need.length < 3 ? v.tags.join(", ").padEnd(3) : v.need,
      }),
    { onSuccess: setResult },
  );
  const find = (mode: Mode, tags: string[], need: string) => {
    go({ tab: "find" });
    search.mutate({ mode, tags, need });
  };
  const openSearch = async (id: string) => {
    const found = await api.get<SearchResult>(bpath(bid, `/network/village/searches/${id}`));
    setResult(found);
    const only = found.options[0];
    go({ tab: "find", house: found.options.length === 1 && only ? only.member_id : undefined });
  };

  const current = data?.deals.find((d) => d.id === deal);
  const selected = house ?? current?.member_id ?? null;
  const short = useMemo(() => (result ? new Set(result.options.map((o) => o.member_id)) : null), [result]);
  const places = useMemo<Place[]>(
    () =>
      (data?.members ?? []).map((m) => {
        const deals =
          data?.deals.filter((d) => d.member_id === m.id && !["closed", "cancelled"].includes(d.status)) ?? [];
        const worst =
          deals.find((d) => d.status === "disputed") ?? deals.find((d) => DEAL[d.status].tone === "warning");
        return {
          id: m.id,
          plot: m.plot,
          name: m.name,
          trade: m.sells[0] ?? m.name,
          storeys: storeys(m.paid_deals),
          lit: m.open_now,
          you: m.you,
          dim: !!short && !short.has(m.id) && !m.you,
          important: !!short?.has(m.id) || deals.length > 0,
          signal: short?.has(m.id) ? "accent" : worst ? DEAL[worst.status].tone : undefined,
          note: m.you ? "your house" : m.open_now ? "open now" : "closed now",
        };
      }),
    [data, short],
  );
  const going = data?.deals.filter((d) => !["closed", "cancelled"].includes(d.status)).length;
  const home = data?.members.find((m) => m.you)?.id;
  const roads = useMemo<Road[]>(
    () =>
      home && !short
        ? (data?.deals ?? [])
            .filter((d) => d.member_id && !["closed", "cancelled"].includes(d.status))
            .map((d) => ({
              id: d.id,
              from: home,
              to: d.member_id as string,
              tone: DEAL[d.status].tone,
              busy: DEAL[d.status].live,
            }))
        : [],
    [data, home, short],
  );

  const member = data?.members.find((m) => m.id === house);
  const pick = (id: string | null) => {
    if (id === "help") navigate({ to: `/b/${bid}/help` as string });
    else if (id === "what-if") navigate({ to: `/b/${bid}/what-if` as string });
    else if (id && id === home) go({ tab: "house" });
    else go({ tab: asked, house: id ?? undefined });
  };
  const close = () => go({ tab: asked });
  const side = !!(deal || (member && !member.you));
  const inset = small
    ? { left: 0, right: 0, bottom: Math.round((window.innerHeight - 56) * 0.52) }
    : { left: 376, right: side ? 376 : 0, bottom: 0 };

  if (error) return <LoadError error={error} retry={refetch} />;
  return (
    <VillageView
      label="The village"
      places={places}
      marks={MARKS}
      roads={roads}
      selected={selected}
      onSelect={pick}
      inset={inset}
      home={home}
    >
      {small && side ? null : (
        <Panel
          side="left"
          title="Village"
          subtitle={
            data
              ? data.open
                ? `${data.joined} checked businesses`
                : `Opens when ${data.opens_at} businesses have joined. ${data.joined} so far.`
              : "Finding the way there"
          }
          header={
            <div className="px-5 pb-4">
              <Segmented
                value={tab}
                onChange={(t) => go({ tab: t })}
                className="w-full [&>button]:flex-1"
                options={[
                  { value: "find", label: "Find" },
                  { value: "deals", label: going ? `Deals (${going})` : "Deals" },
                  { value: "house", label: "My house" },
                ]}
              />
            </div>
          }
        >
          {!data ? (
            <div className="space-y-3">
              <Skeleton className="h-10" />
              <Skeleton className="h-24" />
            </div>
          ) : tab === "find" ? (
            verified ? (
              <Finder
                village={data}
                result={result}
                searching={search.isPending}
                selected={selected}
                onSearch={find}
                onClear={() => {
                  setResult(null);
                  close();
                }}
                onPick={pick}
              />
            ) : (
              <div className="py-4 text-[14px] text-text-2">
                <p>
                  Look around as much as you like. To search and write to others, your own business is checked first.
                </p>
                <Button className="mt-3" variant="primary" size="sm" onClick={() => go({ tab: "house" })}>
                  {data.you ? "See where that stands" : "Join the village"} <ArrowRight className="size-3.5" />
                </Button>
              </div>
            )
          ) : tab === "deals" ? (
            <Deals bid={bid} deals={data.deals} onOpen={(id) => go({ tab: asked, deal: id })} onSearch={openSearch} />
          ) : (
            <MyHouse bid={bid} card={data.you} business={business} />
          )}
        </Panel>
      )}
      {deal ? (
        <DealRoom key={deal} bid={bid} id={deal} currency={business?.currency ?? "USD"} onClose={close} />
      ) : member && !member.you ? (
        <HousePanel
          key={member.id}
          bid={bid}
          member={member}
          members={data?.members ?? []}
          deals={data?.deals.filter((d) => d.member_id === member.id) ?? []}
          search={result}
          myNeeds={data?.you?.needs ?? []}
          mySells={data?.you?.sells ?? []}
          verified={verified}
          onClose={close}
          onFind={(mode, tag) => find(mode, [tag], tag)}
          onDeal={(id) => go({ tab: asked, deal: id })}
        />
      ) : null}
    </VillageView>
  );
}
