/** The forms more than one tab opens: log time, plan a week, order from a supplier, add a supplier. */
import { useState } from "react";
import { FormSheet, MoneyInput } from "@/components/kit";
import { Field, Input, Select, Switch, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction } from "@/lib/queries";
import { refresh, useCurrency, useOpenJobs, useSuppliers, useWorkers } from "./data";
import type { Order, Person, Supplier } from "./types";
import { categoryWord, day, hours, today } from "./words";

const whole = (text: string): number => (/^\d+$/.test(text.trim()) ? Number(text.trim()) : 0);

function JobSelect({
  bid,
  id,
  value,
  onChange,
  optional,
  fixedName,
}: {
  bid: string;
  id: string;
  value: string;
  onChange: (v: string) => void;
  optional?: boolean;
  /** The job is already chosen (the form was opened from it). */
  fixedName?: string;
}) {
  const jobs = useOpenJobs(bid);
  if (fixedName) return <Input id={id} value={fixedName} readOnly disabled />;
  return (
    <Select id={id} value={value} onChange={(e) => onChange(e.target.value)} required={!optional}>
      <option value="">{optional ? "No job" : "Choose a job"}</option>
      {(jobs.rows ?? []).map((j) => (
        <option key={j.id} value={j.id}>
          {j.name}
        </option>
      ))}
    </Select>
  );
}

/* ------------------------------------------------------------------ log time */

