/** Every business this person looks after, those that need something first, with the small safe things to do. */
import { BellRing, CheckCircle2, RotateCcw } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { Loaded, Stat, Stats } from "@/components/kit";
import { Badge, Button, Card, EmptyState, Input, PlatformMark, Segmented } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, formatDateTime, formatDuration, formatNumber, timeAgo } from "@/lib/format";
import { Link } from "@/lib/nav";
import { useAction, useApi } from "@/lib/queries";
import { type ClientPosts, POSTS, type StuckPost } from "./api";

const NEEDS: Record<string, { word: string; tone: "critical" | "warning" | "neutral" }> = {
  failed: { word: "Could not go out", tone: "critical" },
  reconnect: { word: "Account to connect again", tone: "critical" },
  answer: { word: "Waits for their yes", tone: "warning" },
  quiet: { word: "Gone quiet", tone: "neutral" },
};

/** Another person's clock, said as such. */
const theirTime = (iso: string, timeZone: string) =>
  formatDate(iso, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone });

export function Clients() {
  const [name, setName] = useState("");
  const find = useDeferredValue(name.trim());
  const q = useApi<{ items: ClientPosts[]; total: number; staff: boolean; quiet_days: number }>(
    find ? `${POSTS}?q=${encodeURIComponent(find)}` : POSTS,
    { refetchInterval: 30_000, keep: true },
  );
  const [all, setAll] = useState(false);
  return (
    <Loaded query={q}>
      {({ items, total, quiet_days }) => {
        if (!items.length && !name)
          return (
            <Card>
              <EmptyState
                title="You don't look after a business yet"
                body="When a business is given to you, what it posts shows here."
              />
            </Card>
          );
        const sum = (f: (c: ClientPosts) => number) => items.reduce((n, c) => n + f(c), 0);
        const need = items.filter((c) => c.needs);
        const stuck = sum((c) => c.failed_total);
        const again = sum((c) => c.reconnect.length);
        const shown = all ? items : need;
        return (
          <>
            <Stats>
              <Stat
                label="Could not go out"
                value={formatNumber(stuck)}
                tone={stuck ? "critical" : undefined}
                hint="in the last two weeks"
              />
              <Stat
                label="Accounts to connect again"
                value={formatNumber(again)}
                tone={again ? "critical" : undefined}
              />
              <Stat label="Wait for a client's yes" value={formatNumber(sum((c) => c.to_approve))} />
              <Stat
                label="Out today"
                value={formatNumber(sum((c) => c.today.out))}
                hint={`${formatNumber(sum((c) => c.today.to_go))} still to go`}
              />
            </Stats>
            <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-3">
              <Segmented
                size="sm"
                value={all ? "all" : "need"}
                onChange={(v) => setAll(v === "all")}
                options={[
                  { value: "need", label: `Need something (${need.length})` },
                  { value: "all", label: `All (${items.length})` },
                ]}
              />
              {total > items.length || name ? (
                <div className="flex min-w-0 flex-1 flex-wrap items-center gap-3 text-[13px] text-muted">
                  <Input
                    type="search"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Find a business by name"
                    aria-label="Find a business by name"
                    className="h-[38px] max-w-64"
                  />
                  {total > items.length
                    ? `${formatNumber(items.length)} of ${formatNumber(total)} businesses are read here. Find the others by name.`
                    : null}
                </div>
              ) : null}
            </div>
            {shown.length ? (
              <ul className="space-y-4">
                {shown.map((c) => (
                  <Client key={c.business_id} c={c} quietDays={quiet_days} />
                ))}
              </ul>
            ) : (
              <Card>
                <EmptyState
                  icon={<CheckCircle2 className="size-6" />}
                  title="Nothing is stuck"
                  body="Every business you look after is posting as planned."
                  action={<Button onClick={() => setAll(true)}>See all of them</Button>}
                />
              </Card>
            )}
          </>
        );
      }}
    </Loaded>
  );
}

