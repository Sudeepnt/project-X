/**
 * Where the open deals stand, as Panelo draws a pipeline: a block per step, as wide as the money in it, cut into its
 * deals, and filled as high as deals at that step are usually won.
 */
import { Card } from "@/components/ui";
import { stepColor, stepTone } from "@/components/ui/marks";
import { formatMoney, formatNumber, formatPercent } from "@/lib/format";
import { useBoards } from "./data";
import { decisionsPath } from "./links";
import { Go } from "./parts";
import type { Board, Overview } from "./types";

/** The colour of a step: its place among the open steps of its own board. */
export function useSteps(bid: string) {
  const boards = useBoards(bid).data?.items ?? [];
  return (pipeline: string, key: string) => {
    const open = (boards.find((b) => b.id === pipeline) as Board | undefined)?.stages.filter((s) => s.kind === "open");
    const at = open?.findIndex((s) => s.key === key) ?? -1;
    return { tone: stepTone(at), chance: at < 0 ? undefined : open?.[at]?.probability };
  };
}

export function PipelineTop({ bid, info }: { bid: string; info: Overview }) {
  const step = useSteps(bid);
  const [own, ...others] = info.open_value;
  const currency = own?.currency ?? info.currency;
  const money = (v: number) => formatMoney(v, currency, { compact: v >= 1e8 });
  const stages = info.stages.filter((s) => s.currency === currency && s.count);
  const several = new Set(stages.map((s) => s.pipeline_id)).size > 1;
  const likely = Math.round(stages.reduce((n, s) => n + s.value_minor * s.probability, 0));
  const facts = [
    `${money(likely)} likely to come in`,
    info.closing_this_month
      ? `${formatNumber(info.closing_this_month)} expected this month`
      : "none expected this month",
    others.length ? `and ${others.map((o) => formatMoney(o.value_minor, o.currency)).join(", ")} in other money` : null,
  ].filter(Boolean);
  return (
    <Card className="mb-4 p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-3">
        <div className="min-w-0">
          <h2 className="text-2xl leading-8 font-semibold tracking-[-0.02em] tabular">
            {money(own?.value_minor ?? 0)}{" "}
            <span className="text-muted-foreground">
              in {info.open_deals === 1 ? "1 open deal" : `${formatNumber(info.open_deals)} open deals`}
            </span>
          </h2>
          <p className="mt-0.5 text-[13px] text-muted-foreground">{facts.join(" · ")}</p>
        </div>
        <dl className="flex gap-6 text-[13px]">
          <div>
            <dt className="text-muted-foreground">Deals you win</dt>
            <dd className="mt-0.5 text-base font-semibold tabular">
              {info.closed ? formatPercent(info.win_rate, 0) : "—"}
              <span className="ms-1.5 text-[13px] font-normal text-muted-foreground">
                {info.closed ? `of ${formatNumber(info.closed)} closed` : "none closed yet"}
              </span>
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Waiting for your yes</dt>
            <dd className="mt-0.5 text-base font-semibold tabular">
              {info.waiting_for_yes ? (
                <Go to={decisionsPath(bid)} className="font-semibold">
                  {formatNumber(info.waiting_for_yes)}
                </Go>
              ) : (
                "0"
              )}
            </dd>
          </div>
        </dl>
      </div>
      {stages.length ? (
        <ul className="mt-5 grid grid-cols-2 gap-x-2 gap-y-4 sm:flex">
          {stages.map((s) => {
            const { tone } = step(s.pipeline_id, s.key);
            const cuts = Math.min(s.count, 8);
            return (
              <li
                key={s.pipeline_id + s.key}
                className="min-w-0 sm:min-w-28 sm:basis-0"
                style={{ flexGrow: Math.max(1, Math.sqrt(s.value_minor)) }}
                title={`${s.stage}: about ${formatPercent(s.probability, 0)} of deals here are won`}
              >
                <p className="flex min-w-0 items-center gap-1.5 text-[13px]">
                  <span aria-hidden className="size-2 shrink-0 rounded-full" style={{ background: stepColor(tone) }} />
                  <span className="truncate font-medium">{s.stage}</span>
                  <span className="shrink-0 text-muted-foreground tabular">{money(s.value_minor)}</span>
                </p>
                <div aria-hidden className="mt-2 flex h-12 gap-0.5 overflow-hidden rounded-lg">
                  {Array.from({ length: cuts }, (_, i) => (
                    <span
                      // biome-ignore lint/suspicious/noArrayIndexKey: slices of a drawing
                      key={i}
                      className="relative flex-1"
                      style={{ background: `color-mix(in oklab, ${stepColor(tone)} 20%, var(--card))` }}
                    >
                      <span
                        className="absolute inset-x-0 bottom-0"
                        style={{ background: stepColor(tone), height: `${Math.max(6, s.probability * 100)}%` }}
                      />
                    </span>
                  ))}
                </div>
                <p className="mt-1.5 truncate text-xs text-muted-foreground">
                  {s.count === 1 ? "1 deal" : `${formatNumber(s.count)} deals`}
                  {several ? ` · ${s.pipeline}` : ""}
                </p>
              </li>
            );
          })}
        </ul>
      ) : null}
    </Card>
  );
}
