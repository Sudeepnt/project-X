/** How the assistant gets to you: a brief on demand, the ways it may write, and when it looks at your day. */
import { Newspaper } from "lucide-react";
import { useState } from "react";
import { Loaded, Section } from "@/components/kit";
import { Badge, Button, EmptyState, Switch } from "@/components/ui";
import { api } from "@/lib/api";
import { sentence, timeAgo } from "@/lib/format";
import { useAction, useApi, useMe } from "@/lib/queries";
import type { Notification } from "@/lib/types";
import { dayTime, Go, hubPath, Notice, paths, Row, Rows, useZone, wayWord } from "./parts";
import { PhoneWays } from "./phone";
import { useSettings } from "./settings";
import type { AssistantSettings, Brief, Wakeup } from "./types";

export function ReachTab({ bid }: { bid: string }) {
  return (
    <>
      <BriefNow bid={bid} />
      <Ways bid={bid} />
      <div className="grid gap-x-5 lg:grid-cols-2">
        <Told bid={bid} />
        <Looks bid={bid} />
      </div>
    </>
  );
}

/** What it said, line by line. Two reminders in the same words are said once. */
const linesOf = (body?: string) => [...new Set((body ?? "").split("\n").filter((l) => l.trim()))];

function BriefNow({ bid }: { bid: string }) {
  const p = paths(bid);
  const [brief, setBrief] = useState<Brief | null>(null);
  const now = useAction(() => api.post<Brief>(`/api/v1/b/${bid}/assistant/brief`), {
    invalidate: [p.wakeups, p.bell],
    onSuccess: setBrief,
  });
  const undelivered = brief?.undelivered ?? [];
  return (
    <Section
      title="Your brief"
      subtitle="What needs you now: clashes, late reminders, promises, decisions and today's meetings. Each thing is said once."
      action={
        <Button variant="primary" loading={now.isPending} onClick={() => now.mutate()}>
          Brief me now
        </Button>
      }
    >
      <div aria-live="polite">
        {brief?.outcome === "delivered" ? (
          <div className="space-y-3">
            <Notice>
              {linesOf(brief.body).length ? (
                <ul className="space-y-1.5 text-sm text-foreground">
                  {linesOf(brief.body).map((l) => (
                    <li key={l} className="break-words">
                      {l}
                    </li>
                  ))}
                </ul>
              ) : (
                "Your brief is in the app. Open the bell at the top to read it."
              )}
            </Notice>
            {undelivered.length ? (
              <p className="text-[13px] text-warning">
                It could not be sent by {undelivered.map(wayWord).join(" or ")} just now. It is kept in the app.
              </p>
            ) : null}
          </div>
        ) : brief?.outcome === "quiet" ? (
          <p className="text-sm text-foreground/80">Nothing new since the last time it told you.</p>
        ) : brief ? (
          <p className="text-sm text-foreground/80">
            It is switched off, so it did not look. Switch it on under <Go to={hubPath(bid, "settings")}>Settings</Go>.
          </p>
        ) : null}
      </div>
    </Section>
  );
}

/* ------------------------------------------------------------------ the ways it may write */

function Ways({ bid }: { bid: string }) {
  const { query, path } = useSettings(bid);
  const email = useMe().data?.user?.email;
  const save = useAction((channels: string[]) => api.put<AssistantSettings>(path, { channels }), {
    invalidate: [path],
    success: "Saved",
  });
  return (
    <Section
      flush
      title="Where it writes to you"
      subtitle="The morning brief, and what it says during the day. The app always has a copy, under the bell."
    >
      <Loaded query={query} rows={2}>
        {(s) => {
          const on = (id: string) => (save.isPending ? save.variables : s.channels).includes(id);
          const set = (id: string, wanted: boolean) =>
            save.mutate(wanted ? [...new Set([...s.channels, id])] : s.channels.filter((c) => c !== id));
          return (
            <Rows label="Ways it writes to you">
              <Row title="In the app" detail="Under the bell at the top of every page">
                <Badge tone="good">Always on</Badge>
              </Row>
              <Row title="Email" detail={email ? `To ${email}` : "To the address you sign in with"}>
                <Switch
                  label="Write to me by email"
                  checked={on("email")}
                  disabled={save.isPending}
                  onCheckedChange={(v) => set("email", v)}
                />
              </Row>
              <PhoneWays bid={bid} on={on} set={set} busy={save.isPending} />
            </Rows>
          );
        }}
      </Loaded>
    </Section>
  );
}

/* ------------------------------------------------------------------ what it said, and when it looks */

const TOLD_SHOWN = 5;

