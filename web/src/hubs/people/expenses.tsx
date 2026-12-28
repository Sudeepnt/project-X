/** Expenses: what people paid for the business, the yes or no on each, and the way to hand one in. */

import { Receipt } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, Facts, FormSheet, LoadedList, MoneyInput, Section, useParam } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState, Field, Input, Segmented, Select, Sheet, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime, formatMoney } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { billPath } from "./links";
import { Go, Note, PersonSelect, Pill, refresh, useCurrency, Waiting } from "./shared";
import type { Claim } from "./types";
import { CLAIM_KINDS, claimKind, claimWord, day, today } from "./words";

const SHOW = ["submitted", "approved", "paid", "rejected", "all"] as const;
type Show = (typeof SHOW)[number];
const LABEL: Record<Show, string> = {
  submitted: "Waiting",
  approved: "To pay back",
  paid: "Paid",
  rejected: "Turned down",
  all: "All",
};

export const whoPaid = (c: Claim): string =>
  c.paid_by === "company" ? "The company card" : (c.employee_name ?? "Someone no longer listed");

/** The form for handing in an expense. Every member of the business may use it. */
export function HandIn({
  bid,
  people,
  open,
  onClose,
  onDone,
}: {
  bid: string;
  people: { id: string; name: string; role?: string }[];
  open: boolean;
  onClose: () => void;
  onDone?: (c: Claim) => void;
}) {
  const currency = useCurrency(bid);
  const [by, setBy] = useState<"employee" | "company">("employee");
  const [who, setWho] = useState("");
  const [on, setOn] = useState(today());
  const [amount, setAmount] = useState<number | null>(null);
  const [kind, setKind] = useState<string>("travel");
  const [what, setWhat] = useState("");
  const send = useAction(
    () =>
      api.post<Claim>(bpath(bid, "/people/claims"), {
        paid_by: by,
        employee_id: by === "employee" ? who : null,
        spent_on: on,
        amount_minor: amount,
        category: kind,
        description: what.trim(),
      }),
    {
      invalidate: refresh(bid),
      success: "Handed in. An owner or admin says yes or no.",
      onSuccess: (c) => {
        setBy("employee");
        setWho("");
        setOn(today());
        setAmount(null);
        setKind("travel");
        setWhat("");
        onClose();
        onDone?.(c);
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Hand in an expense"
      subtitle="Something bought for the business. Once approved, money a person paid themselves is paid back; card spending goes straight into the books."
      submit="Hand in"
      pending={send.isPending}
      disabled={!amount || !on || what.trim().length < 2 || (by === "employee" && !who)}
      onSubmit={() => send.mutate()}
    >
      <div>
        <p className="mb-1.5 text-[13px] font-medium text-foreground/80">Who paid</p>
        <Segmented
          value={by}
          onChange={setBy}
          options={[
            { value: "employee", label: "Someone on the team" },
            { value: "company", label: "The company card" },
          ]}
        />
      </div>
      {by === "employee" ? (
        <Field label="Who" hint="The person to pay back.">
          {(id) => (
            <PersonSelect id={id} people={people} value={who} onChange={setWho} empty="Choose a person" required />
          )}
        </Field>
      ) : null}
      <Field label="Day it was paid">
        {(id) => (
          <Input id={id} type="date" value={on} max={today()} onChange={(e) => setOn(e.target.value)} required />
        )}
      </Field>
      <Field label="Amount">
        {(id) =>
          currency ? (
            <MoneyInput id={id} value={amount} onChange={setAmount} currency={currency} required />
          ) : (
            <Input id={id} disabled readOnly value="" placeholder="Reading your currency…" />
          )
        }
      </Field>
      <Field label="Kind" hint="Decides which line of your reports the cost lands on.">
        {(id) => (
          <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
            {CLAIM_KINDS.map((k) => (
              <option key={k} value={k}>
                {claimKind(k)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="What it was for">
        {(id) => (
          <Textarea
            id={id}
            value={what}
            onChange={(e) => setWhat(e.target.value)}
            maxLength={500}
            required
            className="min-h-20"
          />
        )}
      </Field>
    </FormSheet>
  );
}

function ClaimSheet({
  bid,
  claim,
  onClose,
  onDecided,
}: {
  bid: string;
  claim: Claim | undefined;
  onClose: () => void;
  onDecided: (c: Claim) => void;
}) {
  const decide = useAction(
    (approve: boolean) => api.post<Claim>(bpath(bid, `/people/claims/${claim?.id}/decide`), { approve }),
    {
      invalidate: [...refresh(bid), bpath(bid, "/finance")],
      success: (c) =>
        c.status === "rejected"
          ? "Turned down"
          : c.status === "paid"
            ? "Approved and booked in your books"
            : "Approved. Paying it back is waiting in your decisions.",
      onSuccess: onDecided,
    },
  );
  const no = async () => {
    const yes = await ask({
      title: "Turn this expense down?",
      body: "It is marked as turned down and nothing is paid. This can't be changed afterwards; the person can hand it in again.",
      confirmLabel: "Turn down",
      destructive: true,
    });
    if (yes) decide.mutate(false);
  };
  const bill = claim?.bill_id ? billPath(bid, claim.bill_id) : null;
  return (
    <Sheet
      open={!!claim}
      onOpenChange={(o) => !o && onClose()}
      title={claim ? formatMoney(claim.amount_minor, claim.currency) : "Expense"}
      subtitle={claim?.description}
    >
      {claim ? (
        <div className="space-y-5">
          <Facts
            rows={[
              ["Where it stands", <Pill key="s" word={claimWord(claim.status)} />],
              ["Who paid", whoPaid(claim)],
              ["Amount", formatMoney(claim.amount_minor, claim.currency)],
              ["Day it was paid", claim.spent_on ? day(claim.spent_on) : null],
              ["Kind", claimKind(claim.category)],
              ["What it was for", claim.description],
              ["Handed in", claim.created_at ? formatDateTime(claim.created_at) : null],
            ]}
          />
          {claim.status === "submitted" ? (
            <div>
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="primary"
                  loading={decide.isPending && decide.variables === true}
                  disabled={decide.isPending}
                  onClick={() => decide.mutate(true)}
                >
                  Approve
                </Button>
                <Button
                  loading={decide.isPending && decide.variables === false}
                  disabled={decide.isPending}
                  onClick={no}
                >
                  Turn down
                </Button>
              </div>
              <p className="mt-2 text-[13px] text-muted-foreground">
                {claim.paid_by === "company"
                  ? "Approving books it as a cost. No money moves: the card already paid."
                  : "Approving books it as a cost and asks you, with a card, before the money is paid back."}
              </p>
            </div>
          ) : claim.status === "approved" && claim.payment_decision_id ? (
            <Waiting bid={bid} id={claim.payment_decision_id}>
              Approved. Paying {whoPaid(claim)} back is asked for with its own card.
            </Waiting>
          ) : claim.status === "paid" && claim.paid_by !== "company" ? (
            <Note tone="good">Paid back.</Note>
          ) : claim.status === "paid" ? (
            <Note tone="good">Booked as a cost in your books.</Note>
          ) : null}
          {bill ? (
            <p className="text-sm">
              <Go to={bill}>See the bill in your books</Go>
            </p>
          ) : null}
        </div>
      ) : null}
    </Sheet>
  );
}

export function ExpensesTab({
  bid,
  people,
}: {
  bid: string;
  people: { id: string; name: string; role?: string; status: string }[];
}) {
  const [shown, setShown] = useParam("show");
  const show: Show = SHOW.includes(shown as Show) ? (shown as Show) : "submitted";
  const list = useList<Claim>(bpath(bid, `/people/claims${show === "all" ? "" : `?status=${show}`}`));
  const [openId, setOpen] = useParam("claim");
  const [adding, setAdding] = useState(false);
  const [decided, setDecided] = useState<Claim | null>(null);
  const columns: Column<Claim>[] = [
    {
      header: "What for",
      cell: (c) => (
        <span>
          <span className="font-medium">{c.description}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">{claimKind(c.category)}</span>
        </span>
      ),
    },
    { header: "Who paid", cell: (c) => whoPaid(c) },
    { header: "Paid on", wide: true, cell: (c) => (c.spent_on ? day(c.spent_on) : "—") },
    { header: "Amount", align: "right", cell: (c) => formatMoney(c.amount_minor, c.currency) },
    { header: "Status", cell: (c) => <Pill word={claimWord(c.status)} /> },
  ];
  return (
    <>
      {decided?.status === "approved" && decided.payment_decision_id ? (
        <div className="mb-5">
          <Waiting bid={bid} id={decided.payment_decision_id}>
            You approved {formatMoney(decided.amount_minor, decided.currency)} for {whoPaid(decided)}. Paying it back is
            waiting for your yes.
          </Waiting>
        </div>
      ) : null}
      <Section
        title="Expenses"
        subtitle="Anyone on the team can hand one in. An owner or admin says yes or no to each."
        action={
          <Button variant="primary" onClick={() => setAdding(true)}>
            Hand in an expense
          </Button>
        }
        flush
      >
        <div className="max-w-full overflow-x-auto px-5 pb-3 [scrollbar-width:none]">
          <Segmented<Show>
            size="sm"
            value={show}
            onChange={(v) => setShown(v === "submitted" ? null : v)}
            options={SHOW.map((s) => ({ value: s, label: LABEL[s] }))}
          />
        </div>
        <LoadedList list={list} rows={3}>
          {(rows) => (
            <DataTable
              label="Expenses"
              rows={rows}
              columns={columns}
              rowKey={(c) => c.id}
              under={(c) =>
                c.status === "approved" && c.payment_decision_id ? (
                  <CardHere bid={bid} id={c.payment_decision_id} />
                ) : null
              }
              onRowClick={(c) => setOpen(c.id)}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                show === "submitted" ? (
                  <EmptyState
                    icon={<Receipt className="size-5" aria-hidden />}
                    title="Nothing waiting for you"
                    body="When someone pays for something for the business, it is handed in here and waits for your yes or no."
                    action={
                      <Button variant="primary" onClick={() => setAdding(true)}>
                        Hand in an expense
                      </Button>
                    }
                  />
                ) : (
                  <EmptyState title="No expenses here" body="Try another filter." />
                )
              }
            />
          )}
        </LoadedList>
      </Section>
      <HandIn
        bid={bid}
        people={people.filter((p) => p.status !== "left")}
        open={adding}
        onClose={() => setAdding(false)}
      />
      <ClaimSheet
        bid={bid}
        claim={list.rows?.find((c) => c.id === openId)}
        onClose={() => setOpen(null)}
        onDecided={(c) => {
          setDecided(c);
          setOpen(null);
        }}
      />
    </>
  );
}
