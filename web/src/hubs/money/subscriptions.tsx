/** Repeat billing: the plans a customer can sign up to, and the people who did. */
import { Plus, Repeat } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, FormSheet, Loaded, MoneyInput, Section } from "@/components/kit";
import { Button, Card, EmptyState, Field, Input, Segmented } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { CopyButton, Go, ListLoaded, Notice, Pill } from "./parts";
import type { Plan, Receivables, Subscription } from "./types";
import { cameBy, everyText, subscriptionWord } from "./words";

const FULL_DATE = { day: "numeric", month: "short", year: "numeric" } as const;

export function SubscriptionsTab({ bid, info }: { bid: string; info: Receivables }) {
  const [adding, setAdding] = useState(false);
  const plans = useApi<{ items: Plan[] }>(bpath(bid, "/finance/plans"));
  const subs = useList<Subscription>(bpath(bid, "/finance/subscriptions?limit=50"));
  const invalidate = [bpath(bid, "/finance/plans"), bpath(bid, "/finance/subscriptions")];
  const retire = useAction((id: string) => api.post(bpath(bid, `/finance/plans/${id}/retire`)), {
    invalidate,
    success: "No longer offered",
  });
  const cancel = useAction((id: string) => api.post(bpath(bid, `/finance/subscriptions/${id}/cancel`)), {
    invalidate,
    success: "Subscription cancelled",
  });
  const askRetire = async (p: Plan) => {
    const yes = await ask({
      title: `Stop offering "${p.name}"?`,
      body: "People already on it keep it; nobody new can sign up. This can't be undone: to offer it again you make a new plan.",
      confirmLabel: "Stop offering it",
      destructive: true,
    });
    if (yes) retire.mutate(p.id);
  };
  const askCancel = async (s: Subscription) => {
    const yes = await ask({
      title: "Cancel this subscription?",
      body: "The customer is not charged again. This can't be undone: they would have to sign up again.",
      confirmLabel: "Cancel subscription",
      destructive: true,
    });
    if (yes) cancel.mutate(s.id);
  };

  const columns: Column<Subscription>[] = [
    {
      header: "Customer",
      cell: (s) => (
        <span>
          <span className="font-medium">{s.customer_name ?? "Unknown customer"}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">
            {s.plan_name ?? "A plan that is gone"}
          </span>
        </span>
      ),
    },
    { header: "Pays", cell: (s) => everyText(s.amount_minor, s.currency, s.interval) },
    { header: "Status", cell: (s) => <Pill word={subscriptionWord(s.status)} /> },
    {
      header: "Paid until",
      cell: (s) => (s.current_period_end ? formatDate(s.current_period_end, FULL_DATE) : "—"),
    },
    { header: "Through", wide: true, cell: (s) => cameBy(s.provider) },
    {
      header: "Change",
      align: "right",
      cell: (s) =>
        s.status === "canceled" || s.status === "cancelled" ? null : (
          <Button size="sm" variant="ghost" onClick={() => askCancel(s)}>
            Cancel subscription
          </Button>
        ),
    },
  ];

  return (
    <>
      {info.takes_online_payments ? null : (
        <Notice tone="warning">
          Sign-up links only work once a payment provider is connected.{" "}
          <Go to={`/b/${bid}/tools`}>Connect one in Tools</Go>
        </Notice>
      )}
      <Section
        title="Plans"
        subtitle="A plan is a price a customer pays by card every month or every year. Share its sign-up link."
        action={
          <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
            New plan
          </Button>
        }
      >
        <Loaded query={plans} rows={2}>
          {(data) =>
            data.items.length ? (
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {[...data.items.filter((p) => p.active), ...data.items.filter((p) => !p.active)].map((p) => (
                  <Card key={p.id} className={`flex flex-col p-4 shadow-none ${p.active ? "" : "bg-muted"}`}>
                    <p className="text-sm font-semibold break-words">{p.name}</p>
                    <p className="mt-1 text-sm text-foreground/80 tabular">
                      {everyText(p.amount_minor, p.currency, p.interval)}
                    </p>
                    {p.active ? (
                      <div className="mt-4 flex flex-wrap gap-2">
                        <CopyButton text={p.subscribe_url} label="Copy sign-up link" done="Sign-up link copied" />
                        <Button size="sm" variant="ghost" onClick={() => askRetire(p)}>
                          Stop offering
                        </Button>
                      </div>
                    ) : (
                      <p className="mt-4 text-[13px] text-muted-foreground">
                        No longer offered. People already on it keep it.
                      </p>
                    )}
                  </Card>
                ))}
              </div>
            ) : (
              <EmptyState
                icon={<Repeat className="size-5" aria-hidden />}
                title="No plans yet"
                body="A plan is a price a customer pays every month or year by card. Make one, then share its sign-up link."
                action={
                  <Button variant="primary" onClick={() => setAdding(true)}>
                    New plan
                  </Button>
                }
              />
            )
          }
        </Loaded>
      </Section>

      <Section title="Subscribers" subtitle="People who signed up and paid." flush>
        <ListLoaded list={subs}>
          {(rows) => (
            <DataTable
              label="Subscribers"
              rows={rows}
              columns={columns}
              rowKey={(s) => s.id}
              hasMore={subs.hasMore}
              onMore={subs.more}
              loadingMore={subs.loadingMore}
              empty={
                <EmptyState
                  title="Nobody has subscribed yet"
                  body="Share a plan's sign-up link with a customer, or put it on your website."
                />
              }
            />
          )}
        </ListLoaded>
      </Section>
      <NewPlan bid={bid} info={info} open={adding} onClose={() => setAdding(false)} />
    </>
  );
}

function NewPlan({ bid, info, open, onClose }: { bid: string; info: Receivables; open: boolean; onClose: () => void }) {
  const [name, setName] = useState("");
  const [amount, setAmount] = useState<number | null>(null);
  const [interval, setEvery] = useState<"month" | "year">("month");
  const save = useAction(
    () => api.post(bpath(bid, "/finance/plans"), { name: name.trim(), amount_minor: amount, interval }),
    {
      invalidate: [bpath(bid, "/finance/plans")],
      success: "Plan added",
      onSuccess: () => {
        setName("");
        setAmount(null);
        setEvery("month");
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="New plan"
      subtitle="A plan can't be changed later. To change a price, stop offering it and make a new one."
      submit="Add plan"
      pending={save.isPending}
      disabled={!name.trim() || !amount || amount <= 0}
      onSubmit={() => save.mutate()}
    >
      <Field label="Name" hint="Customers see this when they sign up.">
        {(id) => <Input id={id} required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label="Price each time">
        {(id) => <MoneyInput id={id} value={amount} onChange={setAmount} currency={info.currency} required />}
      </Field>
      <div className="space-y-1.5">
        <p className="text-[13px] font-medium text-foreground/80">How often</p>
        <Segmented
          value={interval}
          onChange={setEvery}
          options={[
            { value: "month", label: "Every month" },
            { value: "year", label: "Every year" },
          ]}
        />
      </div>
    </FormSheet>
  );
}
