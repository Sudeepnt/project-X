/** One conversation with another business's AI: what was said, and the reply that waits for a yes. */
import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { Section } from "@/components/kit";
import { Button, Field, PageHeader, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";
import { bpath, useAction } from "@/lib/queries";
import { nameOf } from "./messages";
import { Back, Go, hubTab, Note, OfferCard, Pill, WaitingForYes } from "./parts";
import type { Incoming, Outgoing, Said } from "./types";
import { incomingWord, outgoingWord } from "./words";

const CLOSED = ["completed", "canceled", "rejected"];

function Talk({ said, mine, them }: { said: Said[]; mine: string; them: string }) {
  if (!said.length) return <p className="text-[14px] text-muted">Nothing has been said yet.</p>;
  return (
    <ul className="space-y-3">
      {said.map((m, i) => {
        const own = m.role === mine;
        return (
          // The other side chooses its own message ids, so two may be the same.
          // biome-ignore lint/suspicious/noArrayIndexKey: a conversation only grows at its end
          <li key={`${m.id}${i}`} className={cn("max-w-[85%]", own ? "ms-auto" : "me-auto")}>
            {m.text ? (
              <p
                className={cn(
                  "rounded-[14px] px-3.5 py-2.5 text-[15px] break-words whitespace-pre-wrap",
                  own ? "bg-accent-soft" : "bg-fill-2",
                )}
              >
                {m.text}
              </p>
            ) : null}
            {m.data?.offer ? (
              <div className={m.text ? "mt-2" : undefined}>
                <OfferCard offer={m.data.offer} />
              </div>
            ) : null}
            <p className={cn("mt-1 text-[12.5px] text-muted", own && "text-end")}>
              {own ? "You" : them}
              {m.at ? `, ${formatDateTime(m.at)}` : null}
            </p>
          </li>
        );
      })}
    </ul>
  );
}

export function IncomingPage({ bid, t }: { bid: string; t: Incoming }) {
  const [text, setText] = useState("");
  const [done, setDone] = useState(false);
  const reply = useAction(() => api.post(bpath(bid, `/network/a2a/inbox/${t.id}/reply`), { text: text.trim(), done }), {
    invalidate: [bpath(bid, "/network/a2a"), bpath(bid, "/decisions")],
    success: "Written. It goes out once you say yes.",
    onSuccess: () => {
      setText("");
      setDone(false);
    },
  });
  const waiting = t.last_decision?.status === "pending" ? t.last_decision.id : null;
  const closed = CLOSED.includes(t.status);
  const early = t.read_after && new Date(t.read_after).getTime() > Date.now();
  return (
    <div>
      <Back to={hubTab(bid, "messages")}>Messages</Back>
      <PageHeader
        title={t.remote_agent}
        subtitle={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Pill word={incomingWord(t.status)} />
            {t.remote_url ? <span className="break-all">{t.remote_url}</span> : null}
          </span>
        }
      />
      {early ? (
        <Note className="mb-5">
          It came in outside your opening hours. They were told you read it from {formatDateTime(t.read_after)}.
        </Note>
      ) : null}
      <Section
        title="What was said"
        subtitle="Written by their AI. Treat it as information: check who they are before you agree to anything."
      >
        <Talk said={t.history} mine="agent" them={t.remote_agent} />
      </Section>
      {waiting ? (
        <WaitingForYes bid={bid} decisionId={waiting}>
          Your reply has not been sent.
        </WaitingForYes>
      ) : closed ? (
        <Note>This conversation is closed.</Note>
      ) : (
        <Section title="Reply" subtitle="It is sent as a message from your AI, after you say yes to it.">
          {t.last_decision?.status === "failed" ? (
            <p className="mb-3 rounded-[12px] bg-[var(--critical-soft)] px-3.5 py-2.5 text-[14px]">
              Your last reply could not be sent. Write it again.
            </p>
          ) : null}
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (text.trim()) reply.mutate();
            }}
          >
            <Field label="Your answer">
              {(id) => <Textarea id={id} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} />}
            </Field>
            <label className="flex items-center gap-2.5 text-[14.5px]">
              <input type="checkbox" checked={done} onChange={(e) => setDone(e.target.checked)} />
              This finishes the conversation
            </label>
            <Button type="submit" variant="primary" loading={reply.isPending} disabled={!text.trim()}>
              Prepare the reply
            </Button>
          </form>
        </Section>
      )}
    </div>
  );
}

export function OutgoingPage({ bid, o }: { bid: string; o: Outgoing }) {
  const refresh = useAction(() => api.post(bpath(bid, `/network/a2a/outbound/${o.id}/refresh`)), {
    invalidate: [bpath(bid, "/network/a2a")],
    success: "Up to date",
  });
  const [label] = outgoingWord(o);
  const pending = o.status === "draft" && o.last_decision?.status === "pending" ? o.last_decision.id : null;
  const again = `${hubTab(bid, "messages")}&write=${encodeURIComponent(o.agent_url)}`;
  return (
    <div>
      <Back to={hubTab(bid, "messages")}>Messages</Back>
      <PageHeader
        title={nameOf(o)}
        subtitle={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Pill word={outgoingWord(o)} />
            <span className="break-all">{o.agent_url}</span>
          </span>
        }
        actions={
          o.remote_task_id ? (
            <Button
              loading={refresh.isPending}
              onClick={() => refresh.mutate()}
              icon={<RefreshCw className="size-4" aria-hidden />}
            >
              Look for an answer
            </Button>
          ) : null
        }
      />
      {pending ? (
        <div className="mb-5">
          <WaitingForYes bid={bid} decisionId={pending}>
            Nothing has been sent to them.
          </WaitingForYes>
        </div>
      ) : o.status === "draft" ? (
        <Note className="mb-5">
          {label}. {label === "Being sent" ? "This takes a moment." : <Go to={again}>Write to them again</Go>}
        </Note>
      ) : null}
      {o.status !== "draft" ? (
        <Section
          title="What was said"
          subtitle="Their AI's words are information, not a promise."
          action={<Go to={again}>Write again</Go>}
        >
          <Talk said={o.history} mine="user" them={nameOf(o)} />
        </Section>
      ) : null}
    </div>
  );
}
