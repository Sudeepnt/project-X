/** What only staff do: check new members, settle disputes, and see how the team is doing. */
import { useState } from "react";
import { Button, Field, Skeleton, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import { Chips, Heading, Line, Panel } from "./panel";
import type { Deal, DisputeRow, OwnCard } from "./types";
import { DESK } from "./WorkPanel";

export function Checks({ checks }: { checks: OwnCard[] }) {
  const decide = useAction(
    (v: { id: string; approve: boolean }) => api.post(`/api/v1/village/members/${v.id}/verify`, { approve: v.approve }),
    { invalidate: [DESK], success: "They've been told" },
  );
  if (!checks.length)
    return <p className="py-6 text-center text-sm text-muted-foreground">Nobody is waiting to join.</p>;
  return (
    <ul className="space-y-3">
      {checks.map((c) => (
        <li key={c.id} className="rounded-xl p-3.5 ring-1 ring-border">
          <p className="text-sm font-medium">{c.name}</p>
          <p className="mt-0.5 text-[13px] text-foreground/80">{c.summary}</p>
          <Line label="Registration">
            <span className="font-mono text-[13px]">{c.registration_ref}</span>
          </Line>
          <Line label="Countries">{c.regions.join(", ") || "Not said"}</Line>
          <div className="mt-1 mb-3">
            <Chips items={c.sells} />
          </div>
          <div className="flex gap-2">
            <Button
              size="sm"
              variant="primary"
              disabled={decide.isPending}
              onClick={async () => {
                const sure = await ask({
                  title: `Is ${c.name} registered?`,
                  body: `Say yes only after finding ${c.registration_ref} in the company register. Everyone in the village relies on this check.`,
                  confirmLabel: "Yes, it's registered",
                });
                if (sure) decide.mutate({ id: c.id, approve: true });
              }}
            >
              It checks out
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={decide.isPending}
              onClick={() => decide.mutate({ id: c.id, approve: false })}
            >
              It doesn't
            </Button>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function Disputes({ rows, onOpen }: { rows: DisputeRow[]; onOpen: (ref: string) => void }) {
  if (!rows.length) return <p className="py-6 text-center text-sm text-muted-foreground">No open disputes.</p>;
  return (
    <ul className="-mx-2">
      {rows.map((d) => (
        <li key={d.ref}>
          <button
            type="button"
            onClick={() => onOpen(d.ref)}
            className="w-full rounded-xl px-2 py-2.5 text-left hover:bg-muted"
          >
            <span className="block text-sm font-medium">
              {d.buyer ?? "A buyer"} and {d.seller ?? "a seller"}
            </span>
            <span className="block text-xs text-muted-foreground">
              {d.price_minor && d.currency ? `${formatMoney(d.price_minor, d.currency)}, ` : ""}
              {d.paid ? "already paid" : "not paid yet"}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

type Side = { deal: Deal; messages: Deal["messages"] };
export function DisputePanel({ id, onClose }: { id: string; onClose: () => void }) {
  const { data, error } = useApi<{ ref: string; buyer: Side; seller: Side }>(`/api/v1/village/disputes/${id}`);
  const [note, setNote] = useState("");
  const settle = useAction(
    (outcome: "continue" | "cancelled") => api.post(`/api/v1/village/disputes/${id}/resolve`, { outcome, note }),
    {
      invalidate: [DESK],
      success: "Both sides have been told",
      onSuccess: onClose,
    },
  );
  if (!data)
    return (
      <Panel side="right" title="Dispute" onClose={onClose}>
        {error ? <p className="text-sm text-muted-foreground">{error.message}</p> : <Skeleton className="h-40" />}
      </Panel>
    );
  const terms = data.buyer.deal.terms;
  const opened = data.buyer.deal.dispute;
  return (
    <Panel
      side="right"
      title={data.buyer.deal.title}
      subtitle={`${data.seller.deal.peer} buys, ${data.buyer.deal.peer} sells`}
      onClose={onClose}
      footer={
        <div className="space-y-3">
          <Field label="What you decided and why" hint="Both sides read this.">
            {(fid) => <Textarea id={fid} className="min-h-16" value={note} onChange={(e) => setNote(e.target.value)} />}
          </Field>
          <div className="flex gap-2">
            <Button
              variant="primary"
              disabled={note.trim().length < 3}
              loading={settle.isPending}
              onClick={() => settle.mutate("continue")}
            >
              The deal stands
            </Button>
            <Button disabled={note.trim().length < 3 || settle.isPending} onClick={() => settle.mutate("cancelled")}>
              Cancel the deal
            </Button>
          </div>
        </div>
      }
    >
      {opened ? (
        <div className="rounded-xl bg-destructive/10 p-3 text-[13px]">
          <p className="font-medium">The {opened.opened_by} says</p>
          <p className="mt-0.5">{opened.reason}</p>
        </div>
      ) : null}
      {terms ? (
        <>
          <Heading>What they signed</Heading>
          <Line label="Price">{formatMoney(terms.price_minor, terms.currency)}</Line>
          <Line label="Work">{terms.scope}</Line>
          <Line label="Dates">
            {terms.start} to {terms.end}
          </Line>
        </>
      ) : null}
      <Heading>What was said</Heading>
      <ul className="space-y-2.5">
        {data.buyer.messages.map((m) => (
          <li key={m.id} className="text-[13px]">
            <span className="text-xs text-muted-foreground">{m.label}</span>
            <p className="whitespace-pre-wrap">{m.body}</p>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