function Client({ c, quietDays }: { c: ClientPosts; quietDays: number }) {
  const needs = c.needs ? NEEDS[c.needs] : null;
  const facts: [string, string][] = [
    ["Next one", c.next_at ? `${theirTime(c.next_at, c.timezone)}, their time` : "Nothing planned"],
    ["Next 7 days", formatNumber(c.week_ahead)],
    ["Last one out", c.last_out_at ? timeAgo(c.last_out_at) : "None yet"],
    [
      "Posts to",
      c.connected.length ? c.connected.join(", ") : c.practice ? "Pretend accounts" : "No account connected",
    ],
  ];
  const unsure = c.failed.some((f) => f.unsure);
  return (
    <li>
      <Card className="p-5">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-[16px] font-semibold break-words">
            <Link
              to={"/desk/clients" as never}
              search={{ business: c.business_id } as never}
              className="hover:text-accent"
            >
              {c.name}
            </Link>
          </h2>
          {needs ? <Badge tone={needs.tone}>{needs.word}</Badge> : <Badge tone="good">All fine</Badge>}
          {c.practice ? <Badge tone="accent">Practising</Badge> : null}
          {c.my_role === "backup" ? <Badge>You are the backup</Badge> : null}
        </div>
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-[13.5px] lg:grid-cols-4">
          {facts.map(([k, v]) => (
            <div key={k} className="min-w-0">
              <dt className="text-[12.5px] text-muted">{k}</dt>
              <dd className="break-words">{v}</dd>
            </div>
          ))}
        </dl>
        <ul className="mt-3 space-y-2 empty:hidden">
          {c.failed.map((f) => (
            <Stuck key={f.post_id} bid={c.business_id} f={f} />
          ))}
          {c.failed_total > c.failed.length ? (
            <li className="text-[13px] text-muted">
              And {formatNumber(c.failed_total - c.failed.length)} more like these.
            </li>
          ) : null}
          {unsure ? (
            <Remind bid={c.business_id} about="unsure" text="We can't tell if a post went out. Only they can look." />
          ) : null}
          {c.reconnect.length ? (
            <Remind
              bid={c.business_id}
              about="reconnect"
              text={`${c.reconnect.join(", ")}: the login ran out, so posts wait. Only they can connect it again.`}
            />
          ) : null}
          {c.to_approve ? (
            <Remind
              bid={c.business_id}
              about="answer"
              text={`${formatNumber(c.to_approve)} ${c.to_approve === 1 ? "post waits" : "posts wait"} for their yes${
                c.oldest_minutes ? `, the oldest for ${formatDuration(c.oldest_minutes)}` : ""
              }.`}
            />
          ) : null}
          {c.by_hand ? (
            <li className="rounded-[12px] bg-fill-2 px-4 py-2.5 text-[13.5px]">
              {formatNumber(c.by_hand)} {c.by_hand === 1 ? "is" : "are"} ready for them to post by hand.
            </li>
          ) : null}
          {c.needs === "quiet" ? (
            <li className="rounded-[12px] bg-fill-2 px-4 py-2.5 text-[13.5px]">
              Nothing went out in the last {formatNumber(quietDays)} days and nothing is planned. A good moment to help
              them plan.
            </li>
          ) : null}
        </ul>
      </Card>
    </li>
  );
}

function Stuck({ bid, f }: { bid: string; f: StuckPost }) {
  const again = useAction(() => api.post(`${POSTS}/${bid}/${f.post_id}/retry`), {
    invalidate: [POSTS],
    success: "Sending it again now",
  });
  return (
    <li className="flex flex-wrap items-center gap-3 rounded-[12px] bg-[var(--critical-soft)] px-4 py-2.5 text-[13.5px]">
      <PlatformMark platform={f.platform} size={20} />
      <span className="min-w-0 flex-1 basis-48">
        <span className="font-medium">{f.unsure ? "It may have gone out" : f.why || "The platform said no"}</span>
        <span className="block text-[12.5px] text-text-2">{formatDateTime(f.at)}, your time</span>
      </span>
      {f.can_retry ? (
        <Button
          size="sm"
          icon={<RotateCcw className="size-3.5" />}
          loading={again.isPending}
          onClick={() => again.mutate()}
        >
          Send it again
        </Button>
      ) : null}
    </li>
  );
}

function Remind({ bid, about, text }: { bid: string; about: string; text: string }) {
  const remind = useAction(() => api.post(`${POSTS}/${bid}/remind`, { about }), { success: "They get a reminder" });
  return (
    <li className="flex flex-wrap items-center gap-3 rounded-[12px] bg-[var(--warning-soft)] px-4 py-2.5 text-[13.5px]">
      <span className="min-w-0 flex-1 basis-48">{text}</span>
      <Button
        size="sm"
        icon={<BellRing className="size-3.5" />}
        loading={remind.isPending}
        disabled={remind.isSuccess}
        onClick={() => remind.mutate()}
      >
        {remind.isSuccess ? "Reminded" : "Remind them"}
      </Button>
    </li>
  );
}
