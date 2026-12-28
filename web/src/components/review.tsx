/**
 * Who reviews a waiting card. The client has three choices: review it themselves, send this one to the Project X
 * team, or always send this kind there. Used wherever a yes is asked for, so it looks and works the same everywhere.
 */
import { Eye, Repeat2, Send, Undo2, UsersRound } from "lucide-react";
import { type ReactNode, useEffect, useId, useState } from "react";
import { Button, Dialog, DialogContent } from "@/components/ui";
import { api } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { cn } from "@/lib/cn";
import { formatMoney, formatNumber, timeAgo } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, useAction, useApi, useMe } from "@/lib/queries";
import type { Decision } from "@/lib/types";

export const TEAM = `${BRAND.name} team`;
/** Sending a card away, or taking it back, shows on every list and count of the business. */
const EVERYTHING_HERE = (bid: string) => [bpath(bid, "/")];

export type Choice = "me" | "once" | "always";

interface Sent {
  sent: number;
  left: number;
  scope: string | null;
}
interface Ask {
  to: "me" | "projectx";
  always?: boolean;
  everything?: boolean;
  waiting_too?: boolean;
}

const useSend = (bid: string, id: string, success: (r: Sent) => string, onDone?: () => void) =>
  useAction((body: Ask) => api.post<Sent>(bpath(bid, `/decisions/${id}/review`), body), {
    invalidate: EVERYTHING_HERE(bid),
    success,
    onSuccess: onDone,
  });

/** One of the three, as a tile. */
export function ChoiceTile({
  name,
  on,
  icon,
  children,
  onPick,
}: {
  name: string;
  on: boolean;
  icon: ReactNode;
  children: ReactNode;
  onPick: () => void;
}) {
  return (
    <label
      className={cn(
        "relative flex min-h-[74px] cursor-pointer flex-col gap-1.5 rounded-xl bg-card px-2.5 py-2.5 text-[13px] leading-[1.3] font-medium ring-1 transition-shadow sm:min-h-0 sm:flex-row sm:items-center sm:gap-2.5 sm:px-3.5 sm:py-3",
        "has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring",
        on ? "text-foreground ring-2 ring-brand" : "text-foreground/80 ring-border hover:ring-foreground/25",
      )}
    >
      <input type="radio" name={name} checked={on} onChange={onPick} className="absolute size-px opacity-0" />
      <span aria-hidden className={cn("shrink-0 [&_svg]:size-[18px]", on ? "text-brand" : "text-muted-foreground")}>
        {icon}
      </span>
      {children}
    </label>
  );
}

