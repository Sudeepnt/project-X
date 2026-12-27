/** One piece of work in an employee's hands: what it is, how it's done, and the ways to finish it. */
import { type FormEvent, useState } from "react";
import { Button, Field, Input, Select, Skeleton, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney, sentence } from "@/lib/format";
import { useAction, useApi } from "@/lib/queries";
import { Heading, Line, Panel } from "./panel";

interface Packet {
  item: { id: string; title: string; details: string; kind: string; pack: string | null };
  business: { id: string; name: string | null };
  decision: {
    id: string;
    kind: string;
    status: string;
    title: string;
    summary: string;
    why_now: string | null;
    payload: Record<string, unknown>;
    options: { key: string; label: string }[] | null;
    cost_minor: number | null;
    currency: string | null;
    if_no: string | null;
    undo: string | null;
  } | null;
  how_its_done: { steps?: string[] } | null;
}

const REASONS = [
  ["wrong_facts", "Something in it is wrong"],
  ["off_brand", "It doesn't sound like them"],
  ["too_salesy", "Too pushy"],
  ["bad_timing", "Not now"],
  ["not_needed", "It isn't needed"],
  ["too_expensive", "It costs too much"],
  ["other", "Something else"],
];

export const DESK = "/api/v1/village/desk";

export function WorkPanel({ business, item, onClose }: { business: string; item: string; onClose: () => void }) {
  const path = `/api/v1/bench/items/${business}/${item}`;
  const { data, error } = useApi<Packet>(path);
  const [mode, setMode] = useState<"done" | "return" | "reject" | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const [learned, setLearned] = useState("");
  const [reason, setReason] = useState("other");
  const [option, setOption] = useState("");
  const finish = useAction((v: { how: string; body: object }) => api.post(`${path}/${v.how}`, v.body), {
    invalidate: [DESK],
    success: mode === "return" ? "Handed back. They've been told." : "Done. Thank you.",
    onSuccess: onClose,
  });
  if (!data)
    return (
      <Panel side="right" title="Work" onClose={onClose}>
        {error ? <p className="text-sm text-muted-foreground">{error.message}</p> : <Skeleton className="h-40" />}
      </Panel>
    );
  const d = data.decision;
  const decides = d?.status === "pending" && d.kind !== "manual_task";
  const words = Object.entries(d?.payload ?? {}).filter(
    ([, v]) => typeof v === "string" && v.length > 0 && !/^[0-9a-f-]{36}$/.test(v as string),
  );
  const send = (how: string, body: object) => finish.mutate({ how, body });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (mode === "done") send("done", { note, learned });
    else if (mode === "return") send("return", { reason: note });
    else if (mode === "reject") send("reject", { reason_code: reason, note: note || null });
  };
  return (
    <Panel
      side="right"
      title={data.item.title}
      subtitle={`For ${data.business.name}`}
      onClose={onClose}
      footer={
        mode ? (
          <form onSubmit={submit} className="space-y-3">
            {mode === "reject" ? (
              <Field label="Why not?">
                {(id) => (
                  <Select id={id} value={reason} onChange={(e) => setReason(e.target.value)}>
                    {REASONS.map(([k, l]) => (
                      <option key={k} value={k}>
                        {l}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            ) : null}
            <Field
              label={
                mode === "done"
                  ? "What you did"
                  : mode === "return"
                    ? "What you need from them"
                    : "A note for the record"
              }
            >
              {(id) => (
                <Textarea
                  id={id}
                  className="min-h-16"
                  required={mode !== "reject"}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
              )}
            </Field>
            {mode === "done" && data.item.pack ? (
              <Field
                label="What to write down so nobody does this by hand again"
                hint="Optional. The specialist for this work reads it."
              >
                {(id) => <Input id={id} value={learned} onChange={(e) => setLearned(e.target.value)} />}
              </Field>
            ) : null}
            <div className="flex gap-2">
              <Button type="submit" variant="primary" loading={finish.isPending}>
                {mode === "done" ? "Mark as done" : mode === "return" ? "Hand it back" : "Reject it"}
              </Button>
              <Button variant="ghost" onClick={() => setMode(null)}>
                Back
              </Button>
            </div>
          </form>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            {decides ? (
              <>
                <Button
                  variant="primary"
                  loading={finish.isPending}
                  disabled={!!d?.options?.length && !option}
                  onClick={() =>
                    send("approve", { payload_patch: Object.keys(edits).length ? edits : null, option: option || null })
                  }
                >
                  {Object.keys(edits).length ? "Approve with my edits" : "Approve"}
                </Button>
                <Button onClick={() => setMode("reject")}>Reject</Button>
              </>
            ) : (
              <Button variant="primary" onClick={() => setMode("done")}>
                I've done it
              </Button>
            )}
            <Button variant="ghost" onClick={() => setMode("return")}>
              Hand back
            </Button>
          </div>
        )
      }
    >
      {data.item.details && data.item.details !== d?.summary ? (
        <p className="text-sm whitespace-pre-wrap text-foreground/80">{data.item.details}</p>
      ) : null}
      {d ? (
        <>
          <Heading>{d.title}</Heading>
          <p className="text-sm whitespace-pre-wrap">{d.summary}</p>
          <div className="mt-2">
            {d.why_now ? <p className="text-[13px] text-foreground/80">{d.why_now}</p> : null}
            {d.cost_minor ? <Line label="Costs">{formatMoney(d.cost_minor, d.currency ?? "USD")}</Line> : null}
            {d.if_no ? <Line label="If not">{d.if_no}</Line> : null}
            {d.undo ? <Line label="Undo">{d.undo}</Line> : null}
          </div>
          {decides && d.options?.length ? (
            <Field label="Choose one" className="mt-3">
              {(id) => (
                <Select id={id} value={option} onChange={(e) => setOption(e.target.value)}>
                  <option value="">Choose</option>
                  {d.options?.map((o) => (
                    <option key={o.key} value={o.key}>
                      {o.label}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          ) : null}
          {decides && words.length ? (
            <div className="mt-4 space-y-3">
              {words.map(([k, v]) => (
                <Field key={k} label={sentence(k)}>
                  {(id) => (
                    <Textarea
                      id={id}
                      className="min-h-12 text-sm"
                      value={edits[k] ?? (v as string)}
                      onChange={(e) => setEdits({ ...edits, [k]: e.target.value })}
                    />
                  )}
                </Field>
              ))}
            </div>
          ) : null}
        </>
      ) : null}
      {data.how_its_done?.steps?.length ? (
        <>
          <Heading>How it's done</Heading>
          <ol className="list-decimal space-y-1 pl-4 text-[13px] text-foreground/80">
            {data.how_its_done.steps.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
        </>
      ) : null}
    </Panel>
  );
}
