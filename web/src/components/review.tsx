/**
 * Who reviews a waiting card. The client has three choices: review it themselves, send this one to the Project X
 * team, or always send this kind there. All three stand on the thing itself, one press each, wherever a yes is asked
 * for: nobody opens a card only to hand it over. A press says what it costs beside it and can be taken back.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Eye, Hand, ListChecks, Repeat2, Send, Undo2, UsersRound } from "lucide-react";
import { type MouseEvent, type ReactNode, useRef, useState } from "react";
import { toast } from "sonner";
import { Button, Dialog, DialogContent } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { oneOfMany } from "@/lib/cards";
import { checksLeft, type Included, newOnesOn, planPays } from "@/lib/checks";
import { cn } from "@/lib/cn";
import { formatMoney, formatNumber, timeAgo } from "@/lib/format";
import { Link } from "@/lib/nav";
import { bpath, useAction, useApi, useMe } from "@/lib/queries";
import type { Decision } from "@/lib/types";

export const TEAM = `${BRAND.name} team`;
/** Sending a card away, or taking it back, shows on every list and count of the business. */
const EVERYTHING_HERE = (bid: string) => [bpath(bid, "/")];

/** What sending costs, whether there is money for it, and how many could go now. */
export interface Terms {
  price_minor: number;
  currency: string;
  included: Included;
  /** How many more can go now, the ones in the plan too. Null: as many as they like. */
  enough_for: number | null;
  can_top_up: boolean;
  topup_options_minor: number[];
  may_send: boolean;
  may_always: boolean;
  waiting: number;
  everything: "founder" | "team" | "projectx";
}
export const useTerms = (bid: string, on = true) =>
  useApi<Terms>(on ? bpath(bid, "/decisions/terms") : null, { refetchInterval: 60_000 }).data;

/** Someone who may only look. */
export const useLooking = (bid: string) => useMe().data?.businesses.find((b) => b.id === bid)?.role === "viewer";

/* ------------------------------------------------------------------ one press */

interface Undo {
  ids: string[];
  scope: string | null;
  before: unknown[];
}
/** What the server says a press did. A question or a piece of work answers with itself and the choice that stood. */
interface Sent {
  sent: number;
  left: number;
  scope: string | null;
  /** The name of the kind that now always goes over. */
  kind?: string | null;
  undo: Undo;
  rule_scope?: string | null;
  before?: unknown[];
}
/** What a press asks for: where it goes, and whether it is for good. */
export interface Press {
  path: string;
  always: boolean;
  body?: Record<string, unknown>;
  /** What was sent, said afterwards. */
  said: (r: Sent) => string;
  /** How it is taken back, where it isn't the usual way. */
  back?: (r: Sent) => Promise<unknown>;
}

const others = (r: Sent) =>
  r.left
    ? ` ${r.left === 1 ? "1 goes" : `${formatNumber(r.left)} go`} over as soon as your plan or balance has room.`
    : "";

export const pressOne = (d: Pick<Decision, "id">, always: boolean): Press => ({
  path: `/decisions/${d.id}/review`,
  always,
  body: { to: "projectx", ...(always ? { always: true, waiting_too: true } : {}) },
  said: (r) =>
    always
      ? `${r.kind ? `“${r.kind}”` : "This kind"} always goes to the ${TEAM} now.${
          r.sent > 1 ? ` ${formatNumber(r.sent)} went over.` : ""
        }${others(r)}`
      : `Sent to the ${TEAM}. You hear what they say.`,
});
/** Puts back the standing choice that an "always" took the place of. */
export const asBefore = (bid: string, r: Sent) =>
  r.rule_scope
    ? api.post(bpath(bid, "/decisions/take-back"), { ids: [], scope: r.rule_scope, before: r.before ?? [] })
    : Promise.resolve();
export const pressAll = (always: boolean): Press => ({
  path: "/decisions/send",
  always,
  body: { always },
  said: (r) =>
    `${
      always
        ? `Everything goes to the ${TEAM} from now on.${r.sent ? ` ${formatNumber(r.sent)} went over.` : ""}`
        : `${r.sent === 1 ? "1 went" : `${formatNumber(r.sent)} went`} to the ${TEAM}.`
    }${others(r)}`,
});

