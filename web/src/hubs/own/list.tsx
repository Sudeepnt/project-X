/** One kind of own thing: a list to search, or a board with a column for each point it can stand at. */
import { ArrowLeft, EllipsisVertical, History, Plus, Search } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { type Column, DataTable, Loaded, LoadedList, useParam } from "@/components/kit";
import { ownPath, touched, useOwnMap } from "@/components/own/data";
import { aWord, OwnForm } from "@/components/own/form";
import type { OwnBoard, OwnKind, OwnMap, OwnRecord, OwnRow } from "@/components/own/types";
import { inWords, Shown } from "@/components/own/values";
import { Button, Card, Count, EmptyState, Input, PageHeader, ScrollX, Segmented, Sheet } from "@/components/ui";
import { stepColor, stepTone } from "@/components/ui/marks";
import { Menu, MenuChoice, MenuContent, MenuLabel, MenuTrigger } from "@/components/ui/menu";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate, formatNumber, timeAgo } from "@/lib/format";
import { Link, useNavigate } from "@/lib/nav";
import { bpath, useAction, useApi, useList } from "@/lib/queries";

export function Back({ to, search, label }: { to: string; search?: Record<string, string>; label: string }) {
  return (
    <p className="mb-3">
      <Link
        to={to as string}
        search={(search ?? {}) as never}
        className="inline-flex min-h-6 items-center gap-1.5 text-sm font-medium text-foreground/80 hover:text-foreground"
      >
        <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
        {label}
      </Link>
    </p>
  );
}

export function ListPage({ bid, map, kind }: { bid: string; map: OwnMap; kind: OwnKind }) {
  const [view, setView] = useParam("view");
  const [to, setTo] = useParam("to");
  const [of] = useParam("of");
  const [adding, setAdding] = useState(false);
  const [gone, setGone] = useState(false);
  const navigate = useNavigate();
  const board = !!kind.stands && view === "board";
  const open = (id: string) => navigate({ to: ownPath(bid, id) as string });
  return (
    <div>
      <Back to={ownPath(bid)} label="Your own records" />
      <PageHeader
        title={kind.many}
        subtitle={kind.what || undefined}
        actions={
          <>
            <Button variant="ghost" icon={<History className="size-4" />} onClick={() => setGone(true)}>
              Taken away
            </Button>
            {map.may_change ? (
              <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setAdding(true)}>
                Add {aWord(kind.title)}
              </Button>
            ) : null}
          </>
        }
      />
      {to ? (
        <p className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl bg-muted px-4 py-2.5 text-sm">
          Only those linked to {of ?? "one record"}.
          <Button variant="plain" onClick={() => setTo(null)}>
            Show all
          </Button>
        </p>
      ) : null}
      {kind.stands ? (
        <Segmented
          className="mb-4"
          value={board ? "board" : "list"}
          onChange={(v) => setView(v === "board" ? "board" : null)}
          options={[
            { value: "list", label: "List" },
            { value: "board", label: "Board" },
          ]}
        />
      ) : null}
      {board ? (
        <Board bid={bid} map={map} kind={kind} onOpen={open} onAdd={() => setAdding(true)} />
      ) : (
        <Rows bid={bid} map={map} kind={kind} to={to} onOpen={open} onAdd={() => setAdding(true)} />
      )}
      {adding ? (
        <OwnForm
          bid={bid}
          kind={kind}
          people={map.people}
          start={start(kind)}
          open
          onClose={() => setAdding(false)}
          onDone={(r) => open(r.id)}
        />
      ) : null}
      {gone ? <Gone bid={bid} kind={kind} mayChange={map.may_change} onClose={() => setGone(false)} /> : null}
    </div>
  );
}

/** A new one starts at the first point of its board. */
const start = (kind: OwnKind) => {
  const first = kind.details.find((d) => d.key === kind.stands)?.choices.find((c) => !c.hidden);
  return first && kind.stands ? { values: { [kind.stands]: first.key } } : undefined;
};

function Nothing({ kind, map, onAdd }: { kind: OwnKind; map: OwnMap; onAdd: () => void }) {
  return (
    <EmptyState
      title={`No ${kind.many.toLowerCase()} yet`}
      body={map.may_change ? "Add the first one, and link it to the customer or job it belongs to." : undefined}
      action={map.may_change ? <Button onClick={onAdd}>Add {aWord(kind.title)}</Button> : undefined}
    />
  );
}

