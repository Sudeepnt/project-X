/** Reviews: the person's own notes and goals, then the manager's notes and rating, which finish the review. */
import { ClipboardCheck } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, Facts, LoadedList, Section, useParam } from "@/components/kit";
import { Button, EmptyState, Field, Segmented, Sheet, Textarea } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { ChipsInput, Note, Pill, refresh, Sub } from "./shared";
import type { Review } from "./types";
import { cycleName, day, reviewWord, today } from "./words";

const RATINGS = ["1", "2", "3", "4", "5"] as const;
type Rating = (typeof RATINGS)[number] | "";

/** The manager's rating in words, so it never reads as a bare number. */
const ratingText = (n: number | null): string => (n == null ? "—" : `${n} out of 5`);
const late = (r: Review) => r.status !== "done" && r.due_date < today();

function Editor({ bid, r }: { bid: string; r: Review }) {
  const [own, setOwn] = useState(r.self_notes ?? "");
  const [goals, setGoals] = useState<string[]>(r.goals ?? []);
  const [notes, setNotes] = useState("");
  const [rating, setRating] = useState<Rating>("");
  const save = useAction((v: Record<string, unknown>) => api.post<Review>(bpath(bid, `/people/reviews/${r.id}`), v), {
    invalidate: refresh(bid),
    success: (x) => (x.status === "done" ? "Review finished" : "Saved. The review stays open."),
  });
  const finish = async () => {
    const yes = await ask({
      title: "Finish this review?",
      body: "A finished review can't be changed afterwards. Their own notes and goals are saved with it as they are now.",
      confirmLabel: "Finish review",
    });
    if (yes) save.mutate({ self_notes: own, goals, manager_notes: notes.trim(), rating: Number(rating) });
  };
  return (
    <div className="space-y-6">
      <section className="space-y-4">
        <Sub>Their part</Sub>
        <Field label="Their own notes" hint="What they say went well, what was hard, what they want next.">
          {(id) => <Textarea id={id} value={own} onChange={(e) => setOwn(e.target.value)} maxLength={5000} />}
        </Field>
        <Field label="Goals" hint="One at a time, up to 20.">
          {(id) => <ChipsInput id={id} value={goals} onChange={setGoals} max={20} />}
        </Field>
        <div className="flex justify-end">
          <Button
            loading={save.isPending && !("manager_notes" in (save.variables ?? {}))}
            disabled={save.isPending}
            onClick={() => save.mutate({ self_notes: own, goals })}
          >
            Save their part
          </Button>
        </div>
      </section>
      <section className="space-y-4 rounded-xl bg-muted p-4">
        <Sub>The manager's part</Sub>
        <Field label="Manager's notes">
          {(id) => <Textarea id={id} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={5000} />}
        </Field>
        <div>
          <p className="mb-1.5 text-[13px] font-medium text-foreground/80">Rating</p>
          <Segmented<Rating>
            value={rating}
            onChange={setRating}
            options={RATINGS.map((n) => ({ value: n, label: n }))}
          />
          <p className="mt-1.5 text-[13px] text-muted-foreground">
            1 is the lowest and 5 the highest. It is the manager's own view, written by a person.
          </p>
        </div>
        <div className="flex justify-end">
          <Button
            variant="primary"
            loading={save.isPending && "manager_notes" in (save.variables ?? {})}
            disabled={save.isPending || !notes.trim() || !rating}
            onClick={finish}
          >
            Finish review
          </Button>
        </div>
      </section>
    </div>
  );
}