/**
 * Sends on the first press and says so, with the way to take it back. With an empty balance it opens the one place to
 * add money, and what was pressed goes over by itself once that is in. Render `money` beside the buttons.
 */
export function useSending(bid: string, onSent?: () => void) {
  const qc = useQueryClient();
  const [short, setShort] = useState<Press | null>(null);
  const refresh = () =>
    qc.invalidateQueries({ predicate: (q) => String(q.queryKey[0] ?? "").startsWith(bpath(bid, "/")) });
  const undo = async (p: Press, r: Sent) => {
    try {
      await (p.back ? p.back(r) : api.post(bpath(bid, "/decisions/take-back"), r.undo));
      toast.success(p.always ? "Stopped. They wait for you again." : "It's back with you");
    } catch (e) {
      toast.error(errorMessage(e));
    }
    refresh();
  };
  const [busy, setBusy] = useState<Press | null>(null);
  const press = async (p: Press) => {
    setBusy(p);
    try {
      const r = await api.post<Sent>(bpath(bid, p.path), p.body ?? {});
      toast.success(p.said(r), { duration: 9_000, action: { label: "Undo", onClick: () => void undo(p, r) } });
      refresh();
      onSent?.();
    } catch (e) {
      if (e instanceof ApiError && e.code === "wallet_empty") setShort(p);
      else toast.error(errorMessage(e));
    }
    setBusy(null);
  };
  return {
    press,
    busy: !!busy,
    /** Which of the two is on its way. */
    busyWith: busy ? (busy.always ? "always" : "once") : null,
    money: <AddMoney bid={bid} press={short} onClose={() => setShort(null)} />,
  } as const;
}

/**
 * Neither the plan nor the balance can pay: pick an amount, or let it go over by itself when the plan's new checks come.
 */
