/** Who can get into what, person by person, with the people who left and still have something at the top. */

import { KeyRound, Plus } from "lucide-react";
import { useState } from "react";
import { FormSheet, LoadedList, Section } from "@/components/kit";
import { HandHere } from "@/components/review";
import { Badge, Button, EmptyState, Field, Input, Segmented } from "@/components/ui";
import { ask } from "@/components/ui/confirm";
import { areaPath, recordPath } from "@/hubs/registry";
import { api } from "@/lib/api";
import { formatDay } from "@/lib/format";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { GoPath, Notice, officePaths, PersonSelect, Pill, useTick } from "./parts";
import type { Access, Asset } from "./types";
import { accessWord, said, waits } from "./words";

type Show = "all" | "todo" | "removed";
const isTodo = (a: Access) => a.status === "to_grant" || a.status === "to_revoke" || a.left_but_still_has_it;

/** The buttons for one line, from what the list says about it. */
export function AccessActions({ bid, a }: { bid: string; a: Access }) {
  const setUp = useTick(bid, "Marked as set up");
  const removed = useTick(bid, "Marked as taken away");
  const again = useAction(() => api.post<Access>(bpath(bid, `/admin/access/${a.id}/remove`)));
  const note = useAction(
    () => api.post(bpath(bid, "/admin/access"), { employee_id: a.employee_id, system: a.system }),
    { invalidate: officePaths(bid), success: "Marked as set up" },
  );
  const takeAway = useAction(() => api.post<Access>(bpath(bid, `/admin/access/${a.id}/remove`)), {
    invalidate: officePaths(bid),
    success: (r) => (r.status === "revoked" ? "Taken off the list" : "Added to the things to do"),
  });
  const who = a.employee_name ?? "this person";
  if (a.status === "to_grant")
    return (
      <>
        {a.employee_status === "left" ? null : (
          <Button
            size="sm"
            loading={setUp.isPending || note.isPending}
            onClick={() => (waits(a) && a.decision_id ? setUp.mutate({ decision: a.decision_id }) : note.mutate())}
          >
            I set it up
          </Button>
        )}
        <Button size="sm" variant="ghost" loading={takeAway.isPending} onClick={() => takeAway.mutate()}>
          Not needed
        </Button>
      </>
    );
  if (a.status === "to_revoke")
    return said(a) === "yes" ? null : (
      <Button
        size="sm"
        loading={removed.isPending || again.isPending}
        onClick={async () => {
          const sure = await ask({
            title: `Is ${a.system} really taken away from ${who}?`,
            body: "Tick this only once you have closed the account or have the thing back in your hands. Nothing is closed for you.",
            confirmLabel: "Yes, it is",
          });
          if (!sure) return;
          // A task that ran out or was turned down is made again first, so ticking it off always works.
          if (waits(a) && a.decision_id) removed.mutate({ decision: a.decision_id });
          else
            again.mutate(undefined, { onSuccess: (r) => r.decision_id && removed.mutate({ decision: r.decision_id }) });
        }}
      >
        I took it away
      </Button>
    );
  if (a.status === "granted")
    return (
      <Button
        size="sm"
        variant={a.left_but_still_has_it ? "secondary" : "ghost"}
        loading={takeAway.isPending}
        onClick={async () => {
          const sure = await ask({
            title: `Take ${a.system} away from ${who}?`,
            body: "This makes a task for you or whoever looks after it. The account itself is closed by a person, who then ticks it off here.",
            confirmLabel: "Make the task",
          });
          if (sure) takeAway.mutate();
        }}
      >
        Take away
      </Button>
    );
  return null;
}

function Line({ bid, a, open }: { bid: string; a: Access; open?: string }) {
  const day = a.revoked_at ?? a.granted_at;
  return (
    <li className={`flex flex-wrap items-center gap-x-3 gap-y-2 px-5 py-2.5 ${a.id === open ? "bg-accent" : ""}`}>
      <span className="min-w-0 flex-1 basis-40">
        <span className="block text-sm break-words">{a.system}</span>
        {day && (a.status === "granted" || a.status === "revoked") ? (
          <span className="block text-xs text-muted-foreground">
            {a.status === "revoked" ? `Taken away ${formatDay(day)}` : `Since ${formatDay(day)}`}
          </span>
        ) : null}
      </span>
      {a.status === "revoked" ? null : <Pill word={accessWord(a)} />}
      <span className="flex flex-wrap items-center gap-1">
        <AccessActions bid={bid} a={a} />
      </span>
      {waits(a) ? <HandHere bid={bid} id={a.decision_id} className="basis-full" /> : null}
    </li>
  );
}

