/** What to expect: next month's income, what moves the business, and whether earlier forecasts came true. */
import { LineChart as Icon, RefreshCw } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, Loaded, Section } from "@/components/kit";
import { Button, EmptyState, Segmented } from "@/components/ui";
import { areaPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { formatDate, formatMoney, formatPercent } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import { decisionPath, Go, More, Notice, Pill, touched } from "./parts";
import type { Driver, Drivers, Forecast, Forecasts, Prediction, TrackRecord } from "./types";
import { driverValue, driverWord, forecastWord, madeOf, outOf100, partName, shown } from "./words";

function NextMonth({ bid }: { bid: string }) {
  const p = useApi<Prediction>(bpath(bid, "/brain/prediction"));
  return (
    <Section title="Next month's income" subtitle="From how similar businesses that share their numbers grew.">
      <Loaded query={p} rows={1}>
        {(x) =>
          x.ready ? (
            <>
              <p className="text-[22px] font-semibold tracking-[-0.02em] tabular">
                Around {formatMoney(x.likely_minor, x.currency)}
              </p>
              <p className="mt-1 text-sm text-foreground/80">
                It could land anywhere between {formatMoney(x.low_minor, x.currency)} and{" "}
                {formatMoney(x.high_minor, x.currency)}. Last month was {formatMoney(x.last_month_minor, x.currency)}.
              </p>
              <p className="mt-1 text-[13px] text-muted-foreground">
                An estimate, based on {x.based_on?.businesses ?? 0} businesses like yours.{" "}
                {(x.skill?.skill ?? 0) > 0
                  ? "So far it does better than guessing the same as last month."
                  : "It has not yet done better than guessing the same as last month."}
              </p>
            </>
          ) : (
            <p className="text-sm text-foreground/80">Too early to say. {x.why}</p>
          )
        }
      </Loaded>
    </Section>
  );
}

const isMoney = (d: Driver) => d.unit.startsWith("minor");

/** The server's own sentence; for amounts, how many records it rests on (its sentence counts the smallest coin). */
function driverNote(d: Driver): string {
  if (!isMoney(d) || d.status === "missing") return d.note;
  const n = d.quality?.observations ?? 0;
  return n === 1 ? "From one record" : `From ${n} records`;
}

function DriversSection({ bid }: { bid: string }) {
  const read = useApi<Drivers>(bpath(bid, "/strategy/drivers"));
  const columns: Column<Driver>[] = [
    {
      header: "What",
      cell: (d) => {
        const parts = madeOf(d.breakdown);
        return (
          <span>
            {d.label}
            <span className="block text-[13px] font-normal text-muted-foreground">{driverNote(d)}</span>
            {parts ? <span className="block text-[13px] font-normal text-muted-foreground">{parts}</span> : null}
          </span>
        );
      },
    },
    {
      header: "Usually",
      align: "right",
      cell: (d) => <span className="font-medium">{d.summary ? driverValue(d, d.summary.p50) : "—"}</span>,
    },
    {
      header: "Most of the time between",
      align: "right",
      cell: (d) => {
        if (!d.summary) return "—";
        const low = driverValue(d, d.summary.p10, true);
        const high = driverValue(d, d.summary.p90, true);
        return low === high ? "—" : `${low} and ${high}`;
      },
    },
    { header: "How sure", cell: (d) => <Pill word={driverWord(d.status)} /> },
  ];
  return (
    <Section
      title="What moves your business"
      subtitle="Measured from your own records, the latest weeks counting most."
      action={<Go to={areaPath(bid, "what-if")}>Try a what-if with these</Go>}
      flush
    >
      <Loaded query={read} rows={3}>
        {(d) => {
          const known = d.drivers.filter((x) => x.status !== "missing");
          const unknown = d.drivers.filter((x) => x.status === "missing");
          return (
            <>
              <div className="px-5">
                <Notice>
                  How far to trust this picture:{" "}
                  <span className="font-medium text-foreground">{outOf100(d.quality_score)}</span>. It grows as more
                  gets recorded.
                  {d.conditions_changed.length ? (
                    <span className="mt-1 block">
                      Something changed lately in {d.conditions_changed.map(partName).join(", ")}, so older weeks count
                      for less.
                    </span>
                  ) : null}
                </Notice>
              </div>
              <DataTable
                label="What moves your business"
                rows={known}
                columns={columns}
                rowKey={(x) => x.key}
                empty={
                  <EmptyState
                    title="Not enough history yet"
                    body="After a few weeks of leads, deals and invoices, the numbers behind your business show here."
                  />
                }
              />
              {unknown.length ? (
                <div className="border-t border-border px-5 py-4">
                  <More
                    label={
                      unknown.length === 1 ? "One more is not known yet" : `${unknown.length} more are not known yet`
                    }
                  >
                    <ul className="space-y-2 text-sm">
                      {unknown.map((x) => (
                        <li key={x.key}>
                          <span className="font-medium">{x.label}</span>
                          <span className="block text-[13px] text-muted-foreground">{x.note}</span>
                        </li>
                      ))}
                    </ul>
                  </More>
                </div>
              ) : null}
            </>
          );
        }}
      </Loaded>
    </Section>
  );
}

function recordText(t: TrackRecord): string {
  if (!t.checked) return "None has come due yet.";
  const hits = Math.round((t.hit_rate ?? 0) * t.checked);
  return `${hits} of ${t.checked} came true.`;
}

export function ForecastTable({ bid, items, currency }: { bid: string; items: Forecast[]; currency?: string }) {
  const columns: Column<Forecast>[] = [
    {
      header: "What was expected",
      cell: (f) => (
        <span>
          {f.label ?? partName(f.module)}
          <span className="block text-[13px] font-normal text-muted-foreground">
            {f.decision_id ? (
              <Go to={decisionPath(bid, f.decision_id)}>See what you said yes to</Go>
            ) : (
              partName(f.module)
            )}
          </span>
        </span>
      ),
    },
    {
      header: "From, to",
      cell: (f) => (
        <span className="tabular">
          {shown(f.baseline, f.unit, currency)} to {shown(f.expected, f.unit, currency)}
        </span>
      ),
    },
    { header: "How sure", align: "right", cell: (f) => formatPercent(f.confidence, 0) },
    { header: "By", cell: (f) => formatDate(f.due_at, { day: "numeric", month: "short", year: "numeric" }) },
    {
      header: "What happened",
      cell: (f) => (
        <span>
          <Pill word={forecastWord(f.status)} />
          {f.actual != null || f.note ? (
            <span className="mt-0.5 block text-[13px] text-muted-foreground">
              {f.actual != null ? `It reached ${shown(f.actual, f.unit, currency)}` : f.note}
            </span>
          ) : null}
        </span>
      ),
    },
  ];
  return (
    <DataTable
      label="Forecasts"
      rows={items}
      columns={columns}
      rowKey={(f) => f.id}
      empty={<EmptyState title="None of these" body="Pick another choice above." />}
    />
  );
}

function CameTrue({ bid }: { bid: string }) {
  const [status, setStatus] = useState("");
  const all = useApi<Forecasts>(bpath(bid, "/brain/forecasts"));
  const some = useApi<Forecasts>(status ? bpath(bid, `/brain/forecasts?status=${status}`) : null);
  const check = useAction(() => api.post<{ checked: unknown[] }>(bpath(bid, "/brain/forecasts/check")), {
    invalidate: touched(bid),
    success: (r) => {
      if (!r.checked.length) return "Checked. None has come due.";
      return r.checked.length === 1 ? "One forecast was checked" : `${r.checked.length} forecasts were checked`;
    },
  });
  return (
    <Section
      title="Did earlier forecasts come true?"
      subtitle="When something you said yes to promised a change in a number, the number is read again when its time is up."
      action={
        <Button
          size="sm"
          icon={<RefreshCw className="size-4" aria-hidden />}
          loading={check.isPending}
          onClick={() => check.mutate()}
        >
          Check now
        </Button>
      }
      flush
    >
      <Loaded query={all} rows={2}>
        {(f) =>
          f.items.length ? (
            <>
              <div className="space-y-1 px-5 pb-4 text-sm">
                <p className="font-medium">{recordText(f.track_record)}</p>
                {f.track_record.buckets.map((b) => (
                  <p key={b.said} className="text-foreground/80">
                    When it was {formatPercent(b.said, 0)} sure, it came true {formatPercent(b.came_true, 0)} of the
                    time.
                  </p>
                ))}
                <div className="max-w-full overflow-x-auto pt-2">
                  <Segmented
                    size="sm"
                    value={status}
                    onChange={setStatus}
                    options={[
                      { value: "", label: "All" },
                      { value: "open", label: "Waiting" },
                      { value: "hit", label: "Came true" },
                      { value: "miss", label: "Missed" },
                      { value: "unmeasurable", label: "Not measured" },
                    ]}
                  />
                </div>
              </div>
              {status ? (
                <Loaded query={some} rows={1}>
                  {(s) => <ForecastTable bid={bid} items={s.items} currency={f.currency} />}
                </Loaded>
              ) : (
                <ForecastTable bid={bid} items={f.items} currency={f.currency} />
              )}
            </>
          ) : (
            <EmptyState
              icon={<Icon className="size-5" aria-hidden />}
              title="No forecasts yet"
              body="When a card you say yes to names the number it should change, by how much and by when, it is kept here and checked."
            />
          )
        }
      </Loaded>
    </Section>
  );
}

export function OutlookTab({ bid }: { bid: string }) {
  return (
    <>
      <NextMonth bid={bid} />
      <DriversSection bid={bid} />
      <CameTrue bid={bid} />
    </>
  );
}
