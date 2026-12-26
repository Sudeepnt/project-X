/** What you sell: one list, read from the website and the brand book. The living site, quotes and what-ifs use it. */
import { useEffect, useState } from "react";
import { DataTable, FormSheet, Loaded, Section, useParam } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Select, Switch } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { Notice } from "./parts";
import type { Offer, OffersAnswer } from "./types";
import { kindWord, sourceWord } from "./words";

const price = (o: Offer) =>
  o.price_text || (o.price_minor != null && o.currency ? formatMoney(o.price_minor, o.currency) : "");

export function OffersTab({ bid }: { bid: string }) {
  const path = bpath(bid, "/product/offers");
  const q = useApi<OffersAnswer>(path);
  const [open, setOpen] = useParam("offer");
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
            <Section
              title="What you sell"
              subtitle="Read from your live website and your brand book. The living site uses it to know what a visitor looked at."
              action={
                <Button size="sm" loading={refresh.isPending} onClick={() => refresh.mutate()}>
                  Read my website again
                </Button>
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
                          <span className="block max-w-md truncate text-[12.5px] text-muted">{o.description}</span>
                        ) : null}
                      </span>
                    ),
                  },
                  {
                    header: "Price, as shown",
                    cell: (o) => price(o) || <span className="text-muted">None shown</span>,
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
                    body="Put a section called “What you offer, with prices” on your website and put it live. What you list there appears here by itself."
                    action={
                      <Button loading={refresh.isPending} onClick={() => refresh.mutate()}>
                        Read my website again
                      </Button>
                    }
                  />
                }
              />
            </Section>
            {data.items.length ? (
              <p className="px-1 text-[12.5px] text-muted">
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
      {offer.description ? <p className="text-[14px] text-text-2">{offer.description}</p> : null}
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
      <div className="flex items-start justify-between gap-4 rounded-[14px] bg-fill-2 px-4 py-3">
        <div className="min-w-0">
          <p className="text-[14px] font-medium">Use this in the living site, quotes and what-ifs</p>
          <p className="text-[13px] text-muted">
            Switch off to leave it out, for example something you no longer sell. It stays on your pages until you
            remove it there.
          </p>
        </div>
        <Switch checked={active} onCheckedChange={setActive} label="Use this one" />
      </div>
    </FormSheet>
  );
}
