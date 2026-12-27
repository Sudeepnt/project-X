/** Signing: who was asked, who has signed, and the form that asks for a yes before anything is emailed. */
import { CircleCheck, Clock, Plus, Signature, X } from "lucide-react";
import { useState } from "react";
import { FormSheet, Loaded, Section } from "@/components/kit";
import { Button, EmptyState, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { bpath, useAction } from "@/lib/queries";
import { decisionPath, Go, legalPaths, Notice, Pill, type Read, useCard, WaitingNote } from "./parts";
import type { Contract, SignatureRequest } from "./types";
import { signingWord } from "./words";

const FINGERPRINT =
  "A code made from the exact text. If one letter of the contract changed, the code would be different, so it shows what each person signed.";

function Request({ bid, r }: { bid: string; r: SignatureRequest }) {
  const card = useCard(bid, r.status === "draft" ? r.decision_id : null);
  // A request that was asked for and then refused stays "draft" for ever: say what really happened.
  const refused = r.status === "draft" && card && !["pending", "approved", "executed"].includes(card.status);
  const [explained, setExplained] = useState(false);
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <Pill word={refused ? { label: "Not sent", tone: "neutral" } : signingWord(r.status)} />
        <span className="text-[13px] text-muted-foreground">
          {r.completed_at
            ? `Finished ${formatDateTime(r.completed_at)}`
            : r.created_at
              ? `Asked for ${formatDateTime(r.created_at)}`
              : null}
        </span>
      </div>
      {r.status === "draft" && r.decision_id && card?.status === "pending" ? (
        <div className="mt-3">
          <WaitingNote bid={bid} id={r.decision_id}>
            Nothing has been emailed. The signers get their link when you say yes.
          </WaitingNote>
        </div>
      ) : refused ? (
        <p className="mt-2 text-sm text-foreground/80">
          Sending was not approved, so nobody was emailed.{" "}
          {r.decision_id ? <Go to={decisionPath(bid, r.decision_id)}>See the card</Go> : null}
        </p>
      ) : r.status === "void" ? (
        <p className="mt-2 text-sm text-foreground/80">
          The contract's text changed after this was prepared, so it was cancelled. Send it for signature again.
        </p>
      ) : null}
      <ul className="mt-3 space-y-2">
        {r.signers.map((s) => (
          <li key={s.email} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-0.5 text-sm">
            <span className="min-w-0">
              <span className="font-medium break-words">{s.name}</span>
              <span className="block text-[13px] text-muted-foreground break-all">{s.email}</span>
            </span>
            {s.signed_at ? (
              <span className="inline-flex items-center gap-1.5 text-success">
                <CircleCheck className="size-4" aria-hidden />
                Signed {formatDateTime(s.signed_at)}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 text-foreground/80">
                <Clock className="size-4" aria-hidden />
                Not yet
              </span>
            )}
          </li>
        ))}
      </ul>
      <p className="mt-3 flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
        <span>Fingerprint of the text:</span>
        <span className="font-mono break-all">{r.sha256.slice(0, 16)}…</span>
        <button
          type="button"
          aria-label="What is the fingerprint?"
          aria-expanded={explained}
          onClick={() => setExplained((e) => !e)}
          className="inline-flex size-6 items-center justify-center rounded-full bg-muted text-xs font-semibold text-foreground/80 hover:bg-accent"
        >
          ?
        </button>
      </p>
      {explained ? <p className="mt-1 max-w-xl text-xs text-foreground/80">{FINGERPRINT}</p> : null}
    </li>
  );
}

