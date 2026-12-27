/** What we charge for passing work to an expert. The expert's own price is separate and paid to them. */
import { Receipt } from "lucide-react";
import { DataTable, Facts, Loaded, LoadedList, Section } from "@/components/kit";
import { EmptyState } from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { formatDate, formatDay, formatMoney } from "@/lib/format";
import { bpath, useApi, useList } from "@/lib/queries";
import { Go, Pill } from "./parts";
import type { Charge, ExpertSettings } from "./types";
import { chargeStatus, chargeWord, HOW } from "./words";

export function FeesTab({ bid }: { bid: string }) {
  const settings = useApi<ExpertSettings>(bpath(bid, "/desk/settings"));
  const list = useList<Charge>(bpath(bid, "/desk/charges"));
  // These fees are named by the server in US dollars, whatever the business's own currency is.
  const price = (cents: number) => (cents > 0 ? formatMoney(cents, "USD") : "Free");
  return (
    <>
      <Section
        title="What it will cost"
        subtitle="This is our own fee. The expert tells you their price before they start, and you pay them directly."
      >
        <Loaded query={settings} rows={2}>
          {(s) => (
            <Facts
              rows={HOW.map((h) => [
                h.label,
                h.tier === 2 && s.platform_fee_usd_cents[h.fee] > 0
                  ? `${price(s.platform_fee_usd_cents[h.fee])} a month`
                  : price(s.platform_fee_usd_cents[h.fee]),
              ])}
            />
          )}
        </Loaded>
      </Section>
      <Section title="What we charged you" subtitle="Beyond your plan." flush>
        <LoadedList list={list} rows={2}>
          {(rows) => (
            <DataTable
              label="Our fees"
              rows={rows}
              rowKey={(c) => c.id}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                <EmptyState
                  icon={<Receipt className="size-6" />}
                  title="We charged you nothing extra"
                  body="A fee for an expert or a village deal shows up here, with what it was for."
                  action={<Go to={areaPath(bid, "settings", "plan")}>See your plan</Go>}
                />
              }
              columns={[
                {
                  header: "For",
                  cell: (c) => (
                    <span className="block max-w-md">
                      <span className="block font-medium">{chargeWord(c.kind)}</span>
                      {c.note ? <span className="block text-[13px] text-muted-foreground">{c.note}</span> : null}
                    </span>
                  ),
                },
                {
                  header: "Amount",
                  align: "right",
                  className: "whitespace-nowrap",
                  cell: (c) => formatMoney(c.amount_minor, c.currency),
                },
                {
                  header: "When",
                  cell: (c) =>
                    c.period
                      ? formatDay(`${c.period}-01`, { day: undefined, month: "long", year: "numeric" })
                      : formatDate(c.created_at, { day: "numeric", month: "short", year: "numeric" }),
                },
                { header: "Status", cell: (c) => <Pill word={chargeStatus(c.status)} /> },
              ]}
            />
          )}
        </LoadedList>
      </Section>
    </>
  );
}
