/** One person's sheet: their facts, their steps, time off, reviews, training and the team rules still to accept. */
import { useState } from "react";
import { Facts } from "@/components/kit";
import { Badge, Button, Field, Input, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { progress, Steps } from "./checklists";
import { peoplePath } from "./links";
import { Go, Note, Pill, refresh, Sub } from "./shared";
import { type Asked, AskedNote, AskLeave, span, usedLine, workingDays } from "./timeoff";
import type { Allowance, Checklist, Employee, Enrolment, Leave, Review, Rule } from "./types";
import {
  cycleName,
  day,
  leaveKind,
  leaveWord,
  personWord,
  reviewWord,
  standing,
  stepsTitle,
  teamName,
  today,
} from "./words";

function LastDay({ bid, person }: { bid: string; person: Employee }) {
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState(person.end_date ?? "");
  const save = useAction(
    () => api.post<Employee>(bpath(bid, `/people/employees/${person.id}/last-day`), { last_day: date }),
    {
      invalidate: refresh(bid),
      success: (e) =>
        e.status === "left" ? "Saved. They are marked as having left." : "Saved. The leaving steps have started.",
      onSuccess: () => setOpen(false),
    },
  );
  const go = async () => {
    const yes = await ask({
      title: person.end_date ? "Change the last day?" : "Set this as the last day?",
      body: "This starts the leaving steps, asks you to remove their accounts on that day, and pays the last month for the days worked. A last day can be changed later but not taken away.",
      confirmLabel: "Set last day",
    });
    if (yes) save.mutate();
  };
  if (!open)
    return <Button onClick={() => setOpen(true)}>{person.end_date ? "Change the last day" : "Set a last day"}</Button>;
  return (
    <form
      className="w-full rounded-xl bg-muted p-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (date) go();
      }}
    >
      <Field label="Last day at work" hint="Not before their first day.">
        {(id) => (
          <Input
            id={id}
            type="date"
            value={date}
            min={person.start_date}
            onChange={(e) => setDate(e.target.value)}
            required
          />
        )}
      </Field>
      <div className="mt-3 flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" loading={save.isPending} disabled={!date || date < person.start_date}>
          Set last day
        </Button>
      </div>
    </form>
  );
}

