/** Every proposal and how far it got. */

import { FileSignature, Plus } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, LoadedList, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState } from "@/components/ui";
import { formatDate, formatDay, formatMoney } from "@/lib/format";
import { useList } from "@/lib/queries";
import { spath } from "./data";
import { NewDeal } from "./deal-forms";
import { Pill } from "./parts";
import { WriteProposal } from "./proposal-form";
import { ProposalSheet } from "./proposal-sheet";
import type { Deal, Overview, Proposal } from "./types";
import { proposalWord } from "./words";

export function ProposalsTab({ bid, info }: { bid: string; info: Overview }) {
  const [writing, setWriting] = useState<Deal | "pick" | null>(null);
  const [newDeal, setNewDeal] = useState(false);
  const [reading, setReading] = useState<Proposal | null>(null);
  const list = useList<Proposal>(spath(bid, "/proposals?limit=25"));
  const columns: Column<Proposal>[] = [
    {
      header: "Proposal",
      cell: (p) => (
        <span>
          <span className="font-medium">{p.deal_title ?? "A deal that is gone"}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">
            {[p.customer_name ?? "No customer on it", p.quote_number].filter(Boolean).join(" · ")}
          </span>
        </span>
      ),
    },
    {
      header: "Total",
      align: "right",
      cell: (p) => (p.total_minor === null ? "—" : formatMoney(p.total_minor, p.currency ?? undefined)),
    },
    { header: "Written", cell: (p) => formatDate(p.created_at), wide: true },
    { header: "Good until", cell: (p) => formatDay(p.valid_until, { year: undefined }) },
    { header: "How far", cell: (p) => <Pill word={proposalWord(p)} /> },
  ];
  const write = () => (info.open_deals ? setWriting("pick") : setNewDeal(true));
  return (
    <Section
      title="Proposals"
      subtitle="An offer to a customer. They accept it online, and the invoice is drafted for you."
      action={
        <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={write}>
          Write a proposal
        </Button>
      }
      flush
    >
      <LoadedList list={list}>
        {(rows) => (
          <DataTable
            label="Proposals"
            rows={rows}
            columns={columns}
            rowKey={(p) => p.id}
            under={(p) => (p.status === "draft" && p.decision_id ? <CardHere bid={bid} id={p.decision_id} /> : null)}
            onRowClick={setReading}
            hasMore={list.hasMore}
            onMore={list.more}
            loadingMore={list.loadingMore}
            empty={
              <EmptyState
                icon={<FileSignature className="size-5" aria-hidden />}
                title="No proposals yet"
                body="Pick a deal, add what the customer gets and the price. Nothing goes out before you say yes."
                action={
                  <Button variant="primary" onClick={write}>
                    Write a proposal
                  </Button>
                }
              />
            }
          />
        )}
      </LoadedList>
      <WriteProposal
        bid={bid}
        info={info}
        deal={writing === "pick" ? null : writing}
        open={!!writing}
        onClose={() => setWriting(null)}
        onNewDeal={() => {
          setWriting(null);
          setNewDeal(true);
        }}
      />
      <NewDeal bid={bid} info={info} open={newDeal} onClose={() => setNewDeal(false)} onMade={(d) => setWriting(d)} />
      {reading ? <ProposalSheet bid={bid} proposal={reading} onClose={() => setReading(null)} /> : null}
    </Section>
  );
}
