/**
 * The charts, drawn the way Panelo draws them: the lines stretch to their box, the dots, the words and the small card
 * are ordinary page elements laid over them at the same fractions, so they stay sharp at any width. One scale per
 * chart, colours only from the checked chart tokens, words always in text colours. The arrow keys walk the line too.
 */

import { ArrowRight } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useId, useLayoutEffect, useRef, useState } from "react";
import { Delta } from "@/components/ui";
import { cn } from "@/lib/cn";
import { stageLabel } from "@/lib/stages";

/** Four evenly spaced ticks on round numbers (1, 2, 2.5 or 5 times a power of ten). */
export function niceTicks(dataMax: number, count = 4): number[] {
  const raw = Math.max(dataMax, 0) / count || 1;
  const exp = 10 ** Math.floor(Math.log10(raw));
  const f = raw / exp;
  const step = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * exp;
  return Array.from({ length: count + 1 }, (_, i) => i * step);
}

export interface Series {
  key: string;
  label: string;
  values: (number | null)[];
  color?: string; // a CSS variable, e.g. "var(--chart-1)"
  /** For the time before, a plan, a forecast. */
  dashed?: boolean;
  area?: boolean;
}

const VW = 1000;
const VH = 300;

/** The line through the points; a missing value breaks it. */
function pathOf(values: (number | null)[], x: (i: number) => number, y: (v: number) => number): string {
  let d = "";
  let pen = false;
  values.forEach((v, i) => {
    if (v != null) d += `${pen ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`;
    pen = v != null;
  });
  return d;
}
/** The same line closed down to the ground, one shape per unbroken run. */
function areaOf(values: (number | null)[], x: (i: number) => number, y: (v: number) => number, ground: number): string {
  let d = "";
  let start = -1;
  values.forEach((v, i) => {
    if (v == null) return;
    if (start < 0) start = i;
    d += `${start === i ? "M" : "L"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`;
    if (values[i + 1] == null) {
      d += `L${x(i).toFixed(1)} ${ground}L${x(start).toFixed(1)} ${ground}Z`;
      start = -1;
    }
  });
  return d;
}

