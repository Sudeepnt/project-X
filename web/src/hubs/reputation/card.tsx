/** Answering a decision card without leaving this area: saying no with a reason, or reading it and choosing. */
import { useEffect, useState } from "react";
import { FormSheet, Loaded } from "@/components/kit";
import { HandHere, WithUs } from "@/components/review";
import { Button, Field, Select, Sheet, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction, useApi } from "@/lib/queries";
import type { Decision } from "@/lib/types";
import { touched, useYes } from "./data";
import { CopyButton, Note, Pill, Reading } from "./parts";
import { cardWord } from "./words";

/** "No" to one card, with the reason, so the next one is better. */
export function SayNo({
  bid,
  id,
  label = "Say no",
  onDone,
}: {
  bid: string;
  id: string;
  label?: string;
  onDone?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [why, setWhy] = useState("");
  const [note, setNote] = useState("");
  const reasons = useApi<{ code: string; label: string }[]>(open ? bpath(bid, "/decisions/reasons") : null);
  useEffect(() => {
    if (!open) return;
    setWhy("");
    setNote("");
  }, [open]);
  const no = useAction(
    () => api.post(bpath(bid, `/decisions/${id}/reject`), { reason_code: why, note: note.trim() || null }),
    {
      invalidate: touched(bid),
      success: "Noted. Nothing goes out.",
      onSuccess: () => {
        setOpen(false);
        onDone?.();
      },
    },
  );
  return (
    <>
      <Button size="sm" variant="ghost" onClick={() => setOpen(true)}>
        {label}
      </Button>
      <FormSheet
        open={open}
        onClose={() => setOpen(false)}
        title="Say no"
        subtitle="Nothing goes out. The reason helps us do better next time."
        submit="Say no"
        pending={no.isPending}
        disabled={!why}
        onSubmit={() => no.mutate()}
      >
        <Field label="Why not">
          {(f) => (
            <Select id={f} value={why} onChange={(e) => setWhy(e.target.value)}>
              <option value="" disabled>
                Pick a reason
              </option>
              {(reasons.data ?? []).map((r) => (
                <option key={r.code} value={r.code}>
                  {r.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Anything to add" hint="You can leave it empty.">
          {(f) => <Textarea id={f} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />}
        </Field>
      </FormSheet>
    </>
  );
}

/** One card on the side, with its full words and both answers. */
export function CardSheet({ bid, id, onClose }: { bid: string; id: string | null; onClose: () => void }) {
  const card = useApi<Decision>(id ? bpath(bid, `/decisions/${id}`) : null);
  const yes = useYes(
    bid,
    card.data?.kind === "manual_task" ? "Marked as sent" : "Approved. It is on its way.",
    onClose,
  );
  return (
    <Sheet open={!!id} onOpenChange={(o) => !o && onClose()} title={card.data?.title ?? "One moment"}>
      <Loaded query={card}>
        {(d) => (
          <div className="space-y-4">
            {d.summary ? <Reading>{d.summary}</Reading> : null}
            {d.status === "pending" && d.kind === "manual_task" ? (
              <Note>You chose to send these yourself. Copy it into your own email, send it, then tell us.</Note>
            ) : null}
            {d.status === "pending" && d.review?.with === "projectx" ? (
              <WithUs bid={bid} d={d} />
            ) : d.status === "pending" ? (
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                {d.kind === "manual_task" ? <CopyButton text={d.summary} label="Copy the email" done="Copied" /> : null}
                <Button variant="primary" size="sm" loading={yes.isPending} onClick={() => yes.mutate({ id: d.id })}>
                  {d.kind === "manual_task" ? "I have sent it" : "Approve and send"}
                </Button>
                <SayNo bid={bid} id={d.id} onDone={onClose} />
                <HandHere bid={bid} d={d} onSent={onClose} />
              </div>
            ) : (
              <Pill word={cardWord(d.status)} />
            )}
          </div>
        )}
      </Loaded>
    </Sheet>
  );
}