export function LogTimeSheet({
  bid,
  job,
  onClose,
}: {
  bid: string;
  /** Opened from a job: the time is for that job. */
  job?: { id: string; name: string };
  onClose: () => void;
}) {
  const workers = useWorkers(bid);
  const [jobId, setJobId] = useState(job?.id ?? "");
  const [who, setWho] = useState("");
  const [date, setDate] = useState(today());
  const [h, setH] = useState("");
  const [m, setM] = useState("");
  const [billable, setBillable] = useState(true);
  const [note, setNote] = useState("");
  const minutes = whole(h) * 60 + whole(m);
  const person = (workers.rows ?? []).find((w) => `${w.kind}:${w.id}` === who);
  const save = useAction(
    () =>
      api.post(bpath(bid, "/ops/time"), {
        project_id: jobId,
        ...(person?.kind === "contractor" ? { contractor_id: person.id } : { employee_id: person?.id }),
        day: date,
        minutes,
        billable,
        note,
      }),
    { invalidate: refresh(bid, "/ops/time", "/ops/projects"), success: "Time logged", onSuccess: onClose },
  );
  const team = (workers.rows ?? []).filter((w) => w.kind !== "contractor");
  const outside = (workers.rows ?? []).filter((w) => w.kind === "contractor");
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Log time"
      subtitle="Time worked on a job. It counts towards what the job cost."
      submit="Log time"
      pending={save.isPending}
      disabled={!jobId || !person || minutes < 1}
      onSubmit={() => save.mutate()}
    >
      <Field label="Job">
        {(id) => <JobSelect bid={bid} id={id} value={jobId} onChange={setJobId} fixedName={job?.name} />}
      </Field>
      <Field
        label="Who worked"
        hint={workers.rows && !workers.rows.length ? "Add people in Team first, then log their time here." : undefined}
      >
        {(id) => (
          <Select id={id} value={who} onChange={(e) => setWho(e.target.value)} required>
            <option value="">Choose a person</option>
            {team.length ? (
              <optgroup label="Team">
                {team.map((w) => (
                  <option key={w.id} value={`${w.kind}:${w.id}`}>
                    {w.name}
                  </option>
                ))}
              </optgroup>
            ) : null}
            {outside.length ? (
              <optgroup label="Contractors">
                {outside.map((w) => (
                  <option key={w.id} value={`${w.kind}:${w.id}`}>
                    {w.name}
                  </option>
                ))}
              </optgroup>
            ) : null}
          </Select>
        )}
      </Field>
      <Field label="Day">
        {(id) => <Input id={id} type="date" value={date} onChange={(e) => setDate(e.target.value)} required />}
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Hours">
          {(id) => (
            <Input id={id} inputMode="numeric" placeholder="0" value={h} onChange={(e) => setH(e.target.value)} />
          )}
        </Field>
        <Field label="Minutes">
          {(id) => (
            <Input id={id} inputMode="numeric" placeholder="0" value={m} onChange={(e) => setM(e.target.value)} />
          )}
        </Field>
      </div>
      <div className="flex items-center justify-between gap-4">
        <div>
          <p className="text-sm font-medium">Can be billed</p>
          <p className="text-[13px] text-muted-foreground">Switch off for time the customer does not pay for.</p>
        </div>
        <Switch checked={billable} onCheckedChange={setBillable} label="Can be billed" />
      </div>
      <Field label="Note" hint="Optional. What was done.">
        {(id) => <Input id={id} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />}
      </Field>
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ plan a week */

export function PlanSheet({
  bid,
  people,
  week,
  start,
  onClose,
}: {
  bid: string;
  people: Person[];
  /** The Monday the form starts on. */
  week: string;
  /** Opened from a person, or from one of their planned jobs. */
  start?: { employeeId?: string; jobId?: string };
  onClose: () => void;
}) {
  const [who, setWho] = useState(start?.employeeId ?? "");
  const [jobId, setJobId] = useState(start?.jobId ?? "");
  const [date, setDate] = useState(week);
  const person = people.find((p) => p.employee_id === who);
  const planned = date === week ? person?.plans?.find((p) => p.project_id === jobId)?.hours : undefined;
  const [text, setText] = useState(
    String(
      people.find((p) => p.employee_id === start?.employeeId)?.plans?.find((p) => p.project_id === start?.jobId)
        ?.hours ?? "",
    ),
  );
  const value = /^\d+$/.test(text.trim()) ? Number(text.trim()) : null;
  const save = useAction(
    () =>
      api.put<Person>(bpath(bid, "/ops/capacity/plan"), {
        employee_id: who,
        project_id: jobId,
        week: date,
        hours: value,
      }),
    {
      invalidate: refresh(bid, "/ops/capacity"),
      success: (r) =>
        r.overbooked ? `Saved. ${r.name} now has more planned than their hours that week.` : "Plan saved",
      onSuccess: onClose,
    },
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Plan hours"
      subtitle="How many hours one person works on one job in one week."
      submit="Save plan"
      pending={save.isPending}
      disabled={!who || !jobId || !date || value === null}
      onSubmit={() => save.mutate()}
    >
      <Field label="Person">
        {(id) => (
          <Select id={id} value={who} onChange={(e) => setWho(e.target.value)} required>
            <option value="">Choose a person</option>
            {people.map((p) => (
              <option key={p.employee_id} value={p.employee_id}>
                {p.name}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Job">{(id) => <JobSelect bid={bid} id={id} value={jobId} onChange={setJobId} />}</Field>
      <Field label="Week" hint="Any day of the week you mean.">
        {(id) => <Input id={id} type="date" value={date} onChange={(e) => setDate(e.target.value)} required />}
      </Field>
      <Field
        label="Hours that week"
        hint={
          planned !== undefined
            ? `Planned now: ${hours(planned)}. Your number replaces it; 0 clears it.`
            : "From 0 to 80. This replaces what was planned for this person on this job that week; 0 clears it."
        }
      >
        {(id) => (
          <Input
            id={id}
            inputMode="numeric"
            placeholder="0"
            value={text}
            onChange={(e) => setText(e.target.value)}
            required
          />
        )}
      </Field>
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ suppliers and orders */

function SupplierFields({
  v,
  set,
  currency,
}: {
  v: SupplierDraft;
  set: (next: SupplierDraft) => void;
  currency: string | undefined;
}) {
  return (
    <>
      <Field label="Supplier's name">
        {(id) => (
          <Input
            id={id}
            value={v.name}
            maxLength={200}
            onChange={(e) => set({ ...v, name: e.target.value })}
            required
          />
        )}
      </Field>
      <Field label="Email" hint="Orders are emailed here. Without it nothing is sent: the order is only recorded.">
        {(id) => <Input id={id} type="email" value={v.email} onChange={(e) => set({ ...v, email: e.target.value })} />}
      </Field>
      <Field label="What they supply" hint="Optional.">
        {(id) => (
          <Input id={id} value={v.service} maxLength={200} onChange={(e) => set({ ...v, service: e.target.value })} />
        )}
      </Field>
      <Field label="Currency they bill in" hint="Three letters. Left empty, your own currency is used.">
        {(id) => (
          <Input
            id={id}
            value={v.currency}
            maxLength={3}
            placeholder={currency}
            className="uppercase"
            onChange={(e) => set({ ...v, currency: e.target.value.toUpperCase() })}
          />
        )}
      </Field>
    </>
  );
}
interface SupplierDraft {
  name: string;
  email: string;
  service: string;
  currency: string;
}
const NO_SUPPLIER: SupplierDraft = { name: "", email: "", service: "", currency: "" };
const supplierBody = (v: SupplierDraft) => ({
  name: v.name.trim(),
  email: v.email.trim(),
  service: v.service.trim(),
  ...(v.currency.trim().length === 3 ? { currency: v.currency.trim() } : {}),
});
const supplierReady = (v: SupplierDraft) => !!v.name.trim() && (!v.currency.trim() || v.currency.trim().length === 3);

export function SupplierSheet({ bid, onClose }: { bid: string; onClose: () => void }) {
  const currency = useCurrency(bid);
  const [v, set] = useState(NO_SUPPLIER);
  const save = useAction(() => api.post(bpath(bid, "/ops/vendors"), supplierBody(v)), {
    invalidate: refresh(bid, "/ops/vendors"),
    success: "Supplier added",
    onSuccess: onClose,
  });
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Add a supplier"
      subtitle="Someone you buy goods or work from."
      submit="Add supplier"
      pending={save.isPending}
      disabled={!supplierReady(v)}
      onSubmit={() => save.mutate()}
    >
      <SupplierFields v={v} set={set} currency={currency} />
    </FormSheet>
  );
}

export function OrderSheet({
  bid,
  job,
  onClose,
}: {
  bid: string;
  /** Opened from a job: the cost belongs to that job. */
  job?: { id: string; name: string };
  onClose: () => void;
}) {
  const own = useCurrency(bid);
  const suppliers = useSuppliers(bid);
  const active = (suppliers.rows ?? []).filter((s) => s.status === "active");
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState(NO_SUPPLIER);
  const [made, setMade] = useState<Supplier | null>(null);
  const [vendorId, setVendorId] = useState("");
  const [what, setWhat] = useState("");
  const [amount, setAmount] = useState<number | null>(null);
  const [due, setDue] = useState("");
  const [jobId, setJobId] = useState(job?.id ?? "");
  const [category, setCategory] = useState("cost");
  const supplier = active.find((s) => s.id === vendorId) ?? (made?.id === vendorId ? made : undefined);
  const currency = supplier?.currency ?? own ?? "";
  const addSupplier = useAction(
    () => api.post<{ id: string; name: string }>(bpath(bid, "/ops/vendors"), supplierBody(draft)),
    {
      invalidate: refresh(bid, "/ops/vendors"),
      success: "Supplier added",
      onSuccess: (r) => {
        setMade({
          id: r.id,
          name: r.name,
          email: draft.email,
          service: draft.service,
          currency: draft.currency.trim().length === 3 ? draft.currency.trim() : (own ?? ""),
          status: "active",
        });
        setVendorId(r.id);
        setAdding(false);
        setDraft(NO_SUPPLIER);
      },
    },
  );
  const save = useAction(
    () =>
      api.post<Order>(bpath(bid, "/ops/purchase-orders"), {
        vendor_id: vendorId,
        project_id: jobId || null,
        description: what.trim(),
        amount_minor: amount,
        due_on: due,
        category,
      }),
    {
      invalidate: refresh(bid, "/ops/purchase-orders", "/decisions"),
      success: "Order saved. Nothing is sent until you say yes.",
      onSuccess: onClose,
    },
  );
  if (adding) {
    return (
      <FormSheet
        open
        onClose={() => setAdding(false)}
        title="Add a supplier"
        subtitle="Then you come back to the order."
        submit="Add supplier"
        pending={addSupplier.isPending}
        disabled={!supplierReady(draft)}
        onSubmit={() => addSupplier.mutate()}
      >
        <SupplierFields v={draft} set={setDraft} currency={own} />
      </FormSheet>
    );
  }
  const listed = made && !active.some((s) => s.id === made.id) ? [made, ...active] : active;
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Order from a supplier"
      subtitle="The order waits for your yes. Only then is it emailed to the supplier."
      submit="Save order"
      pending={save.isPending}
      disabled={!vendorId || what.trim().length < 2 || !amount || amount <= 0 || !due}
      onSubmit={() => save.mutate()}
    >
      <Field
        label="Supplier"
        hint={
          <button type="button" className="font-medium text-link hover:underline" onClick={() => setAdding(true)}>
            Add a supplier
          </button>
        }
      >
        {(id) => (
          <Select id={id} value={vendorId} onChange={(e) => setVendorId(e.target.value)} required>
            <option value="">{listed.length ? "Choose a supplier" : "No suppliers yet"}</option>
            {listed.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="What you are ordering">
        {(id) => <Textarea id={id} value={what} maxLength={5000} onChange={(e) => setWhat(e.target.value)} required />}
      </Field>
      <Field label="Amount" hint={supplier ? "In the currency this supplier bills in." : undefined}>
        {(id) => <MoneyInput id={id} value={amount} onChange={setAmount} currency={currency} required />}
      </Field>
      <Field label="Needed by" hint={due && due < today() ? `${day(due)} has already passed.` : undefined}>
        {(id) => <Input id={id} type="date" value={due} onChange={(e) => setDue(e.target.value)} required />}
      </Field>
      <Field label="For which job" hint="Optional. The cost then counts towards that job's profit.">
        {(id) => <JobSelect bid={bid} id={id} value={jobId} onChange={setJobId} optional fixedName={job?.name} />}
      </Field>
      <Field label="Kind of cost">
        {(id) => (
          <Select id={id} value={category} onChange={(e) => setCategory(e.target.value)}>
            {["cost", "software", "other"].map((c) => (
              <option key={c} value={c}>
                {categoryWord(c)}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </FormSheet>
  );
}
