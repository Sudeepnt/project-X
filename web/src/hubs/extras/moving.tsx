/** Moving in: bring customers, old invoices and old bills from another program, seen and checked before anything is kept. */
import { Upload } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, Loaded, Section, useParam } from "@/components/kit";
import { Button, EmptyState, Sheet } from "@/components/ui";
import { formatDate, formatNumber } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { ContentIn } from "./content-in";
import { ImportForm } from "./import-form";
import { Checked, Result } from "./import-result";
import { OwnerOnly, Pill, useIsOwner } from "./parts";
import type { Import } from "./types";
import { importWord, KINDS, kindWord } from "./words";

const ABOUT: Record<string, string> = {
  contacts: "Customers and people who asked about something, with their email or phone.",
  invoices: "So your sales history and what is still owed are right from the first day.",
  bills: "So your costs and profit are right from the first day.",
};

export function MovingTab({ bid }: { bid: string }) {
  const [soon, setSoon] = useState(false);
  const list = useApi<{ items: Import[] }>(bpath(bid, "/onboarding/import"), {
    refetchInterval: soon ? 2000 : undefined,
  });
  const moving = (list.data?.items ?? []).some((i) => i.status === "running");
  if (moving !== soon) setSoon(moving);
  const owner = useIsOwner(bid);
  const [kind, setKind] = useState<string | null>(null);
  const [open, setOpen] = useParam("open");
  const chosen = list.data?.items.find((i) => i.id === open);
  const columns: Column<Import>[] = [
    { header: "What", cell: (i) => <span className="font-medium">{kindWord(i.kind)}</span> },
    { header: "Lines in the file", cell: (i) => <span className="tabular">{formatNumber(i.rows)}</span> },
    {
      header: "Added",
      cell: (i) => (i.status === "done" ? <span className="tabular">{formatNumber(i.created)}</span> : "—"),
    },
    { header: "Finished", cell: (i) => (i.finished_at ? formatDate(i.finished_at) : "—"), wide: true },
    { header: "Where it stands", cell: (i) => <Pill word={importWord(i)} /> },
  ];
  return (
    <>
      <Section
        title="Bring your records with you"
        subtitle="Save the list from your old program or spreadsheet as a CSV file and choose it here. You see what was understood before anything is kept."
      >
        {owner ? null : <OwnerOnly />}
        <div className="grid gap-3 sm:grid-cols-3">
          {KINDS.map(([k, label]) => (
            <div key={k} className="flex flex-col gap-2 rounded-xl p-4 ring-1 ring-border">
              <span className="font-medium">{label}</span>
              <p className="flex-1 text-sm text-foreground/80">{ABOUT[k]}</p>
              <div>
                <Button
                  icon={<Upload className="size-4" aria-hidden />}
                  disabled={!owner}
                  aria-label={`Choose a file: ${label.toLowerCase()}`}
                  onClick={() => setKind(k)}
                >
                  Choose a file
                </Button>
              </div>
            </div>
          ))}
        </div>
        <p className="mt-4 text-[13px] text-muted-foreground">
          Nobody you bring in is written to because of it, and nobody is signed up for your newsletter. The file itself
          is deleted once it is brought in.
        </p>
      </Section>
      <Section title="Files so far" flush>
        <Loaded query={list} rows={2}>
          {(d) => (
            <DataTable
              label="Files brought in"
              rows={d.items}
              columns={columns}
              rowKey={(i) => i.id}
              onRowClick={(i) => setOpen(i.id)}
              empty={
                <EmptyState
                  title="Nothing brought in yet"
                  body="Each file you choose is listed here with what became of it."
                />
              }
            />
          )}
        </Loaded>
      </Section>
      <ContentIn bid={bid} />
      {kind ? <ImportForm bid={bid} kind={kind} onClose={() => setKind(null)} onDone={(id) => setOpen(id)} /> : null}
      {open && list.data ? (
        <Sheet
          open
          onOpenChange={(o) => !o && setOpen(null)}
          title={chosen ? kindWord(chosen.kind) : "This file"}
          subtitle={chosen ? undefined : "It was thrown away."}
        >
          {chosen ? (
            chosen.status === "previewed" ? (
              <Checked bid={bid} i={chosen} owner={owner} onGone={() => setOpen(null)} />
            ) : (
              <Result bid={bid} i={chosen} />
            )
          ) : null}
        </Sheet>
      ) : null}
    </>
  );
}
