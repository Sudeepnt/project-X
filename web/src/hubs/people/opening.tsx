/** One role: what it asks for, and everyone who applied, step by step. */
import { UserPlus } from "lucide-react";
import { useState } from "react";
import { Facts, LoadedList, useParam } from "@/components/kit";
import { Badge, Button, Card, EmptyState } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTime, sentence } from "@/lib/format";
import { bpath, useAction, useList } from "@/lib/queries";
import { AddCandidate, CandidateSheet, mustLine } from "./candidate";
import { peoplePath } from "./links";
import { Back, Chips, Go, Note, Pill, refresh } from "./shared";
import type { Candidate, Employee, Opening } from "./types";
import { day, OUT, openingWord, payRange, STAGES, stageWord, teamName } from "./words";

/** One line under a candidate's name that says what is happening at their step. */
function stepLine(c: Candidate): string | null {
  if (c.offer_waiting) return "Offer waiting for your yes";
  if (c.stage === "interview" && c.interview_at) return `Interview ${formatDateTime(c.interview_at)}`;
  if (c.stage === "offer") return "Offer sent, waiting for their answer";
  if (OUT.includes(c.stage) && c.reason) return c.reason;
  return null;
}

function CandidateCard({ c, opening, onOpen }: { c: Candidate; opening: Opening; onOpen: () => void }) {
  const line = stepLine(c);
  return (
    <button
      type="button"
      onClick={onOpen}
      className="block w-full rounded-xl bg-card p-3 text-start shadow-xs ring-1 ring-border hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
    >
      <span className="block text-sm font-medium break-words">{c.name}</span>
      <span className="mt-0.5 block text-xs text-muted-foreground">From: {sentence(c.source)}</span>
      {mustLine(c, opening) ? (
        <span className="mt-0.5 block text-xs text-muted-foreground">{mustLine(c, opening)}</span>
      ) : null}
      {line ? (
        <span className={cn("mt-1 block text-xs", c.offer_waiting ? "text-warning" : "text-foreground/80")}>
          {line}
        </span>
      ) : null}
    </button>
  );
}

