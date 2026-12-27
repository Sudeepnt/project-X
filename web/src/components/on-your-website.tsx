/** On a person: what they did on this business's website. Shows nothing when the website remembers nothing. */
import { Badge } from "@/components/ui";
import { timeAgo } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";

interface Remembered {
  remembered: boolean;
  visits: number;
  last_seen_at: string | null;
  offers: { name: string; closely: boolean }[];
  pages: { slug: string; title: string; views: number }[];
}

export function OnYourWebsite({ bid, contactId }: { bid: string; contactId: string }) {
  const sites = useApi<{ items: { id: string; name: string }[] }>(bpath(bid, "/product/sites"));
  return sites.data?.items.map((s) => (
    <OnSite key={s.id} bid={bid} site={s} contactId={contactId} named={(sites.data?.items.length ?? 0) > 1} />
  ));
}

function OnSite(p: { bid: string; site: { id: string; name: string }; contactId: string; named: boolean }) {
  const { data: r } = useApi<Remembered>(bpath(p.bid, `/product/sites/${p.site.id}/live/contacts/${p.contactId}`));
  if (!r?.remembered) return null;
  const close = r.offers.filter((o) => o.closely);
  const pages = r.pages.slice(0, 4).map((x) => x.title);
  return (
    <section>
      <h3 className="mb-2 text-[13px] font-semibold">On your website{p.named ? `: ${p.site.name}` : ""}</h3>
      <p className="text-[13px] text-foreground/80">
        {r.visits === 1 ? "One visit" : `${r.visits} visits`}, last {timeAgo(r.last_seen_at)}.
        {pages.length ? ` Opened ${pages.join(", ")}.` : ""}
      </p>
      {close.length ? (
        <p className="mt-2 flex flex-wrap items-center gap-1.5 text-[13px] text-foreground/80">
          Looked closely at
          {close.map((o) => (
            <Badge key={o.name} tone="accent">
              {o.name}
            </Badge>
          ))}
        </p>
      ) : null}
    </section>
  );
}
