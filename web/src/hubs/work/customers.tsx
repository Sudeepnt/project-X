/** Looking after the customers you have: how each is doing, getting new ones started, contracts ending soon. */
import { CheckCircle2, Circle } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { DataTable, Loaded, Section, useParam } from "@/components/kit";
import { Badge, Button, EmptyState, Segmented } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, formatMoney, sentence } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { listQuery, refresh } from "./data";
import { contactPath, dealsPath, decisionPath, quotePath } from "./links";
import type { Health, Renewal, StartPlan, StartStep } from "./types";
import { BandBadge, day, Go, RenewalBadge, today } from "./words";

const BANDS = [
  { value: "all", label: "All" },
  { value: "red", label: "At risk" },
  { value: "amber", label: "Watch" },
  { value: "green", label: "Fine" },
] as const;
type Band = (typeof BANDS)[number]["value"];

export function CustomersTab({ bid }: { bid: string }) {
  // After "Check now" the lists fill within a few seconds: read them again a few times.
  const [pulse, setPulse] = useState(0);
  const [watching, setWatching] = useState(false);
  useEffect(() => {
    if (!watching) return;
    const beat = setInterval(() => setPulse((n) => n + 1), 2500);
    const stop = setTimeout(() => setWatching(false), 20_000);
    return () => {
      clearInterval(beat);
      clearTimeout(stop);
    };
  }, [watching]);
  const check = useAction(() => api.post(bpath(bid, "/success/check")), {
    success: "Checking now. The lists below update in a few seconds.",
    onSuccess: () => setWatching(true),
  });
  return (
    <>
      <HealthSection
        bid={bid}
        pulse={pulse}
        action={
          <Button loading={check.isPending || watching} onClick={() => check.mutate()}>
            Check now
          </Button>
        }
      />
      <Starting bid={bid} pulse={pulse} />
      <Renewals bid={bid} pulse={pulse} />
    </>
  );
}

/** Read a list again each time the pulse moves. */
function useAgain(list: { refetch: () => unknown }, pulse: number) {
  // biome-ignore lint/correctness/useExhaustiveDependencies: only the pulse starts a new read
  useEffect(() => {
    if (pulse) list.refetch();
  }, [pulse]);
}

/* ------------------------------------------------------------------ how they are doing */

/** "1 unpaid invoice, 12 days late (-15)": the sentence, and the points it took off. */
function reason(text: string): { words: string; points: string | null } {
  const m = text.match(/^(.*?)\s*\(([-+−]?\d+)\)\s*$/);
  return m ? { words: m[1] ?? text, points: m[2] ?? null } : { words: text, points: null };
}

function HealthSection({ bid, pulse, action }: { bid: string; pulse: number; action: ReactNode }) {
  const [param, setParam] = useParam("risk");
  const band: Band = BANDS.some((b) => b.value === param) ? (param as Band) : "all";
  const health = useList<Health>(bpath(bid, `/success/health${band === "all" ? "" : `?band=${band}`}`));
  useAgain(health, pulse);
  return (
    <Section
      title="How your customers are doing"
      subtitle="Every paying customer gets a score out of 100 each morning, from unpaid invoices, unhappy questions and stalled jobs."
      flush
      action={action}
    >
      <div className="px-5 pb-3">
        <Segmented value={band} onChange={(v) => setParam(v === "all" ? null : v)} options={[...BANDS]} />
      </div>
      <Loaded query={listQuery(health)}>
        {(rows) => (
          <DataTable
            label="How your customers are doing"
            rows={rows}
            hasMore={health.hasMore}
            onMore={health.more}
            loadingMore={health.loadingMore}
            rowKey={(h) => h.contact_id}
            empty={
              band === "all" ? (
                <EmptyState
                  title="No scores yet"
                  body="Customers are scored each morning once they have an invoice, a subscription or a contract. Check now to do it straight away."
                />
              ) : (
                <EmptyState title="Nobody here" body="No customer has this standing right now." />
              )
            }
            columns={[
              {
                header: "Customer",
                cell: (h) => (
                  <span className="inline-flex flex-wrap items-center gap-2">
                    <Go to={contactPath(bid, h.contact_id)}>{h.customer_name ?? "A customer with no name"}</Go>
                    {h.status === "churned" ? <Badge>Left</Badge> : null}
                  </span>
                ),
              },
              {
                header: "Score",
                cell: (h) => (
                  <span className="inline-flex items-center gap-2 whitespace-nowrap">
                    <span className="tabular font-medium">{h.score} of 100</span>
                    <BandBadge value={h.band} />
                  </span>
                ),
              },
              {
                header: "Why",
                cell: (h) =>
                  h.reasons.length ? (
                    <ul className="space-y-0.5 text-[13px] text-foreground/80">
                      {h.reasons.map((r) => {
                        const { words, points } = reason(r);
                        return (
                          <li key={r}>
                            {words}
                            {points ? <span className="text-muted-foreground"> ({points} points)</span> : null}
                          </li>
                        );
                      })}
                    </ul>
                  ) : (
                    <span className="text-[13px] text-muted-foreground">Nothing worrying in the records</span>
                  ),
              },
              {
                header: "To do",
                wide: true,
                cell: (h) =>
                  h.alert_open ? (
                    h.alert_decision_id ? (
                      <Go to={decisionPath(bid, h.alert_decision_id)}>Talk to them this week</Go>
                    ) : (
                      "Talk to them this week"
                    )
                  ) : (
                    <span className="text-muted-foreground">—</span>
                  ),
              },
            ]}
          />
        )}
      </Loaded>
    </Section>
  );
}