function AddMoney({ bid, press, onClose }: { bid: string; press: Press | null; onClose: () => void }) {
  const t = useTerms(bid, !!press);
  const later = async () => {
    if (press) await api.post(bpath(bid, press.path), { ...press.body, when_paid: true });
  };
  const pay = useAction(
    async (amount: number) => {
      await later();
      return api.post<{ url: string }>(bpath(bid, "/wallet/topup"), { amount_minor: amount });
    },
    { invalidate: EVERYTHING_HERE(bid), onSuccess: (r) => r.url && window.location.assign(r.url) },
  );
  const planned = t?.included.a_month ? t.included : null;
  const wait = useAction(later, {
    invalidate: EVERYTHING_HERE(bid),
    success: planned ? `It goes over by itself on ${newOnesOn(planned)}` : undefined,
    onSuccess: onClose,
  });
  const busy = pay.isPending || wait.isPending;
  return (
    <Dialog open={!!press} onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        title={
          planned
            ? `This month's ${formatNumber(planned.a_month)} ${planned.a_month === 1 ? "check is" : "checks are"} used`
            : "Your help balance is empty"
        }
        description={
          !t
            ? "One moment"
            : planned
              ? `Your plan brings new ones on ${newOnesOn(planned)}, and your help balance is empty.${
                  t.can_top_up
                    ? ` To send this now, add some: ${formatMoney(t.price_minor, t.currency)} each, only when it's done.`
                    : ""
                }`
              : `Each one costs ${formatMoney(t.price_minor, t.currency)}, only when it's done.${
                  t.can_top_up ? " Pick an amount, and this goes over by itself as soon as the money is in." : ""
                }`
        }
      >
        {!t ? null : (
          <div className="flex flex-wrap items-center gap-2">
            {planned ? (
              <Button variant="primary" loading={wait.isPending} disabled={busy} onClick={() => wait.mutate()}>
                Send it on {newOnesOn(planned)}
              </Button>
            ) : null}
            {t.can_top_up
              ? t.topup_options_minor.map((amount) => (
                  <Button
                    key={amount}
                    loading={pay.isPending && pay.variables === amount}
                    disabled={busy}
                    onClick={() => pay.mutate(amount)}
                  >
                    Add {formatMoney(amount, t.currency)}
                    <span className="font-normal text-muted-foreground">
                      for {formatNumber(Math.floor(amount / Math.max(1, t.price_minor)))}
                    </span>
                  </Button>
                ))
              : null}
            {!t.can_top_up && !planned ? (
              <>
                <p className="flex-1 basis-60 text-sm">
                  Adding money isn't switched on yet. Until then this stays with you.
                </p>
                <Link to={`/b/${bid}/help` as never} className="text-sm font-medium text-link hover:underline">
                  See your balance
                </Link>
              </>
            ) : null}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

/** What one costs them now: a check of their plan, or money from their balance. For the words on a button. */
const costs = (t: Pick<Terms, "included" | "price_minor" | "currency">) =>
  planPays(t.included)
    ? "Included in your plan, and it counts only when it's done."
    : `${formatMoney(t.price_minor, t.currency)}, only when it's done.`;

/** What sending costs and how far it reaches, in one quiet line beside the buttons. */
export function Price({
  bid,
  className,
  each = true,
  short,
}: {
  bid: string;
  className?: string;
  each?: boolean;
  /** Where the words beside it already say who gets it. */
  short?: boolean;
}) {
  const t = useTerms(bid);
  if (!t?.may_send) return null;
  const { included } = t;
  const price = formatMoney(t.price_minor, t.currency);
  const none = t.enough_for !== null && t.enough_for < 1;
  const enough =
    t.enough_for !== null && (!planPays(included) || t.enough_for < t.waiting)
      ? ` You have enough for ${formatNumber(t.enough_for)}.`
      : "";
  if (planPays(included))
    return (
      <span className={className}>
        {short ? "Included in your plan" : `Sending to the ${TEAM} is included in your plan`}
        {included.left === null
          ? "."
          : `: ${checksLeft(included)}${each && t.waiting > included.left ? `, then ${price} each` : ""}.${each ? enough : ""}`}
      </span>
    );
  return (
    <span className={className}>
      {short ? "" : `Sending to the ${TEAM} costs `}
      {price}
      {each ? " each" : ""}, only when it's done.
      {included.a_month ? ` New checks in your plan come on ${newOnesOn(included)}.` : ""}
      {none ? (
        <>
          {" "}
          <Link to={`/b/${bid}/help` as never} className="font-medium text-link hover:underline">
            Your balance is empty
          </Link>
        </>
      ) : (
        enough
      )}
    </span>
  );
}

/** The same in a few words, where there is only room for those. */
export function Cost({ bid }: { bid: string }) {
  const t = useTerms(bid);
  if (!t?.may_send) return null;
  if (!planPays(t.included))
    return (
      <>
        Send one to {BRAND.name} for {formatMoney(t.price_minor, t.currency)}, paid when it's done.
      </>
    );
  return (
    <>
      Sending one to {BRAND.name} is in your plan
      {t.included.left === null ? "." : `: ${formatNumber(t.included.left)} left this month.`}
    </>
  );
}

/* ------------------------------------------------------------------ the buttons */

const SEGMENT =
  "inline-flex min-h-8 items-center justify-center gap-1.5 whitespace-nowrap px-2.5 text-[13px] @max-2xs:flex-1 @max-2xs:px-1 font-medium transition-colors first:rounded-s-[7px] last:rounded-e-[7px] hover:bg-muted focus-visible:z-10 focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-60 pointer-coarse:min-h-10 [&_svg]:size-3.5 [&_svg]:text-muted-foreground";

/** A few choices that belong together, as one piece. */
export function Joined({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    // biome-ignore lint/a11y/useSemanticElements: a fieldset can't be laid out as one row of joined buttons everywhere
    <div
      role="group"
      aria-label={label}
      className={cn(
        "inline-flex max-w-full divide-x divide-border rounded-lg bg-card shadow-xs ring-1 ring-border",
        className,
      )}
    >
      {children}
    </div>
  );
}

/** One of the two ways to hand something over, as a button of a joined row. */
interface Way {
  press: Press;
  /** What a screen reader calls it. */
  label: string;
  /** What it means and costs, on hover. */
  title: string;
}
/**
 * After a press with a key the card leaves the list, and the place on the page with it: go on to the next card's
 * buttons, or back to this one's when it stays.
 */
async function goOn(from: HTMLElement, after: HTMLElement[]) {
  const page = from.ownerDocument;
  for (let tries = 0; tries < 20; tries++) {
    await new Promise((r) => setTimeout(r, 100));
    if (page.activeElement && page.activeElement !== page.body) return; // they went on themselves
    const to = from.isConnected ? (tries < 19 ? null : from) : after.find((el) => el.isConnected);
    if (to) return to.querySelector<HTMLElement>("button, a")?.focus();
  }
}

/**
 * The row itself: what the reader can do themselves first, then "Send to Project X", then "Always send". It fits the
 * room it is given, down to a card on a board.
 */
function Ways({
  label,
  first,
  once,
  always,
  sending: s,
  className,
}: {
  label: string;
  first?: ReactNode;
  once?: Way | null;
  always?: Way | null;
  sending: ReturnType<typeof useSending>;
  className?: string;
}) {
  const row = useRef<HTMLDivElement>(null);
  const press = async (e: MouseEvent, p: Press) => {
    const here = row.current;
    const all = e.detail === 0 ? [...document.querySelectorAll<HTMLElement>("[data-ways]")] : null; // 0: a key, no mouse
    await s.press(p);
    if (all && here) void goOn(here, all.slice(all.indexOf(here) + 1));
  };
  return (
    <div ref={row} data-ways="" className={cn("@container w-full min-w-0", className)}>
      <Joined label={label} className="@max-2xs:flex">
        {first}
        {once ? (
          <button
            type="button"
            disabled={s.busy}
            aria-label={once.label}
            title={once.title}
            onClick={(e) => press(e, once.press)}
            className={SEGMENT}
          >
            <Send aria-hidden className="@max-md:hidden" />
            {s.busyWith === "once" ? (
              "Sending…"
            ) : (
              <span>
                Send<span className="@max-2xs:hidden"> to {BRAND.name}</span>
                <span className="@max-md:hidden"> team</span>
              </span>
            )}
          </button>
        ) : null}
        {always ? (
          <button
            type="button"
            disabled={s.busy}
            aria-label={always.label}
            title={always.title}
            onClick={(e) => press(e, always.press)}
            className={SEGMENT}
          >
            <Repeat2 aria-hidden className="@max-md:hidden" />
            {s.busyWith === "always" ? (
              "Sending…"
            ) : (
              <span>
                Always<span className="@max-2xs:hidden"> send</span>
              </span>
            )}
          </button>
        ) : null}
      </Joined>
      {s.money}
    </div>
  );
}

/** The word on the first of the three: what opening the card is for. */
export const reviewWord = (d: Pick<Decision, "kind">) =>
  d.kind === "manual_task" ? "Do it myself" : d.kind === "choice" ? "Choose" : "Review";

/**
 * The choices on a card that waits: review it here (`onReview`, or a way to it), send it, always send it. Shows only
 * what this person may do; nothing when the card isn't waiting for them.
 */
export function ThreeWays({
  bid,
  d,
  onReview,
  to,
  open,
  first,
  onSent,
  className,
}: {
  bid: string;
  d: Decision;
  onReview?: () => void;
  to?: string;
  /** The card is open already, by this very button. */
  open?: boolean;
  /** Other words for the first of the three. */
  first?: string;
  onSent?: () => void;
  className?: string;
}) {
  const looking = useLooking(bid);
  const s = useSending(bid, onSent);
  if (d.status !== "pending" || d.review?.with === "projectx") return null;
  const c = looking ? null : d.choices;
  if (!onReview && !to && !c?.may_send) return null;
  const task = d.kind === "manual_task";
  const Icon = task ? Hand : d.kind === "choice" ? ListChecks : Eye;
  const inside = (
    <>
      <Icon aria-hidden className="@max-md:hidden" />
      {first ?? (looking ? "Look" : reviewWord(d))}
    </>
  );
  const price = c ? costs(c) : "";
  const too = c?.waiting_like_it ?? 0;
  return (
    <Ways
      label={`Who reviews: ${d.title}`}
      sending={s}
      className={className}
      first={
        onReview ? (
          <button type="button" aria-expanded={open} onClick={onReview} className={cn(SEGMENT, open && "bg-muted")}>
            {inside}
          </button>
        ) : to ? (
          <Link to={to as never} className={SEGMENT}>
            {inside}
          </Link>
        ) : null
      }
      once={
        c?.may_send
          ? {
              press: pressOne(d, false),
              label: `Send to the ${TEAM}: ${d.title}`,
              title: `One of our people ${task ? "does it" : "reads it, fixes what is off, and answers"} for you. ${price}`,
            }
          : null
      }
      always={
        c?.may_always
          ? {
              press: pressOne(d, true),
              label: `Always send “${c.kind}” to the ${TEAM}`,
              title: `From now on “${c.kind}” goes to our people first${
                too
                  ? `, with the ${too === 1 ? "other one that waits" : `${formatNumber(too)} others that wait`} now`
                  : ""
              }. ${price}`,
            }
          : null
      }
    />
  );
}

/** The same two buttons for something that isn't a card: a customer's question, a piece of work for a person. */
export function SendWays({
  bid,
  name,
  first,
  once,
  always,
  hint,
  onSent,
  className,
}: {
  bid: string;
  /** What is sent, for a screen reader. */
  name: string;
  /** What they can do with it themselves. */
  first?: { word: string; icon: ReactNode; press: () => void };
  once: Press;
  /** Left out where "always" would mean nothing. */
  always?: (Press & { kind: string }) | null;
  /** What our people do with it. */
  hint: string;
  onSent?: () => void;
  className?: string;
}) {
  const t = useTerms(bid);
  const s = useSending(bid, onSent);
  if (!t?.may_send) return null;
  const price = costs(t);
  return (
    <Ways
      label={`Who does it: ${name}`}
      sending={s}
      first={
        first ? (
          <button type="button" onClick={first.press} className={SEGMENT}>
            <span aria-hidden className="contents [&_svg]:@max-md:hidden">
              {first.icon}
            </span>
            {first.word}
          </button>
        ) : null
      }
      className={className}
      once={{ press: once, label: `Send to the ${TEAM}: ${name}`, title: `${hint} ${price}` }}
      always={
        always && t.may_always
          ? {
              press: always,
              label: `Always send “${always.kind}” to the ${TEAM}`,
              title: `From now on “${always.kind}” goes to our people first. ${price}`,
            }
          : null
      }
    />
  );
}

/** Everything that waits, in one press: this once, or from now on too. Above every list of cards. */
export function SendAll({ bid, className }: { bid: string; className?: string }) {
  const t = useTerms(bid);
  const s = useSending(bid);
  const stop = useAction(() => api.delete(bpath(bid, `/help/rules/${encodeURIComponent("*")}`)), {
    invalidate: EVERYTHING_HERE(bid),
    success: "New ones wait for you again",
  });
  if (!t?.may_send) return null;
  const always = t.everything === "projectx";
  if (!t.waiting && !t.may_always) return null;
  return (
    <div className={cn("flex flex-wrap items-center gap-x-4 gap-y-2.5 bg-brand/6 px-4 py-3 sm:px-5", className)}>
      <UsersRound aria-hidden className="size-[18px] shrink-0 text-brand max-sm:hidden" />
      <div className="min-w-0 flex-1 basis-60 text-[13px]">
        <p className="font-medium">
          {always
            ? t.waiting
              ? `${t.waiting === 1 ? "1 still waits" : `${formatNumber(t.waiting)} still wait`} for you. New ones go to the ${TEAM} first.`
              : `Everything goes to the ${TEAM} first.`
            : t.waiting > 1
              ? `The ${TEAM} can take care of all ${formatNumber(t.waiting)} for you`
              : `The ${TEAM} can take care of these for you`}
        </p>
        <Price bid={bid} short className="text-foreground/75" />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {t.waiting > 1 || (always && t.waiting) ? (
          <Button
            size="sm"
            icon={<Send className="size-3.5" aria-hidden />}
            loading={s.busyWith === "once"}
            disabled={s.busy}
            onClick={() => s.press(pressAll(false))}
          >
            {t.waiting === 1 ? "Send it" : `Send all ${formatNumber(t.waiting)}`}
          </Button>
        ) : null}
        {!t.may_always ? null : always ? (
          <Button size="sm" variant="ghost" loading={stop.isPending} onClick={() => stop.mutate()}>
            Review them myself
          </Button>
        ) : (
          <Button
            size="sm"
            icon={<Repeat2 className="size-3.5" aria-hidden />}
            loading={s.busyWith === "always"}
            disabled={s.busy}
            onClick={() => s.press(pressAll(true))}
          >
            Always send everything
          </Button>
        )}
      </div>
      {s.money}
    </div>
  );
}

/* ------------------------------------------------------------------ with our people */

/** Take one card back, or stop sending its kind. */
export function useTakeBack(bid: string, id: string) {
  const back = useAction(() => api.post(bpath(bid, `/decisions/${id}/review`), { to: "me" }), {
    invalidate: EVERYTHING_HERE(bid),
    success: "It's back with you",
  });
  const stop = useAction(() => api.post(bpath(bid, `/decisions/${id}/review`), { to: "me", always: true }), {
    invalidate: EVERYTHING_HERE(bid),
    success: "You review these yourself again",
  });
  return { back, stop };
}

/** The way back, on the row itself. */
export function TakeBack({ bid, d }: { bid: string; d: Decision }) {
  const { back } = useTakeBack(bid, d.id);
  const looking = useLooking(bid);
  if (looking || d.status !== "pending" || d.review?.with !== "projectx" || !d.choices?.may_send) return null;
  return (
    <Button
      size="sm"
      aria-label={`Take it back: ${d.title}`}
      icon={<Undo2 className="size-3.5" aria-hidden />}
      loading={back.isPending}
      onClick={() => back.mutate()}
    >
      Take it back
    </Button>
  );
}

/** The card is with our people: who has it, and the way to take it back. */
export function WithUs({ bid, d }: { bid: string; d: Decision }) {
  const { stop } = useTakeBack(bid, d.id);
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
            <TakeBack bid={bid} d={d} />
            {r.always && d.choices.may_always ? (
              <Button size="sm" variant="ghost" loading={stop.isPending} onClick={() => stop.mutate()}>
                Review this kind myself from now on
              </Button>
            ) : null}
          </div>
        )}
      </div>
    </div>
  );
}

