/** What a partner has earned, month by month, and what we still owe them. */
import { DataTable, Section } from "@/components/kit";
import { Card, EmptyState } from "@/components/ui";
import { formatDate, formatMoney, formatNumber, formatPercent } from "@/lib/format";
import type { Mine } from "./types";
import { monthWord } from "./words";

export function EarningsTab({ mine }: { mine: Mine }) {
  const { currency, owed_minor, months } = mine.earnings;
  return (
    <>
      <Card className="mb-5 px-5 py-5">
        <p className="text-[13px] text-muted-foreground">We owe you</p>
        <p className="mt-1 text-[28px] font-semibold tracking-[-0.04em]">{formatMoney(owed_minor, currency)}</p>
        <p className="mt-1.5 max-w-prose text-sm text-foreground/80">
          Your share is {formatPercent(mine.partner.share_bp / 10_000, 0)} of what businesses pay. We send it by hand
          for now, and write to you when we do.
        </p>
      </Card>
      <Section title="Month by month" flush>
        <DataTable
          label="Earnings month by month"
          rows={months}
          rowKey={(m) => m.period}
          empty={
            <EmptyState
              title="Nothing earned yet"
              body="A month shows here once a business pays for one of your skills."
            />
          }
          columns={[
            { header: "Month", cell: (m) => monthWord(m.period) },
            { header: "Paid for by", align: "right", cell: (m) => formatNumber(m.businesses) },
            { header: "Your share", align: "right", cell: (m) => formatMoney(m.amount_minor, currency) },
            {
              header: "Sent to you",
              align: "right",
              cell: (m) =>
                m.paid_at
                  ? formatDate(m.paid_at)
                  : m.owed_minor < m.amount_minor
                    ? `${formatMoney(m.owed_minor, currency)} to come`
                    : "Not yet",
            },
          ]}
        />
      </Section>
    </>
  );
}
