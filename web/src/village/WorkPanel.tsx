/** One piece of work in an employee's hands: what it is, how it's done, and the ways to finish it. */
import { type FormEvent, useState } from "react";
import { Composer, Conversation } from "@/components/chat";
import { CardBody, type CardFacts } from "@/components/decision";
import { Badge, Button, Field, Input, Select, Skeleton, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime, sentence } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import { Heading, Panel } from "./panel";
import { dueIn } from "./words";

interface Packet {
  item: { id: string; title: string; details: string; kind: string; pack: string | null };
  business: { id: string; name: string | null };
  /** It came by the client's standing choice ("always send"), not one by one. */
  always: boolean;
  decision:
    | (CardFacts & {
        id: string;
        kind: string;
        status: string;
        title: string;
        options: { key: string; label: string }[] | null;
        yes?: string | null;
        wanted_by: string | null;
      })
    | null;
  how_its_done: { steps?: string[] } | null;
  /** A customer's question: the conversation, and what the business has written down about it. */
  ticket: {
    number: number | null;
    subject: string;
    status: string;
    priority: string;
    sentiment: string;
    due_at: string | null;
    customer: string;
    can_email: boolean;
    sign_off: string;
    article: { title: string; body: string } | null;
    messages: { id: string; direction: string; author: string; body: string; at: string | null }[];
  } | null;
}
type Ticket = NonNullable<Packet["ticket"]>;

const REASONS = [
  ["wrong_facts", "Something in it is wrong"],
  ["off_brand", "It doesn't sound like them"],
  ["too_salesy", "Too pushy"],
  ["bad_timing", "Not now"],
  ["not_needed", "It isn't needed"],
  ["too_expensive", "It costs too much"],
  ["other", "Something else"],
];

export const DESK = "/api/v1/village/desk";
const minutesTo = (iso: string) => Math.round((new Date(iso).getTime() - Date.now()) / 60_000);

