import { Sparkles } from "lucide-react";
import { Badge, Button, Card } from "@/components/ui";
import { formatNumber, formatPercent, sentence } from "@/lib/format";
import { Link, useNavigate } from "@/lib/nav";
import type { Goal } from "@/lib/types";

const PACE_TONE: Record<string, "good" | "warning" | "critical"> = {
  ahead: "good",
  on_track: "good",
  behind: "warning",
  at_risk: "critical",
};
const VERDICT_TONE: Record<string, "good" | "warning" | "critical"> = {
  likely: "good",
  achieved: "good",
  stretch: "warning",
  unrealistic: "critical",
};

export function GoalSummary({ goal, bid }: { goal: Goal; bid: string }) {
  const progress = goal.target_value ? Math.min(goal.current_value / goal.target_value, 1) : 0;
  const pace = goal.pace?.status;
  const forecast = goal.forecast;
  const daysLeft =
    goal.pace?.days_left ?? Math.max(0, Math.ceil((new Date(goal.deadline).getTime() - Date.now()) / 864e5));
  return (
    <Link
      to={`/b/${bid}/goals/${goal.id}` as string}
      className="block rounded-[18px] bg-surface p-5 shadow-[var(--shadow-sm)] ring-1 ring-hairline transition-shadow hover:shadow-[var(--shadow-md)]"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[13px] text-muted">Main goal</div>
          <div className="mt-0.5 truncate text-[17px] font-semibold tracking-[-0.02em]">{goal.title}</div>
        </div>
        {pace ? (
          <Badge tone={PACE_TONE[pace] ?? "neutral"}>{sentence(pace)}</Badge>
        ) : forecast ? (
          <Badge tone={VERDICT_TONE[forecast.verdict] ?? "neutral"}>{sentence(forecast.verdict)}</Badge>
        ) : null}
      </div>
      <div className="mt-4 flex flex-wrap items-end gap-x-2 gap-y-1">
        <span className="text-[34px] font-semibold leading-none tracking-[-0.03em] tabular">
          {formatNumber(goal.current_value)}
        </span>
        <span className="pb-1 text-[14px] text-muted">
          of {formatNumber(goal.target_value)} {goal.metric_label.toLowerCase()}
        </span>
      </div>
      <div
        className="mt-3 h-2 overflow-hidden rounded-full bg-fill-2"
        role="progressbar"
        aria-label={`${goal.metric_label} progress`}
        aria-valuenow={Math.round(progress * 100)}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div
          className="h-full rounded-full bg-accent-fill transition-[width] duration-700"
          style={{ width: `${progress * 100}%` }}
        />
      </div>
      <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-[12px] text-muted">
        <span>{daysLeft === 1 ? "1 day left" : `${formatNumber(daysLeft)} days left`}</span>
        {forecast ? (
          <span>
            Forecast {formatNumber(forecast.p10)}–{formatNumber(forecast.p90)} ·{" "}
            {formatPercent(forecast.probability, 0)} chance
          </span>
        ) : null}
        {goal.pace ? <span>Expected by now {formatNumber(goal.pace.expected_to_date)}</span> : null}
      </div>
    </Link>
  );
}

/** Shown where the goal would be when there is none yet. */
export function NoGoal({ bid }: { bid: string }) {
  const navigate = useNavigate();
  return (
    <Card className="p-5">
      <div className="mb-3 flex size-10 items-center justify-center rounded-[12px] bg-accent-soft text-accent">
        <Sparkles className="size-5" />
      </div>
      <div className="text-[17px] font-semibold">Set your main goal</div>
      <p className="mt-1 text-[14px] text-muted">One goal at a time. We forecast it before you commit.</p>
      <Button variant="primary" className="mt-4" onClick={() => navigate({ to: `/b/${bid}/goals/new` as string })}>
        Set a goal
      </Button>
    </Card>
  );
}
