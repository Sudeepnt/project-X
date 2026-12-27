/** Every time a person put the AI right. Later work of the same kind is checked against these. */
import { PencilLine } from "lucide-react";
import { LoadedList } from "@/components/kit";
import { Button, Card, EmptyState } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { MoreButton } from "./more";
import { decisionPath, fieldLabel, Go, hubPath, readable, shown, useWho, useWords } from "./parts";
import type { Correction } from "./types";
import { correctionWord, reasonWord } from "./words";

export function CorrectionRow({ bid, c, withSkill }: { bid: string; c: Correction; withSkill?: boolean }) {
  const words = useWords(bid);
  const { currency, edits } = useWho(bid);
  const own = typeof c.proposed.currency === "string" ? c.proposed.currency : currency;
  const changed = Object.entries(c.should_have_been).filter(([k, v]) => readable(k, v) || readable(k, c.proposed[k]));
  const drop = useAction(() => api.delete(bpath(bid, `/activation/cases/${c.id}`)), {
    invalidate: [bpath(bid, "/activation/cases")],
    success: "It is not used as a rule any more.",
  });
  const oneOff = async () => {
    const yes = await ask({
      title: "Was it a one-off?",
      body: "The AI stops checking new work against this correction. It stays in the list, marked as a one-off.",
      confirmLabel: "It was a one-off",
    });
    if (yes) drop.mutate();
  };
  return (
    <li className="px-5 py-3.5">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-64">
          <p className="text-sm font-medium">
            {words.action(c.action_type)}: {correctionWord(c.source).replace(/^./, (x) => x.toLowerCase())}
          </p>
          <p className="text-[13px] text-muted-foreground">
            {withSkill ? (
              <>
                <Go to={hubPath(bid, c.pack)}>{words.skill(c.pack)}</Go>,{" "}
              </>
            ) : null}
            {formatDate(c.at)}
          </p>
          {c.reason_code || c.note ? (
            <p className="mt-1 text-sm text-foreground/80 break-words">
              {c.reason_code ? `${reasonWord(c.reason_code)}. ` : ""}
              {c.note}
            </p>
          ) : null}
          {changed.length ? (
            <ul className="mt-2 space-y-1.5 text-[13px]">
              {changed.map(([k, v]) => (
                <li key={k} className="break-words">
                  <span className="text-muted-foreground">{fieldLabel(k)}: </span>
                  <span className="line-through decoration-destructive">{shown(k, c.proposed[k], own)}</span>{" "}
                  <span className="sr-only">should have been</span> {shown(k, v, own)}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-3 text-[13px]">
          <Go to={decisionPath(bid, c.decision_id)}>Open it</Go>
          {c.retired ? (
            <span className="text-muted-foreground">A one-off, not used</span>
          ) : edits ? (
            <Button size="sm" variant="ghost" loading={drop.isPending} onClick={oneOff}>
              It was a one-off
            </Button>
          ) : null}
        </div>
      </div>
    </li>
  );
}

export function CorrectionsTab({ bid }: { bid: string }) {
  const list = useList<Correction>(bpath(bid, "/activation/cases?limit=20"));
  return (
    <>
      <p className="mb-4 max-w-2xl text-sm text-foreground/80">
        Each time you change the AI's work, say no or undo it, that is kept here. New work of the same kind is checked
        against it first, so the same mistake does not come back.
      </p>
      <LoadedList list={list} rows={5}>
        {(rows) =>
          rows.length ? (
            <Card className="overflow-hidden">
              <ul className="divide-y divide-border">
                {rows.map((c) => (
                  <CorrectionRow key={c.id} bid={bid} c={c} withSkill />
                ))}
              </ul>
              <MoreButton list={list} />
            </Card>
          ) : (
            <EmptyState
              icon={<PencilLine className="size-5" />}
              title="No corrections yet"
              body="Change something before you say yes to it, or say no with a reason, and it is kept here."
            />
          )
        }
      </LoadedList>
    </>
  );
}