function Told({ bid }: { bid: string }) {
  const [all, setAll] = useState(false);
  const bell = useApi<{ items: Notification[] }>(`${paths(bid).bell}?limit=200`);
  return (
    <Section flush title="What it told you lately" subtitle="Its briefs and the things it said on its own.">
      <Loaded query={bell}>
        {({ items }) => {
          const said = items.filter((n) => n.kind.startsWith("assistant."));
          if (!said.length)
            return (
              <EmptyState
                icon={<Newspaper className="size-6" />}
                title="Nothing said yet"
                body="Your morning briefs show here, and anything it told you during the day."
              />
            );
          return (
            <>
              <Rows label="What it told you">
                {said.slice(0, all ? undefined : TOLD_SHOWN).map((n) => (
                  <li key={n.id} className="px-5 py-3.5">
                    <p className="flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
                      {n.kind === "assistant.brief" ? "Brief" : "During the day"} · {timeAgo(n.created_at)}
                      {n.level === "warning" || n.level === "critical" ? <Badge tone="warning">Important</Badge> : null}
                    </p>
                    <ul className="mt-1 space-y-1 text-sm">
                      {(linesOf(n.body).length ? linesOf(n.body) : [n.title]).map((l) => (
                        <li key={l} className="break-words">
                          {l}
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
              </Rows>
              {said.length > TOLD_SHOWN ? <Fold open={all} onToggle={() => setAll(!all)} /> : null}
            </>
          );
        }}
      </Loaded>
    </Section>
  );
}

const why = (w: Wakeup) => (w.reason === "Asked for it" ? "You asked for a brief" : w.reason || "A look at your day");

function outcome(w: Wakeup): string {
  if (w.status === "pending") return "Planned";
  const said = w.result?.signals?.length ?? 0;
  switch (w.result?.outcome ?? w.status) {
    case "delivered":
      return said === 1 ? "Told you one thing" : said ? `Told you ${said} things` : "Told you";
    case "quiet":
      return "Looked, nothing new";
    case "skipped":
      return "Skipped: switched off, quiet hours, or enough for one day";
    default:
      return sentence(w.result?.outcome ?? w.status);
  }
}

const LOOKS_SHOWN = 5;

function Looks({ bid }: { bid: string }) {
  const zone = useZone(bid);
  const [all, setAll] = useState(false);
  const looks = useApi<{ items: Wakeup[] }>(paths(bid).wakeups);
  return (
    <Section
      flush
      title="When it looks at your day"
      subtitle="It looks on its own at these times, and stays quiet when there is nothing to say."
    >
      <Loaded query={looks}>
        {({ items }) => {
          const next = items.filter((w) => w.status === "pending").sort((a, b) => a.wake_at.localeCompare(b.wake_at));
          const past = items.filter((w) => w.status !== "pending");
          if (!items.length)
            return (
              <EmptyState
                title="Nothing planned"
                body="Once it may speak up on its own, the times it looks at your day show here."
                action={<Go to={hubPath(bid, "settings")}>Open the settings</Go>}
              />
            );
          return (
            <>
              {next.length ? (
                <Rows label="Next">
                  {next.map((w) => (
                    <Row key={w.id} title={why(w)} detail={dayTime(w.wake_at, zone)}>
                      <Badge tone="accent">Next</Badge>
                    </Row>
                  ))}
                </Rows>
              ) : (
                <p className="px-5 pb-4 text-sm text-foreground/80">
                  Nothing is planned next. Choose when under <Go to={hubPath(bid, "settings")}>Settings</Go>.
                </p>
              )}
              {past.length ? (
                <>
                  <h3 className="border-t border-border px-5 pt-4 pb-2 text-[13px] font-medium text-muted-foreground">
                    Earlier
                  </h3>
                  <Rows label="Earlier">
                    {past.slice(0, all ? undefined : LOOKS_SHOWN).map((w) => (
                      <Row key={w.id} title={why(w)} detail={`${dayTime(w.wake_at, zone)} · ${outcome(w)}`} />
                    ))}
                  </Rows>
                </>
              ) : null}
              {past.length > LOOKS_SHOWN ? <Fold open={all} onToggle={() => setAll(!all)} /> : null}
            </>
          );
        }}
      </Loaded>
    </Section>
  );
}

const Fold = ({ open, onToggle }: { open: boolean; onToggle: () => void }) => (
  <div className="border-t border-border px-5 py-3 text-center">
    <Button variant="ghost" size="sm" aria-expanded={open} onClick={onToggle}>
      {open ? "Show fewer" : "Show more"}
    </Button>
  </div>
);