export function Signatures({
  bid,
  c,
  requests,
  onSend,
}: {
  bid: string;
  c: Contract;
  requests: Read<{ items: SignatureRequest[] }>;
  onSend: () => void;
}) {
  const draft = c.status === "draft";
  return (
    <Section
      title="Signatures"
      subtitle="Each signer gets a link by email, reads the contract, types their name and agrees. Their name, the time and the text's fingerprint are kept."
      flush
    >
      <Loaded query={requests} rows={2}>
        {(d) =>
          d.items.length ? (
            <ul className="divide-y divide-border border-t border-border">
              {d.items.map((r) => (
                <Request key={r.request_id} bid={bid} r={r} />
              ))}
            </ul>
          ) : (
            <EmptyState
              icon={<Signature className="size-5" aria-hidden />}
              title={draft ? "Not sent for signature yet" : "No signing record"}
              body={
                draft
                  ? "Say who signs. Each person is emailed a link after you say yes."
                  : "This contract was not signed through a link from here."
              }
              action={
                draft ? (
                  <Button variant="primary" onClick={onSend}>
                    Send for signature
                  </Button>
                ) : undefined
              }
            />
          )
        }
      </Loaded>
    </Section>
  );
}

/* ------------------------------------------------------------------ ask to send it */

interface Row {
  key: number;
  name: string;
  email: string;
}
let rowNo = 0;
const blank = (): Row => ({ key: ++rowNo, name: "", email: "" });
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function SendForSignature({
  bid,
  c,
  open,
  onClose,
}: {
  bid: string;
  c: Contract;
  open: boolean;
  onClose: () => void;
}) {
  const [rows, setRows] = useState<Row[]>(() => [blank(), blank()]);
  const used = rows.filter((r) => r.name.trim() || r.email.trim());
  const ready = used.length > 0 && used.every((r) => r.name.trim() && EMAIL.test(r.email.trim()));
  const set = (key: number, patch: Partial<Row>) =>
    setRows((old) => old.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  const send = useAction(
    () =>
      api.post<{ id: string; decision_id: string }>(bpath(bid, `/legal/contracts/${c.id}/signatures`), {
        signers: used.map((r) => ({ name: r.name.trim(), email: r.email.trim() })),
      }),
    {
      invalidate: legalPaths(bid),
      success: "Waiting for your yes. Nothing is sent until you approve.",
      onSuccess: () => {
        setRows([blank(), blank()]);
        onClose();
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Send for signature"
      subtitle={c.title}
      submit="Ask to send"
      pending={send.isPending}
      disabled={!ready}
      onSubmit={() => send.mutate()}
    >
      <Notice>
        Everyone who must sign goes here, including the person signing for your side. Each gets their own link. Nothing
        is emailed until you say yes on the card this makes.
      </Notice>
      <fieldset className="space-y-3">
        <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">Who signs</legend>
        {rows.map((r, i) => (
          <div key={r.key} className="rounded-xl bg-muted p-3">
            <div className="flex items-start gap-2">
              <div className="min-w-0 flex-1 space-y-2">
                <Input
                  aria-label={`Name of signer ${i + 1}`}
                  placeholder="Full name, as they will type it"
                  maxLength={200}
                  value={r.name}
                  onChange={(e) => set(r.key, { name: e.target.value })}
                />
                <Input
                  aria-label={`Email of signer ${i + 1}`}
                  type="email"
                  placeholder="Email"
                  maxLength={320}
                  value={r.email}
                  onChange={(e) => set(r.key, { email: e.target.value })}
                />
              </div>
              {rows.length > 1 ? (
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label={`Remove signer ${i + 1}`}
                  onClick={() => setRows((old) => old.filter((x) => x.key !== r.key))}
                >
                  <X className="size-4" aria-hidden />
                </Button>
              ) : null}
            </div>
          </div>
        ))}
        {rows.length < 10 ? (
          <Button
            size="sm"
            icon={<Plus className="size-4" aria-hidden />}
            onClick={() => setRows((old) => [...old, blank()])}
          >
            Add another signer
          </Button>
        ) : null}
      </fieldset>
      <p className="text-[13px] text-muted-foreground">
        To sign, each person types their name exactly as you wrote it here, so use the name they go by.
      </p>
    </FormSheet>
  );
}
