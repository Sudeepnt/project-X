/** Contact us: the business's own questions to the people behind the product, and our answers. Free. */
import { ArrowLeft, Check, MessagesSquare } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { Composer, Conversation, Rating } from "@/components/chat";
import { DataTable, Loaded, LoadedList, Section, useParam } from "@/components/kit";
import { Badge, Button, Card, EmptyState, Field, Input, PageHeader, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { timeAgo } from "@/lib/format";
import { Link, useNavigate, useParams } from "@/lib/nav";
import { bpath, useAction, useApi, useBid, useList, useMe } from "@/lib/queries";
import { KINDS, type Request, type Whole } from "./types";

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  return id ? <One key={id} bid={bid} id={id} /> : <All bid={bid} />;
}

const TITLE = `Contact ${BRAND.name}`;

function State({ r }: { r: Pick<Request, "status" | "unread"> }) {
  if (r.unread) return <Badge tone="accent">New answer</Badge>;
  if (r.status === "solved") return <Badge tone="good">Solved</Badge>;
  if (r.status === "waiting") return <Badge>Answered</Badge>;
  return <Badge tone="warning">With us</Badge>;
}

function All({ bid }: { bid: string }) {
  const list = useList<Request>(bpath(bid, "/ask-us"), "items", { refetchInterval: 30_000 });
  const me = useMe().data?.user?.id;
  const navigate = useNavigate();
  const open = (id: string) => navigate({ to: `/b/${bid}/ask-us/${id}` as string });
  return (
    <div>
      <PageHeader
        title={TITLE}
        subtitle="Something is broken, you want to know how it works, or you have an idea? Our people read it and answer. It's free."
      />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Ask bid={bid} onAsked={open} />
        <Section title="What you asked" flush>
          <LoadedList list={list} rows={3}>
            {(rows) => (
              <DataTable
                label="What you asked us"
                rows={rows}
                rowKey={(r) => r.id}
                onRowClick={(r) => open(r.id)}
                hasMore={list.hasMore}
                onMore={list.more}
                loadingMore={list.loadingMore}
                empty={
                  <EmptyState
                    icon={<MessagesSquare className="size-6" />}
                    title="Nothing yet"
                    body="What you ask, and our answers, stay here."
                  />
                }
                columns={[
                  {
                    header: "Question",
                    cell: (r) => (
                      <span className="block min-w-0">
                        <span className="block font-medium">{r.subject}</span>
                        <span className="block text-[13px] text-muted-foreground">
                          {r.asked_by === me || !r.asked_by_name ? "" : `${r.asked_by_name} · `}
                          {timeAgo(r.last_message_at)}
                        </span>
                      </span>
                    ),
                  },
                  { header: "Now", align: "right", cell: (r) => <State r={r} /> },
                ]}
              />
            )}
          </LoadedList>
        </Section>
      </div>
    </div>
  );
}

