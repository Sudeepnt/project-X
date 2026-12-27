/** Training: the courses people are asked to finish, who has each one, and who is done. */
import { ExternalLink, GraduationCap } from "lucide-react";
import { useState } from "react";
import { FormSheet, LoadedList } from "@/components/kit";
import { Badge, Button, Card, EmptyState, Field, Input, Segmented } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { bpath, useAction, useList } from "@/lib/queries";
import { ChipsInput, refresh } from "./shared";
import type { Course, Enrolment } from "./types";
import { day, teamName, today } from "./words";

/** Who a course is for, one whole sentence per case. */
function forWhom(c: Course): string {
  if (c.required_for.includes("*")) return "For everyone";
  const teams = c.required_for.map(teamName);
  if (teams.length === 1) return `For the ${teams[0]} team`;
  return `For these teams: ${teams.join(", ")}`;
}
function doneLine(c: Course): string {
  if (!c.enrolled) return "Nobody has this course yet";
  if (c.done === c.enrolled) return c.enrolled === 1 ? "The one person is done" : `All ${c.enrolled} are done`;
  return `${c.done} of ${c.enrolled} done`;
}
const isLink = (url: string) => /^https?:\/\//i.test(url);

function AddCourse({
  bid,
  teams,
  open,
  onClose,
}: {
  bid: string;
  teams: string[];
  open: boolean;
  onClose: () => void;
}) {
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [who, setWho] = useState<"all" | "teams">("all");
  const [picked, setPicked] = useState<string[]>([]);
  const [days, setDays] = useState("30");
  const n = Number(days);
  const daysOk = Number.isInteger(n) && n >= 1 && n <= 365;
  const urlBad = url.trim() !== "" && !isLink(url.trim());
  const add = useAction(
    () =>
      api.post<{ id: string }>(bpath(bid, "/people/courses"), {
        title: title.trim(),
        url: url.trim(),
        required_for: who === "all" ? ["*"] : picked,
        due_days: n,
      }),
    {
      invalidate: refresh(bid),
      success: "Course added and assigned",
      onSuccess: () => {
        setTitle("");
        setUrl("");
        setWho("all");
        setPicked([]);
        setDays("30");
        onClose();
      },
    },
  );
  const toggle = (t: string) => setPicked((p) => (p.includes(t) ? p.filter((x) => x !== t) : [...p, t]));
  const extra = picked.filter((t) => !teams.includes(t));
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add a course"
      subtitle="It is assigned at once to everyone it is for, and to people who join later. A course can't be changed or removed afterwards."
      submit="Add course"
      pending={add.isPending}
      disabled={title.trim().length < 2 || !daysOk || urlBad || (who === "teams" && !picked.length)}
      onSubmit={() => add.mutate()}
    >
      <Field label="Title">
        {(id) => <Input id={id} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} required />}
      </Field>
      <Field
        label="Link"
        hint="Optional. Where the course is, starting with https://"
        error={urlBad ? "A link starts with https:// or http://" : null}
      >
        {(id) => <Input id={id} type="url" value={url} onChange={(e) => setUrl(e.target.value)} maxLength={500} />}
      </Field>
      <div>
        <p className="mb-1.5 text-[13px] font-medium text-foreground/80">Who it is for</p>
        <Segmented
          value={who}
          onChange={setWho}
          options={[
            { value: "all", label: "Everyone" },
            { value: "teams", label: "Some teams" },
          ]}
        />
      </div>
      {who === "teams" ? (
        <>
          {teams.length ? (
            <fieldset>
              <legend className="mb-1.5 block text-[13px] font-medium text-foreground/80">Teams</legend>
              <div className="flex flex-wrap gap-2">
                {teams.map((t) => (
                  <label
                    key={t}
                    className="inline-flex cursor-pointer items-center gap-2 rounded-full bg-muted px-3 py-1.5 text-[13px] has-[:checked]:bg-accent has-[:checked]:text-link"
                  >
                    <input
                      type="checkbox"
                      className="accent-primary"
                      checked={picked.includes(t)}
                      onChange={() => toggle(t)}
                    />
                    {teamName(t)}
                  </label>
                ))}
              </div>
            </fieldset>
          ) : null}
          <Field label="Another team" hint="Optional. For a team nobody is in yet.">
            {(id) => (
              <ChipsInput
                id={id}
                value={extra}
                onChange={(next) => setPicked([...picked.filter((t) => teams.includes(t)), ...next])}
                lower
              />
            )}
          </Field>
        </>
      ) : null}
      <Field
        label="Days to finish"
        hint="Counted from today, or from a new person's first day."
        error={days.trim() !== "" && !daysOk ? "A whole number from 1 to 365." : null}
      >
        {(id) => <Input id={id} inputMode="numeric" value={days} onChange={(e) => setDays(e.target.value)} required />}
      </Field>
    </FormSheet>
  );
}

