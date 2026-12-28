/** One request: where it stands, the one thing to do next, the case file, the work, and what was signed. */

import { Star } from "lucide-react";
import { useState } from "react";
import { Facts, FormSheet, Section } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, Field, PageHeader, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { cn } from "@/lib/cn";
import { formatDateTime, formatMoney } from "@/lib/format";
import { bpath, useAction } from "@/lib/queries";
import {
  Back,
  badLink,
  Docs,
  DocsInput,
  decisionPath,
  filled,
  Go,
  hubTab,
  Note,
  ownRecord,
  Pill,
  Written,
} from "./parts";
import type { Doc, ExpertRequest } from "./types";
import { howWord, kindWord, requestWord, triggerSay } from "./words";

export function RequestPage({ bid, r }: { bid: string; r: ExpertRequest }) {
  const path = bpath(bid, `/desk/requests/${r.id}`);
  const again = { invalidate: [bpath(bid, "/desk"), bpath(bid, "/decisions")] };
  const end = useAction(() => api.post(`${path}/end`), { ...again, success: "Ended. New work comes back to you." });
  const cancel = useAction(() => api.post(`${path}/cancel`), { ...again, success: "Withdrawn" });
  const name = r.professional ?? "The expert";
  const p = r.packet;
  const why = triggerSay(r.trigger);
  const canWithdraw = ["open", "quoted", "returned"].includes(r.status);
  const closed = ["signed_off", "filed", "ended", "cancelled"].includes(r.status);
  const canEnd = r.tier === 2 && r.status === "accepted";
  return (
    <div>
      <Back to={hubTab(bid, "ask")}>Ask an expert</Back>
      <PageHeader
        title={r.title}
        subtitle={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Pill word={requestWord(r.status)} />
            <span>{kindWord(r.kind)}</span>
            <span>{howWord(r)}</span>
          </span>
        }
        actions={
          canWithdraw ? (
            <Button
              variant="ghost"
              loading={cancel.isPending}
              onClick={async () => {
                const sure = await ask({
                  title: "Withdraw this request?",
                  body: r.decision_id
                    ? "Nobody works on it any more. The decision it is about can then be made without them."
                    : "Nobody works on it any more. You can always ask again.",
                  confirmLabel: "Withdraw it",
                  destructive: true,
                });
                if (sure) cancel.mutate();
              }}
            >
              Withdraw
            </Button>
          ) : canEnd ? (
            <Button
              variant="ghost"
              loading={end.isPending}
              onClick={async () => {
                const sure = await ask({
                  title: `Stop working with ${name}?`,
                  body: "They no longer get your new cases. What they already signed stays signed.",
                  confirmLabel: "End it",
                  destructive: true,
                });
                if (sure) end.mutate();
              }}
            >
              End this
            </Button>
          ) : null
        }
      />
      <Next bid={bid} r={r} path={path} />
      {why ? <Note className="mb-5">{why}</Note> : null}
      <div className="grid items-start gap-5 lg:grid-cols-[1fr_320px]">
        <div>
          {r.final && ["signed_off", "filed"].includes(r.status) ? (
            <Section title="What was signed" subtitle={signedBy(r)}>
              <p className="text-sm leading-relaxed break-words whitespace-pre-wrap">{r.final}</p>
            </Section>
          ) : null}
          <Section title="What they were given">
            {p.action?.title ? (
              <div className="mb-4">
                <p className="text-[13px] font-medium text-foreground/80">About this decision</p>
                <p className="mt-1 text-sm">
                  {r.decision_id ? <Go to={decisionPath(bid, r.decision_id)}>{p.action.title}</Go> : p.action.title}
                  {p.action.amount_minor && p.action.currency
                    ? `, ${formatMoney(p.action.amount_minor, p.action.currency)}`
                    : null}
                </p>
                <CardHere bid={bid} id={r.decision_id} className="mt-2" />
              </div>
            ) : null}
            {p.facts ? <Written label="What they should know">{p.facts}</Written> : null}
            {p.questions?.length ? (
              <div className="mb-4 last:mb-0">
                <p className="text-[13px] font-medium text-foreground/80">Your questions</p>
                <ul className="mt-1 list-disc space-y-1 ps-5 text-sm">
                  {p.questions.map((q) => (
                    <li key={q}>{q}</li>
                  ))}
                </ul>
              </div>
            ) : null}
            {p.draft && p.draft !== r.final ? (
              <Written label={p.original_draft === undefined ? "To check" : "To check, as they corrected it"}>
                {p.draft}
              </Written>
            ) : null}
            {p.original_draft ? <Written label="As you sent it">{p.original_draft}</Written> : null}
            {p.documents?.length ? <Docs docs={p.documents} /> : null}
            {p.answers?.map((a) => (
              <div key={a.at} className="mb-4 last:mb-0">
                <p className="text-[13px] font-medium text-foreground/80">They asked: {a.asked || "for more"}</p>
                <p className="mt-1 text-sm break-words whitespace-pre-wrap">{a.text}</p>
              </div>
            ))}
            {!p.facts && !p.questions?.length && !p.draft && !p.documents?.length && !p.action?.title ? (
              <p className="text-sm text-muted-foreground">
                {closed ? "Only the title." : "Only the title. You can tell them more when they ask."}
              </p>
            ) : null}
          </Section>
          <Section title="What they did">
            {r.work_log.length ? (
              <ol className="space-y-3">
                {[...r.work_log].reverse().map((w) => (
                  <li key={`${w.at}${w.note ?? ""}`} className="border-s-2 border-border ps-3.5">
                    <p className="text-sm break-words whitespace-pre-wrap">
                      {w.note || (w.signed ? "Signed it." : w.edited_draft ? "Corrected the text." : "Worked on it.")}
                    </p>
                    <p className="mt-0.5 flex flex-wrap gap-x-3 text-[13px] text-muted-foreground">
                      <span>
                        {w.by === "desk" ? BRAND.name : w.by}, {formatDateTime(w.at)}
                      </span>
                      {w.note && w.edited_draft ? <span>Corrected the text</span> : null}
                      {w.note && w.signed ? <span>Signed</span> : null}
                      {w.decision ? <Go to={decisionPath(bid, w.decision)}>Open the decision</Go> : null}
                    </p>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="text-sm text-muted-foreground">
                {closed ? "Nothing was noted." : "Their notes and corrections show up here as they work."}
              </p>
            )}
          </Section>
        </div>
        <div>
          <Section title="The facts">
            <Facts
              rows={[
                ["Expert", r.professional],
                ["Asked", r.created_at ? formatDateTime(r.created_at) : null],
                ["Started", r.accepted_at ? formatDateTime(r.accepted_at) : null],
                ["Answer by", r.status === "accepted" && r.respond_by ? formatDateTime(r.respond_by) : null],
                [
                  "Their price",
                  r.quote && r.status !== "quoted"
                    ? formatMoney(r.quote.amount_minor, r.quote.currency ?? "USD")
                    : null,
                ],
                ["Licence", r.signer_licence],
                ["Signed", r.signed_off_at ? formatDateTime(r.signed_off_at) : null],
                ["Carried out", r.proof?.executed_at ? formatDateTime(r.proof.executed_at) : null],
                ["Result", r.proof?.result?.summary ?? null],
                [
                  "The decision",
                  r.decision_id ? (
                    <Go key="d" to={decisionPath(bid, r.decision_id)}>
                      Open it
                    </Go>
                  ) : null,
                ],
                [
                  "Part of",
                  r.parent_id ? (
                    <Go key="p" to={ownRecord(bid, r.parent_id)}>
                      What they look after
                    </Go>
                  ) : null,
                ],
                ["Closed", r.closed_at ? formatDateTime(r.closed_at) : null],
              ]}
            />
          </Section>
          <Rating r={r} path={path} bid={bid} name={name} />
        </div>
      </div>
    </div>
  );
}

const signedBy = (r: ExpertRequest) =>
  r.signer_name && r.signer_licence ? `By ${r.signer_name}, licence ${r.signer_licence}` : (r.signer_name ?? undefined);

/* ------------------------------------------------------------------ the one thing to do next */

function Next({ bid, r, path }: { bid: string; r: ExpertRequest; path: string }) {
  const [answering, setAnswering] = useState(false);
  const decide = useAction((accept: boolean) => api.post<ExpertRequest>(`${path}/quote`, { accept }), {
    invalidate: [bpath(bid, "/desk")],
    success: (x) => (x.status === "accepted" ? "Accepted. They start now." : "Declined. Someone else can take it."),
  });
  const name = r.professional ?? "The expert";
  if (r.status === "quoted" && r.quote) {
    return (
      <Section
        title={`${name} asks ${formatMoney(r.quote.amount_minor, r.quote.currency ?? "USD")}`}
        subtitle="They bill you themselves. Nothing starts until you accept."
      >
        {r.quote.note ? <p className="mb-4 text-sm break-words whitespace-pre-wrap">{r.quote.note}</p> : null}
        <div className="flex flex-wrap gap-2">
          <Button
            variant="primary"
            loading={decide.isPending && decide.variables === true}
            disabled={decide.isPending}
            onClick={() => decide.mutate(true)}
          >
            Accept the price
          </Button>
          <Button
            loading={decide.isPending && decide.variables === false}
            disabled={decide.isPending}
            onClick={async () => {
              const sure = await ask({
                title: "Decline this price?",
                body: `${name} is let go, and another expert can take it.`,
                confirmLabel: "Decline",
              });
              if (sure) decide.mutate(false);
            }}
          >
            Decline
          </Button>
        </div>
      </Section>
    );
  }
  if (r.status === "returned") {
    return (
      <Section title={`${name} needs something from you`}>
        <p className="mb-4 text-sm break-words whitespace-pre-wrap">{r.returned_reason}</p>
        <Button variant="primary" onClick={() => setAnswering(true)}>
          Answer and send it back
        </Button>
        {answering ? <AnswerSheet bid={bid} path={path} name={name} onClose={() => setAnswering(false)} /> : null}
      </Section>
    );
  }
  const say =
    r.status === "open"
      ? "Waiting for a licensed person to take it. You'll be told when someone does, and what they ask for it."
      : r.status === "accepted" && r.tier === 2
        ? `${name} looks after this for you. New work of this kind goes straight to them.`
        : r.status === "accepted" && r.respond_by
          ? `${name} answers by ${formatDateTime(r.respond_by)}. If they miss it, someone else can take it.`
          : r.status === "signed_off" && r.decision_id
            ? "Signed. The decision it is about can be made now."
            : null;
  return say ? <Note className="mb-5">{say}</Note> : null;
}

function AnswerSheet({ bid, path, name, onClose }: { bid: string; path: string; name: string; onClose: () => void }) {
  const [text, setText] = useState("");
  const [docs, setDocs] = useState<Doc[]>([]);
  const send = useAction(
    () => api.post<ExpertRequest>(`${path}/answer`, { text: text.trim(), documents: filled(docs) }),
    {
      invalidate: [bpath(bid, "/desk")],
      success: (r) =>
        r.status === "open" ? "Sent. They have left, so someone else can take it." : `Sent back to ${name}.`,
      onSuccess: onClose,
    },
  );
  const linkError = badLink(docs);
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Give them what they need"
      subtitle={`It goes back to ${name} with everything they already have.`}
      submit="Send it back"
      pending={send.isPending}
      disabled={!text.trim() || linkError}
      onSubmit={() => send.mutate()}
    >
      <Field label="Your answer">
        {(id) => <Textarea id={id} maxLength={20_000} value={text} onChange={(e) => setText(e.target.value)} />}
      </Field>
      <DocsInput value={docs} onChange={setDocs} />
      {linkError ? (
        <p className="text-[13px] text-destructive" role="alert">
          A link starts with http:// or https://.
        </p>
      ) : null}
    </FormSheet>
  );
}

/* ------------------------------------------------------------------ stars */

function Stars({ value, onPick }: { value: number; onPick?: (n: number) => void }) {
  const star = (n: number) => (
    <Star className={cn("size-6", n <= value ? "fill-current text-warning" : "text-muted-foreground")} aria-hidden />
  );
  if (!onPick)
    return (
      <span className="flex gap-1" role="img" aria-label={`${value} of 5 stars`}>
        {[1, 2, 3, 4, 5].map((n) => (
          <span key={n}>{star(n)}</span>
        ))}
      </span>
    );
  return (
    <span className="flex gap-1">
      {[1, 2, 3, 4, 5].map((n) => (
        <button
          key={n}
          type="button"
          aria-label={n === 1 ? "1 star" : `${n} stars`}
          aria-pressed={n === value}
          onClick={() => onPick(n)}
          className="rounded-md p-1 hover:bg-muted"
        >
          {star(n)}
        </button>
      ))}
    </span>
  );
}

function Rating({ r, path, bid, name }: { r: ExpertRequest; path: string; bid: string; name: string }) {
  const [stars, setStars] = useState(0);
  const [comment, setComment] = useState("");
  const rate = useAction(() => api.post(`${path}/rate`, { stars, comment: comment.trim() }), {
    invalidate: [bpath(bid, "/desk")],
    success: "Rated. Thank you.",
  });
  if (r.rating) {
    return (
      <Section title="Your rating">
        <Stars value={r.rating} />
        {r.rating_comment ? <p className="mt-2 text-sm break-words">{r.rating_comment}</p> : null}
      </Section>
    );
  }
  // Someone who never started has nothing to be rated for.
  if (!["signed_off", "filed", "ended"].includes(r.status) || !r.professional || !r.accepted_at) return null;
  return (
    <Section title={`How was ${name}?`} subtitle="It helps other businesses choose.">
      <Stars value={stars} onPick={setStars} />
      {stars ? (
        <div className="mt-3 space-y-3">
          <Field label="Anything to add?">
            {(id) => (
              <Textarea
                id={id}
                className="min-h-16"
                maxLength={1000}
                value={comment}
                onChange={(e) => setComment(e.target.value)}
              />
            )}
          </Field>
          <Button variant="primary" loading={rate.isPending} onClick={() => rate.mutate()}>
            Send rating
          </Button>
        </div>
      ) : null}
    </Section>
  );
}
