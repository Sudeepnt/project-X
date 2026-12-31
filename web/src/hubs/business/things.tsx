/** Everything the business has, by kind; then one kind as a list to search. */
import { Search, Shapes } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { DataTable, Loaded, LoadedList, Section, useParam } from "@/components/kit";
import { ownPath } from "@/components/own/data";
import { Card, EmptyState, Input } from "@/components/ui";
import { formatDate, formatMoney, formatNumber } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { bpath, useApi, useList } from "@/lib/queries";
import { BackLink, Go, hubPath, onMap, Status, useWords } from "./parts";
import type { Kind, ObjectView, Thing } from "./types";
import { manyCalled } from "./words";

export function ThingsTab({ bid }: { bid: string }) {
  const [kind] = useParam("kind");
  return kind ? <OneKind key={kind} bid={bid} kind={onMap(kind)} /> : <Kinds bid={bid} />;
}

function Kinds({ bid }: { bid: string }) {
  const q = useApi<{ items: Kind[] }>(bpath(bid, "/twin/kinds"));
  const words = useWords(bid);
  const [empty, setEmpty] = useState(false);
  return (
    <Loaded query={q} rows={6}>
      {({ items }) => {
        const shown = empty ? items : items.filter((k) => k.count > 0);
        const departments = [...new Set(items.map((k) => k.department))].filter((d) =>
          shown.some((k) => k.department === d),
        );
        return (
          <>
            {departments.map((d) => (
              <Section key={d} title={words.department(d)}>
                <ul className="grid gap-x-8 gap-y-1 sm:grid-cols-2 lg:grid-cols-3">
                  {shown
                    .filter((k) => k.department === d)
                    .sort((a, b) => Number(!!b.own) - Number(!!a.own))
                    .map((k) => (
                      <li
                        key={k.kind}
                        className="flex items-baseline justify-between gap-3 border-b border-border py-2"
                      >
                        <Go
                          to={k.own ? ownPath(bid) : hubPath(bid)}
                          search={k.own ? { kind: k.kind } : { tab: "things", kind: k.kind }}
                          className="text-sm font-medium hover:underline"
                        >
                          {k.many ?? manyCalled(k.kind, k.title)}
                        </Go>
                        <span className="text-sm text-muted-foreground tabular">{formatNumber(k.count)}</span>
                      </li>
                    ))}
                </ul>
              </Section>
            ))}
            {shown.length ? null : <EmptyState icon={<Shapes className="size-5" />} title="Nothing here yet" />}
            <label className="flex items-center gap-2 text-sm text-foreground/80">
              <input
                type="checkbox"
                className="size-4 accent-primary"
                checked={empty}
                onChange={(e) => setEmpty(e.target.checked)}
              />
              Show the kinds you have none of yet
            </label>
          </>
        );
      }}
    </Loaded>
  );
}

function OneKind({ bid, kind }: { bid: string; kind: string }) {
  const [ofKind] = useParam("of_kind");
  const [ofId] = useParam("of_id");
  const [q, setQ] = useState("");
  const typed = useDeferredValue(q.trim());
  const only = ofKind && ofId ? `&of_kind=${encodeURIComponent(ofKind)}&of_id=${encodeURIComponent(ofId)}` : "";
  const list = useList<Thing>(
    bpath(
      bid,
      `/twin/objects/${encodeURIComponent(kind)}?limit=25${only}${typed ? `&q=${encodeURIComponent(typed)}` : ""}`,
    ),
  );
  const owner = useApi<ObjectView>(
    only ? bpath(bid, `/twin/objects/${encodeURIComponent(ofKind ?? "")}/${encodeURIComponent(ofId ?? "")}`) : null,
  ).data;
  const navigate = useNavigate();
  const title = manyCalled(kind, list.first?.title as string | undefined);
  const open = (r: Thing) =>
    navigate({
      to: hubPath(bid, r.id) as string,
      search: (kind === "client" || kind === "person" ? {} : { kind }) as never,
    });
  const money = list.rows?.some((r) => r.amount_minor !== null);
  const states = list.rows?.some((r) => r.status);
  return (
    <>
      {only ? (
        <BackLink
          to={hubPath(bid, ofId)}
          search={ofKind === "client" ? {} : { kind: ofKind ?? "" }}
          label={owner?.name ?? "Back"}
        />
      ) : (
        <BackLink to={hubPath(bid)} search={{ tab: "things" }} label="Everything you have" />
      )}
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-[19px] font-semibold tracking-[-0.02em]">{title}</h2>
          <p className="text-[13px] text-muted-foreground">
            {only ? `Linked to ${owner?.name ?? "one record"}` : ((list.first?.what as string | undefined) ?? "")}
          </p>
        </div>
        <div className="relative w-full sm:w-72">
          <Search
            className="pointer-events-none absolute top-1/2 start-3 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden
          />
          <Input
            type="search"
            className="ps-9"
            aria-label={`Search in ${title}`}
            placeholder="Search by name"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
      </div>
      <LoadedList list={list} rows={6}>
        {(rows) => (
          <Card className="overflow-hidden">
            <DataTable
              label={title}
              rows={rows}
              rowKey={(r) => r.id}
              onRowClick={open}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              columns={[
                { header: "Name", cell: (r) => <span className="font-medium break-words">{r.name}</span> },
                ...(states
                  ? [{ header: "How it stands", cell: (r: Thing) => <Status value={r.stage ?? r.status} /> }]
                  : []),
                ...(money
                  ? [
                      {
                        header: "Amount",
                        align: "right" as const,
                        cell: (r: Thing) =>
                          r.amount_minor === null ? "" : formatMoney(r.amount_minor, r.currency ?? undefined),
                      },
                    ]
                  : []),
                {
                  header: "Added",
                  cell: (r) => (
                    <span className="whitespace-nowrap text-foreground/80">{r.at ? formatDate(r.at) : ""}</span>
                  ),
                },
              ]}
              empty={<EmptyState title={typed ? "Nothing by that name" : "Nothing here yet"} />}
            />
          </Card>
        )}
      </LoadedList>
    </>
  );
}
