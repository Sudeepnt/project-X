/** One test: how each price is doing, what it says so far, and the two decisions: end it, and use the winner. */
import { DataTable, Section } from "@/components/kit";
import { Badge, Button } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate, formatNumber, formatPercent, sentence } from "@/lib/format";
import { useAction } from "@/lib/queries";
import type { Arm, Plan, PriceTest } from "./types";
import { TESTS, usd } from "./words";

const armName = (a: Arm | undefined): string => (a ? `${usd(a.price_usd_month)} a month` : "");

/** What the numbers say, in one sentence. */
function says(t: PriceTest): string {
  const [today] = t.arms;
  const best = t.arms.find((a) => a.name === t.winner);
  if (t.status !== "running") {
    if (t.applied) return `New businesses pay ${armName(best)}.`;
    if (best && best.name === today?.name) return `Ended. Today's price stays.`;
    return `Ended. ${armName(best)} won, and nobody pays it yet.`;
  }
  if (t.arms.some((a) => a.visitors < t.needed_per_price))
    return `Too early to say. Each price needs ${formatNumber(t.needed_per_price)} businesses to look at it first.`;
  if (t.ready && best) return `${armName(best)} brings in the most for each business that looks.`;
  return "Enough businesses have looked, but no price is clearly better yet.";
}

export function TestCard({ t, plan, name }: { t: PriceTest; plan: Plan | undefined; name: string }) {
  const running = t.status === "running";
  const today = t.arms[0];
  const best = t.arms.find((a) => a.name === t.winner);
  const moves = !!best && best.name !== today?.name;
  const end = useAction(
    (winner: string | undefined) => api.post(`${TESTS}/${t.test_id}/conclude`, winner ? { winner } : {}),
    {
      invalidate: [TESTS],
      success: "The test has ended",
    },
  );
  const use = useAction(() => api.post(`${TESTS}/${t.test_id}/apply`), {
    invalidate: [TESTS],
    success: `New businesses now pay ${armName(best)} for ${name}`,
  });
  const keep = async () => {
    const sure = await ask({
      title: "End the test and keep today's price?",
      body: `New businesses go back to seeing ${armName(today)}. A test that has ended can't be started again.`,
      confirmLabel: "End the test",
    });
    if (sure) end.mutate(today?.name);
  };
  const choose = async () => {
    const sure = await ask({
      title: `End the test with ${armName(best)} as the winner?`,
      body: "Everybody new sees today's price again until you choose to use the winner. A test that has ended can't be started again.",
      confirmLabel: "End the test",
    });
    if (sure) end.mutate(undefined);
  };
  const apply = async () => {
    const paying = plan?.paying_now ?? 0;
    const stay =
      paying === 0
        ? "Nobody pays for this plan yet."
        : paying === 1
          ? "The 1 business that pays for this plan now keeps its price."
          : `The ${formatNumber(paying)} businesses that pay for this plan now keep their price.`;
    const sure = await ask({
      title: `Make ${name} cost ${armName(best)} from now on?`,
      body: `Every business that takes this plan from now on sees and pays ${armName(best)} instead of ${usd(plan?.price_usd_month ?? today?.price_usd_month ?? 0)}. ${stay}`,
      confirmLabel: "Change the price",
    });
    if (sure) use.mutate();
  };
  const when = running
    ? `Started ${formatDate(t.started_at)}`
    : `From ${formatDate(t.started_at)} to ${formatDate(t.concluded_at)}`;
  return (
    <Section
      title={name}
      subtitle={when}
      action={
        <Badge tone={running ? "accent" : t.applied ? "good" : "neutral"}>
          {running ? "Running" : t.applied ? "Price in use" : t.status === "concluded" ? "Ended" : sentence(t.status)}
        </Badge>
      }
      flush
    >
      <DataTable
        label={`Prices tested for ${name}`}
        rows={t.arms}
        rowKey={(a) => a.name}
        columns={[
          {
            header: "Price",
            cell: (a) => (
              <span className="block">
                <span className="block font-medium">{armName(a)}</span>
                {a.name === today?.name ? (
                  <span className="block text-[13px] font-normal text-muted-foreground">The price when it started</span>
                ) : a.charges_this_price ? null : (
                  <span className="block text-[13px] font-normal text-warning">Shown, but not charged</span>
                )}
              </span>
            ),
          },
          { header: "Looked", align: "right", cell: (a) => formatNumber(a.visitors) },
          {
            header: "Took the plan",
            align: "right",
            cell: (a) => (a.visitors ? `${formatNumber(a.subscribed)} (${formatPercent(a.conversion)})` : "0"),
          },
          { header: "Brings in, for each that looked", align: "right", cell: (a) => usd(a.revenue_per_visitor_usd) },
          {
            header: "Chance it is best",
            align: "right",
            cell: (a) => (a.visitors ? formatPercent(a.chance_best, 0) : "Not known"),
          },
        ]}
      />
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-5 py-4">
        <p className="min-w-0 text-sm">{says(t)}</p>
        {running ? (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={end.isPending} onClick={keep}>
              End it, keep today's price
            </Button>
            {t.ready && moves ? (
              <Button size="sm" variant="primary" disabled={end.isPending} onClick={choose}>
                End it with the winner
              </Button>
            ) : null}
          </div>
        ) : moves && !t.applied ? (
          best?.charges_this_price ? (
            <Button size="sm" variant="primary" loading={use.isPending} onClick={apply}>
              Use this price
            </Button>
          ) : (
            <p className="text-[13px] text-muted-foreground">
              It can't be used: it has no product at the payments company, so nobody would be charged it. Test it again
              with one.
            </p>
          )
        ) : null}
      </div>
    </Section>
  );
}
