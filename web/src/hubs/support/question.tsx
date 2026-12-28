/** One question from a customer: the whole conversation, a box to answer in, and who it is about. */
import { BookOpen, Check, Copy, MoreHorizontal, RotateCcw, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Composer, Conversation, Rating, type Said } from "@/components/chat";
import { Facts, Loaded, Section } from "@/components/kit";
import { Badge, Button, PageHeader, Segmented, Select } from "@/components/ui";
import { Avatar } from "@/components/ui/marks";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { api } from "@/lib/api";
import { formatDate, formatDateTime, formatMoney } from "@/lib/format";
import { bpath, useAction, useApi, useCurrency, useMe } from "@/lib/queries";
import { stageLabel } from "@/lib/stages";
import { ArticleSheet } from "./articles";
import { contactPath, ownRecord, productItemPath } from "./links";
import { type Contact, CustomerPicker, useMembers } from "./questions";
import type { FullQuestion, Message } from "./types";
import { type Way, WhoAnswers, WithOurPeople } from "./who";
import {
  afterAnswer,
  Back,
  channelWord,
  Go,
  isLate,
  KINDS,
  Note,
  PRIORITIES,
  PriorityBadge,
  promise,
  StatusWord,
  whose,
} from "./words";

const young = (iso: string | null | undefined, seconds: number) =>
  !!iso && Date.now() - new Date(iso).getTime() < seconds * 1000;
/** Something is about to change by itself: it is still being sorted, or an answer is on its way out. */
const sorting = (t: FullQuestion) => t.status === "open" && !t.summary && young(t.created_at, 30);
const moving = (t: FullQuestion) => sorting(t) || t.messages.some((m) => m.state === "sending" && young(m.at, 60));

export function QuestionPage({ bid, id }: { bid: string; id: string }) {
  const [quick, setQuick] = useState(true);
  const ticket = useApi<FullQuestion>(bpath(bid, `/ops/tickets/${id}`), { refetchInterval: quick ? 2500 : 20_000 });
  const busy = !ticket.data || moving(ticket.data);
  useEffect(() => setQuick(busy), [busy]);
  return (
    <div>
      <Back bid={bid} tab="questions">
        Questions
      </Back>
      <Loaded query={ticket}>{(t) => <QuestionView bid={bid} t={t} />}</Loaded>
    </div>
  );
}

/** The one-line summary, unless it only repeats the title. */
const inShort = (t: FullQuestion) =>
  t.summary && t.summary.toLowerCase() !== t.subject.toLowerCase() ? t.summary : undefined;

const stateWord = (m: Message): string | null =>
  m.direction !== "out"
    ? null
    : m.state === "sending"
      ? "On its way"
      : m.state === "failed"
        ? "Not sent"
        : m.decision_id || m.author === "ai"
          ? null
          : "Told them yourself";

