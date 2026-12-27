/** The Contracts tab: every agreement, filtered by where it stands, and the way to add one already signed. */
import { FileSignature, Plus } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, FormSheet, MoneyInput, Section, useParam } from "@/components/kit";
import { Button, EmptyState, Field, Input, Segmented, Select, Switch, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { useNavigate } from "@/lib/nav";
import { bpath, useAction, useList } from "@/lib/queries";
import { hubPath, inRange, ListLoaded, legalPaths, NumberInput, Pill, useRefreshSoon } from "./parts";
import type { Contract } from "./types";
import { CONTRACT_KINDS, contractKind, contractWord, day } from "./words";

const FILTERS = [
  { value: "all", label: "All", status: "" },
  { value: "draft", label: "To sign", status: "draft" },
  { value: "active", label: "In force", status: "active" },
  { value: "ended", label: "Ended", status: "expired,terminated" },
] as const;

function ends(c: Contract): string {
  if (!c.end_date) return c.status === "active" ? "No end date" : "—";
  return c.auto_renews ? `${day(c.end_date)}, then renews by itself` : day(c.end_date);
}

export function ContractsTab({ bid, currency }: { bid: string; currency: string | undefined }) {
  const navigate = useNavigate();
  const [shown, setShown] = useParam("show");
  const filter = FILTERS.find((f) => f.value === shown) ?? FILTERS[0];
  const [adding, setAdding] = useState(false);
  const list = useList<Contract>(
    bpath(bid, `/legal/contracts?limit=50${filter.status ? `&status=${filter.status}` : ""}`),
  );
  const columns: Column<Contract>[] = [
    {
      header: "Contract",
      cell: (c) => (
        <span>
          <span className="font-medium break-words">{c.title}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">With {c.counterparty}</span>
        </span>
      ),
    },
    { header: "Kind", cell: (c) => contractKind(c.kind), wide: true },
    {
      header: "Value",
      align: "right",
      cell: (c) => (c.value_minor > 0 ? formatMoney(c.value_minor, c.currency) : "—"),
    },
    { header: "Ends", cell: ends },
    { header: "Status", cell: (c) => <Pill word={contractWord(c.status)} /> },
  ];
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      Add a signed contract
    </Button>
  );
  return (
    <>
      <Section
        title="Contracts"
        subtitle="When you win a deal or hire someone, the agreement is drafted here for you to read, change and send for signature."
        action={add}
        flush
      >
        <div className="px-5 pb-4">
          <Segmented
            value={filter.value}
            onChange={(v) => setShown(v === "all" ? null : v)}
            options={FILTERS.map((f) => ({ value: f.value, label: f.label }))}
          />
        </div>
        <ListLoaded list={list}>
          {(rows) => (
            <DataTable
              label="Contracts"
              rows={rows}
              columns={columns}
              rowKey={(c) => c.id}
              onRowClick={(c) => navigate({ to: hubPath(bid, c.id) as string })}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                filter.value === "all" ? (
                  <EmptyState
                    icon={<FileSignature className="size-5" aria-hidden />}
                    title="No contracts yet"
                    body="When you win a deal or hire someone, the agreement is drafted here for you. You can also add one you have already signed."
                    action={add}
                  />
                ) : (
                  <EmptyState
                    title="Nothing here"
                    body="No contract stands like this right now."
                    action={<Button onClick={() => setShown(null)}>Show all contracts</Button>}
                  />
                )
              }
            />
          )}
        </ListLoaded>
      </Section>
      <AddContract bid={bid} currency={currency} open={adding} onClose={() => setAdding(false)} />
    </>
  );
}

/* ------------------------------------------------------------------ add one that is already signed */

const BLANK = {
  kind: "customer",
  title: "",
  counterparty: "",
  body: "",
  value_minor: null as number | null,
  start_date: "",
  end_date: "",
  auto_renews: false,
  notice_days: "30",
};

