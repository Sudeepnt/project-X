/** The Questions tab: what customers asked, soonest reply-by first, and a way to add one by hand. */
import { MessageCircleQuestion } from "lucide-react";
import { useState } from "react";
import { DataTable, FormSheet, Loaded, Section, useParam } from "@/components/kit";
import { Badge, Button, EmptyState, Field, Input, Segmented, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { bpath, gpath, useAction, useApi, useList } from "@/lib/queries";
import { listQuery, refresh } from "./data";
import { workRecord } from "./links";
import type { Ticket } from "./types";
import { channelWord, kindWord, PriorityBadge, TicketBadge, useGo } from "./words";

const SHOW = {
  open: { label: "To answer", query: "?status=open" },
  waiting: { label: "Waiting", query: "?status=waiting" },
  solved: { label: "Solved", query: "?status=solved" },
  all: { label: "All", query: "?status=open,waiting,solved" },
} as const;
type Show = keyof typeof SHOW;

/** Past its reply-by time with nothing sent yet. */
export const isLate = (t: Ticket): boolean =>
  t.status === "open" && !t.first_response_at && !!t.sla_due_at && new Date(t.sla_due_at).getTime() < Date.now();

export function QuestionsTab({ bid }: { bid: string }) {
  const [param, setParam] = useParam("show");
  const show: Show = param && param in SHOW ? (param as Show) : "open";
  const tickets = useList<Ticket>(bpath(bid, `/ops/tickets${SHOW[show].query}`));
  const [adding, setAdding] = useState(false);
  const go = useGo();
  return (
    <>
      <Section
        title="Questions from customers"
        subtitle="They arrive from your support email, or you add one. Each is sorted by itself; if a help article answers it, a reply is drafted for your yes."
        flush
        action={
          <Button variant="primary" onClick={() => setAdding(true)}>
            New question
          </Button>
        }
      >
        <div className="px-5 pb-3">
          <Segmented
            value={show}
            onChange={(v) => setParam(v === "open" ? null : v)}
            options={(Object.keys(SHOW) as Show[]).map((k) => ({ value: k, label: SHOW[k].label }))}
          />
        </div>
        <Loaded query={listQuery(tickets)}>
          {(rows) => (
            <DataTable
              label="Questions from customers"
              rows={rows}
              rowKey={(t) => t.id}
              onRowClick={(t) => go(workRecord(bid, t.id))}
              hasMore={tickets.hasMore}
              onMore={tickets.more}
              loadingMore={tickets.loadingMore}
              empty={
                show === "open" || show === "all" ? (
                  <EmptyState
                    icon={<MessageCircleQuestion className="size-6" />}
                    title={show === "open" ? "Nothing to answer" : "No questions yet"}
                    body="Questions arrive from your support email. You can also add one yourself, for a call or a chat."
                    action={
                      <Button variant="primary" onClick={() => setAdding(true)}>
                        New question
                      </Button>
                    }
                  />
                ) : (
                  <EmptyState
                    title={show === "waiting" ? "Nothing is waiting for a customer" : "Nothing solved yet"}
                    body={
                      show === "waiting"
                        ? "A question moves here once your answer has gone out."
                        : "A question moves here when you mark it solved."
                    }
                  />
                )
              }
              columns={[
                {
                  header: "Question",
                  cell: (t) => (
                    <span className="block min-w-0 max-w-xl">
                      <span className="block font-medium">{t.subject}</span>
                      <span className="block truncate text-[13px] text-muted-foreground">
                        {t.customer_name ?? "No customer attached"}
                      </span>
                    </span>
                  ),
                },
                { header: "About", cell: (t) => kindWord(t.kind) },
                {
                  header: "Priority",
                  cell: (t) => (
                    <span className="inline-flex flex-wrap gap-1">
                      <PriorityBadge value={t.priority} />
                      {t.sentiment === "negative" ? <Badge tone="warning">Unhappy</Badge> : null}
                    </span>
                  ),
                },
                {
                  header: "Reply by",
                  className: "whitespace-nowrap",
                  cell: (t) =>
                    t.status !== "open" ? (
                      <TicketBadge value={t.status} />
                    ) : isLate(t) ? (
                      <span className="text-destructive">Late: was {formatDateTime(t.sla_due_at)}</span>
                    ) : (
                      formatDateTime(t.sla_due_at)
                    ),
                },
                { header: "Came in by", wide: true, cell: (t) => channelWord(t.channel) },
              ]}
            />
          )}
        </Loaded>
      </Section>
      {adding ? <NewQuestion bid={bid} onClose={() => setAdding(false)} /> : null}
    </>
  );
}

interface Contact {
  id: string;
  name: string | null;
  company: string | null;
  email: string | null;
}

/** Find a customer by typing part of their name. */
function CustomerPicker({
  bid,
  id,
  value,
  onChange,
}: {
  bid: string;
  id: string;
  value: Contact | null;
  onChange: (c: Contact | null) => void;
}) {
  const [q, setQ] = useState("");
  const term = q.trim();
  const found = useApi<{ items: Contact[] }>(
    term.length >= 2 ? gpath(bid, `/contacts?q=${encodeURIComponent(term)}&limit=6`) : null,
  );
  const label = (c: Contact) => c.name ?? c.company ?? c.email ?? "No name";
  if (value) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-lg bg-muted px-3 py-2 text-sm">
        <span className="min-w-0 truncate">
          <span className="font-medium">{label(value)}</span>
          {value.email && value.name ? <span className="text-muted-foreground"> {value.email}</span> : null}
        </span>
        <Button size="sm" variant="ghost" onClick={() => onChange(null)}>
          Change
        </Button>
      </div>
    );
  }
  return (
    <div>
      <Input
        id={id}
        value={q}
        placeholder="Type a name or an email"
        autoComplete="off"
        onChange={(e) => setQ(e.target.value)}
      />
      {term.length >= 2 ? (
        <ul className="mt-1.5 overflow-hidden rounded-lg ring-1 ring-border" aria-label="People found">
          {(found.data?.items ?? []).map((c) => (
            <li key={c.id}>
              <button
                type="button"
                className="block w-full px-3 py-2 text-start text-sm hover:bg-muted focus-visible:bg-muted focus-visible:outline-none"
                onClick={() => {
                  onChange(c);
                  setQ("");
                }}
              >
                <span className="font-medium">{label(c)}</span>
                {c.email && c.name ? <span className="text-muted-foreground"> {c.email}</span> : null}
              </button>
            </li>
          ))}
          {found.data && !found.data.items.length ? (
            <li className="px-3 py-2 text-[13px] text-muted-foreground">Nobody found with that name.</li>
          ) : null}
          {!found.data && !found.error ? (
            <li className="px-3 py-2 text-[13px] text-muted-foreground">Looking…</li>
          ) : null}
        </ul>
      ) : null}
    </div>
  );
}