function QuestionView({ bid, t }: { bid: string; t: FullQuestion }) {
  const again = { invalidate: afterAnswer(bid) };
  const path = bpath(bid, `/ops/tickets/${t.id}`);
  const me = useMe().data?.user?.id;
  const [article, setArticle] = useState(false);
  const solve = useAction(() => api.post(`${path}/solve`), { ...again, success: "Marked solved" });
  const reopen = useAction(() => api.post(`${path}/reopen`), { ...again, success: "Open again" });
  const rate = useAction((score: number) => api.post(`${path}/csat`, { score }), { ...again, success: "Saved" });
  const solved = t.status === "solved";
  const answered = t.messages.filter((m) => m.direction === "out").at(-1);
  const customer = t.customer?.name ?? t.customer_name;
  const said: Said[] = t.messages.map((m) => ({
    id: m.id,
    side: m.direction === "in" ? "them" : m.direction === "note" ? "note" : "us",
    who: whose(m, me, customer),
    body: m.body,
    at: m.at,
    more: stateWord(m),
  }));
  const copy = async () => {
    await navigator.clipboard.writeText(t.customer_link ?? "");
    toast.success("Copied. Whoever has this link can read the conversation and write back.");
  };
  return (
    <>
      <PageHeader
        title={t.subject}
        subtitle={
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
            {t.number ? <span className="tabular">Number {t.number}</span> : null}
            <StatusWord value={t.status} />
            {t.priority === "normal" ? null : <PriorityBadge value={t.priority} />}
            {t.sentiment === "negative" ? <Badge tone="warning">Unhappy</Badge> : null}
            {t.status === "open" && t.sla_due_at ? (
              <Badge tone={isLate(t) ? "critical" : "neutral"}>
                {isLate(t) ? `Answer is ${promise(t.sla_due_at)}` : `Answer ${promise(t.sla_due_at).toLowerCase()}`}
              </Badge>
            ) : null}
          </span>
        }
        actions={
          <>
            {solved ? (
              <Button
                icon={<RotateCcw className="size-4" />}
                loading={reopen.isPending}
                onClick={() => reopen.mutate()}
              >
                Open again
              </Button>
            ) : (
              <Button icon={<Check className="size-4" />} loading={solve.isPending} onClick={() => solve.mutate()}>
                Mark solved
              </Button>
            )}
            {answered || t.customer_link ? (
              <Menu>
                <MenuTrigger
                  className="flex size-9 shrink-0 items-center justify-center rounded-lg ring-1 ring-border hover:bg-muted aria-expanded:bg-muted"
                  aria-label="More"
                >
                  <MoreHorizontal className="size-4" />
                </MenuTrigger>
                <MenuContent align="end">
                  {answered ? (
                    <MenuItem onClick={() => setArticle(true)}>
                      <BookOpen /> Save the answer as a help article
                    </MenuItem>
                  ) : null}
                  {t.customer_link ? (
                    <MenuItem onClick={copy}>
                      <Copy /> Copy the customer's link
                    </MenuItem>
                  ) : null}
                </MenuContent>
              </Menu>
            ) : null}
          </>
        }
      />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0">
          <Section
            title="Conversation"
            subtitle={sorting(t) ? "Sorting it: what it is about and how urgent it is." : inShort(t)}
          >
            <Conversation said={said} label="Conversation with the customer" />
            {t.messages.some((m) => m.state === "failed") ? (
              <Note className="mt-4">An answer didn't go out. Check their address, then send it again.</Note>
            ) : null}
            {t.returned ? (
              <div className="mt-5 rounded-xl bg-warning/12 p-4 text-sm">
                <p className="font-medium">Our people gave this back to you</p>
                <p className="mt-0.5 break-words whitespace-pre-wrap">{t.returned}</p>
              </div>
            ) : null}
            <div className="mt-6 border-t border-border pt-5">
              {solved ? (
                <>
                  <p className="mb-2.5 text-sm font-medium">How happy were they?</p>
                  <Rating
                    label="How happy the customer was, from 1 to 5"
                    value={t.csat}
                    pending={rate.isPending}
                    onRate={(n) => rate.mutate(n)}
                  />
                  <p className="mt-2 text-[13px] text-muted-foreground">
                    From 1, not at all, to 5, very happy. They can say it themselves on their own page.
                  </p>
                </>
              ) : t.with_us ? (
                <WithOurPeople bid={bid} t={t} />
              ) : (
                <Answer bid={bid} t={t} />
              )}
            </div>
          </Section>
        </div>
        <Side bid={bid} t={t} />
      </div>
      {article && answered ? (
        <ArticleSheet bid={bid} title={t.subject} words={answered.body} onClose={() => setArticle(false)} />
      ) : null}
    </>
  );
}

