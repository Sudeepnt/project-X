/**
 * Who answers a question: the same choices as on every card that waits for a yes, one press each. Answer it yourself,
 * send this one to our people, or always send them the ones that need a person.
 */
import { PenLine, Undo2, UsersRound } from "lucide-react";
import { asBefore, type Press, SendWays, TEAM } from "@/components/review";
import { Button } from "@/components/ui";
import { api } from "@/lib/api";
import { bpath, useAction, useMe } from "@/lib/queries";
import type { FullQuestion } from "./types";
import { afterAnswer } from "./words";

/** The standing choice for answering customers, as "Who reviews what" names it. */
export const RULE = "ops.reply_ticket";
const RANK: Record<string, number> = { viewer: 0, editor: 1, admin: 2, owner: 3 };
export function useMay(bid: string, least: "editor" | "admin"): boolean {
  const role = useMe().data?.businesses.find((b) => b.id === bid)?.role ?? "viewer";
  return (RANK[role] ?? 0) >= (RANK[least] as number);
}

/** Handing a question to our people: this one, or from now on every one that needs a person. */
function handing(bid: string, id: string, always: boolean): Press {
  return {
    path: `/ops/tickets/${id}/hand`,
    always,
    body: { always },
    said: () =>
      always
        ? `Questions that need a person now go to the ${TEAM}.`
        : `Sent to the ${TEAM}. You'll see their answer here.`,
    back: async (r) => {
      await asBefore(bid, r);
      await api.post(bpath(bid, `/ops/tickets/${id}/take-back`));
    },
  };
}

/** Who answers this question, right on it: yourself, one of our people, or always one of our people. */
export function WhoAnswers({
  bid,
  t,
  onAnswer,
}: {
  bid: string;
  t: Pick<FullQuestion, "id" | "subject">;
  /** Opens it to be answered, where it isn't open yet. */
  onAnswer?: () => void;
}) {
  return (
    <SendWays
      bid={bid}
      name={t.subject}
      first={onAnswer ? { word: "Answer", icon: <PenLine />, press: onAnswer } : undefined}
      once={handing(bid, t.id, false)}
      always={{ ...handing(bid, t.id, true), kind: "Answering customers" }}
      hint="One of our people reads this conversation and answers it in your name."
    />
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
