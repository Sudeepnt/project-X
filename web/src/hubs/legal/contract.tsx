/** One contract: what it says, where it stands, the changes asked for, who has signed, and the dates in it. */

import { CalendarClock, PenLine, Send } from "lucide-react";
import { useEffect, useState } from "react";
import { Facts, Section } from "@/components/kit";
import { HandHere } from "@/components/review";
import { Button, EmptyState, PageHeader } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { formatDateTime, formatMoney } from "@/lib/format";
import { bpath, useApi } from "@/lib/queries";
import { recordPath } from "../registry";
import { BackLink, Go, hubPath, Notice, Pill, Reading, useCard, useDone } from "./parts";
import { SendForSignature, Signatures } from "./signatures";
import type { Contract, LegalSettings, Obligation, SignatureRequest } from "./types";
import { Versions } from "./versions";
import { contractKind, contractWord, day, fromNow, promiseKind } from "./words";

/** Where the contract came from, when another screen can show it. */
function origin(bid: string, c: Contract) {
  const links: [string, string | null][] = [
    ["See the customer", c.contact_id ? recordPath(bid, "contact", c.contact_id) : null],
    ["See the deal", c.deal_id ? recordPath(bid, "deal", c.deal_id) : null],
    ["See the team member", c.employee_id ? recordPath(bid, "employee", c.employee_id) : null],
  ];
  const shown = links.filter(([, to]) => to);
  if (!shown.length) return null;
  return (
    <span className="flex flex-wrap justify-end gap-x-4 gap-y-1">
      {shown.map(([label, to]) => (
        <Go key={label} to={to as string}>
          {label}
        </Go>
      ))}
    </span>
  );
}

const FRESH_MS = 3 * 60_000;
const daysWords = (n: number): string => (n === 1 ? "1 day" : `${n} days`);

function ToSign({
  bid,
  c,
  requests,
  onSend,
}: {
  bid: string;
  c: Contract;
  requests: SignatureRequest[] | undefined;
  onSend: () => void;
}) {
  const task = useCard(bid, c.decision_id);
  const settings = useApi<LegalSettings>(bpath(bid, "/legal/settings"));
  const done = useDone(bid, "Marked as signed. It is in force from today.");
  const out = requests?.some((r) => r.status === "sent");
  const asking = useCard(bid, requests?.find((r) => r.status === "draft")?.decision_id);
  const asked = asking?.status === "pending";
  return (
    <Notice tone="warning">
      <p className="font-medium">This contract is not signed yet.</p>
      <p className="mt-0.5 text-foreground/80">
        {out
          ? "It is out for signature. It comes into force by itself when the last person signs."
          : asked
            ? "Sending it for signature waits for your yes (see Signatures below)."
            : "Read it, change it if the other side asks, then send it for signature. Nothing is sent without your yes."}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        {out || asked ? (
          <Button icon={<Send className="size-4" aria-hidden />} onClick={onSend}>
            Send it again
          </Button>
        ) : (
          <Button variant="primary" icon={<Send className="size-4" aria-hidden />} onClick={onSend}>
            Send for signature
          </Button>
        )}
        {c.decision_id && task?.status === "pending" ? (
          <Button
            loading={done.isPending}
            icon={<PenLine className="size-4" aria-hidden />}
            onClick={async () => {
              const yes = await ask({
                title: "Mark this contract as signed?",
                body: "Use this when both sides have signed it another way, on paper for example. It will be in force from today.",
                confirmLabel: "Mark as signed",
              });
              if (yes) done.mutate({ id: c.decision_id as string });
            }}
          >
            It is already signed
          </Button>
        ) : null}
      </div>
      <HandHere bid={bid} id={c.decision_id} className="mt-2.5" />
      {settings.data?.note ? <p className="mt-3 text-[13px] text-foreground/80">{settings.data.note}</p> : null}
    </Notice>
  );
}