function AddContract({
  bid,
  currency,
  open,
  onClose,
}: {
  bid: string;
  currency: string | undefined;
  open: boolean;
  onClose: () => void;
}) {
  const navigate = useNavigate();
  const soon = useRefreshSoon(bid);
  const [f, setF] = useState(BLANK);
  const set = (patch: Partial<typeof BLANK>) => setF((old) => ({ ...old, ...patch }));
  const backwards = !!f.start_date && !!f.end_date && f.end_date < f.start_date;
  const short = f.body.trim().length > 0 && f.body.trim().length < 20;
  const ready =
    !!f.title.trim() &&
    !!f.counterparty.trim() &&
    f.body.trim().length >= 20 &&
    !backwards &&
    inRange(f.notice_days, 0, 365);
  const save = useAction(
    () =>
      api.post<Contract>(bpath(bid, "/legal/contracts"), {
        kind: f.kind,
        title: f.title.trim(),
        counterparty: f.counterparty.trim(),
        body: f.body.trim(),
        value_minor: f.value_minor ?? 0,
        start_date: f.start_date || undefined,
        end_date: f.end_date || undefined,
        auto_renews: f.auto_renews,
        notice_days: Number(f.notice_days),
      }),
    {
      invalidate: legalPaths(bid),
      success: "Added. Dates found in it will show under Deadlines in a moment.",
      onSuccess: (c) => {
        soon();
        setF(BLANK);
        onClose();
        navigate({ to: hubPath(bid, c.id) as string });
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add a signed contract"
      subtitle="For an agreement that both sides have already signed. It counts as in force as soon as you save it."
      submit="Add contract"
      pending={save.isPending}
      disabled={!ready}
      onSubmit={() => save.mutate()}
    >
      <Field label="What kind of contract">
        {(id) => (
          <Select id={id} value={f.kind} onChange={(e) => set({ kind: e.target.value })}>
            {CONTRACT_KINDS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Title">
        {(id) => (
          <Input
            id={id}
            required
            maxLength={200}
            placeholder="Supply agreement"
            value={f.title}
            onChange={(e) => set({ title: e.target.value })}
          />
        )}
      </Field>
      <Field label="With whom" hint="The other side's name, as the contract writes it.">
        {(id) => (
          <Input
            id={id}
            required
            maxLength={200}
            value={f.counterparty}
            onChange={(e) => set({ counterparty: e.target.value })}
          />
        )}
      </Field>
      <Field
        label="The contract's words"
        hint="Paste the full text. Dates promised in it are read out and become reminders."
        error={short ? "Paste the whole contract: this is too short to be one." : null}
      >
        {(id) => (
          <Textarea
            id={id}
            required
            maxLength={200000}
            className="min-h-40"
            value={f.body}
            onChange={(e) => set({ body: e.target.value })}
          />
        )}
      </Field>
      {currency ? (
        <Field label="What it is worth" hint="Leave empty if it has no fixed value.">
          {(id) => (
            <MoneyInput id={id} currency={currency} value={f.value_minor} onChange={(v) => set({ value_minor: v })} />
          )}
        </Field>
      ) : null}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Starts on">
          {(id) => (
            <Input id={id} type="date" value={f.start_date} onChange={(e) => set({ start_date: e.target.value })} />
          )}
        </Field>
        <Field label="Ends on" error={backwards ? "The end is before the start." : null}>
          {(id) => <Input id={id} type="date" value={f.end_date} onChange={(e) => set({ end_date: e.target.value })} />}
        </Field>
      </div>
      <div className="flex items-center justify-between gap-4 rounded-xl bg-muted px-4 py-3">
        <div className="min-w-0">
          <p className="text-sm font-medium">Renews by itself</p>
          <p className="text-[13px] text-muted-foreground">It rolls over at the end unless someone gives notice.</p>
        </div>
        <Switch label="Renews by itself" checked={f.auto_renews} onCheckedChange={(v) => set({ auto_renews: v })} />
      </div>
      <Field
        label="Notice needed, in days"
        hint="How long before the end either side must say it wants out. You are reminded before that day."
        error={f.notice_days !== "" && !inRange(f.notice_days, 0, 365) ? "Between 0 and 365 days." : null}
      >
        {(id) => (
          <NumberInput id={id} min={0} max={365} value={f.notice_days} onChange={(v) => set({ notice_days: v })} />
        )}
      </Field>
    </FormSheet>
  );
}
