/** What you sell: one list, read from the website and the brand book. The living site, quotes and what-ifs use it. */

import { useEffect, useState } from "react";
import { DataTable, FormSheet, Loaded, Section, useParam } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Badge, Button, EmptyState, Field, Input, Select, Switch, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { sitesPath, usePublish } from "./data";
import { Notice } from "./parts";
import type { Item, Offer, OffersAnswer, Site } from "./types";
import { kindWord, sourceWord } from "./words";

const price = (o: Offer) =>
  o.price_text || (o.price_minor != null && o.currency ? formatMoney(o.price_minor, o.currency) : "");

/** What is on the draft of the website and not in the list yet: it joins once the change is live. */
function onDraftOnly(site: Site | undefined, offers: Offer[]): Item[] {
  const known = new Set(offers.filter((o) => o.source !== "brand").map((o) => o.name.trim().toLowerCase()));
  return (site?.pages ?? [])
    .flatMap((p) => p.sections)
    .filter((s) => s.type === "services")
    .flatMap((s) => s.items ?? [])
    .filter((i) => i.title.trim() && !known.has(i.title.trim().toLowerCase()));
}

export function OffersTab({ bid, site }: { bid: string; site?: Site }) {
  const path = bpath(bid, "/product/offers");
  const q = useApi<OffersAnswer>(path);
  const [open, setOpen] = useParam("offer");
  const [adding, setAdding] = useState(false);
  const refresh = useAction(() => api.post<OffersAnswer>(`${path}/refresh`), {
    invalidate: [path],
    success: "Read your website again",
  });
  return (
    <Loaded query={q}>
      {(data) => {
        const buyLabel = (key: string) => data.buy.find((b) => b.key === key)?.label ?? key;
        const chosen = data.items.find((o) => o.id === open);
        return (
          <>
            {site ? <WaitingToGoLive bid={bid} site={site} items={onDraftOnly(site, data.items)} /> : null}
            {adding ? <AddSheet bid={bid} onClose={() => setAdding(false)} /> : null}
            <Section
              title="What you sell"
              subtitle="Read from your live website and your brand book. The living site uses it to know what a visitor looked at."
              action={
                <div className="flex flex-wrap gap-2">
                  {data.items.length ? (
                    <Button size="sm" variant="ghost" loading={refresh.isPending} onClick={() => refresh.mutate()}>
                      Read my website again
                    </Button>
                  ) : null}
                  {site ? (
                    <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
                      Add something you sell
                    </Button>
                  ) : null}
                </div>
              }
              flush
            >
              <DataTable
                label="What the business sells"
                rows={data.items}
                rowKey={(o) => o.id}
                onRowClick={(o) => setOpen(o.id)}
                columns={[
                  {
                    header: "Name",
                    cell: (o) => (
                      <span>
                        <span className="font-medium">{o.name}</span>
                        {o.description ? (
                          <span className="block max-w-md truncate text-xs text-muted-foreground">{o.description}</span>
                        ) : null}
                      </span>
                    ),
                  },
                  {
                    header: "Price, as shown",
                    cell: (o) => price(o) || <span className="text-muted-foreground">None shown</span>,
                  },
                  { header: "Kind", cell: (o) => kindWord(o.kind), wide: true },
                  { header: "How people buy it", cell: (o) => buyLabel(o.buy) },
                  {
                    header: "Used",
                    cell: (o) => (o.active ? <Badge tone="good">In use</Badge> : <Badge>Left out</Badge>),
                  },
                ]}
                empty={
                  <EmptyState
                    title="Nothing listed yet"
                    body={
                      site
                        ? "Add what you sell and it goes on your website. It is in this list once your website is live with it."
                        : "Make your website first. It asks what you sell, and this list follows it."
                    }
                  />
                }
              />
            </Section>
            {data.items.length ? (
              <p className="px-1 text-xs text-muted-foreground">
                To change a name or a price, change it on your website's pages and put the change live. It is read again
                each time you go live.
              </p>
            ) : null}
            {chosen ? <OfferSheet bid={bid} offer={chosen} data={data} onClose={() => setOpen(null)} /> : null}
          </>
        );
      }}
    </Loaded>
  );
}

/** Added to the draft, not seen by anyone yet: one button puts it live. */
function WaitingToGoLive({ bid, site, items }: { bid: string; site: Site; items: Item[] }) {
  const publish = usePublish(bid, site.id);
  if (!items.length) return null;
  const names = items.map((i) => i.title).join(", ");
  return (
    <Notice className="mb-5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <span className="min-w-0 flex-1 basis-60">On your draft, not seen by visitors yet: {names}</span>
        {site.pending_decision_id ? (
          <CardHere bid={bid} id={site.pending_decision_id} read className="flex-1 basis-80" />
        ) : (
          <Button size="sm" variant="primary" loading={publish.isPending} onClick={() => publish.mutate()}>
            {site.status === "published" ? "Put it live" : "Put my website live"}
          </Button>
        )}
      </div>
    </Notice>
  );
}