export function LineChart({
  labels,
  series,
  band,
  height = 224,
  format = (v) => String(Math.round(v)),
  formatLabel = (l) => l,
  target,
}: {
  labels: string[];
  series: Series[];
  band?: { low: (number | null)[]; high: (number | null)[]; label: string };
  height?: number;
  format?: (v: number) => string;
  formatLabel?: (l: string) => string;
  target?: { value: number; label: string };
}) {
  const gradient = `line-${useId().replace(/[^\w-]/g, "")}`;
  const plot = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = plot.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => setWidth(Math.floor(entry?.contentRect.width ?? 0)));
    ro.observe(el);
    setWidth(el.clientWidth);
    return () => ro.disconnect();
  }, []);

  const all = [...series.flatMap((s) => s.values), ...(band?.high ?? []), target?.value ?? 0].filter(
    (v): v is number => v != null,
  );
  const ticks = niceTicks(Math.max(...all, 0));
  const max = ticks[ticks.length - 1] ?? 1;
  const last = Math.max(labels.length - 1, 0);
  const x = (i: number) => (last ? (i / last) * VW : VW / 2);
  const y = (v: number) => (1 - v / max) * VH;
  const left = (i: number) => `${(x(i) / VW) * 100}%`;
  const top = (v: number) => `${(y(v) / VH) * 100}%`;
  const color = (s: Series, i: number) => s.color ?? `var(--chart-${i + 1})`;
  const clamp = (i: number) => Math.min(last, Math.max(0, i));
  // At rest the dots stand on the newest point there is.
  const newest = Math.max(0, ...series.map((s) => s.values.findLastIndex((v) => v != null)));
  const index = clamp(hover ?? newest);

  const track = (clientX: number) => {
    const box = plot.current?.getBoundingClientRect();
    if (box?.width) setHover(clamp(Math.round(((clientX - box.left) / box.width) * last)));
  };
  const onKeyDown = (e: KeyboardEvent) => {
    const next = ({ ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: last } as Record<string, number>)[e.key];
    if (next === undefined) return;
    e.preventDefault();
    setHover(clamp(next));
  };

  const say = (v: number | null | undefined) => (v == null ? "—" : format(v));
  // The words under the line count back from the newest, so the newest always has its name.
  const every = Math.max(1, Math.ceil(labels.length / Math.max(Math.floor(width / 76), 2)));
  const named = labels.map((_, i) => i).filter((i) => (last - i) % every === 0);
  const at = (x(index) / VW) * 100;
  const bandPath = band
    ? (() => {
        const points = band.high
          .map((v, i) => (v == null || band.low[i] == null ? null : i))
          .filter((i): i is number => i != null);
        if (points.length < 2) return "";
        const up = points.map((i) => `${x(i).toFixed(1)} ${y(band.high[i] as number).toFixed(1)}`);
        const down = [...points].reverse().map((i) => `${x(i).toFixed(1)} ${y(band.low[i] as number).toFixed(1)}`);
        return `M${[...up, ...down].join("L")}Z`;
      })()
    : "";
  const legend = series.length > 1 || !!band;
  // The dashed ones lie under the others.
  const order = series.map((s, i) => ({ s, i })).sort((a, b) => Number(!!b.s.dashed) - Number(!!a.s.dashed));

  return (
    <div className="w-full select-none">
      {legend ? (
        <ul className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {series.map((s, i) => (
            <li key={s.key} className="flex items-center gap-1.5">
              <Dash color={color(s, i)} dashed={s.dashed} />
              {s.label}
            </li>
          ))}
          {band ? (
            <li className="flex items-center gap-1.5">
              <span aria-hidden className="h-2 w-3 rounded-[2px] bg-chart-1/20" />
              {band.label}
            </li>
          ) : null}
        </ul>
      ) : null}
      <div className="flex gap-3">
        <div
          ref={plot}
          role="slider"
          tabIndex={0}
          aria-label={series.map((s) => s.label).join(", ")}
          aria-orientation="horizontal"
          aria-valuemin={0}
          aria-valuemax={last}
          aria-valuenow={index}
          aria-valuetext={`${formatLabel(labels[index] ?? "")}: ${series.map((s) => `${s.label} ${say(s.values[index])}`).join(", ")}`}
          onPointerDown={(e) => track(e.clientX)}
          onPointerMove={(e) => track(e.clientX)}
          onPointerLeave={() => setHover(null)}
          onBlur={() => setHover(null)}
          onKeyDown={onKeyDown}
          // A swipe up or down still scrolls the page; one to the side walks the line.
          className="relative min-w-0 flex-1 cursor-crosshair touch-pan-y rounded-sm outline-offset-4"
          style={{ height: height - 24 }}
        >
          <svg
            viewBox={`0 0 ${VW} ${VH}`}
            preserveAspectRatio="none"
            className="absolute inset-0 size-full overflow-visible"
            aria-hidden="true"
          >
            <defs>
              {series.map((s, i) => (
                <linearGradient
                  key={s.key}
                  id={`${gradient}-${i}`}
                  x1="0"
                  y1="0"
                  x2="0"
                  y2={VH}
                  gradientUnits="userSpaceOnUse"
                >
                  <stop offset="0" stopColor={color(s, i)} stopOpacity="0.18" />
                  <stop offset="1" stopColor={color(s, i)} stopOpacity="0" />
                </linearGradient>
              ))}
            </defs>
            {ticks.map((t) => (
              <line
                key={t}
                x1={0}
                x2={VW}
                y1={y(t)}
                y2={y(t)}
                stroke="var(--border)"
                strokeDasharray={t ? "2 4" : undefined}
                vectorEffect="non-scaling-stroke"
              />
            ))}
            {bandPath ? <path d={bandPath} fill="var(--chart-1)" opacity={0.12} /> : null}
            {target ? (
              <line
                x1={0}
                x2={VW}
                y1={y(target.value)}
                y2={y(target.value)}
                stroke="var(--foreground)"
                strokeOpacity={0.45}
                strokeDasharray="6 4"
                vectorEffect="non-scaling-stroke"
              />
            ) : null}
            {series.map((s, i) =>
              s.area ? <path key={s.key} d={areaOf(s.values, x, y, VH)} fill={`url(#${gradient}-${i})`} /> : null,
            )}
            {order.map(({ s, i }) => (
              <path
                key={s.key}
                d={pathOf(s.values, x, y)}
                fill="none"
                stroke={color(s, i)}
                strokeWidth={s.dashed ? 1.5 : 2}
                strokeDasharray={s.dashed ? "4 4" : undefined}
                strokeLinejoin="round"
                strokeLinecap="round"
                vectorEffect="non-scaling-stroke"
              />
            ))}
            {hover !== null ? (
              <line
                x1={x(index)}
                x2={x(index)}
                y1={0}
                y2={VH}
                stroke="var(--foreground)"
                strokeOpacity={0.25}
                vectorEffect="non-scaling-stroke"
              />
            ) : null}
          </svg>
          {target ? (
            <span
              className="absolute end-0 -translate-y-full pb-0.5 text-[11px] text-muted-foreground"
              style={{ top: top(target.value) }}
            >
              {target.label}
            </span>
          ) : null}
          {order.map(({ s, i }) => {
            const v = s.values[index];
            return v == null ? null : (
              <span
                key={s.key}
                aria-hidden
                className={cn(
                  "absolute -translate-x-1/2 -translate-y-1/2 rounded-full border-2",
                  s.dashed ? "size-2 bg-card" : "size-3 border-card shadow-sm",
                )}
                style={{
                  left: left(index),
                  top: top(v),
                  ...(s.dashed ? { borderColor: color(s, i) } : { background: color(s, i) }),
                }}
              />
            );
          })}
          {hover !== null ? (
            <div
              aria-hidden
              className="pointer-events-none absolute top-1 z-10 w-44 rounded-lg bg-popover p-2.5 text-popover-foreground shadow-md ring-1 ring-border"
              style={{
                left:
                  at > 50 ? `max(0px, calc(${at}% - 11rem - 12px))` : `min(calc(100% - 11rem), calc(${at}% + 12px))`,
              }}
            >
              <p className="text-[11px] font-medium text-muted-foreground">{formatLabel(labels[index] ?? "")}</p>
              <dl className="mt-1.5 flex flex-col gap-1 text-xs">
                {series.map((s, i) => (
                  <div key={s.key} className="flex items-center justify-between gap-3">
                    <dt className="flex min-w-0 items-center gap-1.5 text-muted-foreground">
                      <Dash color={color(s, i)} dashed={s.dashed} />
                      <span className="truncate">{s.label}</span>
                    </dt>
                    <dd className={cn("tabular", s.dashed ? "text-muted-foreground" : "font-semibold")}>
                      {say(s.values[index])}
                    </dd>
                  </div>
                ))}
                {band && band.low[index] != null ? (
                  <div className="flex items-center justify-between gap-3 border-t border-border pt-1 text-muted-foreground">
                    <dt>{band.label}</dt>
                    <dd className="tabular">
                      {say(band.low[index])}–{say(band.high[index])}
                    </dd>
                  </div>
                ) : null}
              </dl>
            </div>
          ) : null}
        </div>
        <div aria-hidden className="relative w-11 shrink-0 text-[11px] text-muted-foreground tabular">
          {ticks.map((t) => (
            <span key={t} className="absolute start-0 -translate-y-1/2 whitespace-nowrap" style={{ top: top(t) }}>
              {format(t)}
            </span>
          ))}
        </div>
      </div>
      <div aria-hidden className="relative me-14 mt-2 h-4 text-[11px] text-muted-foreground">
        {named.map((i) => (
          <span
            key={labels[i]}
            className={cn(
              "absolute whitespace-nowrap",
              last === 0 || (i !== last && i !== 0) ? "-translate-x-1/2" : i === last ? "-translate-x-full" : "",
            )}
            style={{ left: left(i) }}
          >
            {formatLabel(labels[i] ?? "")}
          </span>
        ))}
      </div>
    </div>
  );
}

