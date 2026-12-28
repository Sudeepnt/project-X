/** Time off: what was asked for, the card that decides each request, and the way to ask for someone. */

import { CalendarOff } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, Facts, FormSheet, LoadedList, Section, useParam } from "@/components/kit";
import { CardHere } from "@/components/review";
import { Button, EmptyState, Field, Input, Select, Sheet } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { Note, PersonSelect, Pill, refresh, useCard, useCardAction, Waiting } from "./shared";
import type { Allowance, Employee, Leave, LeaveAsked } from "./types";
import { day, LEAVE_KINDS, leaveKind, leaveWord } from "./words";

/** "18 Jan to 22 Jan", or one day. */
export function span(l: { start_date: string; end_date: string }): string {
  return l.start_date === l.end_date ? day(l.start_date) : `${day(l.start_date)} to ${day(l.end_date)}`;
}
export function workingDays(n: number): string {
  return n === 1 ? "1 working day" : `${n} working days`;
}

/** Paid days used in the year a request falls in, as the server counted them. */
export function usedLine(allowance: Allowance | undefined, employeeId: string, year: number): string | null {
  if (!allowance) return null;
  const used = allowance.used.find((u) => u.employee_id === employeeId && u.year === year)?.days ?? 0;
  return `${used} of ${allowance.days_per_year} paid days used in ${year}`;
}

export interface Asked {
  name: string;
  answer: LeaveAsked;
}

