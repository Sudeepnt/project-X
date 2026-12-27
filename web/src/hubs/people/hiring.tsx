/** Hiring: the roles you are filling and how many people are in the running for each. */
import { Briefcase, Plus } from "lucide-react";
import { useState } from "react";
import {
  type Column,
  DataTable,
  FormSheet,
  LoadedList,
  MoneyInput,
  Section,
  Stat,
  Stats,
  useParam,
} from "@/components/kit";
import { Button, EmptyState, Field, Input, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatNumber, formatPercent } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { OpeningView } from "./opening";
import { ChipsInput, Pill, refresh, useCurrency } from "./shared";
import type { Employee, HiringNumbers, Opening } from "./types";
import { day, MAX_RANGE_MINOR, OUT, openingWord, payRange, STAGES, stageWord, teamName } from "./words";

/** Who is in the running, stage by stage, in the order of the steps. Stages the server adds later are listed too. */
export function inTheRunning(o: Opening): string {
  const known = [...STAGES, ...OUT] as string[];
  const order = [...known, ...Object.keys(o.candidates).filter((s) => !known.includes(s))];
  const parts = order
    .filter((s) => !OUT.includes(s) && (o.candidates[s] ?? 0) > 0)
    .map((s) => `${stageWord(s)}: ${o.candidates[s]}`);
  return parts.length ? parts.join(" · ") : "Nobody yet";
}