/** Our people gave it back, and why; or it only waits for money. */
export function HandedBack({ d }: { d: Decision }) {
  if (d.review?.with !== "you") return null;
  if (d.review.when_paid)
    return (
      <p className="rounded-xl bg-muted p-4 text-sm">
        This goes to the {TEAM} by itself once there is money in your help balance. You can still answer it here.
      </p>
    );
  if (!d.review.handed_back) return null;
  return (
    <div className="rounded-xl bg-warning/12 p-4 text-sm">
      <p className="font-medium">Our people gave this back to you</p>
      <p className="mt-0.5 break-words whitespace-pre-wrap">{d.review.handed_back}</p>
    </div>
  );
}

/* ------------------------------------------------------------------ a card shown elsewhere */

/** The card behind something shown elsewhere (a post, an invitation). A page with many of them asks once. */
export const useCard = (bid: string, id: string | null | undefined) =>
  useQuery<Decision>({
    queryKey: [id ? bpath(bid, `/decisions/${id}`) : null],
    queryFn: () => oneOfMany(bid, id as string),
    enabled: !!id,
    refetchInterval: 30_000,
  }).data;

/** Their yes, given in one press where the card stands. It is carried out a few seconds later, so the page reads again. */
export function useYes(bid: string, d: Pick<Decision, "id" | "title"> | undefined, onDone?: () => void) {
  const again = useAction(async () => undefined, { invalidate: EVERYTHING_HERE(bid) });
  return useAction(
    (body: Record<string, unknown> | undefined) =>
      api.post<Decision>(bpath(bid, `/decisions/${d?.id}/approve`), body ?? {}),
    {
      invalidate: EVERYTHING_HERE(bid),
      success: (r) =>
        r.status === "pending" ? "Your yes is in. It also needs a second person's yes." : `Yes given: ${d?.title}`,
      onSuccess: () => {
        for (const ms of [2_500, 6_000]) window.setTimeout(() => again.mutate(), ms);
        onDone?.();
      },
    },
  );
}