function AddSheet({ bid, onClose }: { bid: string; onClose: () => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [shown, setShown] = useState("");
  const add = useAction(
    () => api.post(bpath(bid, "/product/offers"), { name: name.trim(), description, price: shown }),
    { invalidate: [sitesPath(bid)], success: "Added to your website's draft", onSuccess: onClose },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Something you sell"
      subtitle="It goes on the front page of your website, as a draft until you put it live."
      submit="Add it"
      pending={add.isPending}
      disabled={!name.trim()}
      onSubmit={() => add.mutate()}
    >
      <Field label="Name">
        {(id) => <Input id={id} required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label="What they get" hint="A line or two. Optional.">
        {(id) => (
          <Textarea id={id} maxLength={1500} value={description} onChange={(e) => setDescription(e.target.value)} />
        )}
      </Field>
      <Field label="Price" hint="As customers should read it, for example “from $60”. Leave empty to show none.">
        {(id) => <Input id={id} maxLength={60} value={shown} onChange={(e) => setShown(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}

function OfferSheet({
  bid,
  offer,
  data,
  onClose,
}: {
  bid: string;
  offer: Offer;
  data: OffersAnswer;
  onClose: () => void;
}) {
  const path = bpath(bid, "/product/offers");
  const [buy, setBuy] = useState(offer.buy);
  const [url, setUrl] = useState(offer.buy_url ?? "");
  const [kind, setKind] = useState(offer.kind);
  const [active, setActive] = useState(offer.active);
  useEffect(() => {
    setBuy(offer.buy);
    setUrl(offer.buy_url ?? "");
    setKind(offer.kind);
    setActive(offer.active);
  }, [offer]);
  // Only what changed is sent: switching "in use" by hand is remembered differently from leaving it alone.
  const changes: Record<string, unknown> = {};
  if (buy !== offer.buy) changes.buy = buy;
  if (url.trim() !== (offer.buy_url ?? "")) changes.buy_url = url.trim();
  if (kind !== offer.kind) changes.kind = kind;
  if (active !== offer.active) changes.active = active;
  const save = useAction(() => api.patch<Offer>(`${path}/${offer.id}`, changes), {
    invalidate: [path],
    success: "Saved",
    onSuccess: onClose,
  });
  const badUrl = !!url.trim() && !url.trim().startsWith("https://");
  const kinds = [...new Set([...data.kinds, offer.kind])];
  const ways = data.buy.some((b) => b.key === offer.buy)
    ? data.buy
    : [...data.buy, { key: offer.buy, label: offer.buy }];
  return (
    <FormSheet
      open
      onClose={onClose}
      title={offer.name}
      subtitle={[price(offer), sourceWord(offer.source)].filter(Boolean).join(" · ")}
      submit="Save"
      pending={save.isPending}
      disabled={badUrl || !Object.keys(changes).length}
      onSubmit={() => save.mutate()}
    >
      {offer.description ? <p className="text-sm text-foreground/80">{offer.description}</p> : null}
      <Notice>
        The name and the price come from your website. Change them on your website's pages; this list follows when you
        put the change live.
      </Notice>
      <Field
        label="How people buy this"
        hint="Kept for quotes and what-ifs. Buttons on your website still lead to your contact page."
      >
        {(id) => (
          <Select id={id} value={buy} onChange={(e) => setBuy(e.target.value)}>
            {ways.map((b) => (
              <option key={b.key} value={b.key}>
                {b.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field
        label="Where they book or pay"
        hint="The address of your booking or payment page, if you have one. Leave empty if people just ask you."
        error={badUrl ? "The address must start with https://" : null}
      >
        {(id) => (
          <Input
            id={id}
            inputMode="url"
            autoCapitalize="none"
            spellCheck={false}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
        )}
      </Field>
      <Field label="Kind">
        {(id) => (
          <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
            {kinds.map((k) => (
              <option key={k} value={k}>
                {kindWord(k)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <div className="flex items-start justify-between gap-4 rounded-xl bg-muted px-4 py-3">
        <div className="min-w-0">
          <p className="text-sm font-medium">Use this in the living site, quotes and what-ifs</p>
          <p className="text-[13px] text-muted-foreground">
            Switch off to leave it out, for example something you no longer sell. It stays on your pages until you
            remove it there.
          </p>
        </div>
        <Switch checked={active} onCheckedChange={setActive} label="Use this one" />
      </div>
    </FormSheet>
  );
}