function CourseCard({ bid, course, rows }: { bid: string; course: Course; rows: Enrolment[] }) {
  const finish = useAction((id: string) => api.post(bpath(bid, `/people/learning/${id}/done`)), {
    invalidate: refresh(bid),
    success: "Marked as done",
  });
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-[16px] font-semibold tracking-[-0.01em]">{course.title}</h2>
          <p className="mt-0.5 text-[13px] text-muted-foreground">{forWhom(course)}</p>
        </div>
        <Badge tone={course.enrolled && course.done === course.enrolled ? "good" : "neutral"}>{doneLine(course)}</Badge>
      </div>
      {isLink(course.url) ? (
        <a
          href={course.url}
          target="_blank"
          rel="noreferrer"
          className="mt-2 inline-flex max-w-full items-center gap-1 text-[13px] font-medium text-link underline-offset-4 hover:underline"
        >
          <span className="truncate">Open the course</span>
          <ExternalLink className="size-3.5 shrink-0" aria-hidden />
        </a>
      ) : null}
      {rows.length ? (
        <ul className="mt-3 divide-y divide-border border-t border-border text-sm">
          {rows.map((e) => {
            const late = !e.done && e.due_date < today();
            return (
              <li key={e.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2">
                <span>
                  {e.employee_name ?? "Someone no longer listed"}
                  {e.done ? null : (
                    <span className={cn("text-muted-foreground", late && "text-destructive")}>
                      {late ? ` · was due ${day(e.due_date)}` : ` · due ${day(e.due_date)}`}
                    </span>
                  )}
                </span>
                {e.done ? (
                  <Badge tone="good">Done</Badge>
                ) : (
                  <Button
                    size="sm"
                    loading={finish.isPending && finish.variables === e.id}
                    disabled={finish.isPending}
                    onClick={() => finish.mutate(e.id)}
                  >
                    Mark as done
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="mt-3 text-[13px] text-muted-foreground">People on the teams it is for get it when they join.</p>
      )}
    </Card>
  );
}

export function TrainingTab({ bid, teams }: { bid: string; teams: string[] }) {
  const courses = useList<Course>(bpath(bid, "/people/courses"));
  const rows = useList<Enrolment>(bpath(bid, "/people/learning"));
  const [adding, setAdding] = useState(false);
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-2xl text-sm text-muted-foreground">
          Courses people are asked to finish. New people get the ones for them on their first day. Mark someone as done
          when they tell you they finished; it can't be undone.
        </p>
        <Button variant="primary" onClick={() => setAdding(true)}>
          Add a course
        </Button>
      </div>
      <LoadedList list={courses} rows={3}>
        {(list) =>
          list.length ? (
            <div className="grid gap-4 lg:grid-cols-2">
              {list.map((c) => (
                <CourseCard
                  key={c.id}
                  bid={bid}
                  course={c}
                  rows={(rows.rows ?? []).filter((e) => e.course_id === c.id)}
                />
              ))}
            </div>
          ) : (
            <Card>
              <EmptyState
                icon={<GraduationCap className="size-5" aria-hidden />}
                title="No training yet"
                body="Add a course, such as a safety briefing or how your tools work, and it is assigned to everyone it is for."
                action={
                  <Button variant="primary" onClick={() => setAdding(true)}>
                    Add a course
                  </Button>
                }
              />
            </Card>
          )
        }
      </LoadedList>
      <AddCourse bid={bid} teams={teams} open={adding} onClose={() => setAdding(false)} />
    </>
  );
}