function Column({
  title,
  people,
  opening,
  onOpen,
}: {
  title: string;
  people: Candidate[];
  opening: Opening;
  onOpen: (id: string) => void;
}) {
  return (
    <section className="min-w-0 rounded-2xl bg-muted p-2.5" aria-label={title}>
      <h3 className="mb-2 flex items-center justify-between px-1 text-[13px] font-semibold text-foreground/80">
        {title}
        <span className="tabular text-muted-foreground">{people.length}</span>
      </h3>
      {people.length ? (
        <ul className="space-y-2">
          {people.map((c) => (
            <li key={c.id}>
              <CandidateCard c={c} opening={opening} onOpen={() => onOpen(c.id)} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-1 pb-1 text-xs text-muted-foreground">Nobody here</p>
      )}
    </section>
  );
}

function StatusButtons({ bid, opening }: { bid: string; opening: Opening }) {
  const set = useAction(
    (status: string) => api.post<Opening>(bpath(bid, `/people/openings/${opening.id}/status`), { status }),
    {
      invalidate: refresh(bid),
      success: (o) =>
        o.status === "paused"
          ? "Paused. No new candidates until you reopen it."
          : o.status === "closed"
            ? "Role closed"
            : "Role is open again",
    },
  );
  const close = async () => {
    const yes = await ask({
      title: "Close this role?",
      body: "No more candidates can be added. The people already in it stay as they are, and you can reopen the role later.",
      confirmLabel: "Close role",
    });
    if (yes) set.mutate("closed");
  };
  if (opening.status === "filled") return null;
  return (
    <>
      {opening.status === "open" ? (
        <Button loading={set.isPending && set.variables === "paused"} onClick={() => set.mutate("paused")}>
          Pause
        </Button>
      ) : (
        <Button loading={set.isPending && set.variables === "open"} onClick={() => set.mutate("open")}>
          Reopen
        </Button>
      )}
      {opening.status !== "closed" ? (
        <Button loading={set.isPending && set.variables === "closed"} onClick={close}>
          Close
        </Button>
      ) : null}
    </>
  );
}

export function OpeningView({
  bid,
  opening,
  team,
  onBack,
}: {
  bid: string;
  opening: Opening | undefined;
  team: Employee[];
  onBack: () => void;
}) {
  const list = useList<Candidate>(opening ? bpath(bid, `/people/openings/${opening.id}/candidates`) : null);
  const [openId, setOpen] = useParam("candidate");
  const [adding, setAdding] = useState(false);
  if (!opening)
    return (
      <Card>
        <EmptyState
          title="This role isn't here"
          body="It may have been removed, or the link is old."
          action={
            <Button variant="primary" onClick={onBack}>
              See all roles
            </Button>
          }
        />
      </Card>
    );
  // Longest at their step first: the order people have been waiting in, never a ranking.
  const waitingOrder = (a: Candidate, b: Candidate) => a.stage_changed_at.localeCompare(b.stage_changed_at);
  const hiredName = team.find((e) => e.id === opening.hired_employee_id)?.name;
  return (
    <>
      <Back onClick={onBack}>All roles</Back>
      <Card className="mb-5 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="flex flex-wrap items-center gap-2 text-[20px] font-semibold tracking-[-0.02em]">
              {opening.title}
              <Pill word={openingWord(opening.status)} />
            </h2>
            {opening.description ? (
              <p className="mt-1 max-w-2xl text-sm whitespace-pre-wrap text-foreground/80">{opening.description}</p>
            ) : null}
          </div>
          <div className="flex flex-wrap gap-2">
            <StatusButtons bid={bid} opening={opening} />
            {opening.status === "open" ? (
              <Button
                variant="primary"
                icon={<UserPlus className="size-4" aria-hidden />}
                onClick={() => setAdding(true)}
              >
                Add a candidate
              </Button>
            ) : null}
          </div>
        </div>
        <div className="mt-3 max-w-xl">
          <Facts
            rows={[
              ["Team", teamName(opening.team)],
              ["Pay", payRange(opening)],
              ["Opened", day(opening.opened_on)],
              ["Closed", opening.closed_on ? day(opening.closed_on) : null],
              ["Must-haves", opening.must_haves.length ? <Chips key="m" items={opening.must_haves} /> : "None named"],
            ]}
          />
        </div>
        {opening.status === "filled" ? (
          <Note tone="good" className="mt-3">
            {hiredName ? `This role was filled by ${hiredName}.` : "This role was filled."}{" "}
            {opening.hired_employee_id ? (
              <Go to={`${peoplePath(bid, "team")}&person=${opening.hired_employee_id}`}>Open their page</Go>
            ) : null}
          </Note>
        ) : opening.status !== "open" ? (
          <Note className="mt-3">This role is not taking new candidates. Reopen it to add more.</Note>
        ) : null}
      </Card>

      <LoadedList list={list} rows={3}>
        {(rows) => {
          const known = [...STAGES, ...OUT] as string[];
          const others = [...new Set(rows.map((c) => c.stage).filter((s) => !known.includes(s)))];
          const at = (stage: string) => rows.filter((c) => c.stage === stage).sort(waitingOrder);
          const out = rows.filter((c) => OUT.includes(c.stage)).sort(waitingOrder);
          if (!rows.length)
            return (
              <Card>
                <EmptyState
                  icon={<UserPlus className="size-5" aria-hidden />}
                  title="Nobody has applied yet"
                  body="Add candidates here as they write in. Each one moves from a first look to an interview to an offer, and you decide every step."
                  action={
                    opening.status === "open" ? (
                      <Button variant="primary" onClick={() => setAdding(true)}>
                        Add a candidate
                      </Button>
                    ) : undefined
                  }
                />
              </Card>
            );
          return (
            <>
              <p className="mb-3 text-[13px] text-muted-foreground">
                People are listed by how long they have been at their step, longest first. Open someone to move them on.
              </p>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                {[...STAGES, ...others].map((s) => (
                  <Column key={s} title={stageWord(s)} people={at(s)} opening={opening} onOpen={setOpen} />
                ))}
              </div>
              {out.length ? (
                <details className="mt-4 rounded-2xl bg-card p-4 ring-1 ring-border">
                  <summary className="cursor-pointer text-sm font-medium">
                    Not going ahead <Badge>{out.length}</Badge>
                  </summary>
                  <ul className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    {out.map((c) => (
                      <li key={c.id}>
                        <CandidateCard c={c} opening={opening} onOpen={() => setOpen(c.id)} />
                        <p className="mt-1 px-1 text-xs text-muted-foreground">{stageWord(c.stage)}</p>
                      </li>
                    ))}
                  </ul>
                </details>
              ) : null}
            </>
          );
        }}
      </LoadedList>
      <AddCandidate bid={bid} opening={opening} open={adding} onClose={() => setAdding(false)} />
      <CandidateSheet
        bid={bid}
        candidate={list.rows?.find((c) => c.id === openId)}
        opening={opening}
        team={team}
        onClose={() => setOpen(null)}
      />
    </>
  );
}