/** Who answers, and the box to do it in: an answer, or a note only the business sees. */
function Answer({ bid, t }: { bid: string; t: FullQuestion }) {
  const path = bpath(bid, `/ops/tickets/${t.id}`);
  const [way, setWay] = useState<Way>("me");
  const [mode, setMode] = useState<"answer" | "note">("answer");
  const [text, setText] = useState(t.reply_draft ?? "");
  const [note, setNote] = useState("");
  const [told, setTold] = useState(false);
  const canEmail = !!t.customer?.email;
  const byHand = told || !canEmail;
  // A draft that arrives while the page is open fills the box, unless something is written in it already.
  const last = useRef(t.reply_draft ?? "");
  useEffect(() => {
    const draft = t.reply_draft ?? "";
    setText((now) => (now === last.current ? draft : now));
    last.current = draft;
  }, [t.reply_draft]);
  const again = { invalidate: afterAnswer(bid) };
  const answer = useAction(
    (solved: boolean) => api.post(`${path}/reply`, { text: text.trim(), solved, by_hand: byHand }),
    {
      ...again,
      success: byHand ? "Written down" : "Your answer is on its way",
      onSuccess: () => {
        last.current = "";
        setText("");
        setTold(false);
      },
    },
  );
  const keep = useAction(() => api.post(`${path}/note`, { text: note.trim() }), {
    ...again,
    success: "Note kept",
    onSuccess: () => setNote(""),
  });
  const draft = useAction(() => api.post<{ text: string }>(`${path}/draft`), {
    ...again,
    onSuccess: (r) => setText(r.text),
  });
  const send = (solved = false) => text.trim() && !answer.isPending && answer.mutate(solved);
  const drafted = !!t.reply_draft && text.trim() === t.reply_draft.trim();
  return (
    <div className="space-y-4">
      <WhoAnswers bid={bid} t={t} way={way} onWay={setWay} />
      {way === "me" ? (
        <>
          <Segmented
            value={mode}
            onChange={setMode}
            options={[
              { value: "answer", label: "Answer" },
              { value: "note", label: "Note for your team" },
            ]}
          />
          {mode === "note" ? (
            <Composer
              note
              rows={3}
              label="Note for your team"
              placeholder="Only people in your business see this."
              value={note}
              onChange={setNote}
              onSend={() => note.trim() && keep.mutate()}
            >
              <span className="px-1 text-xs text-foreground/80">The customer never sees it.</span>
              <Button size="sm" disabled={!note.trim()} loading={keep.isPending} onClick={() => keep.mutate()}>
                Keep the note
              </Button>
            </Composer>
          ) : (
            <>
              <Composer
                label="Your answer"
                placeholder={byHand ? "What you told them" : `Write to ${t.customer?.name ?? "the customer"}…`}
                value={text}
                onChange={setText}
                onSend={() => send()}
              >
                {drafted ? (
                  <span className="px-1 text-xs text-foreground/80">Drafted by your AI. Nothing is sent yet.</span>
                ) : text ? (
                  <span className="hidden px-1 text-xs text-muted-foreground sm:block">⌘↩ to send</span>
                ) : (
                  <Button
                    size="sm"
                    variant="ghost"
                    icon={<Sparkles className="size-3.5" />}
                    loading={draft.isPending}
                    onClick={() => draft.mutate()}
                  >
                    Write it for me
                  </Button>
                )}
                <span className="ms-auto flex flex-wrap justify-end gap-2">
                  <Button size="sm" disabled={!text.trim() || answer.isPending} onClick={() => send(true)}>
                    {byHand ? "Write down and solve" : "Send and solve"}
                  </Button>
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={!text.trim()}
                    loading={answer.isPending}
                    onClick={() => send()}
                  >
                    {byHand ? "Write it down" : "Send answer"}
                  </Button>
                </span>
              </Composer>
              <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 text-[13px] text-muted-foreground">
                {canEmail ? (
                  <label className="inline-flex min-h-6 cursor-pointer items-center gap-2">
                    <input
                      type="checkbox"
                      className="size-4 accent-brand"
                      checked={told}
                      onChange={(e) => setTold(e.target.checked)}
                    />
                    I already told them, only write it down
                  </label>
                ) : (
                  <span>
                    There is no email address for them, so nothing can be sent. Tell them yourself and write down what
                    you said.
                  </span>
                )}
                {drafted && t.article ? (
                  <span>
                    From your article <Go to={ownRecord(bid, t.article.id)}>{t.article.title}</Go>
                  </span>
                ) : null}
              </div>
            </>
          )}
        </>
      ) : null}
    </div>
  );
}

