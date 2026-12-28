/** Deadlines: the filing calendar and the dates promised in contracts as one list by date, and marking one done. */

import { CalendarCheck, Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { FormSheet, Loaded, Section, useParam } from "@/components/kit";
import { HandHere } from "@/components/review";
import { Badge, Button, EmptyState, Field, Input, Segmented } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { cn } from "@/lib/cn";
import { bpath, useApi } from "@/lib/queries";
import { Go, hubPath, Notice, Pill, useDone } from "./parts";
import { AddRule } from "./rule-form";
import type { Calendar, CalendarItem, Obligation, Rules } from "./types";
import {
  areaWord,
  day,
  fromNow,
  isPast,
  itemWord,
  periodWords,
  promiseKind,
  ruleKind,
  today,
  whenWords,
} from "./words";

const FILTERS = [
  { value: "todo", label: "To do" },
  { value: "done", label: "Done" },
  { value: "contracts", label: "From contracts" },
  { value: "all", label: "All" },
] as const;
type Filter = (typeof FILTERS)[number]["value"];

const CLOSED = ["filed", "waived"];
type Row = { key: string; date: string; item?: CalendarItem; promise?: Obligation };

function show(row: Row, filter: Filter): boolean {
  if (filter === "all") return true;
  if (filter === "contracts") return !!row.promise;
  if (filter === "done") return !!row.item && CLOSED.includes(row.item.status);
  return row.promise ? !isPast(row.date) : !!row.item && !CLOSED.includes(row.item.status);
}

function When({ date, done }: { date: string; done?: boolean }) {
  return (
    <div className="w-full shrink-0 sm:w-28">
      <p className="text-sm font-medium tabular">{day(date)}</p>
      {done ? null : (
        <p className={cn("text-xs", isPast(date) ? "text-destructive" : "text-muted-foreground")}>{fromNow(date)}</p>
      )}
    </div>
  );
}

function ItemRow({ bid, i, onDone }: { bid: string; i: CalendarItem; onDone: () => void }) {
  const covers = periodWords(i.period);
  const closed = CLOSED.includes(i.status);
  return (
    <>
      <When date={i.due_date} done={closed} />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium break-words">{i.title}</p>
        <p className="mt-0.5 text-[13px] text-muted-foreground">
          {covers ? `For ${covers}` : ruleKind(i.kind)}
          {i.authority ? ` · ${i.authority}` : ""}
        </p>
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
          <Pill word={itemWord(i.status)} />
          <Badge>{areaWord(i.area)}</Badge>
          {i.reference ? <span className="text-[13px] text-foreground/80">Reference {i.reference}</span> : null}
        </div>
        {!closed && i.professional && i.status !== "upcoming" && !i.decision_id ? (
          <p className="mt-1.5 text-[13px] text-muted-foreground">
            Rather not do this yourself? <Go to={`/b/${bid}/help`}>Ask an expert on our desk</Go>
          </p>
        ) : null}
        {!closed && i.decision_id ? <HandHere bid={bid} id={i.decision_id} className="mt-2" /> : null}
      </div>
      <div className="shrink-0">
        {!closed && i.decision_id ? (
          <Button size="sm" variant="primary" onClick={onDone}>
            Mark as done
          </Button>
        ) : null}
      </div>
    </>
  );
}

function PromiseRow({ bid, o }: { bid: string; o: Obligation }) {
  const [quote, setQuote] = useState(false);
  return (
    <>
      <When date={o.due_date} />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium break-words">{o.text}</p>
        <p className="mt-0.5 text-[13px] text-muted-foreground">
          From the contract <Go to={hubPath(bid, o.contract_id)}>{o.contract_title || "Open the contract"}</Go>
        </p>
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
          <Badge tone="accent">{promiseKind(o.kind)}</Badge>
          {o.evidence && o.evidence !== o.text ? (
            <button
              type="button"
              className="text-[13px] font-medium text-link underline-offset-4 hover:underline"
              aria-expanded={quote}
              onClick={() => setQuote((q) => !q)}
            >
              {quote ? "Hide the contract's words" : "Show the contract's words"}
            </button>
          ) : null}
        </div>
        {quote ? (
          <blockquote className="mt-2 border-s-2 border-border ps-3 text-[13px] text-foreground/80">
            {o.evidence}
          </blockquote>
        ) : null}
      </div>
    </>
  );
}

/* ------------------------------------------------------------------ mark one done */

function MarkDone({ bid, item, onClose }: { bid: string; item: CalendarItem | undefined; onClose: () => void }) {
  const [reference, setReference] = useState("");
  const [expiry, setExpiry] = useState("");
  const licence = !!item?.rule_key.startsWith("licence:");
  const done = useDone(bid, "Marked as done", () => {
    setReference("");
    setExpiry("");
    onClose();
  });
  const stopped = done.error instanceof ApiError && done.error.code === "needs_professional" ? done.error : null;
  return (
    <FormSheet
      open={!!item}
      onClose={() => {
        done.reset();
        onClose();
      }}
      title="Mark as done"
      subtitle={item?.title}
      submit="Mark as done"
      pending={done.isPending}
      disabled={licence && !!expiry && expiry <= today()}
      onSubmit={() =>
        item?.decision_id &&
        done.mutate({
          id: item.decision_id,
          result: {
            ...(reference.trim() ? { reference: reference.trim() } : {}),
            ...(licence && expiry ? { new_expiry: expiry } : {}),
          },
        })
      }
    >
      <Notice>
        Nothing is filed or paid from here. Do it with {item?.authority || "the office it goes to"} first, then note it
        here so it stops being chased.
      </Notice>
      <Field label="Receipt or reference number" hint="What they gave you as proof. Leave empty if there was none.">
        {(id) => <Input id={id} maxLength={200} value={reference} onChange={(e) => setReference(e.target.value)} />}
      </Field>
      {licence ? (
        <Field
          label="New expiry date"
          hint="The renewed licence's last day. The next reminder is counted from it."
          error={expiry && expiry <= today() ? "The new date must be in the future." : null}
        >
          {(id) => <Input id={id} type="date" value={expiry} onChange={(e) => setExpiry(e.target.value)} />}
        </Field>
      ) : null}
      {stopped ? (
        <Notice tone="warning" className="mb-0">
          {stopped.message} <Go to={`/b/${bid}/help`}>Go to the desk</Go>
        </Notice>
      ) : null}
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ the tab */

export function DeadlinesTab({ bid }: { bid: string }) {
  const calendar = useApi<Calendar>(bpath(bid, "/compliance/calendar"));
  const promises = useApi<{ items: Obligation[] }>(bpath(bid, "/legal/obligations"));
  const rules = useApi<Rules>(bpath(bid, "/compliance/rules"));
  const [shown, setShown] = useParam("show");
  const [open] = useParam("open");
  const filter = (FILTERS.find((f) => f.value === shown) ?? FILTERS[0]).value;
  const [doing, setDoing] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const marked = useRef<HTMLLIElement | null>(null);
  const ready = !!calendar.data;
  useEffect(() => {
    if (ready && open) marked.current?.scrollIntoView?.({ block: "center" });
  }, [ready, open]);

  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      Add your own deadline
    </Button>
  );
  return (
    <>
      <Section
        title="Deadlines"
        subtitle="Filings, payments, renewals and the dates in your contracts. You are reminded as each one comes close."
        action={add}
        flush
      >
        <Loaded query={calendar} rows={4}>
          {(cal) => {
            const rows: Row[] = [
              ...cal.items.map((item) => ({ key: item.id, date: item.due_date, item })),
              ...(promises.data?.items ?? []).map((promise) => ({ key: promise.id, date: promise.due_date, promise })),
            ].sort((a, b) => a.date.localeCompare(b.date));
            // A link to one deadline shows it whatever the filter says.
            const wanted = open && rows.some((r) => r.key === open) ? "all" : filter;
            const list = rows.filter((r) => show(r, wanted));
            return (
              <>
                {cal.starter_rules.length ? (
                  <Notice className="mx-5">{cal.note}</Notice>
                ) : (
                  <Notice className="mx-5">
                    There is no starter calendar for your country yet, so only the deadlines and licences you add
                    yourself are shown.
                  </Notice>
                )}
                {rows.length ? (
                  <div className="px-5 pb-4">
                    <Segmented
                      value={wanted}
                      onChange={(v) => setShown(v === "todo" ? null : v)}
                      options={FILTERS.map((f) => ({ value: f.value, label: f.label }))}
                    />
                  </div>
                ) : null}
                {list.length ? (
                  <ul className="divide-y divide-border border-t border-border">
                    {list.map((r) => (
                      <li
                        key={r.key}
                        ref={r.key === open ? marked : undefined}
                        className={cn(
                          "flex flex-col gap-x-4 gap-y-2 px-5 py-3.5 sm:flex-row sm:items-start",
                          r.key === open && "bg-accent",
                        )}
                      >
                        {r.item ? (
                          <ItemRow bid={bid} i={r.item} onDone={() => setDoing(r.key)} />
                        ) : r.promise ? (
                          <PromiseRow bid={bid} o={r.promise} />
                        ) : null}
                      </li>
                    ))}
                  </ul>
                ) : rows.length ? (
                  <EmptyState
                    title={wanted === "done" ? "Nothing marked done yet" : "Nothing here"}
                    body={
                      wanted === "contracts"
                        ? "Dates are read out of each contract once it is signed, and listed here."
                        : wanted === "done"
                          ? "A deadline moves here once you mark it done."
                          : "Nothing is waiting for you."
                    }
                  />
                ) : (
                  <EmptyState
                    icon={<CalendarCheck className="size-5" aria-hidden />}
                    title="No deadlines yet"
                    body="Add the filings, payments and renewals your business must not miss, and they will turn into reminders."
                    action={add}
                  />
                )}
                <MarkDone bid={bid} item={cal.items.find((i) => i.id === doing)} onClose={() => setDoing(null)} />
              </>
            );
          }}
        </Loaded>
      </Section>
      {rules.data?.own.length ? (
        <Section
          title="Deadlines you added"
          subtitle="Your own rules. Each one puts its dates on the list above by itself."
          flush
        >
          <ul className="divide-y divide-border border-t border-border">
            {rules.data.own.map((r) => (
              <li key={r.id} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-5 py-3">
                <div className="min-w-0">
                  <p className="text-sm font-medium break-words">{r.title}</p>
                  <p className="mt-0.5 text-[13px] text-muted-foreground">
                    {ruleKind(r.kind)}
                    {r.authority ? ` · ${r.authority}` : ""} · {areaWord(r.area)}
                  </p>
                </div>
                <p className="text-[13px] text-foreground/80">{whenWords(r)}</p>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
      <AddRule bid={bid} open={adding} onClose={() => setAdding(false)} />
    </>
  );
}
