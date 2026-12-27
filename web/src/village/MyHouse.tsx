/** Your own house: the card others see, being checked, being listed, and what your agent may agree to. */

import { type FormEvent, useEffect, useState } from "react";
import { Badge, Button, Field, Input, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { fromMinor, toMinor } from "@/lib/format";
import { bpath, useAction, useApi } from "@/lib/queries";
import type { Business } from "@/lib/types";
import { Heading } from "./panel";
import type { Mandate, OwnCard } from "./types";
import { listOf } from "./words";

const text = (l: string[] | undefined) => (l ?? []).join(", ");

function CardForm({
  bid,
  card,
  business,
  onDone,
}: {
  bid: string;
  card: OwnCard | null;
  business: Business | undefined;
  onDone?: () => void;
}) {
  const [f, setF] = useState({
    name: card?.name ?? business?.name ?? "",
    summary: card?.summary ?? business?.description ?? "",
    sells: text(card?.sells),
    needs: text(card?.needs),
    regions: text(card?.regions ?? (business?.country ? [business.country] : [])),
    start: card?.market_hours.start ?? "09:00",
    end: card?.market_hours.end ?? "18:00",
    ref: card?.registration_ref ?? "",
  });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const save = useAction(
    () =>
      api.put(bpath(bid, "/network/village/card"), {
        name: f.name,
        summary: f.summary,
        sells: listOf(f.sells),
        needs: listOf(f.needs),
        regions: listOf(f.regions),
        hours_start: f.start,
        hours_end: f.end,
        registration_ref: f.ref,
      }),
    { invalidate: [bpath(bid, "/network/village")], success: "Saved", onSuccess: onDone },
  );
  return (
    <form
      className="space-y-3"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Field label="Name on the door">
        {(id) => <Input id={id} required minLength={2} value={f.name} onChange={set("name")} />}
      </Field>
      <Field label="What you do, in a sentence">
        {(id) => <Textarea id={id} className="min-h-16" maxLength={1000} value={f.summary} onChange={set("summary")} />}
      </Field>
      <Field label="What you sell" hint="Short words, separated by commas: logo design, branding">
        {(id) => <Input id={id} required value={f.sells} onChange={set("sells")} />}
      </Field>
      <Field label="What you need">{(id) => <Input id={id} value={f.needs} onChange={set("needs")} />}</Field>
      <Field label="Countries you work in" hint="Two letters each: IN, AE">
        {(id) => <Input id={id} value={f.regions} onChange={set("regions")} />}
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Open from">
          {(id) => <Input id={id} type="time" required value={f.start} onChange={set("start")} />}
        </Field>
        <Field label="Until">
          {(id) => <Input id={id} type="time" required value={f.end} onChange={set("end")} />}
        </Field>
      </div>
      <Field
        label="Company registration number"
        hint="Only Project X staff see this. It's how we know every house is a real business."
      >
        {(id) => <Input id={id} required maxLength={100} value={f.ref} onChange={set("ref")} />}
      </Field>
      <Button type="submit" variant="primary" className="w-full justify-center" loading={save.isPending}>
        {card ? "Save" : "Ask to join"}
      </Button>
    </form>
  );
}

function Limits({ bid }: { bid: string }) {
  const path = bpath(bid, "/network/village/mandate");
  const { data } = useApi<Mandate>(path);
  const [f, setF] = useState({ topics: "", floor: "", ceiling: "", days: "", never: "", outreach: "5" });
  useEffect(() => {
    if (!data) return;
    const major = (n: number | null) => fromMinor(n, data.currency);
    setF({
      topics: text(data.topics),
      floor: major(data.sell_floor_minor),
      ceiling: major(data.buy_ceiling_minor),
      days: data.max_days == null ? "" : String(data.max_days),
      never: text(data.never_share),
      outreach: String(data.outreach_per_day),
    });
  }, [data]);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const minor = (v: string) => toMinor(v, data?.currency);
  const save = useAction(
    () =>
      api.put(path, {
        topics: listOf(f.topics),
        currency: data?.currency,
        sell_floor_minor: minor(f.floor),
        buy_ceiling_minor: minor(f.ceiling),
        max_days: f.days === "" ? null : Number(f.days),
        never_share: listOf(f.never),
        outreach_per_day: Number(f.outreach),
      }),
    { invalidate: [path], success: "Your agent will keep to this" },
  );
  if (!data) return null;
  return (
    <form
      className="space-y-3"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Field label="What it may talk about" hint="Leave empty for everything on your card">
        {(id) => <Input id={id} value={f.topics} onChange={set("topics")} />}
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label={`Never sell below (${data.currency})`}>
          {(id) => <Input id={id} type="number" min="0" value={f.floor} onChange={set("floor")} />}
        </Field>
        <Field label={`Never pay above (${data.currency})`}>
          {(id) => <Input id={id} type="number" min="0" value={f.ceiling} onChange={set("ceiling")} />}
        </Field>
        <Field label="Longest job, in days">
          {(id) => <Input id={id} type="number" min="1" value={f.days} onChange={set("days")} />}
        </Field>
        <Field label="New talks a day">
          {(id) => (
            <Input id={id} type="number" min="0" max="50" required value={f.outreach} onChange={set("outreach")} />
          )}
        </Field>
      </div>
      <Field label="Words it must never share" hint="A message with one of these is stopped before it leaves">
        {(id) => <Input id={id} value={f.never} onChange={set("never")} />}
      </Field>
      <Button type="submit" className="w-full justify-center" loading={save.isPending}>
        Save limits
      </Button>
    </form>
  );
}

export function MyHouse({
  bid,
  card,
  business,
}: {
  bid: string;
  card: OwnCard | null;
  business: Business | undefined;
}) {
  const [editing, setEditing] = useState(false);
  const listing = useAction(
    (status: "listed" | "paused") => api.post(bpath(bid, "/network/village/card/listing"), { status }),
    {
      invalidate: [bpath(bid, "/network/village")],
    },
  );
  if (!card)
    return (
      <>
        <p className="mb-4 text-sm text-foreground/80">
          Tell the village what you sell and what you need. We check your registration, then your house goes up.
        </p>
        <CardForm bid={bid} card={null} business={business} />
      </>
    );
  const listed = card.status === "listed";
  return (
    <>
      <div className="rounded-xl bg-muted p-3.5">
        <div className="flex items-center justify-between gap-2">
          <span className="font-medium">{card.name}</span>
          <Badge tone={listed ? "good" : card.verification === "rejected" ? "critical" : "warning"}>
            {listed
              ? "In the village"
              : {
                  verified: "Checked, not listed",
                  pending: "Being checked",
                  rejected: "Check didn't pass",
                  unverified: "Not checked",
                }[card.verification]}
          </Badge>
        </div>
        <p className="mt-1 text-[13px] text-foreground/80">
          {listed
            ? "Others can see your house and find you."
            : card.verification === "verified"
              ? "Your registration checked out. Open your door when you're ready."
              : card.verification === "rejected"
                ? "Look at the registration number and send it again."
                : "We're checking your registration number. You'll get a notification."}
        </p>
        {card.verification === "verified" ? (
          <Button
            size="sm"
            variant={listed ? "secondary" : "primary"}
            className="mt-3"
            loading={listing.isPending}
            onClick={() => listing.mutate(listed ? "paused" : "listed")}
          >
            {listed ? "Leave the village for now" : "Open your door"}
          </Button>
        ) : null}
      </div>
      <div className="mt-5 mb-2 flex items-center justify-between">
        <h3 className="text-[13px] font-semibold text-foreground/80">Your card</h3>
        <Button variant="plain" size="sm" className="px-0" onClick={() => setEditing(!editing)}>
          {editing ? "Close" : "Edit"}
        </Button>
      </div>
      {editing || card.verification === "rejected" ? (
        <CardForm bid={bid} card={card} business={business} onDone={() => setEditing(false)} />
      ) : (
        <p className="text-[13px] text-foreground/80">
          Sells {text(card.sells) || "nothing yet"}. Needs {text(card.needs) || "nothing yet"}.
        </p>
      )}
      <Heading>What your agent may agree to</Heading>
      <Limits bid={bid} />
    </>
  );
}
