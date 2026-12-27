/** Work from the trial period: what the AI would have done. A person says whether it was right. */
import { ClipboardCheck } from "lucide-react";
import { useState } from "react";
import { FormSheet, LoadedList, MoneyInput } from "@/components/kit";
import { Button, Card, EmptyState, Field, Input, Segmented, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { MoreButton } from "./more";
import { fieldLabel, Go, hubPath, isMoney, Preview, readable, useWho, useWords } from "./parts";
import type { Draft } from "./types";
import { REASONS, reasonWord } from "./words";

interface Mark {
  id: string;
  right: boolean;
  instead?: Record<string, unknown>;
  reason_code?: string;
  note?: string;
}

export function CheckTab({ bid }: { bid: string }) {
  const [show, setShow] = useState<"new" | "seen">("new");
  const list = useList<Draft>(bpath(bid, `/activation/shadow?graded=${show === "seen"}&limit=20`));
  const words = useWords(bid);
  const { currency, edits } = useWho(bid);
  const [wrong, setWrong] = useState<Draft | null>(null);
  const mark = useAction(({ id, ...body }: Mark) => api.post(bpath(bid, `/activation/shadow/${id}`), body), {
    invalidate: [bpath(bid, "/activation")],
    success: "Thank you. It learns from this.",
    onSuccess: () => setWrong(null),
  });
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-xl text-sm text-foreground/80">
          What the AI would have done while on trial. Nothing here was sent. Say whether it was right.
        </p>
        <Segmented
          size="sm"
          value={show}
          onChange={setShow}
          options={[
            { value: "new", label: "To check" },
            { value: "seen", label: "Checked" },
          ]}
        />
      </div>
      <LoadedList list={list} rows={4}>
        {(rows) =>
          rows.length ? (
            <div className="space-y-4">
              {rows.map((d) => (
                <Card key={d.id} className="p-5">
                  <p className="text-[13px] text-muted-foreground">
                    {words.action(d.action_type)}, {formatDateTime(d.at)}
                  </p>
                  <h2 className="mt-0.5 text-[16px] font-semibold break-words">{d.title}</h2>
                  {d.summary ? <p className="mt-1 text-sm text-foreground/80 break-words">{d.summary}</p> : null}
                  {d.why_now ? <p className="mt-1 text-[13px] text-muted-foreground">Why now: {d.why_now}</p> : null}
                  <div className="mt-3">
                    <Preview data={d.preview ?? d.payload} currency={currency} />
                  </div>
                  {d.graded ? (
                    <p className="mt-3 text-sm">
                      <span className={d.graded.right ? "font-medium text-success" : "font-medium text-destructive"}>
                        {d.graded.right ? "Right" : "Wrong"}
                      </span>
                      <span className="text-muted-foreground">
                        {d.graded.by === "match" ? ", read from what you did yourself" : ", you said"}
                      </span>
                      {d.note ? <span className="block text-foreground/80">{d.note}</span> : null}
                    </p>
                  ) : edits ? (
                    <div className="mt-4 flex flex-wrap gap-2">
                      <Button
                        variant="primary"
                        loading={mark.isPending && mark.variables?.id === d.id && mark.variables.right}
                        onClick={() => mark.mutate({ id: d.id, right: true })}
                      >
                        It was right
                      </Button>
                      <Button onClick={() => setWrong(d)}>It was wrong</Button>
                    </div>
                  ) : null}
                </Card>
              ))}
              <MoreButton list={list} />
            </div>
          ) : show === "new" ? (
            <EmptyState
              icon={<ClipboardCheck className="size-5" />}
              title="Nothing to check"
              body="When a skill is on trial, what it would have done shows here."
              action={
                <Go to={hubPath(bid)} search={{ tab: "trial" }}>
                  See which skills are on trial
                </Go>
              }
            />
          ) : (
            <EmptyState title="Nothing checked yet" />
          )
        }
      </LoadedList>
      {wrong ? (
        <Wrong
          key={wrong.id}
          d={wrong}
          currency={currency}
          pending={mark.isPending}
          onClose={() => setWrong(null)}
          onSave={mark.mutate}
        />
      ) : null}
    </>
  );
}

/** What it should have been: the same facts, ready to correct. */
function Wrong({
  d,
  currency,
  pending,
  onClose,
  onSave,
}: {
  d: Draft;
  currency?: string;
  pending: boolean;
  onClose: () => void;
  onSave: (m: Mark) => void;
}) {
  const fields = Object.entries(d.payload).filter(([k, v]) => readable(k, v)) as [string, string | number][];
  const own = typeof d.payload.currency === "string" ? d.payload.currency : (currency ?? "USD");
  const [values, setValues] = useState<Record<string, string | number | null>>(Object.fromEntries(fields));
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const set = (k: string, v: string | number | null) => setValues({ ...values, [k]: v });
  const instead = Object.fromEntries(
    fields
      .map(([k, was]): [string, unknown] => [
        k,
        typeof was === "number" && values[k] !== null ? Number(values[k]) : values[k],
      ])
      .filter(([k, v]) => v !== d.payload[k] && v !== null && !Number.isNaN(v)),
  );
  return (
    <FormSheet
      open
      onClose={onClose}
      title="What should it have been?"
      subtitle={d.title}
      submit="Save the correction"
      pending={pending}
      disabled={!reason && !note.trim() && !Object.keys(instead).length}
      onSubmit={() =>
        onSave({
          id: d.id,
          right: false,
          ...(Object.keys(instead).length ? { instead } : {}),
          ...(reason ? { reason_code: reason } : {}),
          ...(note.trim() ? { note: note.trim() } : {}),
        })
      }
    >
      <Field label="What was wrong?">
        {(id) => (
          <Select id={id} value={reason} onChange={(e) => setReason(e.target.value)}>
            <option value="">Pick a reason</option>
            {REASONS.map((r) => (
              <option key={r} value={r}>
                {reasonWord(r)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="In your words" hint="The AI reads this before it does the same kind of work again.">
        {(id) => <Textarea id={id} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />}
      </Field>
      {fields.length ? (
        <div className="space-y-3">
          <p className="text-[13px] text-muted-foreground">If the facts were wrong, correct them here.</p>
          {fields.map(([k, was]) => (
            <Field key={k} label={fieldLabel(k)}>
              {(id) =>
                isMoney(k) && typeof was === "number" ? (
                  <MoneyInput id={id} value={values[k] as number | null} currency={own} onChange={(v) => set(k, v)} />
                ) : typeof was === "string" && was.length > 80 ? (
                  <Textarea id={id} value={String(values[k] ?? "")} onChange={(e) => set(k, e.target.value)} />
                ) : (
                  <Input
                    id={id}
                    type={typeof was === "number" ? "number" : "text"}
                    step="any"
                    value={String(values[k] ?? "")}
                    onChange={(e) => set(k, e.target.value)}
                  />
                )
              }
            </Field>
          ))}
        </div>
      ) : null}
    </FormSheet>
  );
}