function Side({ bid, t }: { bid: string; t: FullQuestion }) {
  const currency = useCurrency(bid);
  const path = bpath(bid, `/ops/tickets/${t.id}`);
  const members = useMembers(bid);
  const me = useMe().data?.user?.id;
  const [picked, setPicked] = useState<Contact | null>(null);
  const change = useAction((body: object) => api.patch(path, body), { invalidate: afterAnswer(bid), success: "Saved" });
  const c = t.customer;
  const item = t.product_item_id ? productItemPath(bid, t.product_item_id) : null;
  const pick = "h-8 w-full text-[13px]";
  return (
    <div className="min-w-0">
      <Section title="Who asked">
        {c ? (
          <>
            <div className="mb-2 flex items-center gap-3">
              <Avatar name={c.name ?? c.email} size={40} />
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold">{c.name ?? "No name"}</p>
                <p className="truncate text-[13px] text-muted-foreground">{c.email ?? "No email address"}</p>
              </div>
            </div>
            <Facts
              rows={[
                ["Business", c.company],
                ["Is a", stageLabel(c.stage)],
                ["Has spent", formatMoney(c.lifetime_value_minor, currency)],
                ["Known since", formatDate(c.since, { month: "short", year: "numeric" })],
              ]}
            />
            <p className="mt-2 text-[13px]">
              <Go to={contactPath(bid, c.id)}>Open their profile</Go>
            </p>
          </>
        ) : (
          <div className="space-y-2">
            <p className="text-sm text-foreground/80">
              Nobody is attached. Say who asked, so your answer reaches them.
            </p>
            <CustomerPicker bid={bid} id="who-asked" value={picked} onChange={setPicked} />
            {picked ? (
              <Button
                size="sm"
                variant="primary"
                loading={change.isPending}
                onClick={() => change.mutate({ contact_id: picked.id })}
              >
                It was them
              </Button>
            ) : null}
          </div>
        )}
      </Section>
      <Section title="About this question">
        <Facts
          rows={[
            [
              "Who has it",
              <Select
                key="who"
                aria-label="Who has it"
                className={pick}
                value={t.assignee_id ?? ""}
                disabled={change.isPending}
                onChange={(e) => change.mutate({ assignee_id: e.target.value || null })}
              >
                <option value="">Anyone</option>
                {members
                  .filter((m) => m.role !== "viewer")
                  .map((m) => (
                    <option key={m.user_id} value={m.user_id}>
                      {m.user_id === me ? "Me" : m.name}
                    </option>
                  ))}
              </Select>,
            ],
            [
              "About",
              <Select
                key="kind"
                aria-label="What it is about"
                className={pick}
                value={t.kind}
                disabled={change.isPending}
                onChange={(e) => change.mutate({ kind: e.target.value })}
              >
                {Object.entries(KINDS).map(([k, label]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </Select>,
            ],
            [
              "Priority",
              <Select
                key="priority"
                aria-label="Priority"
                className={pick}
                value={t.priority}
                disabled={change.isPending}
                onChange={(e) => change.mutate({ priority: e.target.value })}
              >
                {PRIORITIES.map((p) => (
                  <option key={p.key} value={p.key}>
                    {p.label}
                  </option>
                ))}
              </Select>,
            ],
            ["Came from", channelWord(t.channel)],
            ["Arrived", t.created_at ? formatDateTime(t.created_at) : null],
            ["Answer by", t.status === "open" && t.sla_due_at ? formatDateTime(t.sla_due_at) : null],
            ["First answer", t.first_response_at ? formatDateTime(t.first_response_at) : null],
            ["Solved", t.solved_at ? formatDateTime(t.solved_at) : null],
            [
              "Passed on",
              t.product_item_id ? (
                item ? (
                  <Go key="p" to={item}>
                    To Product
                  </Go>
                ) : (
                  "To Product"
                )
              ) : null,
            ],
          ]}
        />
      </Section>
      {t.earlier.length ? (
        <Section title="They asked before">
          <ul className="divide-y divide-border text-sm">
            {t.earlier.map((e) => (
              <li key={e.id} className="flex items-baseline justify-between gap-3 py-2 first:pt-0 last:pb-0">
                <Go to={ownRecord(bid, e.id)} className="min-w-0 truncate">
                  {e.subject}
                </Go>
                <span className="shrink-0 text-[13px] text-muted-foreground">
                  {e.status === "solved" ? formatDate(e.created_at) : "Still open"}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
    </div>
  );
}
