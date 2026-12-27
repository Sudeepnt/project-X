/** Joining and leaving: the steps for each person who is starting or going, ticked as they are done. */
import { Check, ListChecks } from "lucide-react";
import { LoadedList, useParam } from "@/components/kit";
import { Badge, Button, Card, EmptyState, Segmented } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { bpath, useAction, useList } from "@/lib/queries";
import { peoplePath } from "./links";
import { Go, refresh } from "./shared";
import type { Checklist, Step } from "./types";
import { checklistKind, day, stepOwner, today } from "./words";

/** How a step was finished, as one whole sentence. */
function doneLine(s: Step): string {
  if (s.by === "records") return `Ticked from your records on ${day(s.done_at)}`;
  return `Done on ${day(s.done_at)}`;
}

/** The steps of one checklist, each with its tick. Used here and on a person's sheet. */
export function Steps({ bid, list }: { bid: string; list: Checklist }) {
  const tick = useAction(
    (key: string) => api.post<Checklist>(bpath(bid, `/people/checklists/${list.id}/steps/${key}`)),
    {
      invalidate: refresh(bid),
      success: (c) => (c.status === "done" ? "Every step is done." : "Step ticked"),
    },
  );
  return (
    <ul className="divide-y divide-border">
      {list.steps.map((s) => {
        const late = !s.done_at && !!s.due && s.due < today();
        return (
          <li key={s.key} className="flex items-start gap-3 py-2.5">
            <span
              className={cn(
                "mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full",
                s.done_at ? "bg-success/10 text-success" : "ring-1 ring-border",
              )}
              aria-hidden
            >
              {s.done_at ? <Check className="size-3.5" /> : null}
            </span>
            <div className="min-w-0 flex-1">
              <p className={cn("text-sm", s.done_at && "text-foreground/80")}>{s.title}</p>
              <p className="mt-0.5 text-xs text-muted-foreground">
                {s.done_at ? (
                  doneLine(s)
                ) : (
                  <>
                    For: {stepOwner(s.owner)}
                    {s.due ? (
                      <span className={cn(late && "text-destructive")}>
                        {late ? ` · was due ${day(s.due)}` : ` · due ${day(s.due)}`}
                      </span>
                    ) : null}
                  </>
                )}
              </p>
            </div>
            {s.done_at ? null : (
              <Button
                size="sm"
                loading={tick.isPending && tick.variables === s.key}
                disabled={tick.isPending}
                onClick={() => tick.mutate(s.key)}
              >
                Mark as done
              </Button>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** "3 of 5 steps done", one whole sentence per case. */
export function progress(list: Checklist): string {
  const done = list.steps.filter((s) => s.done_at).length;
  if (done === list.steps.length) return "Every step is done";
  if (done === 0) return list.steps.length === 1 ? "1 step to do" : `${list.steps.length} steps to do`;
  return `${done} of ${list.steps.length} steps done`;
}

/** "Joining: Asha" for the kinds we know; any new kind still gets a plain heading. */
export function listTitle(list: Checklist): string {
  const who = list.employee_name ?? "Someone who is no longer listed";
  return `${checklistKind(list.kind)}: ${who}`;
}

const SHOW = ["open", "done"] as const;
type Show = (typeof SHOW)[number];

export function ChecklistsTab({ bid }: { bid: string }) {
  const [shown, setShown] = useParam("show");
  const show: Show = shown === "done" ? "done" : "open";
  const lists = useList<Checklist>(bpath(bid, `/people/checklists?status=${show}`));
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-2xl text-sm text-muted-foreground">
          Steps appear by themselves when someone joins or when you set their last day. Some tick themselves when your
          records show they are done (accounts set up or removed, rules accepted, final pay made).
        </p>
        <Segmented<Show>
          size="sm"
          value={show}
          onChange={(v) => setShown(v === "open" ? null : v)}
          options={[
            { value: "open", label: "In progress" },
            { value: "done", label: "Finished" },
          ]}
        />
      </div>
      <LoadedList list={lists} rows={3}>
        {(rows) =>
          rows.length ? (
            <div className="grid gap-4 lg:grid-cols-2">
              {rows.map((list) => (
                <Card key={list.id} className="p-5">
                  <div className="mb-1 flex flex-wrap items-start justify-between gap-2">
                    <h2 className="text-[16px] font-semibold tracking-[-0.01em]">{listTitle(list)}</h2>
                    <Badge tone={list.status === "done" ? "good" : "neutral"}>{progress(list)}</Badge>
                  </div>
                  <p className="mb-2 text-[13px]">
                    <Go to={`${peoplePath(bid, "team")}&person=${list.employee_id}`}>Open this person</Go>
                  </p>
                  <Steps bid={bid} list={list} />
                </Card>
              ))}
              {lists.hasMore ? (
                <div className="lg:col-span-2">
                  <Button variant="ghost" size="sm" loading={lists.loadingMore} onClick={() => lists.more()}>
                    Show more
                  </Button>
                </div>
              ) : null}
            </div>
          ) : (
            <Card>
              <EmptyState
                icon={<ListChecks className="size-5" aria-hidden />}
                title={show === "open" ? "Nothing in progress" : "Nothing finished yet"}
                body={
                  show === "open"
                    ? "Steps appear here when someone joins or leaves. Add a person or set a last day under Team."
                    : "Checklists move here once every step is done."
                }
                action={<Go to={peoplePath(bid, "team")}>Go to your team</Go>}
              />
            </Card>
          )
        }
      </LoadedList>
    </>
  );
}