function Rows({
  bid,
  map,
  kind,
  to,
  onOpen,
  onAdd,
}: {
  bid: string;
  map: OwnMap;
  kind: OwnKind;
  to?: string;
  onOpen: (id: string) => void;
  onAdd: () => void;
}) {
  const [q, setQ] = useState("");
  const typed = useDeferredValue(q.trim());
  const only = `${to ? `&to=${encodeURIComponent(to)}` : ""}${typed ? `&q=${encodeURIComponent(typed)}` : ""}`;
  const list = useList<OwnRow>(bpath(bid, `/map/things/${kind.key}?limit=25${only}`));
  const total = Number(list.first?.total ?? 0);
  // Where it stands, then the first few details that fit in a row; all of them are on its own page.
  const stands = kind.details.find((d) => d.key === kind.stands);
  const others = kind.details.filter((d) => d !== stands && d.type !== "long_text" && d.type !== "link").slice(0, 3);
  const columns: Column<OwnRow>[] = [
    { header: kind.name_label, cell: (r) => <span className="font-medium break-words">{r.name}</span> },
    ...(stands ? [stands, ...others] : others).map((d) => ({
      header: d.title,
      align: d.type === "money" || d.type === "number" ? ("right" as const) : undefined,
      cell: (r: OwnRow) =>
        d === stands ? (
          inWords(d, r.values[d.key], map.people) ? (
            <Shown detail={d} value={r.values[d.key]} people={map.people} />
          ) : (
            "—"
          )
        ) : (
          inWords(d, r.values[d.key], map.people) || "—"
        ),
    })),
    {
      header: "Added",
      cell: (r) => <span className="whitespace-nowrap text-foreground/80">{formatDate(r.at)}</span>,
    },
  ];
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div className="relative w-full sm:w-80">
          <Search
            className="pointer-events-none absolute top-1/2 start-3 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden
          />
          <Input
            type="search"
            className="ps-9"
            aria-label={`Search ${kind.many.toLowerCase()}`}
            placeholder="Search in all their details"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
        {list.rows ? (
          <p className="text-[13px] text-muted-foreground tabular" role="status">
            {total === 1 ? "1 found" : `${formatNumber(total)} found`}
          </p>
        ) : null}
      </div>
      <LoadedList list={list} rows={6}>
        {(rows) => (
          <Card className="overflow-hidden">
            <DataTable
              label={kind.many}
              rows={rows}
              rowKey={(r) => r.id}
              onRowClick={(r) => onOpen(r.id)}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              columns={columns}
              empty={
                typed || to ? (
                  <EmptyState title="Nothing found" body="Try fewer or other words." />
                ) : (
                  <Nothing kind={kind} map={map} onAdd={onAdd} />
                )
              }
            />
          </Card>
        )}
      </LoadedList>
    </>
  );
}

/* ------------------------------------------------------------------ the board */

