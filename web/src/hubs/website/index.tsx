/** Website: the business's own site, how it greets each visitor, its address, and what comes in through it. */
import { type ReactNode, useEffect } from "react";
import { HubPage, Loaded } from "@/components/kit";
import { useNavigate, useParams } from "@/lib/nav";
import { useBid } from "@/lib/queries";
import { AddressTab } from "./address";
import { CampaignsTab } from "./campaigns";
import { useSites } from "./data";
import { sitePath } from "./links";
import { LivingTab } from "./living";
import { LookTab } from "./look";
import { MessagesTab } from "./messages";
import { OffersTab } from "./offers";
import { SiteTab } from "./overview";
import { PagesTab } from "./pages";
import { NeedsSite } from "./parts";
import { ShortLinksTab } from "./shortlinks";
import type { Site, SitesAnswer } from "./types";

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  const sites = useSites(bid);
  return <Loaded query={sites}>{(data) => <Hub bid={bid} data={data} id={id} />}</Loaded>;
}

/** A link that carries something other than a website (one of the things the business sells): show it on its tab. */
function ToOffer({ bid, id }: { bid: string; id: string }) {
  const navigate = useNavigate();
  // biome-ignore lint/correctness/useExhaustiveDependencies: go once, when the address is known
  useEffect(() => {
    navigate({ to: sitePath(bid) as string, search: { tab: "sell", offer: id } as never, replace: true });
  }, [bid, id]);
  return null;
}

function Hub({ bid, data, id }: { bid: string; data: SitesAnswer; id?: string }) {
  const items = data.items ?? [];
  const named = id ? items.find((s) => s.id === id) : undefined;
  if (id && !named) return <ToOffer bid={bid} id={id} />;
  // One website: the one the address names, else the one that is live, else the first.
  const site: Site | undefined = named ?? items.find((s) => s.status === "published") ?? items[0];
  const need = (what: string, render: (s: Site) => ReactNode) => () =>
    site ? render(site) : <NeedsSite what={what} />;
  return (
    <HubPage
      title="Website"
      subtitle="Your own site: what it says, how it greets each visitor, and where people find it."
      tabs={[
        {
          id: "site",
          label: "Your website",
          render: () => <SiteTab bid={bid} site={site} sites={items} ways={data.ways} themes={data.themes} />,
        },
        {
          id: "living",
          label: "Living site",
          render: need(
            "Once your website is live it can remember each visitor and lead them back to what they looked at.",
            (s) => <LivingTab bid={bid} site={s} />,
          ),
        },
        {
          id: "pages",
          label: "Pages",
          render: need("Then you can change every page and every word here.", (s) => <PagesTab bid={bid} site={s} />),
        },
        {
          id: "look",
          label: "Look",
          render: need("Then you can pick its look, its name and its logo here.", (s) => (
            <LookTab bid={bid} site={s} />
          )),
        },
        {
          id: "address",
          label: "Your address",
          render: need("Then you can connect a domain you own here.", (s) => <AddressTab bid={bid} site={s} />),
        },
        { id: "messages", label: "Messages", render: () => <MessagesTab bid={bid} site={site} /> },
        { id: "sell", label: "What you sell", render: () => <OffersTab bid={bid} site={site} /> },
        { id: "campaigns", label: "Campaign pages", render: () => <CampaignsTab bid={bid} /> },
        { id: "links", label: "Short links", render: () => <ShortLinksTab bid={bid} /> },
      ]}
    />
  );
}
