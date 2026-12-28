import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import {
  AlertTriangle,
  Archive,
  ArrowLeft,
  ArrowUp,
  FlaskConical,
  Inbox as InboxIcon,
  MoreHorizontal,
  RotateCcw,
  Search,
  User,
} from "lucide-react";
import { useEffect, useState } from "react";
import { HandOver, useCard } from "@/components/review";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  PageHeader,
  PlatformMark,
  platformLabel,
  Segmented,
  StatusBadge,
  Tip,
} from "@/components/ui";
import { Avatar } from "@/components/ui/marks";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTime, formatMoney, sentence, timeAgo } from "@/lib/format";
import { gpath, useAction, useApi, useBid, useCurrency } from "@/lib/queries";
import { stageLabel } from "@/lib/stages";
import type { Contact, InboxItem } from "@/lib/types";
import { LoadError, Loading } from "./system";

type Item = InboxItem & { priority: number; decision_id: string | null; replied_at: string | null };

const CATEGORY_TONE: Record<string, "critical" | "warning" | "accent" | "neutral" | "good"> = {
  negative: "critical",
  sensitive: "critical",
  spam: "neutral",
  sales_intent: "good",
  common_question: "accent",
  support: "warning",
  praise: "good",
};

function sentimentLabel(s: number | null): string | null {
  if (s == null) return null;
  return s <= -0.3 ? "Negative" : s >= 0.3 ? "Positive" : "Neutral";
}

const nameOf = (i: Item) => i.author_name ?? (i.author_handle ? `@${i.author_handle}` : "Someone");

/** A person with the mark of the place they wrote from on its corner. */
function From({ item, size = 36 }: { item: Item; size?: number }) {
  return (
    <span className="relative shrink-0 self-start">
      <Avatar name={nameOf(item).replace(/^@/, "")} size={size} />
      <span className="absolute -end-1 -bottom-1 rounded-[7px] bg-card p-px">
        <PlatformMark platform={item.platform} size={16} />
      </span>
    </span>
  );
}

function Row({ item, on, onOpen }: { item: Item; on: boolean; onOpen: () => void }) {
  return (
    <li>
      <button
        type="button"
        onClick={onOpen}
        aria-current={on || undefined}
        className={cn(
          "relative flex w-full gap-3 rounded-lg px-3 py-2.5 text-start",
          on
            ? "bg-muted before:absolute before:inset-y-3 before:start-0 before:w-[3px] before:rounded-full before:bg-brand"
            : "hover:bg-muted/60",
        )}
      >
        <From item={item} />
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline justify-between gap-2">
            <span className="truncate text-sm font-semibold">{nameOf(item)}</span>
            <span className="shrink-0 text-xs text-muted-foreground">{timeAgo(item.received_at)}</span>
          </span>
          <span dir="auto" className="mt-0.5 line-clamp-2 text-[13px] leading-snug text-foreground/80">
            {item.text}
          </span>
          {item.category || item.status === "drafted" || item.status === "escalated" ? (
            <span className="mt-1.5 flex flex-wrap gap-1">
              {item.category ? (
                <Badge tone={CATEGORY_TONE[item.category] ?? "neutral"}>{sentence(item.category)}</Badge>
              ) : null}
              {item.status === "drafted" ? <Badge tone="accent">Draft ready</Badge> : null}
              {item.status === "escalated" ? <Badge tone="critical">Escalated</Badge> : null}
            </span>
          ) : null}
        </span>
      </button>
    </li>
  );
}

