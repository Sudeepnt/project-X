/** Start from a person: everyone who buys from the business, or everyone it knows. */
import { Search, UsersRound } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { DataTable, LoadedList } from "@/components/kit";
import { Card, EmptyState, Input, Segmented } from "@/components/ui";
import { formatDate } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { bpath, useList } from "@/lib/queries";
import { hubPath, Status } from "./parts";
import type { Thing } from "./types";

export function CustomersTab({ bid }: { bid: string }) {
  const [who, setWho] = useState<"client" | "person">("client");
  const [q, setQ] = useState("");
  const words = useDeferredValue(q.trim());
  const list = useList<Thing>(
    bpath(bid, `/twin/objects/${who}?limit=25${words ? `&q=${encodeURIComponent(words)}` : ""}`),
  );
  const navigate = useNavigate();
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative min-w-0 flex-1 basis-60">
          <Search
            className="pointer-events-none absolute top-1/2 start-3 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden
          />
          <Input
            type="search"
            className="ps-9"
            aria-label="Find a person"
            placeholder="A name, an email or a company"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
        <Segmented
          size="sm"
          value={who}
          onChange={setWho}
          options={[
            { value: "client", label: "Customers" },
            { value: "person", label: "Everyone" },
          ]}
        />
      </div>
      <p className="mb-3 text-[13px] text-muted-foreground">
        {who === "client"
          ? "Everyone with a deal, an invoice, a job or a payment, and everyone you marked as a customer."
          : "Everyone your business knows, whether they buy from you or not."}
      </p>
      <LoadedList list={list} rows={6}>
        {(rows) => (
          <Card className="overflow-hidden">
            <DataTable
              label={who === "client" ? "Customers" : "Everyone you know"}
              rows={rows}
              rowKey={(r) => r.id}
              onRowClick={(r) => navigate({ to: hubPath(bid, r.id) as string })}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              columns={[
                { header: "Name", cell: (r) => <span className="font-medium break-words">{r.name}</span> },
                {
                  header: "Company",
                  cell: (r) => r.company || <span className="text-muted-foreground">None given</span>,
                },
                { header: "Where they are", cell: (r) => <Status value={r.stage} /> },
                { header: "Since", cell: (r) => <span className="text-foreground/80">{formatDate(r.at)}</span> },
              ]}
              empty={
                <EmptyState
                  icon={<UsersRound className="size-5" />}
                  title={words ? "Nobody by that name" : "Nobody here yet"}
                  body={
                    words
                      ? "Try fewer letters, or look under Everyone."
                      : who === "client"
                        ? "Someone is a customer here once they have a deal, an invoice, a job or a payment."
                        : "People show up here when they write, sign up or are added."
                  }
                />
              }
            />
          </Card>
        )}
      </LoadedList>
    </>
  );
}
