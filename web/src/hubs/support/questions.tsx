/** The Questions tab: what waits for an answer, soonest promise first, and a way to add one by hand. */
import { MessageCircleQuestion, Search } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { DataTable, FormSheet, LoadedList, Section, useParam } from "@/components/kit";
import { TEAM } from "@/components/review";
import { Badge, Button, EmptyState, Field, Input, Segmented, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { bpath, gpath, useAction, useApi, useList, useMe } from "@/lib/queries";
import { ownRecord } from "./links";
import type { Listed, Member, Question } from "./types";
import { useMay, WhoAnswers } from "./who";
import { afterAnswer, channelWord, isLate, KINDS, kindWord, PriorityBadge, promise, StatusWord, useGo } from "./words";

const SHOW = {
  open: { label: "To answer", status: "open" },
  waiting: { label: "Waiting", status: "waiting" },
  solved: { label: "Solved", status: "solved" },
  all: { label: "All", status: "open,waiting,solved" },
} as const;
type Show = keyof typeof SHOW;

/** The people of this business, for a name beside a question. Not everyone may read the list. */
export const useMembers = (bid: string) => useApi<Member[]>(bpath(bid, "/members")).data ?? [];

export function QuestionsTab({ bid }: { bid: string }) {
  const [param, setShow] = useParam("show");
  const [who, setWho] = useParam("who");
  const [kind, setKind] = useParam("kind");
  const [typed, setTyped] = useState("");
  const q = useDeferredValue(typed.trim());
  const show: Show = param && param in SHOW ? (param as Show) : "open";
  const query = new URLSearchParams({ status: q ? SHOW.all.status : SHOW[show].status });
  if (q) query.set("q", q);
  if (who) query.set("who", who);
  if (kind) query.set("kind", kind);
  const path = bpath(bid, `/ops/tickets?${query}`);
  const list = useList<Question>(path, "items", { refetchInterval: 30_000 });
  const counts = useApi<Listed>(bpath(bid, "/ops/tickets?status=open&limit=1"), { refetchInterval: 30_000 }).data
    ?.counts;
  const members = useMembers(bid);
  const me = useMe().data?.user?.id;
  const [adding, setAdding] = useState(false);
  const go = useGo();
  const may = useMay(bid, "editor");
  const narrowed = !!(q || who || kind);
  const holder = (t: Question) =>
    t.with_projectx
      ? TEAM
      : t.assignee_id
        ? t.assignee_id === me
          ? "You"
          : (members.find((m) => m.user_id === t.assignee_id)?.name ?? "Someone on your team")
        : "Anyone";
  return (
    <>
      <Section
        title="Questions from customers"
        subtitle="From your email, your website, your help page, or added by you."
        flush
        action={
          <Button variant="primary" onClick={() => setAdding(true)}>
            New question
          </Button>
        }
      >
        <div className="flex flex-wrap items-center gap-3 px-4 pb-3 sm:px-5">
          <div className="max-w-full overflow-x-auto">
            <Segmented
              value={show}
              onChange={(v) => setShow(v === "open" ? null : v)}
              options={(Object.keys(SHOW) as Show[]).map((k) => {
                const n = k === "open" ? counts?.open : k === "waiting" ? counts?.waiting : 0;
                return { value: k, label: n ? `${SHOW[k].label} · ${n}` : SHOW[k].label };
              })}
            />
          </div>
          <div className="relative w-full sm:ms-auto sm:w-56">
            <Search
              aria-hidden
              className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
            />
            <Input
              type="search"
              className="ps-9"
              aria-label="Search questions"
              placeholder="Words or a name"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
            />
          </div>
          <Select
            aria-label="Who has it"
            className="w-[calc(50%-6px)] sm:w-40"
            value={who ?? ""}
            onChange={(e) => setWho(e.target.value)}
          >
            <option value="">Whoever has it</option>
            <option value="me">Mine</option>
            <option value="nobody">Nobody yet</option>
            <option value="projectx">{TEAM}</option>
          </Select>
          <Select
            aria-label="What it is about"
            className="w-[calc(50%-6px)] sm:w-36"
            value={kind ?? ""}
            onChange={(e) => setKind(e.target.value)}
          >
            <option value="">Everything</option>
            {Object.entries(KINDS).map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </Select>
        </div>
        <LoadedList list={list}>
          {(rows) => (
            <DataTable
              label="Questions from customers"
              rows={rows}
              rowKey={(t) => t.id}
              onRowClick={(t) => go(ownRecord(bid, t.id))}
              under={(t) =>
                may && t.status === "open" && !t.with_projectx ? (
                  <WhoAnswers bid={bid} t={t} onAnswer={() => go(ownRecord(bid, t.id))} />
                ) : null
              }
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={narrowed ? <Nothing q={q} /> : <Empty show={show} onAdd={() => setAdding(true)} />}
              columns={[
                {
                  header: "Question",
                  cell: (t) => (
                    <span className="block min-w-0 max-w-xl">
                      <span className="block font-medium">{t.subject}</span>
                      <span className="block truncate text-[13px] text-muted-foreground">
                        {t.number ? `${t.number} · ` : ""}
                        {t.customer_name ?? "Nobody attached"}
                      </span>
                    </span>
                  ),
                },
                {
                  header: "About",
                  cell: (t) => (
                    <span className="inline-flex flex-wrap items-center gap-1.5">
                      {kindWord(t.kind)}
                      {t.priority === "urgent" || t.priority === "high" ? <PriorityBadge value={t.priority} /> : null}
                      {t.sentiment === "negative" ? <Badge tone="warning">Unhappy</Badge> : null}
                    </span>
                  ),
                },
                { header: "Who has it", wide: true, cell: holder },
                {
                  header: show === "open" && !q ? "Answer by" : "Now",
                  className: "whitespace-nowrap",
                  cell: (t) =>
                    t.status === "open" && t.sla_due_at ? (
                      <span className={isLate(t) ? "font-medium text-destructive" : undefined}>
                        {promise(t.sla_due_at)}
                      </span>
                    ) : (
                      <StatusWord value={t.status} />
                    ),
                },
                {
                  header: "Last word",
                  wide: true,
                  align: "right",
                  className: "whitespace-nowrap",
                  cell: (t) => timeAgo(t.last_message_at ?? t.created_at),
                },
              ]}
            />
          )}
        </LoadedList>
      </Section>
      {adding ? <NewQuestion bid={bid} onClose={() => setAdding(false)} /> : null}
    </>
  );
}

const Nothing = ({ q }: { q: string }) => (
  <EmptyState title="Nothing matches" body={q ? "Try a name, or one word from the question." : "Try another choice."} />
);

function Empty({ show, onAdd }: { show: Show; onAdd: () => void }) {
  if (show === "waiting")
    return (
      <EmptyState
        title="Nothing is waiting for a customer"
        body="A question moves here once your answer has gone out. When they write back, it comes back to you."
      />
    );
  if (show === "solved")
    return <EmptyState title="Nothing solved yet" body="A question moves here when you mark it solved." />;
  return (
    <EmptyState
      icon={<MessageCircleQuestion className="size-6" />}
      title={show === "open" ? "Nothing to answer" : "No questions yet"}
      body="Questions arrive by themselves from your email, your website and your help page. You can also add one, for a call or a chat."
      action={
        <Button variant="primary" onClick={onAdd}>
          New question
        </Button>
      }
    />
  );
}

export interface Contact {
  id: string;
  name: string | null;
  company: string | null;
  email: string | null;
}

/** Find a customer by typing part of their name. */
export function CustomerPicker({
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
  const [known, setKnown] = useState(true);
  const [customer, setCustomer] = useState<Contact | null>(null);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [channel, setChannel] = useState("phone");
  const go = useGo();
  const save = useAction(
    () =>
      api.post<Question>(bpath(bid, "/ops/tickets"), {
        subject: subject.trim(),
        body: body.trim(),
        channel,
        ...(known ? { contact_id: customer?.id ?? null } : { name: name.trim() || null, email: email.trim() || null }),
      }),
    {
      invalidate: afterAnswer(bid),
      success: "Question added. It is being sorted now.",
      onSuccess: (t) => go(ownRecord(bid, t.id)),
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
      <div className="space-y-3">
        <Segmented
          value={known ? "known" : "new"}
          onChange={(v) => setKnown(v === "known")}
          options={[
            { value: "known", label: "Someone you know" },
            { value: "new", label: "Someone new" },
          ]}
        />
        {known ? (
          <Field label="Who asked" hint="Optional. With an email address, your answer is sent to them.">
            {(id) => <CustomerPicker bid={bid} id={id} value={customer} onChange={setCustomer} />}
          </Field>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Name">
              {(id) => <Input id={id} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />}
            </Field>
            <Field label="Email">
              {(id) => (
                <Input id={id} type="email" value={email} maxLength={320} onChange={(e) => setEmail(e.target.value)} />
              )}
            </Field>
          </div>
        )}
      </div>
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
