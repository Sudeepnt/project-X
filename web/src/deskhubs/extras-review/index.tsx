/** Skills partners want to offer: what waits for our answer, and what businesses can already add. */
import { PackageCheck } from "lucide-react";
import { DataTable, Loaded, Section, useParam } from "@/components/kit";
import { EmptyState, PageHeader } from "@/components/ui";
import { formatNumber } from "@/lib/format";
import { useApi } from "@/lib/queries";
import { Payouts } from "./payouts";
import { Review } from "./review";
import type { Listing, Waiting } from "./types";
import { countryName, MARKET, priceWord } from "./words";

export function Page() {
  const [open, setOpen] = useParam("skill");
  const queue = useApi<{ items: Waiting[] }>(`${MARKET}/review`, { refetchInterval: 60_000 });
  const live = useApi<{ items: Listing[] }>(`${MARKET}/packs`);
  if (open)
    return (
      <Loaded query={queue}>
        {({ items }) => <Review v={items.find((x) => x.id === open)} onBack={() => setOpen(null)} />}
      </Loaded>
    );
  const name = (l: Listing) => (
    <span className="block">
      <span className="block font-medium">{l.title}</span>
      <span className="block text-[13px] font-normal text-muted-foreground">
        {l.partner ? `By ${l.partner}` : "Partner not named"}
        {l.country ? `, for ${countryName(l.country)}` : ""}
      </span>
    </span>
  );
  return (
    <div>
      <PageHeader
        title="Skills from partners"
        subtitle="Outside partners write skills that businesses here can add. Nothing reaches a business until one of us has read it and said yes."
      />
      <Section title="Waiting for our answer" flush>
        <Loaded query={queue}>
          {({ items }) => (
            <DataTable
              label="Waiting for our answer"
              rows={items}
              rowKey={(v) => v.id}
              onRowClick={(v) => setOpen(v.id)}
              empty={
                <EmptyState
                  icon={<PackageCheck className="size-6" />}
                  title="Nothing to read"
                  body="A skill shows up here when a partner sends it in. The ones that waited longest come first."
                />
              }
              columns={[
                { header: "Skill", cell: name },
                {
                  header: "Is it new?",
                  cell: (v) => (v.live_version ? `A change to one in use by ${formatNumber(v.installs)}` : "New"),
                },
                { header: "Price", align: "right", className: "whitespace-nowrap", cell: priceWord },
              ]}
            />
          )}
        </Loaded>
      </Section>
      <Section title="On offer now" subtitle="What every business can find and add." flush>
        <Loaded query={live}>
          {({ items }) => (
            <DataTable
              label="On offer now"
              rows={items}
              rowKey={(l) => l.id}
              empty={<EmptyState title="Nothing on offer yet" body="A skill shows up here once you approve it." />}
              columns={[
                { header: "Skill", cell: name },
                { header: "Used by", align: "right", cell: (l) => formatNumber(l.installs) },
                {
                  header: "Rated",
                  align: "right",
                  cell: (l) => (l.rating == null ? "Not yet" : `${formatNumber(l.rating)} of 5`),
                },
                { header: "Price", align: "right", className: "whitespace-nowrap", cell: priceWord },
              ]}
            />
          )}
        </Loaded>
      </Section>
      <Payouts />
    </div>
  );
}