function Body({ bid, person, team }: { bid: string; person: Employee; team: Employee[] }) {
  const q = `?employee_id=${person.id}`;
  const lists = useList<Checklist>(bpath(bid, `/people/checklists${q}`));
  const leave = useList<Leave>(bpath(bid, `/people/leave${q}`));
  const reviews = useList<Review>(bpath(bid, `/people/reviews${q}`));
  const training = useList<Enrolment>(bpath(bid, `/people/learning${q}`));
  const rules = useList<Rule>(bpath(bid, "/people/policies"));
  const allowance = (leave.first as { allowance?: Allowance } | undefined)?.allowance;
  const [asking, setAsking] = useState(false);
  const [asked, setAsked] = useState<Asked | null>(null);
  const finish = useAction((id: string) => api.post(bpath(bid, `/people/learning/${id}/done`)), {
    invalidate: refresh(bid),
    success: "Marked as done",
  });
  const accept = useAction(
    (rule: string) => api.post(bpath(bid, `/people/policies/${rule}/acknowledge`), { employee_id: person.id }),
    { invalidate: refresh(bid), success: "Recorded as accepted" },
  );
  const toAccept = (rules.rows ?? []).filter((r) => !r.acknowledged_by.includes(person.id));
  const gone = person.status === "left";
  return (
    <div className="space-y-6">
      <Facts
        rows={[
          [
            "Where they stand",
            <span key="s" className="inline-flex flex-wrap items-center justify-end gap-x-2 gap-y-1">
              <span className="text-foreground/80">{standing(person)}</span>
              <Pill word={personWord(person.status)} />
            </span>,
          ],
          ["Email", person.email],
          ["Team", teamName(person.team)],
          ["Manager", team.find((e) => e.id === person.manager_id)?.name ?? null],
          ["Pay each month", formatMoney(person.monthly_salary_minor, person.currency)],
          ["Paid days off", usedLine(allowance, person.id, Number(today().slice(0, 4)))],
        ]}
      />
      {asked ? <AskedNote bid={bid} asked={asked} /> : null}
      <div className="flex flex-wrap gap-2">
        {gone ? null : (
          <Button variant="primary" onClick={() => setAsking(true)}>
            Ask for time off
          </Button>
        )}
        <LastDay bid={bid} person={person} />
      </div>

      {(lists.rows ?? []).map((list) => (
        <section key={list.id}>
          <Sub action={<Badge tone={list.status === "done" ? "good" : "neutral"}>{progress(list)}</Badge>}>
            {stepsTitle(list.kind)}
          </Sub>
          <Steps bid={bid} list={list} />
        </section>
      ))}

      <section>
        <Sub>Time off</Sub>
        {leave.rows?.length ? (
          <ul className="divide-y divide-border text-sm">
            {leave.rows.map((l) => (
              <li key={l.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2">
                <span>
                  {span(l)}
                  <span className="text-muted-foreground">
                    {" "}
                    · {leaveKind(l.kind)}, {workingDays(l.days)}
                  </span>
                </span>
                <span className="inline-flex items-center gap-2">
                  <Pill word={leaveWord(l.status)} />
                  <Go to={`${peoplePath(bid, "time-off")}&leave=${l.id}`}>Open</Go>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">No time off asked for.</p>
        )}
      </section>

      <section>
        <Sub>Reviews</Sub>
        {reviews.rows?.length ? (
          <ul className="divide-y divide-border text-sm">
            {reviews.rows.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2">
                <span>
                  {cycleName(r.cycle)}
                  <span className="text-muted-foreground"> · due {day(r.due_date)}</span>
                </span>
                <span className="inline-flex items-center gap-2">
                  <Pill word={reviewWord(r.status)} />
                  <Go to={`${peoplePath(bid, "reviews")}&review=${r.id}`}>Open</Go>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">No reviews yet. The first is made by itself after they start.</p>
        )}
      </section>

      <section>
        <Sub>Training</Sub>
        {training.rows?.length ? (
          <ul className="divide-y divide-border text-sm">
            {training.rows.map((t) => (
              <li key={t.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2">
                <span>
                  {t.course}
                  <span className="text-muted-foreground">{t.done ? "" : ` · due ${day(t.due_date)}`}</span>
                </span>
                {t.done ? (
                  <Badge tone="good">Done</Badge>
                ) : (
                  <Button
                    size="sm"
                    loading={finish.isPending && finish.variables === t.id}
                    onClick={() => finish.mutate(t.id)}
                  >
                    Mark as done
                  </Button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">No training assigned.</p>
        )}
      </section>

      {gone ? null : (
        <section>
          <Sub>Team rules still to accept</Sub>
          {rules.rows === undefined ? (
            <p className="text-sm text-muted-foreground">Reading the rules…</p>
          ) : toAccept.length ? (
            <>
              <ul className="divide-y divide-border text-sm">
                {toAccept.map((r) => (
                  <li key={r.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2">
                    <Go to={`${peoplePath(bid, "rules")}&rule=${r.id}`}>{r.title}</Go>
                    <Button
                      size="sm"
                      loading={accept.isPending && accept.variables === r.id}
                      onClick={() => accept.mutate(r.id)}
                    >
                      Mark as accepted
                    </Button>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-[13px] text-muted-foreground">
                Use this when they signed on paper or told you they have read it.
              </p>
            </>
          ) : rules.rows.length ? (
            <Note tone="good">They have accepted every team rule.</Note>
          ) : (
            <p className="text-sm text-muted-foreground">You have no team rules yet.</p>
          )}
        </section>
      )}
      <AskLeave
        bid={bid}
        people={team}
        fixed={person}
        open={asking}
        onClose={() => setAsking(false)}
        onAsked={setAsked}
      />
    </div>
  );
}

export function PersonSheet({
  bid,
  id,
  team,
  onClose,
}: {
  bid: string;
  id: string | undefined;
  team: Employee[];
  onClose: () => void;
}) {
  const person = team.find((e) => e.id === id);
  return (
    <Sheet
      open={!!id}
      onOpenChange={(o) => !o && onClose()}
      title={person?.name ?? "Person"}
      subtitle={person ? `${person.role}, ${teamName(person.team)}` : undefined}
    >
      {person ? (
        <Body key={person.id} bid={bid} person={person} team={team} />
      ) : (
        <Note tone="critical">This person could not be found. They may have been removed.</Note>
      )}
    </Sheet>
  );
}
