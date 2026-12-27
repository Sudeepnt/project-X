/** What a member who is not an owner or admin sees: hand in an expense, and read the team rules. */
import { Receipt, ScrollText } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, HubPage, LoadedList, Section, useParam } from "@/components/kit";
import { Button, EmptyState } from "@/components/ui";
import { formatDate, formatMoney } from "@/lib/format";
import { bpath, useList } from "@/lib/queries";
import { HandIn, whoPaid } from "./expenses";
import { hub } from "./meta";
import { RuleSheet } from "./rules";
import { Note } from "./shared";
import type { Claim, Person, Rule } from "./types";
import { claimKind } from "./words";

function MyExpenses({ bid }: { bid: string }) {
  const people = useList<Person>(bpath(bid, "/people/directory"));
  const [adding, setAdding] = useState(false);
  const [sent, setSent] = useState<Claim[]>([]);
  const columns: Column<Claim>[] = [
    {
      header: "What for",
      cell: (c) => (
        <span>
          <span className="font-medium">{c.description}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">{claimKind(c.category)}</span>
        </span>
      ),
    },
    { header: "Who paid", cell: (c) => whoPaid(c) },
    { header: "Amount", align: "right", cell: (c) => formatMoney(c.amount_minor, c.currency) },
  ];
  return (
    <>
      <Section
        title="Expenses"
        subtitle="Hand in what you or a colleague paid for the business. An owner or admin says yes or no."
        action={
          <Button variant="primary" onClick={() => setAdding(true)}>
            Hand in an expense
          </Button>
        }
        flush
      >
        <DataTable
          label="Expenses handed in just now"
          rows={sent}
          columns={columns}
          rowKey={(c) => c.id}
          empty={
            <EmptyState
              icon={<Receipt className="size-5" aria-hidden />}
              title="Hand in an expense"
              body="What you hand in now is listed here until you leave the page. Only owners and admins see the full list and what was decided."
              action={
                <Button variant="primary" onClick={() => setAdding(true)}>
                  Hand in an expense
                </Button>
              }
            />
          }
        />
      </Section>
      <HandIn
        bid={bid}
        people={people.rows ?? []}
        open={adding}
        onClose={() => setAdding(false)}
        onDone={(c) => setSent((s) => [c, ...s])}
      />
    </>
  );
}

function ReadRules({ bid }: { bid: string }) {
  const list = useList<Rule>(bpath(bid, "/people/policies"));
  const [openId, setOpen] = useParam("rule");
  const columns: Column<Rule>[] = [
    { header: "Rule", cell: (r) => <span className="font-medium">{r.title}</span> },
    { header: "Version", align: "right", cell: (r) => r.version },
    { header: "Last changed", cell: (r) => (r.updated_at ? formatDate(r.updated_at) : "—") },
  ];
  return (
    <>
      <Section title="Team rules" subtitle="What everyone on the team is asked to read and accept." flush>
        <LoadedList list={list} rows={3}>
          {(rows) => (
            <DataTable
              label="Team rules"
              rows={rows}
              columns={columns}
              rowKey={(r) => r.id}
              onRowClick={(r) => setOpen(r.id)}
              empty={
                <EmptyState
                  icon={<ScrollText className="size-5" aria-hidden />}
                  title="No team rules yet"
                  body="When an owner or admin writes one, you can read it here."
                />
              }
            />
          )}
        </LoadedList>
      </Section>
      <RuleSheet bid={bid} id={openId} people={[]} manage={false} onClose={() => setOpen(null)} />
    </>
  );
}

export function MemberPage({ bid }: { bid: string }) {
  return (
    <HubPage
      title={hub.title}
      subtitle="Hand in an expense and read the team rules."
      tabs={[
        { id: "expenses", label: "Expenses", render: () => <MyExpenses bid={bid} /> },
        { id: "rules", label: "Team rules", render: () => <ReadRules bid={bid} /> },
      ]}
    >
      <Note className="mb-5">
        The rest of this page (the team, hiring, time off, pay, reviews) is for owners and admins of this business.
      </Note>
    </HubPage>
  );
}
