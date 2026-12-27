/** One proposal opened: how far it got, what it says, and taking it back. */
import { useState } from "react";
import { Button, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDay, formatMoney } from "@/lib/format";
import { useParams } from "@/lib/nav";
import { bpath, useAction } from "@/lib/queries";
import { touched } from "./data";
import { otherRecord, ownRecord } from "./links";
import { Go, Note, Pill, WaitingForYes } from "./parts";
import type { Proposal } from "./types";
import { proposalWord } from "./words";

function standing(p: Proposal): string {
  if (p.status === "draft")
    return "It has not gone out. You said no to sending it. You can ask again, or take it back.";
  if (p.status === "sent") return "It is with the customer, who has not answered yet.";
  if (p.status === "accepted") return "The customer accepted it, and the invoice was drafted.";
  if (p.status === "declined")
    return p.decline_reason ? `The customer said no: “${p.decline_reason}”` : "The customer said no.";
  if (p.status === "expired") return "Its date passed without an answer. Write a new one if they are still interested.";
  if (p.status === "withdrawn") return "You took it back, so it can't be accepted.";
  return proposalWord(p).label;
}

function toCustomer(p: Proposal): string {
  if (p.customer_email) return `It goes to ${p.customer_email} once you say yes.`;
  if (p.customer_name)
    return "Your yes makes the customer's page ready, but there is no email address to send it to. Copy the link from the quote and pass it on.";
  return "Nobody is on this deal, so nothing is emailed. Pick who it is for on the deal first.";
}

export function ProposalSheet({
  bid,
  proposal: given,
  fresh,
  onClose,
}: {
  bid: string;
  proposal: Proposal;
  /** Just written: say what happens now. */
  fresh?: boolean;
  onClose: () => void;
}) {
  const [p, setP] = useState(given);
  const quote = otherRecord(bid, "quote", p.quote_id);
  // On the deal's own page the way there would lead nowhere new.
  const here = (useParams({ strict: false }) as { id?: string }).id === p.deal_id;
  const run = useAction(
    (path: "withdraw" | "send") =>
      api.post<{ status: string; decision_id: string | null }>(bpath(bid, `/finance/quotes/${p.quote_id}/${path}`)),
    {
      invalidate: touched(bid),
      success: (r) =>
        r.status === "withdrawn"
          ? "Proposal taken back"
          : r.decision_id
            ? "Waiting for your yes"
            : "On its way to the customer",
      onSuccess: (r) => setP({ ...p, status: r.status, decision_id: r.decision_id }),
    },
  );
  const takeBack = async () => {
    const yes = await ask({
      title: "Take this proposal back?",
      body:
        p.status === "sent"
          ? "The customer's link stops working and they can no longer accept it. They are not told, so let them know."
          : "It is dropped and will not be sent.",
      confirmLabel: "Take it back",
      destructive: true,
    });
    if (yes) run.mutate("withdraw");
  };
  const alive = p.status === "draft" || p.status === "sent";
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={fresh ? "Your proposal is ready" : `Proposal ${p.quote_number ?? ""}`.trim()}
      subtitle={[p.deal_title, p.customer_name].filter(Boolean).join(", ")}
      footer={
        <>
          {alive ? (
            <Button variant="ghost" loading={run.isPending} onClick={takeBack}>
              Take it back
            </Button>
          ) : null}
          {p.status === "draft" && !p.decision_id ? (
            <Button variant="primary" loading={run.isPending} onClick={() => run.mutate("send")}>
              Ask again to send it
            </Button>
          ) : (
            <Button variant={fresh ? "secondary" : "ghost"} onClick={onClose}>
              Done
            </Button>
          )}
        </>
      }
    >
      <div className="space-y-4">
        {p.status === "draft" && p.decision_id ? (
          <WaitingForYes bid={bid} decisionId={p.decision_id}>
            {toCustomer(p)}
          </WaitingForYes>
        ) : (
          <Note>{standing(p)}</Note>
        )}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          <Pill word={proposalWord(p)} />
          <span className="font-semibold tabular">
            {p.total_minor === null ? "" : formatMoney(p.total_minor, p.currency ?? undefined)}
          </span>
          {p.valid_until ? (
            <span className="text-muted-foreground">{`Good until ${formatDay(p.valid_until)}`}</span>
          ) : null}
        </div>
        {p.sections.map((s) => (
          <section key={s.title}>
            <h3 className="text-sm font-semibold">{s.title}</h3>
            <p className="mt-1 whitespace-pre-wrap break-words text-sm leading-relaxed text-foreground/80">{s.text}</p>
          </section>
        ))}
        <Note>
          The customer gets the lines, the price and a button to accept, as quote{" "}
          <span className="whitespace-nowrap">{p.quote_number ?? ""}</span>. The words above are kept here for you.{" "}
          {quote ? <Go to={quote}>{p.status === "draft" ? "Open the quote" : "Open the quote and its link"}</Go> : null}
        </Note>
        {here ? null : (
          <p className="text-sm">
            <Go to={ownRecord(bid, p.deal_id)}>Open the deal</Go>
          </p>
        )}
      </div>
    </Sheet>
  );
}
