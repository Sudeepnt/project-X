/** What should our plans cost? Tests where new businesses see one of a few prices, and what came of them. */
import { Tags } from "lucide-react";
import { useState } from "react";
import { DataTable, Loaded, Section } from "@/components/kit";
import { Badge, Button, Card, EmptyState, PageHeader } from "@/components/ui";
import { formatNumber, sentence } from "@/lib/format";
import { useApi } from "@/lib/queries";
import { StartSheet } from "./start";
import { TestCard } from "./test";
import type { Tests } from "./types";
import { TESTS, usd } from "./words";

export function Page() {
  const query = useApi<Tests>(TESTS);
  const [plan, setPlan] = useState<string | null>(null);
  return (
    <div>
      <PageHeader
        title="Price tests"
        subtitle="Find out what our own plans should cost. Each new business sees one price and keeps it. Businesses that already pay are never part of a test."
      />
      <Loaded query={query}>
        {({ items, plans }) => {
          const named = (key: string) => plans.find((p) => p.key === key);
          const testing = (key: string) => items.some((t) => t.plan === key && t.status === "running");
          return (
            <>
              <Section title="Our plans today" flush>
                <DataTable
                  label="Plans"
                  rows={plans}
                  rowKey={(p) => p.key}
                  columns={[
                    { header: "Plan", cell: (p) => <span className="font-medium">{p.name}</span> },
                    { header: "New businesses pay", align: "right", cell: (p) => `${usd(p.price_usd_month)} a month` },
                    { header: "Pay for it now", align: "right", cell: (p) => formatNumber(p.paying_now) },
                    {
                      header: "",
                      align: "right",
                      cell: (p) =>
                        testing(p.key) ? (
                          <Badge tone="accent">Being tested</Badge>
                        ) : (
                          <Button size="sm" onClick={() => setPlan(p.key)}>
                            Test a price
                          </Button>
                        ),
                    },
                  ]}
                />
              </Section>
              {items.length ? (
                items.map((t) => (
                  <TestCard key={t.test_id} t={t} plan={named(t.plan)} name={named(t.plan)?.name ?? sentence(t.plan)} />
                ))
              ) : (
                <Card>
                  <EmptyState
                    icon={<Tags className="size-6" />}
                    title="No price has been tested yet"
                    body="Start with one plan and one other price. Businesses that already pay notice nothing, and the plan keeps its price until you choose the new one."
                  />
                </Card>
              )}
              <StartSheet plan={plan ? named(plan) : undefined} onClose={() => setPlan(null)} />
            </>
          );
        }}
      </Loaded>
    </div>
  );
}