/* ------------------------------------------------------------------ getting started */

function Starting({ bid, pulse }: { bid: string; pulse: number }) {
  const plans = useList<StartPlan>(bpath(bid, "/success/onboarding"));
  useAgain(plans, pulse);
  const [param, setParam] = useParam("plans");
  const all = param === "all";
  return (
    <Section
      title="Getting new customers started"
      subtitle="A plan starts when a deal is won. Kickoff and first result tick themselves from your records; the other two are yours."
      action={
        <Segmented
          value={all ? "all" : "open"}
          onChange={(v) => setParam(v === "all" ? "all" : null)}
          options={[
            { value: "open", label: "Under way" },
            { value: "all", label: "All" },
          ]}
        />
      }
    >
      <Loaded query={listQuery(plans)} rows={2}>
        {(every) => {
          const rows = all ? every : every.filter((p) => p.status !== "done");
          return rows.length ? (
            <>
              <div className="grid gap-4 lg:grid-cols-2">
                {rows.map((p) => (
                  <PlanCard key={p.id} bid={bid} plan={p} />
                ))}
              </div>
              {plans.hasMore ? (
                <div className="pt-4 text-center">
                  <Button variant="ghost" size="sm" loading={plans.loadingMore} onClick={() => plans.more()}>
                    Show more
                  </Button>
                </div>
              ) : null}
            </>
          ) : (
            <EmptyState
              title="Nobody is getting started right now"
              body={
                every.length
                  ? "Every plan is finished. Choose All to see them."
                  : "When you win a deal, a four-step plan for that customer appears here."
              }
              action={every.length ? undefined : <Go to={dealsPath(bid)}>Go to your deals</Go>}
            />
          );
        }}
      </Loaded>
    </Section>
  );
}

function PlanCard({ bid, plan }: { bid: string; plan: StartPlan }) {
  const title = plan.customer_name ?? plan.deal_title ?? "A new customer";
  return (
    <div className="rounded-xl p-4 ring-1 ring-border">
      <div className="mb-2 flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-medium">
            {plan.contact_id ? <Go to={contactPath(bid, plan.contact_id)}>{title}</Go> : title}
          </p>
          {plan.deal_title && plan.customer_name ? (
            <p className="text-[13px] text-muted-foreground">{plan.deal_title}</p>
          ) : null}
        </div>
        {plan.status === "done" ? (
          <Badge tone="good">All done</Badge>
        ) : plan.status === "open" ? (
          <Badge tone="accent">Under way</Badge>
        ) : (
          <Badge>{sentence(plan.status)}</Badge>
        )}
      </div>
      <ul className="divide-y divide-border">
        {plan.steps.map((s) => (
          <PlanStep key={s.key} bid={bid} planId={plan.id} step={s} />
        ))}
      </ul>
    </div>
  );
}