function OpenRole({ bid, open, onClose, teams }: { bid: string; open: boolean; onClose: () => void; teams: string[] }) {
  const currency = useCurrency(bid);
  const [title, setTitle] = useState("");
  const [team, setTeam] = useState("");
  const [about, setAbout] = useState("");
  const [musts, setMusts] = useState<string[]>([]);
  const [from, setFrom] = useState<number | null>(null);
  const [to, setTo] = useState<number | null>(null);
  const [, setRole] = useParam("role");
  const backwards = from != null && to != null && to < from;
  const tooBig = (from ?? 0) > MAX_RANGE_MINOR || (to ?? 0) > MAX_RANGE_MINOR;
  const add = useAction(
    () =>
      api.post<Opening>(bpath(bid, "/people/openings"), {
        title: title.trim(),
        ...(team.trim() ? { team: team.trim() } : {}),
        description: about.trim(),
        must_haves: musts,
        salary_min_minor: from ?? 0,
        salary_max_minor: to ?? from ?? 0,
      }),
    {
      invalidate: refresh(bid),
      success: "Role opened. Add candidates as they write in.",
      onSuccess: (o) => {
        setTitle("");
        setTeam("");
        setAbout("");
        setMusts([]);
        setFrom(null);
        setTo(null);
        onClose();
        setRole(o.id);
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title="Open a role"
      subtitle="A job you want to fill. Candidates are added to it and move through the steps to an offer."
      submit="Open role"
      pending={add.isPending}
      disabled={!title.trim() || backwards || tooBig}
      onSubmit={() => add.mutate()}
    >
      <Field label="Job title">
        {(id) => <Input id={id} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={160} required />}
      </Field>
      <Field label="Team" hint="Optional. The person joins this team when hired.">
        {(id) => (
          <>
            <Input id={id} value={team} onChange={(e) => setTeam(e.target.value)} maxLength={60} list={`${id}-teams`} />
            <datalist id={`${id}-teams`}>
              {teams.map((t) => (
                <option key={t} value={teamName(t)} />
              ))}
            </datalist>
          </>
        )}
      </Field>
      <Field label="What the job is" hint="Optional. A few lines for yourself and whoever helps you hire.">
        {(id) => <Textarea id={id} value={about} onChange={(e) => setAbout(e.target.value)} maxLength={4000} />}
      </Field>
      <Field
        label="Must-haves"
        hint="What a good candidate has, one at a time. Each candidate's page shows which of these they list. Nobody is turned down by it."
      >
        {(id) => (
          <ChipsInput id={id} value={musts} onChange={setMusts} placeholder="For example: driving licence" lower />
        )}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Pay each month, from" hint="Optional.">
          {(id) =>
            currency ? (
              <MoneyInput id={id} value={from} onChange={setFrom} currency={currency} />
            ) : (
              <Input id={id} disabled readOnly value="" />
            )
          }
        </Field>
        <Field
          label="Up to"
          error={
            backwards
              ? "This is less than the first amount."
              : tooBig
                ? "That is too large for a month's pay. Give the range for one month."
                : null
          }
        >
          {(id) =>
            currency ? (
              <MoneyInput id={id} value={to} onChange={setTo} currency={currency} />
            ) : (
              <Input id={id} disabled readOnly value="" />
            )
          }
        </Field>
      </div>
    </FormSheet>
  );
}

function Numbers({ n }: { n: HiringNumbers | undefined }) {
  if (!n) return null;
  return (
    <Stats>
      <Stat
        label="People in the running"
        value={formatNumber(n.candidates_in_pipeline)}
        hint="Across every open role"
      />
      <Stat
        label="Days to fill a role"
        value={n.avg_days_to_hire == null ? "—" : formatNumber(n.avg_days_to_hire)}
        hint={n.avg_days_to_hire == null ? "Known after the first hire" : "On average, from opening to hired"}
      />
      <Stat label="Hired through a role" value={formatNumber(n.hires)} />
      <Stat
        label="Still here after 90 days"
        value={n.still_there_at_90_days == null ? "—" : formatPercent(n.still_there_at_90_days, 0)}
        hint={n.still_there_at_90_days == null ? "Not yet known" : "Of the people hired through a role"}
      />
    </Stats>
  );
}

export function HiringTab({ bid, team }: { bid: string; team: Employee[] }) {
  const list = useList<Opening>(bpath(bid, "/people/openings"));
  const numbers = (list.first as { numbers?: HiringNumbers } | undefined)?.numbers;
  const [roleId, setRole] = useParam("role");
  const [adding, setAdding] = useState(false);
  const teams = [...new Set(team.map((e) => e.team))].sort();
  const ORDER = ["open", "paused", "filled", "closed"];
  const rank = (o: Opening) => (ORDER.includes(o.status) ? ORDER.indexOf(o.status) : ORDER.length);
  const columns: Column<Opening>[] = [
    {
      header: "Role",
      cell: (o) => (
        <span>
          <span className="font-medium">{o.title}</span>
          <span className="block text-[13px] font-normal text-muted-foreground">{teamName(o.team)}</span>
        </span>
      ),
    },
    { header: "Pay", wide: true, cell: (o) => payRange(o) },
    { header: "In the running", cell: (o) => inTheRunning(o) },
    { header: "Opened", wide: true, cell: (o) => day(o.opened_on) },
    { header: "Status", cell: (o) => <Pill word={openingWord(o.status)} /> },
  ];
  if (roleId)
    return (
      <LoadedList list={list} rows={3}>
        {(rows) => (
          <OpeningView bid={bid} opening={rows.find((o) => o.id === roleId)} team={team} onBack={() => setRole(null)} />
        )}
      </LoadedList>
    );
  return (
    <>
      <Numbers n={numbers} />
      <Section
        title="Roles"
        subtitle="Open a role, add the people who apply, and move each one on. An offer only goes out after your yes."
        action={
          <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
            Open a role
          </Button>
        }
        flush
      >
        <LoadedList list={list} rows={3}>
          {(rows) => (
            <DataTable
              label="Roles"
              rows={[...rows].sort((a, b) => rank(a) - rank(b))}
              columns={columns}
              rowKey={(o) => o.id}
              onRowClick={(o) => setRole(o.id)}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                <EmptyState
                  icon={<Briefcase className="size-5" aria-hidden />}
                  title="No roles open"
                  body="Open a role when you want to hire. You add candidates as they apply, and the person you take on joins your team with their joining steps ready."
                  action={
                    <Button variant="primary" onClick={() => setAdding(true)}>
                      Open a role
                    </Button>
                  }
                />
              }
            />
          )}
        </LoadedList>
      </Section>
      <OpenRole bid={bid} open={adding} onClose={() => setAdding(false)} teams={teams} />
    </>
  );
}