/** The three choices, and what the second and third do when they are picked. The first leaves the card as it is. */
export function ReviewChoices({
  bid,
  d,
  choice,
  onChoice,
  onSent,
}: {
  bid: string;
  d: Decision;
  choice: Choice;
  onChoice: (c: Choice) => void;
  onSent?: () => void;
}) {
  const name = useId();
  const [all, setAll] = useState(false);
  const [too, setToo] = useState(false);
  const send = useSend(
    bid,
    d.id,
    (r) =>
      r.scope
        ? `${r.scope === "*" ? "Everything" : `“${d.choices?.kind}”`} now goes to the ${TEAM} first.${
            r.sent > 1 ? ` ${formatNumber(r.sent)} went over.` : ""
          }${r.left ? ` ${formatNumber(r.left)} stay with you: your balance ran out.` : ""}`
        : `Sent to the ${TEAM}. You'll hear what they say.`,
    onSent,
  );
  const c = d.choices;
  if (!c?.may_send) return null;
  const task = d.kind === "manual_task";
  const price = formatMoney(c.price_minor, c.currency);
  const others = all ? c.waiting_in_all : c.waiting_like_it;
  const short = c.enough_for !== null && c.enough_for < 1;
  return (
    <div className="space-y-3">
      <fieldset>
        <legend className="mb-2 text-[13px] font-medium text-foreground/80">
          {task ? "Who does this?" : "Who reviews this?"}
        </legend>
        <div className="grid grid-cols-3 gap-2">
          <ChoiceTile name={name} on={choice === "me"} icon={<Eye />} onPick={() => onChoice("me")}>
            {task ? "Do it myself" : "Review it myself"}
          </ChoiceTile>
          <ChoiceTile name={name} on={choice === "once"} icon={<Send />} onPick={() => onChoice("once")}>
            {`Send to ${TEAM}`}
          </ChoiceTile>
          <ChoiceTile name={name} on={choice === "always"} icon={<Repeat2 />} onPick={() => onChoice("always")}>
            {`Always send to ${TEAM}`}
          </ChoiceTile>
        </div>
      </fieldset>
      {choice === "me" ? null : (
        <div className="space-y-4 rounded-xl bg-muted p-4 text-sm">
          <p className="text-foreground/80">
            {choice === "once"
              ? task
                ? "One of our people does it for you, or hands it back and says why."
                : "One of our people reads it, fixes what is off, and says yes or no for you. You hear the answer."
              : "From now on our people get these first. They fix what is off and say yes or no for you. You can take any of them back, or stop this, whenever you like."}
          </p>
          {choice === "always" && c.may_always ? (
            <fieldset className="space-y-2">
              <legend className="mb-1.5 text-[13px] font-medium text-foreground/80">
                What should always go to them?
              </legend>
              {[
                { on: !all, set: () => setAll(false), title: c.kind, more: "Only this kind" },
                {
                  on: all,
                  set: () => setAll(true),
                  title: "Everything",
                  more: "Every kind that waits for a yes. Large payments still need a second yes.",
                },
              ].map((o) => (
                <label key={o.title} className="flex cursor-pointer items-start gap-2.5">
                  <input
                    type="radio"
                    name={`${name}-what`}
                    checked={o.on}
                    onChange={o.set}
                    className="mt-0.5 size-4 shrink-0 accent-brand"
                  />
                  <span>
                    <span className="block font-medium">{o.title}</span>
                    <span className="block text-[13px] text-muted-foreground">{o.more}</span>
                  </span>
                </label>
              ))}
              {others ? (
                <label className="flex cursor-pointer items-start gap-2.5 border-t border-border pt-3">
                  <input
                    type="checkbox"
                    checked={too}
                    onChange={(e) => setToo(e.target.checked)}
                    className="mt-0.5 size-4 shrink-0 accent-brand"
                  />
                  <span>
                    {others === 1
                      ? "Also send the other one that waits now"
                      : `Also send the ${formatNumber(others)} others that wait now`}
                    <span className="text-muted-foreground"> ({formatMoney(c.price_minor * others, c.currency)})</span>
                  </span>
                </label>
              ) : null}
            </fieldset>
          ) : null}
          {choice === "always" && !c.may_always ? (
            <p className="font-medium">Only the owner or an admin can choose this. You can still send this one.</p>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
              <p className="min-w-0 text-[13px] text-foreground/80">
                {short ? (
                  <>
                    <span className="font-medium">Your help balance is empty.</span> Each one costs {price}.{" "}
                    {c.can_top_up ? null : "Adding money isn't switched on yet. "}
                    <Link to={`/b/${bid}/help` as never} className="font-medium text-link hover:underline">
                      {c.can_top_up ? "Add money" : "See your balance"}
                    </Link>
                  </>
                ) : (
                  <>
                    {choice === "once" ? price : `${price} each`}, from your help balance, only when it's done.
                    {c.enough_for === null ? "" : ` You have enough for ${formatNumber(c.enough_for)}.`}
                  </>
                )}
              </p>
              <Button
                variant="primary"
                disabled={short}
                loading={send.isPending}
                onClick={() =>
                  send.mutate(
                    choice === "once"
                      ? { to: "projectx" }
                      : { to: "projectx", always: true, everything: all, waiting_too: too && others > 0 },
                  )
                }
              >
                {choice === "once" ? "Send it" : "Always send"}
              </Button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** The card is with our people: who has it, and the way to take it back. */
export function WithUs({ bid, d }: { bid: string; d: Decision }) {
  const back = useSend(bid, d.id, () => "It's back with you");
  const stop = useSend(bid, d.id, () => "You review these yourself again");
  const looking = useLooking(bid);
  const r = d.review;
  if (r?.with !== "projectx") return null;
  return (
    <div className="flex items-start gap-3 rounded-xl bg-brand/8 p-4 text-sm">
      <UsersRound aria-hidden className="mt-0.5 size-[18px] shrink-0 text-brand" />
      <div className="min-w-0 flex-1">
        <p className="font-medium">
          {r.in_hand ? `${r.person ?? "One of our people"} is on it now` : `With the ${TEAM}`}
        </p>
        <p className="mt-0.5 text-[13px] text-foreground/80">
          {r.since ? `${r.always ? "Went over by itself" : "Sent"} ${timeAgo(r.since)}. ` : ""}
          You hear the answer as soon as they give it.
        </p>
        {looking || !d.choices?.may_send ? null : (
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              size="sm"
              icon={<Undo2 className="size-3.5" />}
              loading={back.isPending}
              onClick={() => back.mutate({ to: "me" })}
            >
              Take it back
            </Button>
            {r.always && d.choices.may_always ? (
              <Button
                size="sm"
                variant="ghost"
                loading={stop.isPending}
                onClick={() => stop.mutate({ to: "me", always: true })}
              >
                Review this kind myself from now on
              </Button>
            ) : null}
          </div>
        )}
      </div>
    </div>
  );
}

/** Our people gave it back, and why. */
export function HandedBack({ d }: { d: Decision }) {
  if (d.review?.with !== "you" || !d.review.handed_back) return null;
  return (
    <div className="rounded-xl bg-warning/12 p-4 text-sm">
      <p className="font-medium">Our people gave this back to you</p>
      <p className="mt-0.5 break-words whitespace-pre-wrap">{d.review.handed_back}</p>
    </div>
  );
}

/** Someone who may only look. */
const useLooking = (bid: string) => useMe().data?.businesses.find((b) => b.id === bid)?.role === "viewer";

/**
 * The same three choices for a place that asks for a yes in its own words (an invitation, a letter): a quiet line that
 * opens them, or who has the card now.
 */
export function HandOver({ bid, d, onSent }: { bid: string; d: Decision | undefined; onSent?: () => void }) {
  const [open, setOpen] = useState(false);
  const [choice, setChoice] = useState<Choice>("once");
  const looking = useLooking(bid);
  if (d?.status !== "pending") return null;
  if (d.review?.with === "projectx") return <WithUs bid={bid} d={d} />;
  if (looking || !d.choices?.may_send) return null;
  return (
    <>
      <button
        type="button"
        onClick={() => {
          setChoice("once");
          setOpen(true);
        }}
        className="inline-flex min-h-6 items-center gap-1.5 text-[13px] font-medium text-link hover:underline"
      >
        <Send aria-hidden className="size-3.5" />
        Send to {TEAM}
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent title={d.title} wide>
          <ReviewChoices
            bid={bid}
            d={d}
            choice={choice}
            onChoice={(c) => (c === "me" ? setOpen(false) : setChoice(c))}
            onSent={() => {
              setOpen(false);
              onSent?.();
            }}
          />
        </DialogContent>
      </Dialog>
    </>
  );
}

/** Which of the three is picked on this card; another card starts at the first again. */
export function useChoice(id: string | null | undefined) {
  const [choice, setChoice] = useState<Choice>("me");
  // biome-ignore lint/correctness/useExhaustiveDependencies: another card starts clean
  useEffect(() => setChoice("me"), [id]);
  return [choice, setChoice] as const;
}

/** The card behind something shown elsewhere (a post, an invitation). */
export const useCard = (bid: string, id: string | null | undefined) =>
  useApi<Decision>(id ? bpath(bid, `/decisions/${id}`) : null, { refetchInterval: 30_000 }).data;

/** The first words of a note about something that waits: for them, or for our people when they have the card. */
export function WhoseYes({ bid, id }: { bid: string; id: string }) {
  const d = useCard(bid, id);
  return (
    <span className="font-medium">
      {d?.review?.with === "projectx" ? `The ${TEAM} is reviewing this.` : "Waiting for your yes."}
    </span>
  );
}
