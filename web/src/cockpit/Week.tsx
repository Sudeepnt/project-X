/** The smaller cards of the cockpit: this week's priorities, what is coming up, and the briefing. */
import { AlertTriangle, CalendarClock, CheckCircle2, Info } from "lucide-react";
import type { ReactNode } from "react";
import { Badge, Button, Card, CardHeader, Skeleton } from "@/components/ui";
import { recordPath } from "@/hubs/registry";
import { formatDay, formatMoney, formatNumber } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, useApi } from "@/lib/queries";
import type { BriefingItem } from "@/lib/types";
import { target } from "./go";
import { areasOfDepartment } from "./places";
import type { Agenda, AgendaItem, Deadline, Deadlines } from "./types";

/** A row that is a link when there is somewhere to go, and plain text when there is not. */
function Row({ to, children }: { to: string | null; children: ReactNode }) {
  const cls = "flex w-full items-start gap-3 rounded-[12px] px-3 py-2.5 text-start";
  if (!to) return <div className={cls}>{children}</div>;
  return (
    <Link {...(target(to) as { to: string })} className={`${cls} hover:bg-fill-2`}>
      {children}
    </Link>
  );
}

function agendaLink(bid: string, item: AgendaItem): string | null {
  const decision = item.decision_ids?.[0];
  if (decision) return `/b/${bid}/decisions/${decision}`;
  const home = areasOfDepartment(item.owner)[0];
  const incident = item.key.match(/^incident:(.+)$/)?.[1];
  if (incident) {
    // The screen that opens incidents when there is one; else its department; else the server's own
    // address for it, which the router sends to the nearest screen.
    return recordPath(bid, "incident", incident) ?? (home ? `/b/${bid}/${home.id}` : `/b/${bid}/incidents/${incident}`);
  }
  return home ? `/b/${bid}/${home.id}` : null;
}

export function ThisWeek({ bid, agenda }: { bid: string; agenda: Agenda | undefined }) {
  if (!agenda) {
    return (
      <Card>
        <CardHeader title="This week" />
        <div className="space-y-2 px-5 pb-5">
          <Skeleton className="h-10" />
          <Skeleton className="h-10" />
        </div>
      </Card>
    );
  }
  return (
    <Card>
      <CardHeader title="This week" subtitle="What matters most, in order, and whose it is." />
      {agenda.items.length ? (
        <ol className="space-y-0.5 px-2 pb-3">
          {agenda.items.slice(0, 5).map((item) => (
            <li key={item.key}>
              <Row to={agendaLink(bid, item)}>
                <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-fill-2 text-[12px] font-semibold tabular text-text-2">
                  {item.rank}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[14px] font-medium break-words">{item.title}</span>
                  {item.why ? <span className="block text-[13px] text-muted break-words">{item.why}</span> : null}
                  <span className="mt-1 flex flex-wrap items-center gap-1.5 text-[12px] text-muted">
                    {item.owner_role ? <span>{item.owner_role}</span> : null}
                    {item.needs_founder ? <Badge tone="warning">Needs you</Badge> : null}
                    {item.carried_weeks ? (
                      <Badge>
                        {item.carried_weeks === 1 ? "Carried over a week" : `Carried over ${item.carried_weeks} weeks`}
                      </Badge>
                    ) : null}
                  </span>
                </span>
              </Row>
            </li>
          ))}
        </ol>
      ) : (
        <p className="px-5 pb-5 text-[14px] text-muted">Nothing stands out this week.</p>
      )}
    </Card>
  );
}

function deadlineLink(bid: string, d: Deadline): string | null {
  const record = d.entity ? recordPath(bid, d.entity.kind, d.entity.id) : null;
  if (record) return record;
  const home = d.department ? areasOfDepartment(d.department)[0] : undefined;
  return home ? `/b/${bid}/${home.id}` : null;
}

export function ComingUp({ bid, currency }: { bid: string; currency: string }) {
  const { data, error } = useApi<Deadlines>(bpath(bid, "/twin/deadlines"));
  if (error) return null;
  const calendar = areasOfDepartment("calendar")[0];
  const total = data?.total ?? data?.items.length ?? 0;
  return (
    <Card>
      <CardHeader
        title="Coming up"
        subtitle={
          data?.overdue
            ? data.overdue === 1
              ? "1 date has passed and is still open."
              : `${formatNumber(data.overdue)} dates have passed and are still open.`
            : "Dates across the business: bills, filings, renewals, reminders."
        }
        action={
          calendar && total > 5 ? (
            <Link to={`/b/${bid}/${calendar.id}` as string} className="shrink-0">
              <Button size="sm" variant="ghost">
                See all {formatNumber(total)}
              </Button>
            </Link>
          ) : null
        }
      />
      {!data ? (
        <div className="space-y-2 px-5 pb-5">
          <Skeleton className="h-9" />
          <Skeleton className="h-9" />
        </div>
      ) : data.items.length ? (
        <ul className="space-y-0.5 px-2 pb-3">
          {data.items.slice(0, 5).map((d) => (
            <li key={`${d.kind}${d.entity?.id ?? d.title}${d.date}`}>
              <Row to={deadlineLink(bid, d)}>
                <CalendarClock
                  className={`mt-0.5 size-4 shrink-0 ${d.overdue ? "text-critical" : "text-muted"}`}
                  aria-hidden
                />
                <span className="min-w-0 flex-1">
                  <span className="block text-[14px] font-medium break-words">{d.title}</span>
                  <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[12.5px] text-muted">
                    <span>{formatDay(d.date)}</span>
                    {d.overdue ? <Badge tone="critical">Overdue</Badge> : null}
                    {typeof d.amount_minor === "number" ? (
                      <span>{formatMoney(d.amount_minor, d.currency ?? currency)}</span>
                    ) : null}
                  </span>
                </span>
              </Row>
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-5 pb-5 text-[14px] text-muted">Nothing dated in the weeks ahead.</p>
      )}
    </Card>
  );
}

const LEVEL: Record<string, { icon: ReactNode; word: string }> = {
  critical: { icon: <AlertTriangle className="size-4 text-critical" aria-hidden />, word: "Urgent" },
  warning: { icon: <AlertTriangle className="size-4 text-warning" aria-hidden />, word: "Worth a look" },
  success: { icon: <CheckCircle2 className="size-4 text-good" aria-hidden />, word: "Good news" },
  info: { icon: <Info className="size-4 text-accent" aria-hidden />, word: "For you to know" },
};

export function Briefing({ bid, items }: { bid: string; items: BriefingItem[] }) {
  return (
    <Card>
      <CardHeader title="Briefing" />
      {items.length ? (
        <ul className="space-y-0.5 px-2 pb-3">
          {items.map((b) => {
            const level = LEVEL[b.level] ?? (LEVEL.info as { icon: ReactNode; word: string });
            return (
              <li key={`${b.kind}${b.title}`}>
                <Row to={b.link ? `/b/${bid}${b.link}` : null}>
                  <span className="mt-0.5 shrink-0">
                    {level.icon}
                    <span className="sr-only">{level.word}: </span>
                  </span>
                  <span className="min-w-0">
                    <span className="block text-[14px] font-medium break-words">{b.title}</span>
                    {b.body ? <span className="block text-[13px] text-muted break-words">{b.body}</span> : null}
                  </span>
                </Row>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="px-5 pb-5 text-[14px] text-muted">Nothing unusual today.</p>
      )}
    </Card>
  );
}