/** The form that asks for time off. With `fixed` it is for that one person. */
export function AskLeave({
  bid,
  people,
  fixed,
  open,
  onClose,
  onAsked,
}: {
  bid: string;
  people: Employee[];
  fixed?: Employee;
  open: boolean;
  onClose: () => void;
  onAsked: (a: Asked) => void;
}) {
  const [who, setWho] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [kind, setKind] = useState<string>("annual");
  const person = fixed ?? people.find((p) => p.id === who);
  const backwards = !!from && !!to && to < from;
  const send = useAction(
    () =>
      api.post<LeaveAsked>(bpath(bid, `/people/employees/${person?.id}/leave`), {
        start_date: from,
        end_date: to || from,
        kind,
      }),
    {
      invalidate: refresh(bid),
      onSuccess: (answer) => {
        setWho("");
        setFrom("");
        setTo("");
        setKind("annual");
        onClose();
        onAsked({ name: person?.name ?? "", answer });
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title={fixed ? `Time off for ${fixed.name}` : "Ask for time off"}
      subtitle="This puts a card in your decisions. It is checked against the paid days left and who else on the team is off."
      submit="Ask for time off"
      pending={send.isPending}
      disabled={!person || !from || backwards}
      onSubmit={() => send.mutate()}
    >
      {fixed ? null : (
        <Field label="Who">
          {(id) => (
            <PersonSelect
              id={id}
              people={people.filter((p) => p.status !== "left")}
              value={who}
              onChange={setWho}
              empty="Choose a person"
              required
            />
          )}
        </Field>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="First day off">
          {(id) => <Input id={id} type="date" value={from} onChange={(e) => setFrom(e.target.value)} required />}
        </Field>
        <Field
          label="Last day off"
          hint="Leave empty for a single day."
          error={backwards ? "This is before the first day." : null}
        >
          {(id) => (
            <Input id={id} type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} />
          )}
        </Field>
      </div>
      <Field label="Kind" hint="Weekends are not counted. Unpaid days come off that month's pay.">
        {(id) => (
          <Select id={id} value={kind} onChange={(e) => setKind(e.target.value)}>
            {LEAVE_KINDS.map((k) => (
              <option key={k} value={k}>
                {leaveKind(k)}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </FormSheet>
  );
}

/** What the form answered, said plainly: waiting for a yes, or already approved by a rule you set. */
export function AskedNote({ bid, asked }: { bid: string; asked: Asked }) {
  if (asked.answer.status === "pending" && asked.answer.decision_id)
    return (
      <Waiting bid={bid} id={asked.answer.decision_id}>
        Time off for {asked.name} ({workingDays(asked.answer.days)}) is waiting for your yes.
      </Waiting>
    );
  return (
    <Note tone="good">
      Time off for {asked.name} ({workingDays(asked.answer.days)}) is recorded.
    </Note>
  );
}

/** One request: its facts, what the card warns about, and the yes or the cancelling. */
export function LeaveSheet({
  bid,
  leave,
  allowance,
  onClose,
}: {
  bid: string;
  leave: Leave | undefined;
  allowance: Allowance | undefined;
  onClose: () => void;
}) {
  const card = useCard(bid, leave?.decision_id);
  const approve = useCardAction(bid, "approve", "Approved. It shows as approved in a moment.");
  const undo = useCardAction(bid, "undo", "Cancelled. It shows as cancelled in a moment.");
  const waiting = leave?.status === "pending" && card.data?.status === "pending";
  const cancel = async () => {
    if (!leave?.decision_id) return;
    const yes = await ask({
      title: "Cancel this time off?",
      body: "The approved days are taken back and no longer count against their paid days.",
      confirmLabel: "Cancel the time off",
      destructive: true,
    });
    if (yes) undo.mutate(leave.decision_id);
  };
  return (
    <Sheet
      open={!!leave}
      onOpenChange={(o) => !o && onClose()}
      title={leave ? `${leave.employee_name ?? "Someone"}: ${leaveKind(leave.kind).toLowerCase()}` : "Time off"}
      subtitle={leave ? `${span(leave)}, ${workingDays(leave.days)}` : undefined}
    >
      {leave ? (
        <div className="space-y-5">
          <Facts
            rows={[
              ["Where it stands", <Pill key="s" word={leaveWord(leave.status)} />],
              ["Who", leave.employee_name ?? "—"],
              ["First day off", day(leave.start_date)],
              ["Last day off", day(leave.end_date)],
              ["Working days", leave.days],
              ["Kind", leaveKind(leave.kind)],
              ["Asked on", leave.asked_at ? formatDateTime(leave.asked_at) : null],
              ["Paid days", usedLine(allowance, leave.employee_id, Number(leave.start_date.slice(0, 4))) ?? null],
            ]}
          />
          {waiting && leave.decision_id ? (
            <>
              {card.data?.reasons.length ? (
                <Note tone="warning">
                  <p className="font-medium">Worth knowing before you say yes</p>
                  <ul className="mt-1 list-disc space-y-0.5 ps-5">
                    {card.data.reasons.map((r) => (
                      <li key={r.code}>{r.message}</li>
                    ))}
                  </ul>
                </Note>
              ) : null}
              <Waiting
                bid={bid}
                id={leave.decision_id}
                yes={
                  <Button
                    size="sm"
                    variant="primary"
                    loading={approve.isPending}
                    onClick={() => approve.mutate(leave.decision_id as string)}
                  >
                    Approve this time off
                  </Button>
                }
              >
                To say no, open the card.
              </Waiting>
            </>
          ) : leave.status === "pending" ? (
            <Note>The yes was given, or the card is being read. This updates in a moment.</Note>
          ) : leave.status === "approved" && card.data?.can_undo ? (
            <div>
              <Button loading={undo.isPending} onClick={cancel}>
                Cancel this time off
              </Button>
              <p className="mt-2 text-[13px] text-muted-foreground">
                Use this when plans change. Tell the person yourself.
              </p>
            </div>
          ) : leave.status === "declined" ? (
            <Note>The card was answered no, or nobody answered it in time. Ask again if plans change.</Note>
          ) : null}
        </div>
      ) : null}
    </Sheet>
  );
}

export function TimeOffTab({ bid, team }: { bid: string; team: Employee[] }) {
  const list = useList<Leave>(bpath(bid, "/people/leave"));
  const allowance = (list.first as { allowance?: Allowance } | undefined)?.allowance;
  const [openId, setOpen] = useParam("leave");
  const [asking, setAsking] = useState(false);
  const [asked, setAsked] = useState<Asked | null>(null);
  const columns: Column<Leave>[] = [
    {
      header: "Who",
      cell: (l) => <span className="font-medium">{l.employee_name ?? "Someone no longer listed"}</span>,
    },
    { header: "Days off", cell: (l) => span(l) },
    { header: "Working days", align: "right", cell: (l) => l.days },
    { header: "Kind", cell: (l) => leaveKind(l.kind) },
    { header: "Status", cell: (l) => <Pill word={leaveWord(l.status)} /> },
  ];
  return (
    <>
      {asked ? (
        <div className="mb-5">
          <AskedNote bid={bid} asked={asked} />
        </div>
      ) : null}
      <Section
        title="Time off"
        subtitle={
          allowance
            ? `Each person has ${allowance.days_per_year} paid days a year. Every request waits for a yes.`
            : "Every request waits for a yes."
        }
        action={
          <Button variant="primary" onClick={() => setAsking(true)} disabled={!team.some((e) => e.status !== "left")}>
            Ask for time off
          </Button>
        }
        flush
      >
        <LoadedList list={list} rows={3}>
          {(rows) => (
            <DataTable
              label="Time off"
              rows={rows}
              columns={columns}
              rowKey={(l) => l.id}
              under={(l) =>
                l.status === "pending" && l.decision_id ? <CardHere bid={bid} id={l.decision_id} /> : null
              }
              onRowClick={(l) => setOpen(l.id)}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                <EmptyState
                  icon={<CalendarOff className="size-5" aria-hidden />}
                  title="No time off asked for yet"
                  body="Ask for time off for someone on the team. You get a card to say yes or no, with a warning if it stretches their paid days or leaves a team short."
                  action={
                    team.some((e) => e.status !== "left") ? (
                      <Button variant="primary" onClick={() => setAsking(true)}>
                        Ask for time off
                      </Button>
                    ) : undefined
                  }
                />
              }
            />
          )}
        </LoadedList>
      </Section>
      <AskLeave bid={bid} people={team} open={asking} onClose={() => setAsking(false)} onAsked={setAsked} />
      <LeaveSheet
        bid={bid}
        leave={list.rows?.find((l) => l.id === openId)}
        allowance={allowance}
        onClose={() => setOpen(null)}
      />
    </>
  );
}