function ReviewSheet({ bid, r, onClose }: { bid: string; r: Review | undefined; onClose: () => void }) {
  return (
    <Sheet
      open={!!r}
      onOpenChange={(o) => !o && onClose()}
      title={r ? `${r.employee_name ?? "Someone"}: ${cycleName(r.cycle).toLowerCase()}` : "Review"}
      subtitle={r ? (late(r) ? `Was due ${day(r.due_date)}` : `Due ${day(r.due_date)}`) : undefined}
    >
      {r ? (
        r.status === "done" ? (
          <div className="space-y-6">
            <Facts
              rows={[
                ["Where it stands", <Pill key="s" word={reviewWord(r.status)} />],
                ["Rating", ratingText(r.rating)],
                ["Finished", r.completed_at ? formatDateTime(r.completed_at) : null],
              ]}
            />
            <section>
              <Sub>Manager's notes</Sub>
              <p className="text-sm whitespace-pre-wrap text-foreground/80">{r.manager_notes || "None written."}</p>
            </section>
            <section>
              <Sub>Their own notes</Sub>
              <p className="text-sm whitespace-pre-wrap text-foreground/80">{r.self_notes || "None written."}</p>
            </section>
            <section>
              <Sub>Goals</Sub>
              {r.goals?.length ? (
                <ul className="list-disc space-y-1 ps-5 text-sm text-foreground/80">
                  {r.goals.map((g) => (
                    <li key={g}>{g}</li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted-foreground">None set.</p>
              )}
            </section>
            <Note>A finished review can't be changed.</Note>
          </div>
        ) : (
          <Editor key={r.id} bid={bid} r={r} />
        )
      ) : null}
    </Sheet>
  );
}

export function ReviewsTab({ bid }: { bid: string }) {
  const list = useList<Review>(bpath(bid, "/people/reviews"));
  const [openId, setOpen] = useParam("review");
  const who = (r: Review) => (
    <span>
      <span className="font-medium">{r.employee_name ?? "Someone no longer listed"}</span>
      <span className="block text-[13px] font-normal text-muted-foreground">{cycleName(r.cycle)}</span>
    </span>
  );
  const todo: Column<Review>[] = [
    { header: "Who", cell: who },
    {
      header: "Due",
      cell: (r) => (
        <span className={cn(late(r) && "text-destructive")}>
          {late(r) ? `${day(r.due_date)}, overdue` : day(r.due_date)}
        </span>
      ),
    },
    {
      header: "So far",
      wide: true,
      cell: (r) => (r.self_notes || r.goals?.length ? "Their part is started" : "Nothing written yet"),
    },
  ];
  const finished: Column<Review>[] = [
    { header: "Who", cell: who },
    { header: "Rating", cell: (r) => ratingText(r.rating) },
    { header: "Finished", cell: (r) => (r.completed_at ? day(r.completed_at) : day(r.due_date)) },
  ];
  return (
    <>
      <LoadedList list={list} rows={3}>
        {(rows) => {
          const open = rows.filter((r) => r.status !== "done");
          const done = rows.filter((r) => r.status === "done");
          return (
            <>
              <Section
                title="To do"
                subtitle="A review is made by itself a while after each person starts, and for everyone twice a year. It is finished when the manager's notes and rating are in."
                flush
              >
                <DataTable
                  label="Reviews to do"
                  rows={open}
                  columns={todo}
                  rowKey={(r) => r.id}
                  onRowClick={(r) => setOpen(r.id)}
                  hasMore={list.hasMore}
                  onMore={list.more}
                  loadingMore={list.loadingMore}
                  empty={
                    <EmptyState
                      icon={<ClipboardCheck className="size-5" aria-hidden />}
                      title={rows.length ? "No reviews to do" : "No reviews yet"}
                      body="Reviews appear here by themselves: one after each person's first months, and one for everyone twice a year. They can't be started by hand yet."
                    />
                  }
                />
              </Section>
              {done.length ? (
                <Section title="Done" flush>
                  <DataTable
                    label="Finished reviews"
                    rows={done}
                    columns={finished}
                    rowKey={(r) => r.id}
                    onRowClick={(r) => setOpen(r.id)}
                  />
                </Section>
              ) : null}
            </>
          );
        }}
      </LoadedList>
      <ReviewSheet bid={bid} r={list.rows?.find((r) => r.id === openId)} onClose={() => setOpen(null)} />
    </>
  );
}
