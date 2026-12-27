/** How selling is going: how often a deal is won, how long it takes, and why deals are lost. */
import { Loaded, Section, Stat, Stats } from "@/components/kit";
import { EmptyState } from "@/components/ui";
import { formatMoney, formatNumber, formatPercent, sentence } from "@/lib/format";
import { useApi } from "@/lib/queries";
import { spath } from "./data";
import { boardPath, tabPath } from "./links";
import { Bar, Go } from "./parts";
import type { Overview, Scorecard } from "./types";

function days(n: number | null): string {
  if (n === null) return "—";
  if (n < 1) return "Same day";
  const whole = Math.round(n);
  return whole === 1 ? "1 day" : `${formatNumber(whole)} days`;
}
const deals = (n: number) => (n === 1 ? "1 deal" : `${formatNumber(n)} deals`);
const reason = (r: string) => (r === "not logged" ? "No reason given" : sentence(r));

export function ResultsTab({ bid, info }: { bid: string; info: Overview }) {
  const card = useApi<Scorecard>(spath(bid, "/scorecard"));
  return (
    <Loaded query={card} rows={4}>
      {(c) => {
        const lost = Object.entries(c.loss_reasons);
        const most = Math.max(1, ...lost.map(([, n]) => n));
        return (
          <>
            <Stats className="lg:grid-cols-3">
              <Stat
                label="Deals closed"
                value={formatNumber(c.closed)}
                hint={
                  c.closed
                    ? `In the last ${c.window_days} days, and ${formatPercent(c.win_rate, 0)} of them won`
                    : "None closed yet"
                }
              />
              <Stat
                label="From first hello to won"
                value={days(c.days_lead_to_deal)}
                hint="The usual time, for deals you won"
              />
              <Stat
                label="Closing this month"
                value={formatNumber(info.closing_this_month)}
                hint="Open deals with a date still to come this month"
              />
            </Stats>
            <div className="grid gap-5 lg:grid-cols-2">
              <Section title="Why deals are lost" subtitle={`In the last ${c.window_days} days, most common first.`}>
                {lost.length ? (
                  <ul className="space-y-3">
                    {lost.map(([why, n]) => (
                      <li key={why}>
                        <div className="mb-1 flex items-baseline justify-between gap-4 text-sm">
                          <span className="min-w-0 break-words">{reason(why)}</span>
                          <span className="shrink-0 text-muted-foreground tabular">{deals(n)}</span>
                        </div>
                        <Bar share={n / most} />
                      </li>
                    ))}
                  </ul>
                ) : c.closed ? (
                  <p className="text-sm text-foreground/80">You lost none in that time.</p>
                ) : (
                  <EmptyState title="No deals closed yet" body="This fills in as deals are won or lost." />
                )}
              </Section>
              <Section
                title="Open deals by stage"
                subtitle={
                  <>
                    See them side by side on <Go to={boardPath(bid)}>the board</Go>.
                  </>
                }
              >
                <ByStage bid={bid} info={info} />
              </Section>
            </div>
          </>
        );
      }}
    </Loaded>
  );
}

function ByStage({ bid, info }: { bid: string; info: Overview }) {
  if (!info.stages.length)
    return (
      <p className="text-sm text-foreground/80">
        No open deals. <Go to={tabPath(bid, "deals")}>Add one</Go>
      </p>
    );
  const most = Math.max(1, ...info.stages.map((s) => s.count));
  const several = info.boards > 1 && new Set(info.stages.map((s) => s.pipeline)).size > 1;
  return (
    <ul className="space-y-3">
      {info.stages.map((s) => (
        <li key={`${s.pipeline} ${s.stage} ${s.currency}`}>
          <div className="mb-1 flex items-baseline justify-between gap-4 text-sm">
            <span>{several ? `${s.stage}, ${s.pipeline}` : s.stage}</span>
            <span className="shrink-0 text-muted-foreground tabular">
              {`${deals(s.count)}, ${formatMoney(s.value_minor, s.currency)}`}
            </span>
          </div>
          <Bar share={s.count / most} />
        </li>
      ))}
    </ul>
  );
}
