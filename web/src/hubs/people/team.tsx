/** The Team tab: who works here, the way to add someone, and one person's sheet. */
import { UserPlus, UsersRound } from "lucide-react";
import { useState } from "react";
import { type Column, DataTable, FormSheet, MoneyInput, Section, useParam } from "@/components/kit";
import { Button, EmptyState, Field, Input, Segmented } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { bpath, useAction } from "@/lib/queries";
import { decisionsPath, peoplePath } from "./links";
import { PersonSheet } from "./person";
import { Go, Note, PersonSelect, Pill, refresh, useCurrency } from "./shared";
import type { Employee } from "./types";
import { day, isEmail, MAX_PAY_MINOR, personWord, teamName, today } from "./words";

const SHOW = ["current", "left", "all"] as const;
type Show = (typeof SHOW)[number];
const LABEL: Record<Show, string> = { current: "On the team", left: "Left", all: "Everyone" };

function AddPerson({
  bid,
  team,
  open,
  onClose,
  onAdded,
}: {
  bid: string;
  team: Employee[];
  open: boolean;
  onClose: () => void;
  onAdded: (e: Employee) => void;
}) {
  const currency = useCurrency(bid);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("");
  const [group, setGroup] = useState("");
  const [start, setStart] = useState(today());
  const [pay, setPay] = useState<number | null>(null);
  const [manager, setManager] = useState("");
  const teams = [...new Set(team.map((e) => e.team))].sort();
  const emailBad = email.trim() !== "" && !isEmail(email);
  const payBad = pay != null && pay > MAX_PAY_MINOR;
  const add = useAction(
    () =>
      api.post<Employee>(bpath(bid, "/people/employees"), {
        name: name.trim(),
        email: email.trim(),
        role: role.trim(),
        ...(group.trim() ? { team: group.trim() } : {}),
        start_date: start,
        monthly_salary_minor: pay ?? 0,
        manager_id: manager || null,
      }),
    {
      invalidate: refresh(bid),
      onSuccess: (e) => {
        setName("");
        setEmail("");
        setRole("");
        setGroup("");
        setStart(today());
        setPay(null);
        setManager("");
        onClose();
        onAdded(e);
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Add a person"
      subtitle="For someone you have already hired. The joining steps, their first review and any required training start by themselves."
      submit="Add to the team"
      pending={add.isPending}
      disabled={!name.trim() || !isEmail(email) || !role.trim() || !start || pay == null || payBad}
      onSubmit={() => add.mutate()}
    >
      <Field label="Name">
        {(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required />}
      </Field>
      <Field
        label="Email"
        hint="Payslips and the agreement to sign go here."
        error={emailBad ? "This doesn't look like an email address." : null}
      >
        {(id) => (
          <Input
            id={id}
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            maxLength={320}
            required
          />
        )}
      </Field>
      <Field label="Job title">
        {(id) => <Input id={id} value={role} onChange={(e) => setRole(e.target.value)} maxLength={120} required />}
      </Field>
      <Field
        label="Team"
        hint="Optional. Used for who covers whom during time off, and for training meant for one team."
      >
        {(id) => (
          <>
            <Input
              id={id}
              value={group}
              onChange={(e) => setGroup(e.target.value)}
              maxLength={60}
              list={`${id}-teams`}
            />
            <datalist id={`${id}-teams`}>
              {teams.map((t) => (
                <option key={t} value={teamName(t)} />
              ))}
            </datalist>
          </>
        )}
      </Field>
      <Field label="First day" hint="A day still to come is fine: they show as starting soon until then.">
        {(id) => <Input id={id} type="date" value={start} onChange={(e) => setStart(e.target.value)} required />}
      </Field>
      <Field
        label="Pay each month"
        hint="Before anything is held back. Type 0 for someone who is not paid a salary."
        error={payBad ? "That is too large to be a month's pay." : null}
      >
        {(id) =>
          currency ? (
            <MoneyInput id={id} value={pay} onChange={setPay} currency={currency} required />
          ) : (
            <Input id={id} disabled readOnly value="" placeholder="Reading your currency…" />
          )
        }
      </Field>
      <Field label="Their manager" hint="Optional.">
        {(id) => (
          <PersonSelect
            id={id}
            people={team.filter((e) => e.status !== "left")}
            value={manager}
            onChange={setManager}
            empty="Nobody, or not decided"
          />
        )}
      </Field>
    </FormSheet>
  );
}

export function TeamTab({ bid, team }: { bid: string; team: Employee[] }) {
  const [shown, setShown] = useParam("show");
  const show: Show = SHOW.includes(shown as Show) ? (shown as Show) : "current";
  const [openId, setOpen] = useParam("person");
  const [adding, setAdding] = useState(false);
  const [added, setAdded] = useState<Employee | null>(null);
  const nameOf = (id: string | null) => team.find((e) => e.id === id)?.name;
  const rows = team.filter((e) =>
    show === "all" ? true : show === "left" ? e.status === "left" : e.status !== "left",
  );
  const columns: Column<Employee>[] = [
    {
      header: "Name",
      cell: (e) => (
        <span>
          <span className="font-medium">{e.name}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">{e.role}</span>
        </span>
      ),
    },
    { header: "Team", cell: (e) => teamName(e.team) },
    { header: "Manager", wide: true, cell: (e) => nameOf(e.manager_id) ?? "—" },
    { header: "First day", wide: true, cell: (e) => day(e.start_date) },
    { header: "Pay each month", align: "right", cell: (e) => formatMoney(e.monthly_salary_minor, e.currency) },
    {
      header: "Status",
      cell: (e) => (
        <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-0.5">
          <Pill word={personWord(e.status)} />
          {e.status === "leaving" && e.end_date ? (
            <span className="text-[13px] text-muted-foreground">on {day(e.end_date)}</span>
          ) : null}
        </span>
      ),
    },
  ];
  return (
    <>
      {added ? (
        <Note tone="good" className="mb-5">
          {added.name} is on the team. The joining steps have started, and the agreement to sign and their accounts to
          set up are waiting in <Go to={decisionsPath(bid)}>your decisions</Go>.{" "}
          <Go to={peoplePath(bid, "checklists")}>See the joining steps</Go>
        </Note>
      ) : null}
      <Section
        title="Team"
        subtitle="Everyone who works for you. Open a person to see their steps, time off, reviews and training."
        action={
          <Button variant="primary" icon={<UserPlus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
            Add a person
          </Button>
        }
        flush
      >
        {team.length ? (
          <div className="px-5 pb-3">
            <Segmented<Show>
              size="sm"
              value={show}
              onChange={(v) => setShown(v === "current" ? null : v)}
              options={SHOW.map((s) => ({ value: s, label: LABEL[s] }))}
            />
          </div>
        ) : null}
        <DataTable
          label="Team"
          rows={rows}
          columns={columns}
          rowKey={(e) => e.id}
          onRowClick={(e) => setOpen(e.id)}
          empty={
            team.length ? (
              <EmptyState title={show === "left" ? "Nobody has left" : "Nobody here"} body="Try another filter." />
            ) : (
              <EmptyState
                icon={<UsersRound className="size-5" aria-hidden />}
                title="Nobody on the team yet"
                body="Add your first person, or open a role under Hiring and take them on from there."
                action={
                  <Button variant="primary" onClick={() => setAdding(true)}>
                    Add a person
                  </Button>
                }
              />
            )
          }
        />
      </Section>
      <AddPerson bid={bid} team={team} open={adding} onClose={() => setAdding(false)} onAdded={setAdded} />
      <PersonSheet bid={bid} id={openId} team={team} onClose={() => setOpen(null)} />
    </>
  );
}