function Detail({ bid, item, onBack }: { bid: string; item: Item; onBack: () => void }) {
  const [text, setText] = useState(item.reply_text ?? item.ai_draft ?? "");
  // biome-ignore lint/correctness/useExhaustiveDependencies: deliberately resets local state when the selection changes
  useEffect(() => setText(item.reply_text ?? item.ai_draft ?? ""), [item.id, item.ai_draft, item.reply_text]);
  const card = useCard(bid, item.status === "drafted" ? item.decision_id : null);
  const inv = [gpath(bid, "/inbox"), `/api/v1/b/${bid}/decisions`];
  const reply = useAction(() => api.post(gpath(bid, `/inbox/${item.id}/reply`), { text }), {
    invalidate: inv,
    success: "Reply sent",
  });
  const status = useAction((s: string) => api.post(gpath(bid, `/inbox/${item.id}/status`), { status: s }), {
    invalidate: inv,
    success: (r) => `Marked ${(r as Item)?.status ?? "updated"}`,
  });
  const done = ["replied", "closed"].includes(item.status);
  const mood = sentimentLabel(item.sentiment);
  const send = () => text.trim() && !reply.isPending && reply.mutate();
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center gap-3 border-b border-border px-4 py-3">
        <Button size="icon" variant="ghost" className="md:hidden" aria-label="All messages" onClick={onBack}>
          <ArrowLeft className="size-4 rtl:rotate-180" />
        </Button>
        <From item={item} />
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-sm font-semibold">{nameOf(item)}</h2>
          <p className="truncate text-[13px] text-muted-foreground">
            {sentence(item.kind)} on {platformLabel(item.platform)} · {formatDateTime(item.received_at)}
          </p>
        </div>
        {item.status !== "closed" ? (
          <Tip content="Close it, no reply needed">
            <Button size="icon" variant="ghost" aria-label="Close" onClick={() => status.mutate("closed")}>
              <Archive className="size-4" />
            </Button>
          </Tip>
        ) : (
          <Button size="sm" icon={<RotateCcw className="size-3.5" />} onClick={() => status.mutate("open")}>
            Reopen
          </Button>
        )}
        {item.contact_id || (item.status !== "escalated" && !done) ? (
          <Menu>
            <MenuTrigger
              className="flex size-9 shrink-0 items-center justify-center rounded-lg text-foreground/80 hover:bg-muted aria-expanded:bg-muted"
              aria-label="More"
            >
              <MoreHorizontal className="size-4" />
            </MenuTrigger>
            <MenuContent align="end">
              {item.contact_id ? <ProfileItem bid={bid} id={item.contact_id} /> : null}
              {item.status !== "escalated" && !done ? (
                <MenuItem onClick={() => status.mutate("escalated")}>
                  <AlertTriangle /> Escalate
                </MenuItem>
              ) : null}
            </MenuContent>
          </Menu>
        ) : null}
      </div>
      <div className="flex-1 space-y-4 overflow-y-auto px-4 py-5">
        <div className="flex flex-wrap justify-center gap-1.5">
          {item.category ? (
            <Badge tone={CATEGORY_TONE[item.category] ?? "neutral"}>{sentence(item.category)}</Badge>
          ) : null}
          {mood ? (
            <Badge tone={mood === "Negative" ? "critical" : mood === "Positive" ? "good" : "neutral"}>{mood}</Badge>
          ) : null}
          <StatusBadge status={item.status} />
        </div>
        <div className="flex items-end gap-2.5">
          <Avatar name={nameOf(item).replace(/^@/, "")} size={28} />
          <div className="max-w-[80%]">
            <div
              dir="auto"
              className="rounded-xl rounded-es-sm bg-muted px-3.5 py-2.5 text-sm break-words whitespace-pre-wrap"
            >
              {item.text}
            </div>
          </div>
        </div>
        {item.reply_text && done ? (
          <div className="ms-auto max-w-[80%]">
            <div
              dir="auto"
              className="rounded-xl rounded-ee-sm bg-brand-fill px-3.5 py-2.5 text-sm break-words whitespace-pre-wrap text-white"
            >
              {item.reply_text}
            </div>
            <p className="mt-1 text-end text-xs text-muted-foreground">
              {item.replied_at ? timeAgo(item.replied_at) : "Sent"}
            </p>
          </div>
        ) : null}
        {item.decision_id && item.status === "drafted" ? (
          card?.review?.with === "projectx" ? (
            <HandOver bid={bid} d={card} />
          ) : (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl bg-muted px-3.5 py-2.5 text-[13px]">
              <p>
                A reply is waiting for approval.{" "}
                <Link to={`/b/${bid}/decisions/${item.decision_id}` as string} className="font-medium text-link">
                  Review it
                </Link>
                , or write your own below.
              </p>
              <HandOver bid={bid} d={card} />
            </div>
          )
        ) : null}
        {item.category === "sensitive" || item.category === "negative" ? (
          <p className="rounded-xl bg-destructive/10 px-3.5 py-2.5 text-[13px] text-destructive">
            This one needs a person. Automatic replies are off for negative and sensitive messages.
          </p>
        ) : null}
      </div>
      {!done ? (
        <div className="p-3">
          <div className="rounded-xl bg-muted p-3 focus-within:ring-2 focus-within:ring-ring/40">
            <textarea
              rows={3}
              dir="auto"
              aria-label="Reply"
              placeholder={`Reply to ${nameOf(item)}…`}
              className="block w-full resize-none bg-transparent px-1 text-sm outline-none placeholder:text-muted-foreground"
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send();
              }}
            />
            <div className="mt-2 flex items-center justify-between gap-3">
              <span className="px-1 text-xs text-muted-foreground">
                {item.ai_draft && text === item.ai_draft ? "Draft written in your brand voice" : "⌘↩ to send"}
              </span>
              <Button
                size="sm"
                variant="primary"
                icon={<ArrowUp className="size-4" />}
                disabled={!text.trim()}
                loading={reply.isPending}
                onClick={send}
              >
                Send {item.kind === "dm" ? "message" : "reply"}
              </Button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function ProfileItem({ bid, id }: { bid: string; id: string }) {
  const navigate = useNavigate();
  return (
    <MenuItem onClick={() => navigate({ to: `/b/${bid}/audience?contact=${id}` as string })}>
      <User /> Open their profile
    </MenuItem>
  );
}

/** Who is writing, beside the conversation on a wide screen. */
function Who({ bid, item }: { bid: string; item: Item }) {
  const currency = useCurrency(bid);
  const { data: c } = useApi<Contact>(item.contact_id ? gpath(bid, `/contacts/${item.contact_id}`) : null);
  const name = c?.name ?? nameOf(item);
  const facts: [string, string | null | undefined][] = [
    ["Email", c?.email],
    ["Business", c?.company],
    [platformLabel(item.platform), item.author_handle ? `@${item.author_handle}` : null],
    ["First came from", c?.first_touch?.platform ? platformLabel(c.first_touch.platform) : null],
    ["Has spent", c ? formatMoney(c.lifetime_value_minor, currency) : null],
    ["Lead score", c ? String(c.lead_score) : null],
    ["Next step", c?.next_action],
  ];
  return (
    <aside aria-label="Who is writing" className="hidden min-h-0 overflow-y-auto xl:block">
      <div className="flex flex-col items-center border-b border-border px-5 pt-7 pb-5 text-center">
        <Avatar name={name.replace(/^@/, "")} size={56} />
        <p className="mt-3 max-w-full truncate text-[15px] font-semibold">{name}</p>
        {c ? (
          <Badge tone="accent" className="mt-1.5">
            {stageLabel(c.stage)}
          </Badge>
        ) : (
          <p className="mt-0.5 text-[13px] text-muted-foreground">Not one of your contacts yet</p>
        )}
        {item.contact_id ? (
          <Link
            to={`/b/${bid}/audience?contact=${item.contact_id}` as string}
            className="mt-3 text-[13px] font-medium text-link"
          >
            Open their profile
          </Link>
        ) : null}
      </div>
      <dl className="space-y-2.5 px-5 py-4 text-[13px]">
        {facts
          .filter(([, v]) => v)
          .map(([k, v]) => (
            <div key={k} className="flex items-baseline justify-between gap-4">
              <dt className="shrink-0 text-muted-foreground">{k}</dt>
              <dd className="min-w-0 truncate text-end font-medium">{v}</dd>
            </div>
          ))}
      </dl>
    </aside>
  );
}

const TODAY = () => new Date().toDateString();

export function Inbox() {
  const bid = useBid();
  const search = useSearch({ strict: false }) as { item?: string; filter?: string };
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const filter = search.filter ?? "open,drafted,escalated";
  const { data, isLoading, error } = useApi<{ items: Item[]; counts: Record<string, number> }>(
    gpath(bid, `/inbox?status_filter=${filter}`),
    { refetchInterval: 20_000 },
  );
  const simulate = useAction(() => api.post(gpath(bid, "/inbox/simulate")), {
    invalidate: [gpath(bid, "/inbox")],
    success: "Added sample messages",
  });
  const needle = q.trim().toLowerCase();
  const items = (data?.items ?? []).filter(
    (i) => !needle || `${i.author_name ?? ""} ${i.author_handle ?? ""} ${i.text}`.toLowerCase().includes(needle),
  );
  const selected = items.find((i) => i.id === search.item) ?? items[0];
  const set = (patch: Record<string, string | undefined>) =>
    navigate({ to: ".", search: { ...search, ...patch } as never, replace: true });
  const counts = data?.counts ?? {};
  const needs = (counts.open ?? 0) + (counts.drafted ?? 0) + (counts.escalated ?? 0);
  const today = TODAY();
  const groups = (
    [
      ["Today", items.filter((i) => new Date(i.received_at).toDateString() === today)],
      ["Earlier", items.filter((i) => new Date(i.received_at).toDateString() !== today)],
    ] as const
  ).filter(([, list]) => list.length);
  return (
    <div>
      <PageHeader
        title="Inbox"
        subtitle="Comments, DMs and mentions from every channel. Triaged and drafted for you; anything touchy comes to a person."
        actions={
          <Button
            icon={<FlaskConical className="size-4" />}
            onClick={() => simulate.mutate()}
            loading={simulate.isPending}
          >
            Simulate
          </Button>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="max-w-full overflow-x-auto">
          <Segmented
            value={filter}
            onChange={(v) => set({ filter: v, item: undefined })}
            options={[
              { value: "open,drafted,escalated", label: `Needs reply${needs ? ` · ${needs}` : ""}` },
              { value: "escalated", label: "Escalated" },
              { value: "replied", label: "Replied" },
              { value: "closed", label: "Closed" },
            ]}
          />
        </div>
        {data?.items.length ? (
          <div className="relative w-full sm:ms-auto sm:w-64">
            <Search
              aria-hidden
              className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
            />
            <Input
              type="search"
              className="ps-9"
              aria-label="Search messages"
              placeholder="Search messages"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
        ) : null}
      </div>
      {isLoading ? (
        <Loading />
      ) : error ? (
        <LoadError error={error} />
      ) : !items.length ? (
        <Card>
          <EmptyState
            icon={<InboxIcon className="size-6" />}
            title={needle ? "Nothing matches" : "Inbox zero"}
            body={
              needle
                ? "Try a name or a word from the message."
                : "New comments and messages show up here within a minute."
            }
          />
        </Card>
      ) : (
        <Card className="grid h-[calc(100dvh-250px)] min-h-[500px] grid-rows-1 overflow-hidden md:grid-cols-[320px_minmax(0,1fr)] xl:grid-cols-[320px_minmax(0,1fr)_280px]">
          <div
            className={cn("min-h-0 overflow-y-auto border-border p-2 md:border-e", search.item && "hidden md:block")}
          >
            {groups.map(([label, list]) => (
              <section key={label} aria-label={label}>
                <h2 className="eyebrow px-3 pt-2 pb-1.5 text-muted-foreground">{label}</h2>
                <ul className="space-y-0.5 pb-2">
                  {list.map((i) => (
                    <Row key={i.id} item={i} on={selected?.id === i.id} onOpen={() => set({ item: i.id })} />
                  ))}
                </ul>
              </section>
            ))}
          </div>
          {selected ? (
            <>
              <div className={cn("min-h-0 min-w-0 border-border xl:border-e", !search.item && "hidden md:block")}>
                <Detail bid={bid} item={selected} onBack={() => set({ item: undefined })} />
              </div>
              <Who bid={bid} item={selected} />
            </>
          ) : null}
        </Card>
      )}
    </div>
  );
}