export function WorkPanel({ business, item, onClose }: { business: string; item: string; onClose: () => void }) {
  const path = `/api/v1/bench/items/${business}/${item}`;
  const { data, error } = useApi<Packet>(path);
  const [mode, setMode] = useState<"done" | "return" | "reject" | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({}); // fields of the card, by name
  const [posts, setPosts] = useState<Record<string, string>>({}); // the words of a post, by place
  const [reply, setReply] = useState<string | null>(null);
  const [answer, setAnswer] = useState("");
  const [note, setNote] = useState("");
  const [learned, setLearned] = useState("");
  const [reason, setReason] = useState("other");
  const [option, setOption] = useState("");
  const finish = useAction((v: { how: string; body: object }) => api.post(`${path}/${v.how}`, v.body), {
    invalidate: [DESK],
    success: mode === "return" ? "Handed back. They've been told." : "Done. Thank you.",
    onSuccess: onClose,
  });
  if (!data)
    return (
      <Panel side="right" title="Work" onClose={onClose}>
        {error ? <p className="text-sm text-muted-foreground">{error.message}</p> : <Skeleton className="h-40" />}
      </Panel>
    );
  const d = data.decision;
  const decides = d?.status === "pending" && d.kind !== "manual_task";
  const answering = typeof d?.preview?.incoming === "string";
  const words = Object.entries(d?.payload ?? {}).filter(
    ([k, v]) =>
      typeof v === "string" &&
      v.length > 0 &&
      !/^[0-9a-f-]{36}$/.test(v) &&
      !/(_id|_at|_type|_key|_hash)$/.test(k) &&
      !(answering && k === "text"), // the reply has its own box
  );
  const patch: Record<string, unknown> = {
    ...edits,
    ...(reply != null ? { text: reply } : {}),
    ...(Object.keys(posts).length
      ? { edits: Object.fromEntries(Object.entries(posts).map(([k, text]) => [k, { text }])) }
      : {}),
  };
  const changed = Object.keys(patch).length > 0;
  const t = data.ticket;
  const writes = !!t && !d && data.item.kind === "answer"; // nothing drafted: they write the answer
  const drafted = !!t && decides && typeof d?.payload.text === "string"; // drafted by the AI: they check it
  const due = t?.due_at ?? (d?.status === "pending" ? (d.wanted_by ?? d.expires_at) : null);
  const send = (how: string, body: object) => finish.mutate({ how, body });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (mode === "done") send("done", { note, learned });
    else if (mode === "return") send("return", { reason: note });
    else if (mode === "reject") send("reject", { reason_code: reason, note: note || null });
  };
  return (
    <Panel
      side="right"
      title={data.item.title}
      subtitle={`For ${data.business.name}`}
      onClose={onClose}
      footer={
        mode ? (
          <form onSubmit={submit} className="space-y-3">
            {mode === "reject" ? (
              <Field label="Why not?">
                {(id) => (
                  <Select id={id} value={reason} onChange={(e) => setReason(e.target.value)}>
                    {REASONS.map(([k, l]) => (
                      <option key={k} value={k}>
                        {l}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            ) : null}
            <Field
              label={
                mode === "done"
                  ? "What you did"
                  : mode === "return"
                    ? "What you need from them"
                    : "A note for the record"
              }
            >
              {(id) => (
                <Textarea
                  id={id}
                  className="min-h-16"
                  required={mode !== "reject"}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
              )}
            </Field>
            {mode === "done" && data.item.pack ? (
              <Field
                label="What to write down so nobody does this by hand again"
                hint="Optional. The specialist for this work reads it."
              >
                {(id) => <Input id={id} value={learned} onChange={(e) => setLearned(e.target.value)} />}
              </Field>
            ) : null}
            <div className="flex gap-2">
              <Button type="submit" variant="primary" loading={finish.isPending}>
                {mode === "done" ? "Mark as done" : mode === "return" ? "Hand it back" : "Reject it"}
              </Button>
              <Button variant="ghost" onClick={() => setMode(null)}>
                Back
              </Button>
            </div>
          </form>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            {writes ? (
              <>
                <Button
                  variant="primary"
                  disabled={!answer.trim() || !t.can_email}
                  loading={finish.isPending}
                  onClick={() => send("answer", { text: answer.trim(), solved: false })}
                >
                  Send answer
                </Button>
                <Button
                  disabled={!answer.trim() || !t.can_email || finish.isPending}
                  onClick={() => send("answer", { text: answer.trim(), solved: true })}
                >
                  Send and solve
                </Button>
              </>
            ) : decides ? (
              <>
                <Button
                  variant="primary"
                  loading={finish.isPending}
                  disabled={!!d?.options?.length && !option}
                  onClick={() => send("approve", { payload_patch: changed ? patch : null, option: option || null })}
                >
                  {changed ? "Approve with my edits" : (d?.yes ?? "Approve")}
                </Button>
                <Button onClick={() => setMode("reject")}>Reject</Button>
              </>
            ) : (
              <Button variant="primary" onClick={() => setMode("done")}>
                I've done it
              </Button>
            )}
            <Button variant="ghost" onClick={() => setMode("return")}>
              Hand back
            </Button>
          </div>
        )
      }
    >
      {data.item.details && data.item.details !== d?.summary ? (
        <p className="text-sm whitespace-pre-wrap text-foreground/80">{data.item.details}</p>
      ) : null}
      {d || t ? (
        <>
          <div className="mb-4 flex flex-wrap gap-1.5">
            {due ? (
              <Badge tone={minutesTo(due) <= 60 ? "critical" : "warning"}>
                {minutesTo(due) > 0 ? `Wanted ${dueIn(minutesTo(due))}` : "Its time has passed"}
              </Badge>
            ) : null}
            {t?.sentiment === "negative" ? <Badge tone="warning">Unhappy</Badge> : null}
            <Badge>{data.always ? "They always send us this kind" : "They sent this one"}</Badge>
          </div>
          {due ? <p className="mb-4 text-[13px] text-muted-foreground">{formatDateTime(due)}, your time.</p> : null}
        </>
      ) : null}
      {t ? <Talk t={t} business={data.business.name ?? "The business"} /> : null}
      {writes ? <Write t={t} value={answer} onChange={setAnswer} /> : null}
      {drafted ? (
        <>
          <Heading>The answer that is ready</Heading>
          <Write
            t={t}
            value={edits.text ?? String(d?.payload.text)}
            onChange={(text) => setEdits({ ...edits, text })}
            hint="Drafted by their AI. Change what isn't right."
          />
        </>
      ) : d ? (
        <>
          {d.title !== data.item.title ? <Heading>{d.title}</Heading> : null}
          <div className="space-y-5">
            <CardBody
              d={d}
              editable={decides}
              edits={posts}
              setEdits={setPosts}
              reply={reply}
              setReply={setReply}
              forUs
            />
          </div>
          {decides && d.options?.length ? (
            <Field label="Choose one" className="mt-3">
              {(id) => (
                <Select id={id} value={option} onChange={(e) => setOption(e.target.value)}>
                  <option value="">Choose</option>
                  {d.options?.map((o) => (
                    <option key={o.key} value={o.key}>
                      {o.label}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ) : null}
          {decides && words.length ? (
            <div className="mt-5 space-y-3">
              <h3 className="text-[13px] font-semibold">Change the words here</h3>
              {words.map(([k, v]) => (
                <Field key={k} label={sentence(k)}>
                  {(id) => (
                    <Textarea
                      id={id}
                      className="min-h-12 text-sm"
                      value={edits[k] ?? (v as string)}
                      onChange={(e) => setEdits({ ...edits, [k]: e.target.value })}
                    />
                  )}
                </Field>
              ))}
            </div>
          ) : null}
        </>
      ) : null}
      {data.how_its_done?.steps?.length ? (
        <>
          <Heading>How it's done</Heading>
          <ol className="list-decimal space-y-1 pl-4 text-[13px] text-foreground/80">
            {data.how_its_done.steps.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
        </>
      ) : null}
    </Panel>
  );
}

/** What was said so far. The operator sees this one question, and the customer's first name. */
function Talk({ t, business }: { t: Ticket; business: string }) {
  return (
    <div className="mb-5">
      <Conversation
        label="Conversation with the customer"
        said={t.messages.map((m) => ({
          id: m.id,
          side: m.direction === "in" ? "them" : "us",
          who:
            m.direction === "in"
              ? t.customer || "The customer"
              : m.author === "projectx"
                ? "One of us"
                : m.author === "ai"
                  ? `${business}, their AI`
                  : business,
          body: m.body,
          at: m.at,
        }))}
      />
    </div>
  );
}

function Write({
  t,
  value,
  onChange,
  hint,
}: {
  t: Ticket;
  value: string;
  onChange: (v: string) => void;
  hint?: string;
}) {
  if (!t.can_email)
    return (
      <p className="rounded-xl bg-warning/12 p-3.5 text-sm">
        There is no email address for this customer, so an answer can't reach them. Hand it back and say so.
      </p>
    );
  return (
    <div className="space-y-4">
      {hint ? <p className="-mt-1 text-[13px] text-foreground/80">{hint}</p> : null}
      <Composer
        label="Your answer, in the business's name"
        placeholder={`Write to ${t.customer || "the customer"}, in the business's name…`}
        rows={5}
        value={value}
        onChange={onChange}
        onSend={() => {}}
      >
        <span className="px-1 text-xs whitespace-pre-wrap text-muted-foreground">
          {t.sign_off ? `Ends with: ${t.sign_off}` : "They don't see your name."}
        </span>
      </Composer>
      {t.article ? (
        <details className="rounded-xl p-3.5 ring-1 ring-border">
          <summary className="cursor-pointer text-[13px] font-medium">
            What they wrote down about this: {t.article.title}
          </summary>
          <p className="mt-2 text-[13px] leading-relaxed break-words whitespace-pre-wrap text-foreground/80">
            {t.article.body}
          </p>
        </details>
      ) : null}
    </div>
  );
}