/** A second press of a double click must not land on the next card, which stands in the same place. */
export function useSettled(): () => boolean {
  const since = useRef(performance.now());
  return () => performance.now() - since.current > 400;
}

/** The yes, named after what it does. Only on a card a yes alone answers; anything else is opened first. */
export function YesButton({
  bid,
  d,
  size,
  onDone,
}: {
  bid: string;
  d: Decision;
  size?: "sm" | "md";
  onDone?: () => void;
}) {
  const yes = useYes(bid, d, onDone);
  const settled = useSettled();
  const looking = useLooking(bid);
  if (looking || !d.plain || d.status !== "pending" || d.review?.with === "projectx") return null;
  return (
    <Button
      size={size}
      variant="primary"
      icon={<Check className={size === "sm" ? "size-3.5" : "size-4"} aria-hidden />}
      loading={yes.isPending}
      onClick={() => settled() && yes.mutate(undefined)}
    >
      {d.yes ?? "Approve"}
    </Button>
  );
}

/**
 * Everything one can do with a card, right where the thing it is about stands: its yes, a look at it, and the two ways
 * to hand it over. With our people: who has it, and the way back.
 */
export function CardHere({
  bid,
  id,
  d: given,
  read = false,
  yes,
  onReview,
  otherwise = null,
  onSent,
  className,
}: {
  bid: string;
  id?: string | null;
  d?: Decision;
  /** The whole of it is on this screen already, so its yes can be given here. */
  read?: boolean;
  /** The page's own way to say yes, in its own words. */
  yes?: ReactNode;
  /** Opens it here instead of on its own page. */
  onReview?: () => void;
  /** Shown when nothing waits any more. */
  otherwise?: ReactNode;
  onSent?: () => void;
  className?: string;
}) {
  const asked = useCard(bid, given ? null : id);
  const d = given ?? asked;
  if (!d) return null;
  if (d.status !== "pending") return otherwise;
  if (d.review?.with === "projectx")
    return (
      <div className={cn("flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[13px]", className)}>
        <span className="text-foreground/80">With the {TEAM}</span>
        <TakeBack bid={bid} d={d} />
      </div>
    );
  const says = yes ?? (read && d.plain ? <YesButton bid={bid} d={d} size="sm" /> : null);
  return (
    <div className={cn("flex flex-wrap items-center gap-2", className)}>
      {says}
      <ThreeWays
        bid={bid}
        d={d}
        onReview={onReview}
        to={onReview ? undefined : `/b/${bid}/decisions/${d.id}`}
        first={says ? "Open the card" : undefined}
        onSent={onSent}
        className="w-auto max-w-full flex-1 basis-72 text-start"
      />
    </div>
  );
}

