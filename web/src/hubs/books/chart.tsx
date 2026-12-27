/** The next weeks of cash as a picture: one line for cash, small bars for money in and out, and the same numbers as a table. */
import { useState } from "react";
import { cn } from "@/lib/cn";
import { formatMoney } from "@/lib/format";
import type { Week } from "./types";
import { day } from "./words";

const W = 720;
const LINE_H = 170;
const BAR_H = 64;
const PAD = 10;

function Swatch({ color, label }: { color: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="size-2.5 rounded-[3px]" style={{ background: color }} aria-hidden />
      {label}
    </span>
  );
}

export function CashChart({ weeks, currency, start }: { weeks: Week[]; currency: string; start: number }) {
  const lowest = weeks.reduce((at, w, i) => (w.closing < (weeks[at]?.closing ?? 0) ? i : at), 0);
  const [active, setActive] = useState<number | null>(null);
  if (!weeks.length) return null;
  const shown = weeks[active ?? lowest] as Week;
  const money = (n: number) => formatMoney(n, currency);

  const values = [start, ...weeks.map((w) => w.closing)];
  const top = Math.max(...values, 0);
  const bottom = Math.min(...values, 0);
  const span = top - bottom || 1;
  const step = W / weeks.length;
  const x = (i: number) => step * i + step / 2;
  const y = (v: number) => PAD + ((top - v) / span) * (LINE_H - PAD * 2);
  const points = weeks.map((w, i) => `${x(i).toFixed(1)},${y(w.closing).toFixed(1)}`);
  const line = `M${points.join(" L")}`;
  const area = `${line} L${x(weeks.length - 1).toFixed(1)},${y(0).toFixed(1)} L${x(0).toFixed(1)},${y(0).toFixed(1)} Z`;

  const biggest = Math.max(1, ...weeks.map((w) => Math.max(w.inflow, w.outflow)));
  const bar = (v: number) => (v > 0 ? Math.max(2, (v / biggest) * (BAR_H - 6)) : 0);
  const bw = Math.min(14, step / 2 - 3);
  const labels = [0, Math.floor((weeks.length - 1) / 2), weeks.length - 1];

  return (
    <div>
      <p className="mb-3 min-h-10 text-[13px] text-foreground/80" aria-live="polite">
        <span className="font-medium text-foreground">Week of {day(shown.week_start)}:</span> cash at the end{" "}
        <span className={cn("font-medium tabular", shown.closing < 0 ? "text-destructive" : "text-foreground")}>
          {money(shown.closing)}
        </span>
        , money in <span className="tabular">{money(shown.inflow)}</span>, money out{" "}
        <span className="tabular">{money(shown.outflow)}</span>
        {active === null ? <span className="text-muted-foreground"> (the lowest week)</span> : null}
      </p>
      <div className="relative">
        <svg
          viewBox={`0 0 ${W} ${LINE_H}`}
          className="block h-auto w-full"
          role="img"
          aria-label="Cash at the end of each of the next weeks. The same numbers are in the table below."
        >
          <line
            x1="0"
            x2={W}
            y1={y(0)}
            y2={y(0)}
            stroke="var(--input)"
            strokeWidth="1"
            vectorEffect="non-scaling-stroke"
          />
          {top > 0 ? (
            <line
              x1="0"
              x2={W}
              y1={y(top)}
              y2={y(top)}
              stroke="var(--border)"
              strokeWidth="1"
              vectorEffect="non-scaling-stroke"
            />
          ) : null}
          <path d={area} fill="var(--chart-1)" opacity="0.08" />
          <path
            d={line}
            fill="none"
            stroke="var(--chart-1)"
            strokeWidth="2"
            strokeLinejoin="round"
            strokeLinecap="round"
            vectorEffect="non-scaling-stroke"
          />
          <line
            x1={x(active ?? lowest)}
            x2={x(active ?? lowest)}
            y1="0"
            y2={LINE_H}
            stroke="var(--input)"
            strokeWidth="1"
            vectorEffect="non-scaling-stroke"
          />
          <circle
            cx={x(active ?? lowest)}
            cy={y(shown.closing)}
            r="5"
            fill={shown.closing < 0 ? "var(--destructive)" : "var(--chart-1)"}
            stroke="var(--card)"
            strokeWidth="2"
          />
        </svg>
        <svg viewBox={`0 0 ${W} ${BAR_H}`} className="mt-2 block h-auto w-full" aria-hidden>
          <line
            x1="0"
            x2={W}
            y1={BAR_H - 1}
            y2={BAR_H - 1}
            stroke="var(--input)"
            strokeWidth="1"
            vectorEffect="non-scaling-stroke"
          />
          {weeks.map((w, i) => (
            <g key={w.week_start}>
              <rect
                x={x(i) - bw - 1}
                y={BAR_H - 1 - bar(w.inflow)}
                width={bw}
                height={bar(w.inflow)}
                rx="3"
                fill="var(--chart-1)"
              />
              <rect
                x={x(i) + 1}
                y={BAR_H - 1 - bar(w.outflow)}
                width={bw}
                height={bar(w.outflow)}
                rx="3"
                fill="var(--chart-2)"
              />
            </g>
          ))}
        </svg>
        {/* One column per week: point at it, tab to it or tap it to read that week above. */}
        <div className="absolute inset-0 flex">
          {weeks.map((w, i) => (
            <button
              key={w.week_start}
              type="button"
              aria-label={`Week of ${day(w.week_start)}: cash ${money(w.closing)}, money in ${money(w.inflow)}, money out ${money(w.outflow)}`}
              className={cn(
                "h-full flex-1 rounded-md focus-visible:outline-2 focus-visible:outline-ring",
                active === i && "bg-muted",
              )}
              onMouseEnter={() => setActive(i)}
              onMouseLeave={() => setActive(null)}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
              onClick={() => setActive(i)}
            />
          ))}
        </div>
      </div>
      <div className="mt-1.5 flex justify-between text-xs text-muted-foreground">
        {labels.map((i) => (
          <span key={i}>{day(weeks[i]?.week_start)}</span>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-foreground/80">
        <Swatch color="var(--chart-1)" label="Cash at the end of the week (line), money in (bars)" />
        <Swatch color="var(--chart-2)" label="Money out" />
      </div>
      <details className="mt-4 text-[13px]">
        <summary className="cursor-pointer font-medium text-link">Week by week, as numbers</summary>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-xs tabular sm:text-[13px]" aria-label="The next weeks of cash">
            <thead>
              <tr className="eyebrow text-muted-foreground">
                <th scope="col" className="py-1.5 text-start font-normal">
                  Week of
                </th>
                <th scope="col" className="py-1.5 ps-2 text-end font-normal">
                  Money in
                </th>
                <th scope="col" className="py-1.5 ps-2 text-end font-normal">
                  Money out
                </th>
                <th scope="col" className="py-1.5 ps-2 text-end font-normal">
                  Cash at the end
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border border-t border-border">
              {weeks.map((w) => (
                <tr key={w.week_start}>
                  <td className="py-1.5">{day(w.week_start)}</td>
                  <td className="py-1.5 ps-2 text-end">{money(w.inflow)}</td>
                  <td className="py-1.5 ps-2 text-end">{money(w.outflow)}</td>
                  <td className={cn("py-1.5 ps-2 text-end", w.closing < 0 && "text-destructive")}>
                    {money(w.closing)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}

/** Two amounts side by side as bars (this month and last, plan and actual), each with its number. */
export function Bars({
  rows,
  currency,
}: {
  rows: { label: string; value: number; tone?: "muted" }[];
  currency: string;
}) {
  const biggest = Math.max(1, ...rows.map((r) => Math.abs(r.value)));
  return (
    <ul className="space-y-2">
      {rows.map((r) => (
        <li key={r.label} className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-3 text-[13px]">
          <span className="truncate text-foreground/80">{r.label}</span>
          <span className="h-2.5 rounded-full bg-muted" aria-hidden>
            <span
              className="block h-full rounded-full"
              style={{
                width: `${Math.max(r.value ? 2 : 0, (Math.abs(r.value) / biggest) * 100)}%`,
                background: r.tone === "muted" ? "var(--muted-foreground)" : "var(--chart-1)",
                opacity: r.tone === "muted" ? 0.45 : 1,
              }}
            />
          </span>
          <span className={cn("tabular", r.value < 0 && "text-destructive")}>{formatMoney(r.value, currency)}</span>
        </li>
      ))}
    </ul>
  );
}
