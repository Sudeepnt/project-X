/** This month's money, what AI costs us, and whether each plan pays for itself. */
import { DataTable, Loaded, Section, Stat, Stats } from "@/components/kit";
import { Badge, EmptyState } from "@/components/ui";
import { formatDateTime, formatDay, formatMoney, formatNumber, formatPercent, sentence } from "@/lib/format";
import { useApi } from "@/lib/queries";
import type { Numbers } from "./types";
import { cents, feeWord } from "./words";

const LIMIT = 0.2; // our own rule: AI may cost at most a fifth of what a business pays

export function NumbersTab() {
  const query = useApi<Numbers>("/api/v1/platform/numbers");
  return <Loaded query={query}>{(n) => <Month n={n} />}</Loaded>;
}

function Month({ n }: { n: Numbers }) {
  const share = n.compute_share_of_revenue;
  const fees = Object.entries(n.revenue.fees_by_kind_minor).flatMap(([kind, by]) =>
    Object.entries(by).map(([currency, minor]) => ({ kind, currency, minor })),
  );
  return (
    <div>
      <p className="mb-4 text-sm text-foreground/80">
        {formatDay(`${n.month}-01`, { day: undefined, month: "long", year: "numeric" })} so far, for real businesses.
        Practice ones are left out.
      </p>
      <Stats>
        <Stat
          label="Businesses that pay"
          value={formatNumber(n.businesses.paying)}
          hint={`Out of ${formatNumber(n.businesses.active)} active`}
        />
        <Stat
          label="Money in this month"
          value={formatMoney(cents(n.revenue.total_usd), "USD")}
          hint={`${formatMoney(cents(n.revenue.subscriptions_usd), "USD")} from plans`}
        />
        <Stat
          label="Left after AI costs"
          value={formatMoney(cents(n.gross_margin_usd), "USD")}
          tone={n.gross_margin_usd < 0 ? "critical" : undefined}
          hint={`AI cost ${formatMoney(cents(n.compute_usd_this_month), "USD")}`}
        />
        <Stat
          label="Businesses that left"
          value={n.churn_30d == null ? "None to count" : formatPercent(n.churn_30d)}
          tone={n.churn_30d != null && n.churn_30d > 0.05 ? "warning" : undefined}
          hint="In the last 30 days"
        />
      </Stats>
      <Section
        title="Does each plan pay for itself?"
        subtitle={
          share == null
            ? "Our rule: AI may cost us at most a fifth of what a business pays."
            : `Our rule: AI may cost us at most a fifth of what a business pays. Over all plans it is ${formatPercent(share)}.`
        }
        flush
      >
        <DataTable
          label="Plans"
          rows={n.unit_economics}
          rowKey={(p) => p.plan}
          empty={<EmptyState title="No real businesses yet" body="Each plan shows up here once a business is on it." />}
          columns={[
            { header: "Plan", cell: (p) => sentence(p.plan) },
            { header: "Businesses", align: "right", cell: (p) => formatNumber(p.businesses) },
            { header: "They pay a month", align: "right", cell: (p) => formatMoney(cents(p.price_usd), "USD") },
            {
              header: "AI costs us, each",
              align: "right",
              cell: (p) => formatMoney(cents(p.compute_usd_per_business), "USD"),
            },
            {
              header: "",
              align: "right",
              cell: (p) =>
                p.businesses_over_20pct ? (
                  <Badge tone="warning">{formatNumber(p.businesses_over_20pct)} cost too much</Badge>
                ) : p.compute_share != null && p.compute_share > LIMIT ? (
                  <Badge tone="warning">Costs too much</Badge>
                ) : (
                  <Badge tone="good">Pays for itself</Badge>
                ),
            },
          ]}
        />
      </Section>
      <Section title="Fees beside the plans" subtitle="In the currency each was charged in." flush>
        <DataTable
          label="Fees"
          rows={fees}
          rowKey={(f) => `${f.kind}-${f.currency}`}
          empty={
            <EmptyState
              title="No fees this month"
              body="What we earn from expert work, deals between businesses and partner skills shows up here."
            />
          }
          columns={[
            { header: "From", cell: (f) => feeWord(f.kind) },
            { header: "This month", align: "right", cell: (f) => formatMoney(f.minor, f.currency) },
          ]}
        />
      </Section>
      <p className="text-xs text-muted-foreground">Read from the records on {formatDateTime(n.as_of)}.</p>
    </div>
  );
}
