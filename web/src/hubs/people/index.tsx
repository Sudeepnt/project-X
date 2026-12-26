/** People: the team, hiring, time off, pay, expenses, freelancers, team rules, reviews, training, checklists. */
import { type ReactNode, useEffect, useState } from "react";
import { HubPage, LoadedList, Stat, Stats } from "@/components/kit";
import { Button, EmptyState, Skeleton } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { formatMoney, formatNumber } from "@/lib/format";
import { useNavigate, useParams } from "@/lib/nav";
import { bpath, useApi, useBid, useList, useMe } from "@/lib/queries";
import { ChecklistsTab } from "./checklists";
import { ExpensesTab } from "./expenses";
import { FreelancersTab } from "./freelancers";
import { HiringTab } from "./hiring";
import { peoplePath } from "./links";
import { MemberPage } from "./member";
import { hub } from "./meta";
import { PayTab } from "./pay";
import { ReviewsTab } from "./reviews";
import { RulesTab } from "./rules";
import { useCockpit } from "./shared";
import { TeamTab } from "./team";
import { TimeOffTab } from "./timeoff";
import { TrainingTab } from "./training";
import type { Employee, Found } from "./types";

export function Page() {
  const bid = useBid();
  const { id } = useParams({ strict: false }) as { id?: string };
  return id ? <OpenRecord bid={bid} id={id} /> : <Hub bid={bid} />;
}

function offToday(n: number): string {
  if (n === 0) return "Everyone is in";
  return n === 1 ? "1 person has approved time off" : `${n} people have approved time off`;
}

function Hub({ bid }: { bid: string }) {
  const team = useList<Employee>(bpath(bid, "/people/employees"));
  const cockpit = useCockpit(bid);
  // The server says who may see pay and personal records (it answers 403); everyone else gets the two things
  // members can do. The answer is remembered while the list is read again, so the page does not flip back.
  const denied = team.rows === undefined && team.error instanceof ApiError && team.error.status === 403;
  const allowed = team.rows !== undefined;
  const [memberOnly, setMemberOnly] = useState(false);
  useEffect(() => {
    if (denied) setMemberOnly(true);
    else if (allowed) setMemberOnly(false);
  }, [denied, allowed]);
  // Only a hint for what to show while waiting for that answer: a member sees a quiet page, not tabs that vanish.
  const role = useMe().data?.businesses.find((b) => b.id === bid)?.role;
  if (denied || (memberOnly && !allowed)) return <MemberPage bid={bid} />;
  if (!allowed && !team.error && role && role !== "owner" && role !== "admin")
    return (
      <div className="space-y-3" aria-busy>
        <Skeleton className="h-20" />
        <Skeleton className="h-20" />
      </div>
    );
  const n = cockpit.data?.numbers;
  const currency = cockpit.data?.business.currency;
  const waiting = n?.hr?.claims_waiting ?? 0;
  const withTeam = (render: (rows: Employee[]) => ReactNode) => () => (
    <LoadedList list={team} rows={4}>
      {render}
    </LoadedList>
  );
  const teams = [...new Set((team.rows ?? []).map((e) => e.team))].sort();
  const render: Record<string, () => ReactNode> = {
    team: withTeam((rows) => <TeamTab bid={bid} team={rows} />),
    hiring: withTeam((rows) => <HiringTab bid={bid} team={rows} />),
    "time-off": withTeam((rows) => <TimeOffTab bid={bid} team={rows} />),
    pay: () => <PayTab bid={bid} />,
    expenses: withTeam((rows) => <ExpensesTab bid={bid} people={rows} />),
    freelancers: () => <FreelancersTab bid={bid} />,
    rules: withTeam((rows) => <RulesTab bid={bid} people={rows} />),
    reviews: () => <ReviewsTab bid={bid} />,
    training: () => <TrainingTab bid={bid} teams={teams} />,
    checklists: () => <ChecklistsTab bid={bid} />,
  };
  return (
    <HubPage
      title={hub.title}
      subtitle="Your team, hiring, time off, pay and expenses. Offers, time off and anything that moves money wait for your yes."
      tabs={hub.tabs.map((t) => ({
        id: t.id,
        label: t.label,
        count: t.id === "expenses" ? waiting : null,
        render: render[t.id] ?? (() => null),
      }))}
    >
      <Stats>
        <Stat label="People on the team" value={formatNumber(n?.headcount)} />
        <Stat
          label="Pay each month"
          value={currency ? formatMoney(n?.monthly_payroll_minor, currency, { compact: true }) : "—"}
          hint="All salaries, before anything is held back"
        />
        <Stat
          label="Off today"
          value={formatNumber(n?.off_today)}
          hint={n?.off_today == null ? undefined : offToday(n.off_today)}
        />
        <Stat label="Roles open" value={formatNumber(n?.hiring?.open_roles)} />
      </Stats>
    </HubPage>
  );
}

/** Where each kind of record lives on this page. A kind this page has no place for yet lands on the team. */
const PLACE: Record<string, (f: Found) => Record<string, string>> = {
  employee: (f) => ({ tab: "team", show: "all", person: f.id }),
  opening: (f) => ({ tab: "hiring", role: f.id }),
  candidate: (f) => ({ tab: "hiring", ...(f.opening_id ? { role: f.opening_id } : {}), candidate: f.id }),
  leave_request: (f) => ({ tab: "time-off", leave: f.id }),
  payroll_run: () => ({ tab: "pay" }),
  expense_claim: (f) => ({ tab: "expenses", show: "all", claim: f.id }),
  contractor: (f) => ({ tab: "freelancers", freelancer: f.id }),
  hr_policy: (f) => ({ tab: "rules", rule: f.id }),
  performance_review: (f) => ({ tab: "reviews", review: f.id }),
  checklist: () => ({ tab: "checklists" }),
  course: () => ({ tab: "training" }),
  enrollment: () => ({ tab: "training" }),
};

/** A link that names one record (/people/<id>): ask the server what it is and open it where it lives. */
function OpenRecord({ bid, id }: { bid: string; id: string }) {
  const navigate = useNavigate();
  const found = useApi<Found>(bpath(bid, `/people/records/${id}`));
  const search = found.data ? (PLACE[found.data.kind]?.(found.data) ?? { tab: "team" }) : null;
  const target = search ? JSON.stringify(search) : null;
  useEffect(() => {
    if (target) navigate({ to: `/b/${bid}/people`, search: JSON.parse(target), replace: true } as never);
  }, [target, bid, navigate]);
  if (found.error)
    return (
      <EmptyState
        title="This isn't here"
        body="Nothing in People has this address. It may have been removed, or the link is old."
        action={
          <Button variant="primary" onClick={() => navigate({ to: peoplePath(bid) } as never)}>
            Go to People
          </Button>
        }
      />
    );
  return (
    <div className="space-y-3" aria-busy>
      <Skeleton className="h-20" />
      <Skeleton className="h-20" />
    </div>
  );
}