function Promises({ bid, c }: { bid: string; c: Contract }) {
  // The text of a contract that has just come into force is still being read: look again until its dates show.
  const since = c.signed_at ?? c.created_at;
  const [reading, setReading] = useState(
    () => c.status === "active" && !!since && Date.now() - new Date(since).getTime() < FRESH_MS,
  );
  const all = useApi<{ items: Obligation[] }>(bpath(bid, "/legal/obligations"), {
    refetchInterval: reading ? 4000 : undefined,
  });
  const mine = (all.data?.items ?? []).filter((o) => o.contract_id === c.id);
  const found = mine.length > 0;
  useEffect(() => {
    if (!reading) return;
    if (found) {
      setReading(false);
      return;
    }
    const t = setTimeout(() => setReading(false), FRESH_MS);
    return () => clearTimeout(t);
  }, [reading, found]);
  return (
    <Section
      title="Dates in this contract"
      subtitle="Promises with a date, read out of the text. Each one is on your reminders."
      flush
    >
      {mine.length ? (
        <ul className="divide-y divide-border border-t border-border">
          {mine.map((o) => (
            <li key={o.id} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-5 py-3">
              <div className="min-w-0">
                <p className="text-sm break-words">{o.text}</p>
                <p className="mt-0.5 text-[13px] text-muted-foreground">{promiseKind(o.kind)}</p>
              </div>
              <p className="shrink-0 text-sm tabular">
                {day(o.due_date)} <span className="text-[13px] text-muted-foreground">({fromNow(o.due_date)})</span>
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState
          icon={<CalendarClock className="size-5" aria-hidden />}
          title="No dates found"
          body={
            c.status === "draft"
              ? "Dates are read out of a contract once it is signed."
              : reading
                ? "The text is being read. Dates found in it show here in a moment."
                : "No promise with a date still to come was found in the text."
          }
          action={
            <Go to={hubPath(bid)} search={{ tab: "deadlines" }}>
              See all your deadlines
            </Go>
          }
        />
      )}
    </Section>
  );
}

export function ContractPage({ bid, contract: c }: { bid: string; contract: Contract }) {
  const [sending, setSending] = useState(false);
  const requests = useApi<{ items: SignatureRequest[] }>(bpath(bid, `/legal/contracts/${c.id}/signatures`));
  const draft = c.status === "draft";
  return (
    <div>
      <BackLink bid={bid} tab="contracts" label="Contracts" />
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="min-w-0 break-words">{c.title}</span>
            <Pill word={contractWord(c.status)} />
          </span>
        }
        subtitle={`With ${c.counterparty}`}
      />
      {draft ? <ToSign bid={bid} c={c} requests={requests.data?.items} onSend={() => setSending(true)} /> : null}
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <Section title="What it says" subtitle={draft ? "The text as it would be signed today." : undefined}>
          <Reading text={c.body || "This contract has no text yet."} tall />
        </Section>
        <Section title="The facts">
          <Facts
            rows={[
              ["Kind", contractKind(c.kind)],
              ["With", c.counterparty],
              ["Worth", c.value_minor > 0 ? formatMoney(c.value_minor, c.currency) : null],
              ["Starts", c.start_date ? day(c.start_date) : null],
              ["Ends", c.end_date ? day(c.end_date) : c.status === "active" ? "No end date" : null],
              ["At the end", c.end_date ? (c.auto_renews ? "It renews by itself" : "It stops") : null],
              ["Notice needed", c.status === "active" || c.end_date ? daysWords(c.notice_days) : null],
              ["Signed", c.signed_at ? formatDateTime(c.signed_at) : null],
              ["Added", c.created_at ? formatDateTime(c.created_at) : null],
              ["Came from", origin(bid, c)],
            ]}
          />
        </Section>
      </div>
      <Signatures bid={bid} c={c} requests={requests} onSend={() => setSending(true)} />
      <Versions bid={bid} c={c} />
      <Promises key={`${c.id}:${c.status}`} bid={bid} c={c} />
      <SendForSignature bid={bid} c={c} open={sending} onClose={() => setSending(false)} />
    </div>
  );
}