export function AccessTab({ bid, open }: { bid: string; open?: string }) {
  const list = useList<Access>(bpath(bid, "/admin/access?limit=200"));
  const [show, setShow] = useState<Show>("all");
  const [adding, setAdding] = useState(false);
  const add = (
    <Button variant="primary" icon={<Plus className="size-4" aria-hidden />} onClick={() => setAdding(true)}>
      Note what someone has
    </Button>
  );
  return (
    <>
      <Section
        title="Who has access to what"
        subtitle="Accounts, keys and equipment, person by person. When someone joins or leaves, the things to do appear here by themselves."
        action={add}
        flush
      >
        <LoadedList list={list} rows={4}>
          {(rows) => {
            if (!rows.length)
              return (
                <EmptyState
                  icon={<KeyRound className="size-5" aria-hidden />}
                  title="Nothing noted yet"
                  body="Note who has the email account, the alarm code or a laptop. When they leave, you'll be told what to take back."
                  action={add}
                />
              );
            const left = rows.filter((a) => a.left_but_still_has_it);
            const wanted = rows.filter((a) =>
              show === "removed" ? a.status === "revoked" : show === "todo" ? isTodo(a) : a.status !== "revoked",
            );
            const people = new Map<string, Access[]>();
            for (const a of wanted) people.set(a.employee_id, [...(people.get(a.employee_id) ?? []), a]);
            const groups = [...people.entries()].sort(([, a], [, b]) => {
              const urgent = (g: Access[]) => (g.some((x) => x.left_but_still_has_it) ? 0 : g.some(isTodo) ? 1 : 2);
              return urgent(a) - urgent(b) || (a[0]?.employee_name ?? "").localeCompare(b[0]?.employee_name ?? "");
            });
            return (
              <>
                <div className="px-5 pb-3">
                  {left.length ? (
                    <Notice tone="critical">
                      <span className="font-medium">
                        {left.length === 1
                          ? "1 thing is still in the hands of someone who left."
                          : `${left.length} things are still in the hands of people who left.`}
                      </span>{" "}
                      Close those accounts or collect the equipment, then tick them off.
                    </Notice>
                  ) : null}
                  <Segmented
                    value={show}
                    onChange={setShow}
                    options={[
                      { value: "all", label: "Now" },
                      { value: "todo", label: "To do" },
                      { value: "removed", label: "Taken away" },
                    ]}
                  />
                </div>
                {groups.length ? (
                  groups.map(([id, mine]) => {
                    const p = mine[0] as Access;
                    const path = recordPath(bid, "employee", id);
                    return (
                      <div key={id} className="border-t border-border pt-3 pb-1">
                        <h3 className="flex flex-wrap items-center gap-2 px-5 text-sm font-semibold">
                          {path ? (
                            <GoPath path={path}>{p.employee_name ?? "Someone no longer listed"}</GoPath>
                          ) : (
                            (p.employee_name ?? "Someone no longer listed")
                          )}
                          {p.employee_status === "left" ? <Badge>Left</Badge> : null}
                          {p.employee_status === "leaving" ? (
                            <Badge tone="warning">{p.last_day ? `Last day ${formatDay(p.last_day)}` : "Leaving"}</Badge>
                          ) : null}
                          {p.employee_status === "onboarding" ? <Badge tone="accent">Joining</Badge> : null}
                        </h3>
                        <ul>
                          {mine.map((a) => (
                            <Line key={a.id} bid={bid} a={a} open={open} />
                          ))}
                        </ul>
                      </div>
                    );
                  })
                ) : (
                  <EmptyState
                    title={show === "todo" ? "Nothing to do" : "Nothing here"}
                    body={
                      show === "todo"
                        ? "Everyone has what they need, and nobody who left still has anything."
                        : "What you take away from people is kept here."
                    }
                  />
                )}
                {list.hasMore ? (
                  <div className="border-t border-border px-5 py-3 text-center">
                    <Button variant="ghost" size="sm" loading={list.loadingMore} onClick={() => list.more()}>
                      Show more
                    </Button>
                  </div>
                ) : null}
              </>
            );
          }}
        </LoadedList>
        <p className="border-t border-border px-5 py-3 text-[13px] text-muted-foreground">
          What every new person should get is set under{" "}
          <GoPath path={areaPath(bid, "legal", "settings")}>Contracts and deadlines, Settings</GoPath>.
        </p>
      </Section>
      {adding ? <NoteAccess bid={bid} onClose={() => setAdding(false)} /> : null}
    </>
  );
}

function NoteAccess({ bid, onClose }: { bid: string; onClose: () => void }) {
  const assets = useApi<{ items: Asset[] }>(bpath(bid, "/admin/assets"));
  const standard = useApi<{ standard_access: string[] }>(bpath(bid, "/legal/settings"));
  const [who, setWho] = useState("");
  const [what, setWhat] = useState("");
  const names = [
    ...new Set([
      ...(standard.data?.standard_access ?? []),
      ...(assets.data?.items ?? []).filter((a) => a.kind === "software" && a.status === "active").map((a) => a.name),
    ]),
  ];
  const save = useAction(() => api.post(bpath(bid, "/admin/access"), { employee_id: who, system: what.trim() }), {
    invalidate: officePaths(bid),
    success: "Noted",
    onSuccess: () => setWhat(""),
  });
  return (
    <FormSheet
      open
      onClose={onClose}
      title="Note what someone has"
      subtitle="Something they can already get into or already hold. This only writes it down; it gives nobody anything."
      submit="Note it"
      pending={save.isPending}
      disabled={!who || what.trim().length < 2}
      onSubmit={() => save.mutate()}
    >
      <Field label="Person">{(id) => <PersonSelect bid={bid} id={id} value={who} onChange={setWho} withLeft />}</Field>
      <Field
        label="What they have"
        hint="For an app on your equipment list, use the same name: that is how the seats in use are counted."
      >
        {(id) => (
          <Input
            id={id}
            maxLength={80}
            placeholder="Alarm code"
            value={what}
            onChange={(e) => setWhat(e.target.value)}
          />
        )}
      </Field>
      {names.length ? (
        <div className="flex flex-wrap gap-2">
          {names.map((n) => (
            <Button key={n} size="sm" aria-pressed={what === n} onClick={() => setWhat(n)}>
              {n}
            </Button>
          ))}
        </div>
      ) : null}
    </FormSheet>
  );
}