function NewQuestion({ bid, onClose }: { bid: string; onClose: () => void }) {
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [customer, setCustomer] = useState<Contact | null>(null);
  const [channel, setChannel] = useState("phone");
  const go = useGo();
  const save = useAction(
    () =>
      api.post<Ticket>(bpath(bid, "/ops/tickets"), {
        subject: subject.trim(),
        body: body.trim(),
        contact_id: customer?.id ?? null,
        channel,
      }),
    {
      invalidate: refresh(bid, "/ops/tickets"),
      success: "Question added. It is being sorted now.",
      onSuccess: (t) => go(workRecord(bid, t.id)),
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="New question"
      subtitle="For something a customer asked on a call, in a chat or in person."
      submit="Add question"
      pending={save.isPending}
      disabled={!subject.trim() || !body.trim()}
      onSubmit={() => save.mutate()}
    >
      <Field label="In a few words">
        {(id) => (
          <Input id={id} value={subject} maxLength={300} onChange={(e) => setSubject(e.target.value)} required />
        )}
      </Field>
      <Field label="What they asked" hint="Their own words work best: the question is sorted from them.">
        {(id) => <Textarea id={id} value={body} maxLength={20000} onChange={(e) => setBody(e.target.value)} required />}
      </Field>
      <Field label="Customer" hint="Optional. With a customer, an approved answer is emailed to them.">
        {(id) => <CustomerPicker bid={bid} id={id} value={customer} onChange={setCustomer} />}
      </Field>
      <Field label="How it came in">
        {(id) => (
          <Select id={id} value={channel} onChange={(e) => setChannel(e.target.value)}>
            {["phone", "chat", "email"].map((c) => (
              <option key={c} value={c}>
                {channelWord(c)}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </FormSheet>
  );
}