function Ask({ bid, onAsked }: { bid: string; onAsked: (id: string) => void }) {
  // The person's menu passes the page they came from, so "this screen is broken" says which one.
  const [from] = useParam("from");
  const [kind, setKind] = useState<string>("problem");
  const [subject, setSubject] = useState("");
  const [text, setText] = useState("");
  const send = useAction(
    () =>
      api.post<Request>(bpath(bid, "/ask-us"), {
        kind,
        subject: subject.trim(),
        text: text.trim(),
        page: (from ?? "").slice(0, 300),
      }),
    {
      invalidate: [bpath(bid, "/ask-us")],
      success: "We have it. You'll hear from us here and by email.",
      onSuccess: (r) => onAsked(r.id),
    },
  );
  return (
    <Card className="p-4 sm:p-5">
      <form
        className="space-y-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          send.mutate();
        }}
      >
        <Field label="What is it about?">
          {(id) => (
            <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
              {KINDS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="In a few words">
          {(id) => (
            <Input id={id} required maxLength={200} value={subject} onChange={(e) => setSubject(e.target.value)} />
          )}
        </Field>
        <Field
          label={kind === "problem" ? "What happened, and what did you expect?" : "Tell us more"}
          hint={from ? "We also see which screen you came from." : "Please leave out passwords and card numbers."}
        >
          {(id) => (
            <Textarea
              id={id}
              className="min-h-36"
              required
              maxLength={10_000}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
          )}
        </Field>
        <Button type="submit" variant="primary" loading={send.isPending} disabled={!subject.trim() || !text.trim()}>
          Send to us
        </Button>
      </form>
    </Card>
  );
}

function One({ bid, id }: { bid: string; id: string }) {
  const path = bpath(bid, `/ask-us/${id}`);
  const q = useApi<Whole>(path, { refetchInterval: 15_000 });
  return (
    <div>
      <Link
        to={`/b/${bid}/ask-us` as string}
        className="mb-3 inline-flex items-center gap-1.5 text-sm font-medium text-link hover:underline"
      >
        <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
        {TITLE}
      </Link>
      <Loaded query={q}>{(r) => <Talk bid={bid} r={r} path={path} />}</Loaded>
    </div>
  );
}

function Talk({ bid, r, path }: { bid: string; r: Whole; path: string }) {
  const me = useMe().data?.user;
  const list = bpath(bid, "/ask-us");
  const again = { invalidate: [list] };
  const [text, setText] = useState("");
  const reply = useAction(() => api.post(`${path}/reply`, { text: text.trim() }), {
    ...again,
    success: "Sent",
    onSuccess: () => setText(""),
  });
  const solved = useAction((rating: number | null) => api.post(`${path}/solved`, { rating }), again);
  const send = () => text.trim() && !reply.isPending && reply.mutate();
  const done = r.status === "solved";
  // Opening it is reading it: the list says "New answer" until then.
  const refetch = useList<Request>(list).refetch;
  // biome-ignore lint/correctness/useExhaustiveDependencies: when a new answer has been read
  useEffect(() => {
    if (r.unread) refetch();
  }, [r.unread, r.last_message_at]);
  return (
    <div className="max-w-3xl">
      <PageHeader
        title={r.subject}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <span className="tabular">Number {r.number}</span>
            <State r={{ status: r.status, unread: false }} />
          </span>
        }
        actions={
          done ? null : (
            <Button icon={<Check className="size-4" />} loading={solved.isPending} onClick={() => solved.mutate(null)}>
              It's solved
            </Button>
          )
        }
      />
      <Card className="p-4 sm:p-5">
        <Conversation
          label={`Your conversation with ${BRAND.name}`}
          said={r.messages.map((m) => ({
            id: m.id,
            side: m.side === "client" ? "us" : "them",
            who:
              m.side === "client"
                ? m.author_name === me?.name
                  ? "You"
                  : m.author_name || "Your team"
                : `${m.author_name}, ${BRAND.name}`,
            body: m.body,
            at: m.at,
          }))}
        />
        {done ? (
          <div className="mt-6 border-t border-border pt-5">
            <p className="mb-2.5 text-sm font-medium">{r.rating ? "Thank you for telling us" : "How did we do?"}</p>
            <Rating
              label="How happy you are, from 1 to 5"
              value={r.rating}
              pending={solved.isPending}
              onRate={(n) => solved.mutate(n)}
            />
          </div>
        ) : r.status === "open" ? (
          <p className="mt-6 text-[13px] text-muted-foreground">
            It is with our people. You'll see the answer here, and get it by email.
          </p>
        ) : null}
        <div className="mt-6">
          <Composer
            label="Write back"
            placeholder={done ? "Something still wrong? Write, and it opens again." : "Write back…"}
            rows={3}
            maxLength={10_000}
            value={text}
            onChange={setText}
            onSend={send}
          >
            <span />
            <Button size="sm" variant="primary" disabled={!text.trim()} loading={reply.isPending} onClick={send}>
              Send
            </Button>
          </Composer>
        </div>
      </Card>
    </div>
  );
}