function PlanStep({ bid, planId, step }: { bid: string; planId: string; step: StartStep }) {
  const tick = useAction(() => api.post(bpath(bid, `/success/onboarding/${planId}/steps/${step.key}`)), {
    invalidate: refresh(bid, "/success/onboarding"),
    success: "Ticked",
  });
  const late = !step.done_at && !!step.due && step.due < today();
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-2.5">
      {step.done_at ? (
        <CheckCircle2 className="size-5 shrink-0 text-success" aria-hidden />
      ) : (
        <Circle className="size-5 shrink-0 text-muted-foreground" aria-hidden />
      )}
      <div className="min-w-0 flex-1 basis-44">
        <p className="text-sm">{step.title}</p>
        <p className={late ? "text-xs text-destructive" : "text-xs text-muted-foreground"}>
          {step.done_at
            ? step.by === "records"
              ? `Done ${formatDate(step.done_at)}, ticked from your records`
              : `Done ${formatDate(step.done_at)}`
            : step.due
              ? late
                ? `Late: was due ${day(step.due)}`
                : `Due ${day(step.due)}`
              : "No date"}
        </p>
      </div>
      {!step.done_at ? (
        <Button size="sm" loading={tick.isPending} onClick={() => tick.mutate()} aria-label={`Tick: ${step.title}`}>
          Tick
        </Button>
      ) : null}
    </li>
  );
}

/* ------------------------------------------------------------------ renewals */

function upsell(r: Renewal): string | null {
  if (!r.upsell) return null;
  if (r.upsell.why === "healthy") return "Doing well: a good moment to offer more";
  if (r.upsell.why === "usage") return "Used more than their plan two months running";
  return r.upsell.why ? sentence(r.upsell.why) : null;
}

function Renewals({ bid, pulse }: { bid: string; pulse: number }) {
  const renewals = useList<Renewal>(bpath(bid, "/success/renewals"));
  useAgain(renewals, pulse);
  return (
    <Section
      title="Contracts ending soon"
      subtitle="Customer contracts that end within 60 days and do not renew by themselves. A renewal quote is prepared for each."
      flush
    >
      <Loaded query={listQuery(renewals)} rows={2}>
        {(rows) => (
          <DataTable
            label="Contracts ending soon"
            rows={rows}
            hasMore={renewals.hasMore}
            onMore={renewals.more}
            loadingMore={renewals.loadingMore}
            rowKey={(r) => r.id}
            empty={
              <EmptyState
                title="No contracts end in the next 60 days"
                body="When one comes up, it appears here with a renewal quote ready to send."
              />
            }
            columns={[
              {
                header: "Customer",
                cell: (r) => (
                  <span className="block">
                    <span className="block font-medium">
                      {r.contact_id && r.customer_name ? (
                        <Go to={contactPath(bid, r.contact_id)}>{r.customer_name}</Go>
                      ) : (
                        (r.customer_name ?? r.contract_title ?? "A customer contract")
                      )}
                    </span>
                    {r.contract_title && r.customer_name ? (
                      <span className="block text-[13px] text-muted-foreground">{r.contract_title}</span>
                    ) : null}
                  </span>
                ),
              },
              { header: "Ends", className: "whitespace-nowrap", cell: (r) => day(r.ends_on) },
              { header: "Worth", align: "right", cell: (r) => formatMoney(r.value_minor, r.currency) },
              { header: "Status", cell: (r) => <RenewalBadge value={r.status} /> },
              {
                header: "Renewal quote",
                wide: true,
                cell: (r) => {
                  const to = r.quote_id ? quotePath(bid, r.quote_id) : null;
                  return (
                    <span className="block">
                      {r.quote_id ? (
                        to ? (
                          <Go to={to}>Quote ready</Go>
                        ) : (
                          "Quote ready"
                        )
                      ) : (
                        "No quote: the contract has no value"
                      )}
                      {upsell(r) ? <span className="block text-[13px] text-muted-foreground">{upsell(r)}</span> : null}
                    </span>
                  );
                },
              },
            ]}
          />
        )}
      </Loaded>
    </Section>
  );
}
