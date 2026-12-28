/**
 * Who answers this question: the same three choices as on every card that waits for a yes. Do it yourself, send this
 * one to our people, or always send them the ones that need a person.
 */
import { PenLine, Repeat2, Send, Undo2, UsersRound } from "lucide-react";
import { useId } from "react";
import { ChoiceTile, TEAM } from "@/components/review";
import { Button } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney, formatNumber } from "@/lib/format";
import { bpath, useAction, useApi, useMe } from "@/lib/queries";
import type { FullQuestion } from "./types";
import { afterAnswer, Go } from "./words";

export type Way = "me" | "once" | "always";

interface Wallet {
  currency: string;
  touch_price_minor: number;
  touches_left: number | null;
  can_top_up: boolean;
}
/** The standing choice for answering customers, as "Who reviews what" names it. */
export const RULE = "ops.reply_ticket";
const RANK: Record<string, number> = { viewer: 0, editor: 1, admin: 2, owner: 3 };
export function useMay(bid: string, least: "editor" | "admin"): boolean {
  const role = useMe().data?.businesses.find((b) => b.id === bid)?.role ?? "viewer";
  return (RANK[role] ?? 0) >= (RANK[least] as number);
}

export function WhoAnswers({
  bid,
  t,
  way,
  onWay,
}: {
  bid: string;
  t: FullQuestion;
  way: Way;
  onWay: (w: Way) => void;
}) {
  const name = useId();
  const mayAlways = useMay(bid, "admin");
  const wallet = useApi<Wallet>(way === "me" ? null : bpath(bid, "/wallet")).data;
  const hand = useAction(() => api.post(bpath(bid, `/ops/tickets/${t.id}/hand`), { always: way === "always" }), {
    invalidate: afterAnswer(bid),
    success:
      way === "always"
        ? `Questions that need a person now go to the ${TEAM}`
        : `Sent to the ${TEAM}. You'll see their answer here.`,
    onSuccess: () => onWay("me"),
  });
  const short = wallet?.touches_left != null && wallet.touches_left < 1;
  const price = wallet ? formatMoney(wallet.touch_price_minor, wallet.currency) : "";
  return (
    <div className="space-y-3">
      <fieldset>
        <legend className="mb-2 text-[13px] font-medium text-foreground/80">Who answers this?</legend>
        <div className="grid grid-cols-3 gap-2">
          <ChoiceTile name={name} on={way === "me"} icon={<PenLine />} onPick={() => onWay("me")}>
            Answer it myself
          </ChoiceTile>
          <ChoiceTile name={name} on={way === "once"} icon={<Send />} onPick={() => onWay("once")}>
            {`Send to ${TEAM}`}
          </ChoiceTile>
          <ChoiceTile name={name} on={way === "always"} icon={<Repeat2 />} onPick={() => onWay("always")}>
            {`Always send to ${TEAM}`}
          </ChoiceTile>
        </div>
      </fieldset>
      {way === "me" ? null : (
        <div className="space-y-4 rounded-xl bg-muted p-4 text-sm">
          <p className="text-foreground/80">
            {way === "once"
              ? "One of our people reads this conversation and answers it in your name. They see this question and nothing else about the customer."
              : "From now on our people get every question that needs a person, and answer in your name. You can take any of them back, or stop this, whenever you like."}
          </p>
          {way === "always" && !mayAlways ? (
            <p className="font-medium">Only the owner or an admin can choose this. You can still send this one.</p>
          ) : wallet ? (
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
              <p className="min-w-0 text-[13px] text-foreground/80">
                {short ? (
                  <>
                    <span className="font-medium">Your help balance is empty.</span> Each one costs {price}.{" "}
                    {wallet.can_top_up ? null : "Adding money isn't switched on yet. "}
                    <Go to={`/b/${bid}/help`}>{wallet.can_top_up ? "Add money" : "See your balance"}</Go>
                  </>
                ) : (
                  <>
                    {way === "once" ? price : `${price} each`}, from your help balance, only when it's done.
                    {wallet.touches_left == null ? "" : ` You have enough for ${formatNumber(wallet.touches_left)}.`}
                  </>
                )}
              </p>
              <Button variant="primary" disabled={short} loading={hand.isPending} onClick={() => hand.mutate()}>
                {way === "once" ? "Send it" : "Always send"}
              </Button>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}

/** Our people have it: who, and the way to take it back. */
export function WithOurPeople({ bid, t }: { bid: string; t: FullQuestion }) {
  const again = { invalidate: afterAnswer(bid) };
  const back = useAction(() => api.post(bpath(bid, `/ops/tickets/${t.id}/take-back`)), {
    ...again,
    success: "It's back with you",
  });
  const stop = useAction(
    async () => {
      await api.delete(bpath(bid, `/help/rules/${RULE}`));
      await api.post(bpath(bid, `/ops/tickets/${t.id}/take-back`));
    },
    { ...again, success: "You answer these yourself again" },
  );
  const may = useMay(bid, "editor");
  const mayStop = useMay(bid, "admin");
  if (!t.with_us) return null;
  return (
    <div className="flex items-start gap-3 rounded-xl bg-brand/8 p-4 text-sm">
      <UsersRound aria-hidden className="mt-0.5 size-[18px] shrink-0 text-brand" />
      <div className="min-w-0 flex-1">
        <p className="font-medium">{t.with_us.in_hand ? "One of our people is on it now" : `With the ${TEAM}`}</p>
        <p className="mt-0.5 text-[13px] text-foreground/80">
          {t.with_us.always ? "It went over by itself. " : ""}You see their answer here as soon as it goes out.
        </p>
        {may ? (
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              size="sm"
              icon={<Undo2 className="size-3.5" />}
              loading={back.isPending}
              onClick={() => back.mutate()}
            >
              Take it back
            </Button>
            {t.with_us.always && t.always_ours && mayStop ? (
              <Button size="sm" variant="ghost" loading={stop.isPending} onClick={() => stop.mutate()}>
                Answer these myself from now on
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}