/** Beside a page's own yes and no: hand it to our people, once or always. With them: who has it, and the way back. */
export function HandHere({
  bid,
  id,
  d: given,
  onSent,
  className,
}: {
  bid: string;
  id?: string | null;
  d?: Decision;
  onSent?: () => void;
  className?: string;
}) {
  const asked = useCard(bid, given ? null : id);
  const d = given ?? asked;
  if (d?.status !== "pending") return null;
  if (d.review?.with === "projectx") return <WithUs bid={bid} d={d} />;
  return <ThreeWays bid={bid} d={d} onSent={onSent} className={className} />;
}

/**
 * "Waiting for your yes", on the page of the thing that waits. Nothing has happened yet, and the screen says so; the
 * yes and the other two choices are right under it, not a page further on.
 */
export function WaitsHere({
  bid,
  id,
  yes,
  children,
  className,
}: {
  bid: string;
  id: string;
  /** The page's own way to say yes, in its own words. */
  yes?: ReactNode;
  children?: ReactNode;
  className?: string;
}) {
  const d = useCard(bid, id);
  return (
    <div className={cn("rounded-xl bg-warning/12 px-4 py-3 text-sm text-foreground", className)}>
      <p>
        <span className="font-medium">
          {d?.review?.with === "projectx" ? `The ${TEAM} is reviewing this.` : "Waiting for your yes."}
        </span>{" "}
        {children}
      </p>
      <CardHere bid={bid} d={d} id={id} read yes={yes} className="mt-2.5" />
    </div>
  );
}