function Dash({ color, dashed }: { color: string; dashed?: boolean }) {
  return (
    <span
      aria-hidden
      className={cn("w-3.5 shrink-0", dashed ? "border-t-2 border-dashed" : "h-0.5 rounded-full")}
      style={dashed ? { borderColor: color } : { background: color }}
    />
  );
}

/** A line with no words, for the foot of a card: where a number has been. */
export function Sparkline({
  values,
  color = "var(--chart-1)",
  height = 36,
}: {
  values: number[];
  color?: string;
  height?: number;
}) {
  const gradient = `spark-${useId().replace(/[^\w-]/g, "")}`;
  if (values.length < 2) return <div aria-hidden style={{ height }} />;
  const max = Math.max(...values, 0) || 1;
  const x = (i: number) => (i / (values.length - 1)) * 100;
  const y = (v: number) => height - 1.5 - (v / max) * (height - 4);
  return (
    <svg
      viewBox={`0 0 100 ${height}`}
      preserveAspectRatio="none"
      className="block w-full overflow-visible"
      style={{ height }}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={color} stopOpacity="0.2" />
          <stop offset="1" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={areaOf(values, x, y, height)} fill={`url(#${gradient})`} />
      <path
        d={pathOf(values, x, y)}
        fill="none"
        stroke={color}
        strokeWidth={1.5}
        strokeLinejoin="round"
        strokeLinecap="round"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

/** Horizontal bars with direct labels; hover shows the exact value. Magnitude = one hue. */
export function Bars({
  rows,
  format = (v) => String(Math.round(v)),
  color = "var(--chart-1)",
}: {
  rows: { label: ReactNode; value: number; hint?: string }[];
  format?: (v: number) => string;
  color?: string;
}) {
  const max = Math.max(...rows.map((r) => r.value), 1);
  return (
    <ul className="space-y-2.5">
      {rows.map((r, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: rows are positional
        <li key={i} className="group" title={r.hint}>
          <div className="mb-1 flex items-center justify-between gap-3 text-[13px]">
            <span className="flex min-w-0 items-center gap-2 text-foreground/80">{r.label}</span>
            <span className="tabular font-medium text-foreground">{format(r.value)}</span>
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full transition-[width] duration-500 group-hover:brightness-110"
              style={{ width: `${Math.max((r.value / max) * 100, r.value > 0 ? 2 : 0)}%`, background: color }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** The funnel: bar length = how many reached each stage; conversion printed between stages. */
export function FunnelChart({
  stages,
}: {
  stages: { stage: string; reached: number; count: number; conversion_to_next: number | null }[];
}) {
  const max = Math.max(...stages.map((s) => s.reached), 1);
  return (
    <ol className="space-y-1">
      {stages.map((s, i) => {
        const share = Math.max((s.reached / max) * 100, s.reached ? 1.5 : 0);
        return (
          <li key={s.stage}>
            <div className="flex items-center gap-3">
              <span className="w-28 shrink-0 text-[13px] text-foreground/80">{stageLabel(s.stage)}</span>
              <div
                className="relative h-7 flex-1 overflow-hidden rounded-md bg-muted"
                title={`${s.count} now at “${stageLabel(s.stage)}”; ${s.reached} reached it`}
              >
                <div
                  className="h-full rounded-md transition-[width] duration-500"
                  style={{ width: `${share}%`, background: "var(--chart-1)" }}
                />
                <span
                  className="tabular absolute inset-y-0 flex items-center px-2.5 text-xs font-medium"
                  style={share > 85 ? { right: `${100 - share}%`, color: "var(--card)" } : { left: `${share}%` }}
                >
                  {s.reached.toLocaleString()}
                </span>
              </div>
              <span className="w-14 shrink-0 text-right text-xs tabular text-muted-foreground">
                {s.count.toLocaleString()} now
              </span>
            </div>
            {s.conversion_to_next != null && i < stages.length - 1 ? (
              <div className="ms-[124px] py-0.5 text-xs text-muted-foreground tabular">
                ↓ {(s.conversion_to_next * 100).toFixed(0)}%
              </div>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}

/** A number on a card with where it has been under it. The arrow says up or down; the colour, whether that is good. */
export function StatTile({
  label,
  value,
  delta,
  hint,
  spark,
  icon,
  className,
}: {
  label: string;
  value: ReactNode;
  delta?: { value: string; good: boolean; up?: boolean } | null;
  hint?: ReactNode;
  spark?: number[];
  icon?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex h-full flex-col overflow-hidden rounded-xl bg-card ring-1 ring-border", className)}>
      <div className="px-4 pt-3.5 pb-3">
        <p className="flex min-h-5 items-center gap-1.5 text-[13px] text-muted-foreground [&_svg]:size-[15px]">
          {icon}
          <span className="min-w-0">{label}</span>
        </p>
        <p className="mt-1 flex flex-wrap items-center gap-x-2 text-[22px] leading-8 font-semibold tracking-[-0.02em] tabular">
          {value}
          {delta ? (
            <Delta up={delta.up ?? delta.good} good={delta.good}>
              {delta.value}
            </Delta>
          ) : null}
        </p>
        {hint ? <p className="mt-0.5 text-[13px] text-muted-foreground">{hint}</p> : null}
      </div>
      {spark && spark.length > 1 ? (
        <div className="mt-auto">
          <Sparkline values={spark} height={34} />
        </div>
      ) : null}
    </div>
  );
}

/**
 * A number in its own small sheet with one line under it: what it was before, or what it means. Panelo's card from the
 * social dashboard. It either leads somewhere (wrap it in a link) or, with `onPick`, chooses what the chart below shows.
 */
export function NumberCard({
  label,
  value,
  delta,
  foot,
  icon,
  spark,
  picked,
  onPick,
  leads,
}: {
  label: string;
  value: ReactNode;
  delta?: { value: string; good: boolean; up?: boolean } | null;
  foot?: ReactNode;
  icon?: ReactNode;
  spark?: number[];
  picked?: boolean;
  onPick?: () => void;
  /** It opens a page: an arrow says so. */
  leads?: boolean;
}) {
  const inside = (
    <>
      <span
        className={cn(
          "block overflow-hidden rounded-[10px] bg-card shadow-xs ring-1 transition-shadow",
          picked ? "ring-foreground/70" : "ring-border",
        )}
      >
        <span className="flex items-start justify-between gap-2 px-3.5 pt-3 pb-2.5">
          <span className="min-w-0">
            <span className="block text-[13px] leading-5 text-muted-foreground">{label}</span>
            <span className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[22px] leading-8 font-semibold tracking-[-0.02em] text-foreground tabular">
              {value}
              {delta ? (
                <Delta up={delta.up ?? delta.good} good={delta.good}>
                  {delta.value}
                </Delta>
              ) : null}
            </span>
          </span>
          {icon ? (
            <span
              aria-hidden
              className="hidden size-8 shrink-0 items-center justify-center rounded-lg text-foreground/70 ring-1 ring-border sm:flex [&_svg]:size-4"
            >
              {icon}
            </span>
          ) : null}
        </span>
        {spark && spark.length > 1 ? <Sparkline values={spark} height={28} /> : null}
      </span>
      <span className="flex min-h-9 flex-1 items-center justify-between gap-2 px-3 pt-1 text-[13px] leading-[18px] text-muted-foreground">
        <span className="min-w-0">{foot}</span>
        {leads ? (
          <ArrowRight className="size-4 shrink-0 transition-transform group-hover:translate-x-0.5" aria-hidden />
        ) : null}
      </span>
    </>
  );
  const box = "group flex h-full w-full flex-col rounded-[14px] bg-muted p-1 text-start ring-1 ring-border";
  return onPick ? (
    <button type="button" aria-pressed={picked} onClick={onPick} className={box}>
      {inside}
    </button>
  ) : (
    <span className={box}>{inside}</span>
  );
}
