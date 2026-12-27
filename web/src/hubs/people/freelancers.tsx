/** Freelancers: people you pay by invoice, their details, and the invoices recorded for them. */
import { PenLine, UserPlus } from "lucide-react";
import { useEffect, useState } from "react";
import { type Column, DataTable, Facts, FormSheet, LoadedList, MoneyInput, Section, useParam } from "@/components/kit";
import { Button, EmptyState, Field, Input, Segmented, Select, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { billPath, decisionPath } from "./links";
import { Go, Note, Pill, refresh, Sub, useCurrency, Waiting } from "./shared";
import type { Freelancer, FreelancerInvoice, InvoiceRecorded } from "./types";
import { billWord, day, freelancerWord, isEmail, MAX_PAY_MINOR } from "./words";

const rateLine = (f: Freelancer): string =>
  f.rate_minor ? `${formatMoney(f.rate_minor, f.currency)} an hour` : "No hourly rate";

/** Add a freelancer, or correct one's details. */
function FreelancerForm({
  bid,
  edit,
  open,
  onClose,
}: {
  bid: string;
  edit?: Freelancer;
  open: boolean;
  onClose: () => void;
}) {
  const own = useCurrency(bid);
  const currency = edit?.currency ?? own;
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [rate, setRate] = useState<number | null>(null);
  // Start from the record each time the form opens.
  useEffect(() => {
    if (!open) return;
    setName(edit?.name ?? "");
    setEmail(edit?.email ?? "");
    setRate(edit?.rate_minor ?? null);
  }, [open, edit]);
  const emailBad = email.trim() !== "" && !isEmail(email);
  const rateBad = rate != null && rate > MAX_PAY_MINOR;
  const save = useAction(
    () => {
      const body = { name: name.trim(), email: email.trim(), rate_minor: rate || null };
      return edit
        ? api.put<Freelancer>(bpath(bid, `/people/contractors/${edit.id}`), {
            ...body,
            active: edit.status === "active",
          })
        : api.post<{ id: string }>(bpath(bid, "/people/contractors"), body);
    },
    { invalidate: refresh(bid), success: edit ? "Saved" : "Freelancer added", onSuccess: onClose },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title={edit ? "Change their details" : "Add a freelancer"}
      subtitle={edit ? undefined : "Someone you pay by invoice rather than by salary."}
      submit={edit ? "Save" : "Add freelancer"}
      pending={save.isPending}
      disabled={!name.trim() || emailBad || rateBad}
      onSubmit={() => save.mutate()}
    >
      <Field label="Name" hint="The person or their business, as it appears on their invoices.">
        {(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required />}
      </Field>
      <Field label="Email" hint="Optional." error={emailBad ? "This doesn't look like an email address." : null}>
        {(id) => (
          <Input id={id} type="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={320} />
        )}
      </Field>
      <Field
        label="Hourly rate"
        hint="Optional. With a rate you can record an invoice by hours worked."
        error={rateBad ? "That is too large for an hourly rate." : null}
      >
        {(id) =>
          currency ? (
            <MoneyInput id={id} value={rate} onChange={setRate} currency={currency} />
          ) : (
            <Input id={id} disabled readOnly value="" />
          )
        }
      </Field>
    </FormSheet>
  );
}

function RecordInvoice({
  bid,
  freelancers,
  fixed,
  open,
  onClose,
  onRecorded,
}: {
  bid: string;
  freelancers: Freelancer[];
  fixed?: Freelancer;
  open: boolean;
  onClose: () => void;
  onRecorded: (r: { name: string; amount_minor: number; currency: string; bill_id: string }) => void;
}) {
  const [who, setWho] = useState("");
  const [ref, setRef] = useState("");
  const [by, setBy] = useState<"amount" | "hours">("amount");
  const [amount, setAmount] = useState<number | null>(null);
  const [hours, setHours] = useState("");
  const [due, setDue] = useState("");
  const f = fixed ?? freelancers.find((x) => x.id === who);
  const byHours = by === "hours" && !!f?.rate_minor;
  const h = Number(hours);
  const hoursOk = hours.trim() !== "" && Number.isFinite(h) && h > 0 && h <= 1000;
  const save = useAction(
    () =>
      api.post<InvoiceRecorded>(bpath(bid, `/people/contractors/${f?.id}/invoices`), {
        reference: ref.trim(),
        due_date: due,
        ...(byHours ? { hours: h } : { amount_minor: amount }),
      }),
    {
      invalidate: [...refresh(bid), bpath(bid, "/finance")],
      onSuccess: (r) => {
        setWho("");
        setRef("");
        setBy("amount");
        setAmount(null);
        setHours("");
        setDue("");
        onClose();
        if (f) onRecorded({ name: f.name, amount_minor: r.amount_minor, currency: f.currency, bill_id: r.bill_id });
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title={fixed ? `Invoice from ${fixed.name}` : "Record an invoice"}
      subtitle="The invoice becomes a bill in your books. Paying it is asked for with a card; nothing leaves your bank from here."
      submit="Record invoice"
      pending={save.isPending}
      disabled={!f || !ref.trim() || !due || (byHours ? !hoursOk : !amount)}
      onSubmit={() => save.mutate()}
    >
      {fixed ? null : (
        <Field label="Freelancer">
          {(id) => (
            <Select id={id} value={who} onChange={(e) => setWho(e.target.value)} required>
              <option value="">Choose a freelancer</option>
              {freelancers
                .filter((x) => x.status === "active")
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.name}
                  </option>
                ))}
            </Select>
          )}
        </Field>
      )}
      <Field label="Invoice number" hint="As written on their invoice. The same number twice is recorded only once.">
        {(id) => <Input id={id} value={ref} onChange={(e) => setRef(e.target.value)} maxLength={80} required />}
      </Field>
      {f?.rate_minor ? (
        <div>
          <p className="mb-1.5 text-[13px] font-medium text-foreground/80">The invoice is for</p>
          <Segmented
            value={by}
            onChange={setBy}
            options={[
              { value: "amount", label: "An amount" },
              { value: "hours", label: "Hours worked" },
            ]}
          />
        </div>
      ) : null}
      {byHours ? (
        <Field
          key="hours"
          label="Hours"
          hint={f ? `Charged at ${rateLine(f)}. The total is worked out when you record it.` : undefined}
          error={hours.trim() !== "" && !hoursOk ? "Type a number of hours, up to 1,000." : null}
        >
          {(id) => (
            <Input id={id} inputMode="decimal" value={hours} onChange={(e) => setHours(e.target.value)} required />
          )}
        </Field>
      ) : (
        <Field key="amount" label="Amount" hint="The full amount on the invoice, tax included.">
          {(id) =>
            f ? (
              <MoneyInput id={id} value={amount} onChange={setAmount} currency={f.currency} required />
            ) : (
              <Input id={id} disabled readOnly value="" placeholder="Choose a freelancer first" />
            )
          }
        </Field>
      )}
      <Field label="Due on">
        {(id) => <Input id={id} type="date" value={due} onChange={(e) => setDue(e.target.value)} required />}
      </Field>
    </FormSheet>
  );
}

function InvoiceRows({ bid, rows }: { bid: string; rows: FreelancerInvoice[] }) {
  return (
    <ul className="divide-y divide-border text-sm">
      {rows.map((i) => (
        <li key={i.bill_id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2">
          <span>
            {i.reference || "Invoice"}
            <span className="text-muted-foreground">
              {" "}
              · {formatMoney(i.amount_minor, i.currency)}, due {day(i.due_date)}
            </span>
          </span>
          <span className="inline-flex items-center gap-2">
            <Pill word={billWord(i.status)} />
            {i.status === "open" && i.decision_id ? <Go to={decisionPath(bid, i.decision_id)}>Open the card</Go> : null}
          </span>
        </li>
      ))}
    </ul>
  );
}

function FreelancerSheet({
  bid,
  f,
  onClose,
  onInvoice,
}: {
  bid: string;
  f: Freelancer | undefined;
  onClose: () => void;
  onInvoice: () => void;
}) {
  const invoices = useList<FreelancerInvoice>(
    f ? bpath(bid, `/people/contractors/invoices?contractor_id=${f.id}`) : null,
  );
  const [editing, setEditing] = useState(false);
  const flip = useAction(
    (active: boolean) =>
      api.put<Freelancer>(bpath(bid, `/people/contractors/${f?.id}`), {
        name: f?.name,
        email: f && isEmail(f.email) ? f.email : "",
        rate_minor: f?.rate_minor ?? null,
        active,
      }),
    {
      invalidate: refresh(bid),
      success: (r) => (r.status === "active" ? "Working with them again" : "Ended. No more invoices can be recorded."),
    },
  );
  const end = async () => {
    const yes = await ask({
      title: `Stop working with ${f?.name}?`,
      body: "No more invoices can be recorded for them. Invoices already recorded stay, and you can start again later.",
      confirmLabel: "Stop working with them",
    });
    if (yes) flip.mutate(false);
  };
  return (
    <Sheet
      open={!!f}
      onOpenChange={(o) => !o && onClose()}
      title={f?.name ?? "Freelancer"}
      subtitle={f ? rateLine(f) : undefined}
    >
      {f ? (
        <div className="space-y-6">
          <Facts
            rows={[
              ["Where it stands", <Pill key="s" word={freelancerWord(f.status)} />],
              ["Email", f.email || "Not given"],
              ["Hourly rate", f.rate_minor ? formatMoney(f.rate_minor, f.currency) : "Not set"],
              ["Paid in", f.currency],
              ["Added", f.created_at ? day(f.created_at) : null],
            ]}
          />
          {f.email && !isEmail(f.email) ? (
            <Note tone="warning">The email on file doesn't look like an address. Change their details to fix it.</Note>
          ) : null}
          <div className="flex flex-wrap gap-2">
            {f.status === "active" ? (
              <Button variant="primary" onClick={onInvoice}>
                Record an invoice
              </Button>
            ) : null}
            <Button icon={<PenLine className="size-4" aria-hidden />} onClick={() => setEditing(true)}>
              Change details
            </Button>
            {f.status === "active" ? (
              <Button variant="ghost" loading={flip.isPending} onClick={end}>
                Stop working with them
              </Button>
            ) : (
              <Button loading={flip.isPending} onClick={() => flip.mutate(true)}>
                Work with them again
              </Button>
            )}
          </div>
          <section>
            <Sub>Their invoices</Sub>
            {invoices.rows === undefined ? (
              <p className="text-sm text-muted-foreground">Reading their invoices…</p>
            ) : invoices.rows.length ? (
              <InvoiceRows bid={bid} rows={invoices.rows} />
            ) : (
              <p className="text-sm text-muted-foreground">No invoices recorded yet.</p>
            )}
          </section>
          <FreelancerForm bid={bid} edit={f} open={editing} onClose={() => setEditing(false)} />
        </div>
      ) : null}
    </Sheet>
  );
}

export function FreelancersTab({ bid }: { bid: string }) {
  const list = useList<Freelancer>(bpath(bid, "/people/contractors"));
  const invoices = useList<FreelancerInvoice>(bpath(bid, "/people/contractors/invoices"));
  const [openId, setOpen] = useParam("freelancer");
  const [adding, setAdding] = useState(false);
  const [invoicing, setInvoicing] = useState<false | "any" | "open">(false);
  const [recorded, setRecorded] = useState<{
    name: string;
    amount_minor: number;
    currency: string;
    bill_id: string;
  } | null>(null);
  const opened = list.rows?.find((x) => x.id === openId);
  const card = invoices.rows?.find((i) => i.bill_id === recorded?.bill_id)?.decision_id;
  const active = (list.rows ?? []).some((x) => x.status === "active");
  const columns: Column<Freelancer>[] = [
    {
      header: "Name",
      cell: (f) => (
        <span>
          <span className="font-medium">{f.name}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">{f.email || "No email"}</span>
        </span>
      ),
    },
    {
      header: "Hourly rate",
      align: "right",
      cell: (f) => (f.rate_minor ? formatMoney(f.rate_minor, f.currency) : "—"),
    },
    { header: "Status", cell: (f) => <Pill word={freelancerWord(f.status)} /> },
  ];
  const invoiceColumns: Column<FreelancerInvoice>[] = [
    {
      header: "From",
      cell: (i) => (
        <span>
          <span className="font-medium">{i.contractor_name}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">{i.reference}</span>
        </span>
      ),
    },
    { header: "Amount", align: "right", cell: (i) => formatMoney(i.amount_minor, i.currency) },
    { header: "Due", cell: (i) => day(i.due_date) },
    { header: "Status", cell: (i) => <Pill word={billWord(i.status)} /> },
    {
      header: "",
      cell: (i) =>
        i.status === "open" && i.decision_id ? (
          <Go to={decisionPath(bid, i.decision_id)}>Open the card</Go>
        ) : billPath(bid, i.bill_id) ? (
          <Go to={billPath(bid, i.bill_id) as string}>See the bill</Go>
        ) : null,
    },
  ];
  return (
    <>
      {recorded ? (
        <div className="mb-5">
          {card ? (
            <Waiting bid={bid} id={card}>
              Recorded {formatMoney(recorded.amount_minor, recorded.currency)} from {recorded.name}. Paying it is
              waiting for your yes.
            </Waiting>
          ) : (
            <Note tone="good">
              Recorded {formatMoney(recorded.amount_minor, recorded.currency)} from {recorded.name}. It is a bill in
              your books.
            </Note>
          )}
        </div>
      ) : null}
      <Section
        title="Freelancers"
        subtitle="People you pay by invoice. Record each invoice here and it becomes a bill that waits for your yes."
        action={
          <div className="flex flex-wrap gap-2">
            {active ? <Button onClick={() => setInvoicing("any")}>Record an invoice</Button> : null}
            <Button
              variant="primary"
              icon={<UserPlus className="size-4" aria-hidden />}
              onClick={() => setAdding(true)}
            >
              Add a freelancer
            </Button>
          </div>
        }
        flush
      >
        <LoadedList list={list} rows={3}>
          {(rows) => (
            <DataTable
              label="Freelancers"
              rows={rows}
              columns={columns}
              rowKey={(f) => f.id}
              onRowClick={(f) => setOpen(f.id)}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                <EmptyState
                  icon={<UserPlus className="size-5" aria-hidden />}
                  title="No freelancers yet"
                  body="Add the people you pay by invoice. When their invoice arrives, record it here and paying it is asked for with a card."
                  action={
                    <Button variant="primary" onClick={() => setAdding(true)}>
                      Add a freelancer
                    </Button>
                  }
                />
              }
            />
          )}
        </LoadedList>
      </Section>
      {invoices.rows?.length ? (
        <Section title="Invoices recorded" subtitle="Latest due first." flush>
          <DataTable
            label="Freelancer invoices"
            rows={invoices.rows}
            columns={invoiceColumns}
            rowKey={(i) => i.bill_id}
            hasMore={invoices.hasMore}
            onMore={invoices.more}
            loadingMore={invoices.loadingMore}
          />
        </Section>
      ) : null}
      <FreelancerForm bid={bid} open={adding} onClose={() => setAdding(false)} />
      <RecordInvoice
        bid={bid}
        freelancers={list.rows ?? []}
        fixed={invoicing === "open" ? opened : undefined}
        open={invoicing !== false}
        onClose={() => setInvoicing(false)}
        onRecorded={setRecorded}
      />
      <FreelancerSheet bid={bid} f={opened} onClose={() => setOpen(null)} onInvoice={() => setInvoicing("open")} />
    </>
  );
}