function Board({
  bid,
  map,
  kind,
  onOpen,
  onAdd,
}: {
  bid: string;
  map: OwnMap;
  kind: OwnKind;
  onOpen: (id: string) => void;
  onAdd: () => void;
}) {
  const q = useApi<OwnBoard>(bpath(bid, `/map/things/${kind.key}/board`));
  const [over, setOver] = useState<string | null>(null);
  const [held, setHeld] = useState<string | null>(null);
  const move = useAction(
    ({ id, at }: { id: string; at: string }) =>
      api.patch<OwnRecord>(bpath(bid, `/map/thing/${id}`), { values: { [kind.stands as string]: at } }),
    { invalidate: touched(bid) },
  );
  const stands = kind.details.find((d) => d.key === kind.stands);
  const beside = kind.details.filter((d) => d !== stands && d.type !== "long_text" && d.type !== "link");
  const offered = stands?.choices.filter((c) => !c.hidden) ?? [];
  return (
    <Loaded query={q} rows={6}>
      {({ columns }) => {
        if (!columns.some((c) => c.count)) {
          return (
            <Card>
              <Nothing kind={kind} map={map} onAdd={onAdd} />
            </Card>
          );
        }
        const take = (key: string) => map.may_change && offered.some((c) => c.key === key);
        return (
          <ScrollX label={`${kind.many} by where they stand`} className="-mx-1 px-1 pb-2">
            <ul className="flex flex-col gap-3 sm:flex-row sm:items-start">
              {columns.map((c) => {
                const place = offered.findIndex((o) => o.key === c.key);
                return (
                  <li
                    key={c.key}
                    onDragOver={(e) => {
                      if (!held || !take(c.key)) return;
                      e.preventDefault();
                      setOver(c.key);
                    }}
                    onDragLeave={() => setOver((o) => (o === c.key ? null : o))}
                    onDrop={(e) => {
                      e.preventDefault();
                      setOver(null);
                      if (held && !c.items.some((x) => x.id === held)) move.mutate({ id: held, at: c.key });
                      setHeld(null);
                    }}
                    className={cn(
                      "min-w-0 rounded-xl bg-muted p-2 sm:min-w-60 sm:flex-1",
                      over === c.key && "ring-2 ring-ring",
                    )}
                  >
                    <h2 className="flex items-center gap-2 px-1.5 py-1 text-sm font-semibold">
                      <span
                        aria-hidden
                        className="size-2 rounded-full"
                        style={{ background: stepColor(stepTone(place)) }}
                      />
                      {c.title}
                      <Count>{c.count}</Count>
                    </h2>
                    <ul className="mt-1 space-y-2">
                      {c.items.map((r) => (
                        <li key={r.id}>
                          {/* biome-ignore lint/a11y/noStaticElementInteractions: picking a card up with the mouse; "Move to" does the same */}
                          <div
                            draggable={map.may_change}
                            onDragStart={(e) => {
                              e.dataTransfer.setData("text/plain", r.id);
                              e.dataTransfer.effectAllowed = "move";
                              setHeld(r.id);
                            }}
                            onDragEnd={() => setHeld(null)}
                            className="relative rounded-lg bg-card ring-1 ring-border"
                          >
                            <button
                              type="button"
                              onClick={() => onOpen(r.id)}
                              className="block w-full rounded-lg py-2.5 ps-3 pe-10 text-start hover:bg-muted"
                            >
                              <span className="block text-sm font-medium break-words">{r.name}</span>
                              {beside
                                .map((d) => [d, inWords(d, r.values[d.key], map.people)] as const)
                                .filter(([, text]) => text)
                                .slice(0, 2)
                                .map(([d, text]) => (
                                  <span key={d.key} className="mt-0.5 block truncate text-[13px] text-foreground/80">
                                    <span className="text-muted-foreground">{d.title}: </span>
                                    {text}
                                  </span>
                                ))}
                            </button>
                            {map.may_change ? (
                              <Menu>
                                <MenuTrigger
                                  aria-label={`Move ${r.name}`}
                                  className="absolute top-1.5 end-1.5 grid size-8 place-items-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground pointer-coarse:size-10"
                                >
                                  <EllipsisVertical className="size-4" aria-hidden />
                                </MenuTrigger>
                                <MenuContent align="end">
                                  <MenuLabel>Move to</MenuLabel>
                                  {offered.map((o) => (
                                    <MenuChoice
                                      key={o.key}
                                      checked={o.key === c.key}
                                      onChoose={() => o.key !== c.key && move.mutate({ id: r.id, at: o.key })}
                                    >
                                      {o.title}
                                    </MenuChoice>
                                  ))}
                                </MenuContent>
                              </Menu>
                            ) : null}
                          </div>
                        </li>
                      ))}
                      {c.items.length ? null : (
                        <li className="px-1.5 pb-1.5 text-[13px] text-muted-foreground">None here.</li>
                      )}
                      {c.count > c.items.length ? (
                        <li className="px-1.5 pb-1 text-[13px] text-muted-foreground">
                          The newest {c.items.length}. The list has all of them.
                        </li>
                      ) : null}
                    </ul>
                  </li>
                );
              })}
            </ul>
          </ScrollX>
        );
      }}
    </Loaded>
  );
}

/* ------------------------------------------------------------------ taken away, and back again */

function Gone({
  bid,
  kind,
  mayChange,
  onClose,
}: {
  bid: string;
  kind: OwnKind;
  mayChange: boolean;
  onClose: () => void;
}) {
  const q = useApi<{ items: { id: string; name: string; at: string }[] }>(bpath(bid, `/map/things/${kind.key}/gone`));
  const back = useAction((id: string) => api.post(bpath(bid, `/map/thing/${id}/restore`)), {
    invalidate: touched(bid),
    success: "It is back",
  });
  useOwnMap(bid);
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Taken away"
      subtitle="Kept for 30 days, then gone for good. Until then it can be put back."
    >
      <Loaded query={q} rows={3}>
        {({ items }) =>
          items.length ? (
            <ul className="divide-y divide-border">
              {items.map((x) => (
                <li key={x.id} className="flex items-center justify-between gap-3 py-2.5">
                  <span className="min-w-0">
                    <span className="block text-sm font-medium break-words">{x.name}</span>
                    <span className="block text-[13px] text-muted-foreground">{timeAgo(x.at)}</span>
                  </span>
                  {mayChange ? (
                    <Button
                      size="sm"
                      loading={back.isPending && back.variables === x.id}
                      onClick={() => back.mutate(x.id)}
                    >
                      Put back
                    </Button>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="Nothing was taken away" body="In the last 30 days." />
          )
        }
      </Loaded>
    </Sheet>
  );
}
