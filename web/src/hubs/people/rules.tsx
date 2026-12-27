/** Team rules: what the team is asked to read and accept, who has, and who has not yet. */
import { ScrollText } from "lucide-react";
import { useEffect, useState } from "react";
import { type Column, DataTable, FormSheet, LoadedList, Section, useParam } from "@/components/kit";
import { Button, EmptyState, Field, Input, Sheet, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { bpath, useAction, useApi, useList } from "@/lib/queries";
import { Note, refresh, Sub } from "./shared";
import type { Rule, RuleText } from "./types";

type Named = { id: string; name: string; status: string };

/** "4 of 6 have accepted", one whole sentence per case. Counted over the people on the team now. */
export function acceptedLine(rule: { acknowledged_by: string[] }, people: Named[]): string {
  const total = people.length;
  const have = people.filter((p) => rule.acknowledged_by.includes(p.id)).length;
  if (!total) return "Nobody on the team yet";
  if (have === total) return total === 1 ? "The one person on the team has accepted" : `All ${total} have accepted`;
  if (have === 0) return "Nobody has accepted yet";
  return `${have} of ${total} have accepted`;
}

function RuleForm({ bid, edit, open, onClose }: { bid: string; edit?: RuleText; open: boolean; onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  useEffect(() => {
    if (!open) return;
    setTitle(edit?.title ?? "");
    setBody(edit?.body ?? "");
  }, [open, edit]);
  const [, setRule] = useParam("rule");
  const save = useAction(
    () => {
      const content = { title: title.trim(), body: body.trim() };
      return edit
        ? api.put<{ id: string; version: number }>(bpath(bid, `/people/policies/${edit.id}`), content)
        : api.post<{ id: string; version: number }>(bpath(bid, "/people/policies"), content);
    },
    {
      invalidate: refresh(bid),
      success: edit ? "Saved. Everyone is asked to accept the new text." : "Rule written",
      onSuccess: (r) => {
        onClose();
        if (!edit) setRule(r.id);
      },
    },
  );
  return (
    <FormSheet
      open={open}
      onClose={onClose}
      title={edit ? "Change the text" : "Write a rule"}
      subtitle={
        edit
          ? "Saving makes a new version. Everyone who accepted the old one is asked to accept again."
          : "Something everyone on the team should read and accept, such as how time off or expenses work."
      }
      submit={edit ? "Save new version" : "Save rule"}
      pending={save.isPending}
      disabled={title.trim().length < 2 || body.trim().length < 10}
      onSubmit={() => save.mutate()}
    >
      <Field label="Title">
        {(id) => <Input id={id} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} required />}
      </Field>
      <Field label="Text" hint="Plain words work best. At least a sentence.">
        {(id) => (
          <Textarea
            id={id}
            value={body}
            onChange={(e) => setBody(e.target.value)}
            maxLength={50000}
            required
            className="min-h-64"
          />
        )}
      </Field>
    </FormSheet>
  );
}

/** One rule: its text, who accepted it, and (for owners and admins) the ways to record and change. */
export function RuleSheet({
  bid,
  id,
  people,
  manage,
  onClose,
}: {
  bid: string;
  id: string | undefined;
  /** The people on the team now; empty when the reader may not see them. */
  people: Named[];
  /** Owners and admins record acceptances and change the text. */
  manage: boolean;
  onClose: () => void;
}) {
  const rule = useApi<RuleText>(id ? bpath(bid, `/people/policies/${id}`) : null);
  const [editing, setEditing] = useState(false);
  const accept = useAction(
    (employee: string) => api.post(bpath(bid, `/people/policies/${id}/acknowledge`), { employee_id: employee }),
    { invalidate: refresh(bid), success: "Recorded as accepted" },
  );
  const r = rule.data;
  const when = new Map((r?.acknowledged ?? []).map((a) => [a.employee_id, a.at]));
  const yes = people.filter((p) => when.has(p.id));
  const notYet = people.filter((p) => !when.has(p.id));
  return (
    <Sheet
      open={!!id}
      onOpenChange={(o) => !o && onClose()}
      title={r?.title ?? "Team rule"}
      subtitle={
        r
          ? r.updated_at
            ? `Version ${r.version}, last changed ${formatDate(r.updated_at, { day: "numeric", month: "short", year: "numeric" })}`
            : `Version ${r.version}`
          : undefined
      }
    >
      {rule.error && !r ? (
        <Note tone="critical">This rule could not be found. It may have been removed.</Note>
      ) : !r ? (
        <p className="text-sm text-muted-foreground">Reading the rule…</p>
      ) : (
        <div className="space-y-6">
          <div className="rounded-xl bg-muted p-4 text-sm leading-relaxed whitespace-pre-wrap">{r.body}</div>
          {manage ? (
            <>
              <div>
                <Button onClick={() => setEditing(true)}>Change the text</Button>
              </div>
              <section>
                <Sub>Still to accept</Sub>
                {notYet.length ? (
                  <>
                    <ul className="divide-y divide-border text-sm">
                      {notYet.map((p) => (
                        <li key={p.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2">
                          {p.name}
                          <Button
                            size="sm"
                            loading={accept.isPending && accept.variables === p.id}
                            onClick={() => accept.mutate(p.id)}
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
                ) : (
                  <Note tone="good">
                    {people.length ? "Everyone on the team has accepted this version." : "Nobody is on the team yet."}
                  </Note>
                )}
              </section>
              {yes.length ? (
                <section>
                  <Sub>Accepted</Sub>
                  <ul className="divide-y divide-border text-sm">
                    {yes.map((p) => (
                      <li key={p.id} className="flex flex-wrap items-center justify-between gap-x-3 py-2">
                        {p.name}
                        <span className="text-[13px] text-muted-foreground">{formatDate(when.get(p.id))}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              ) : null}
              <RuleForm bid={bid} edit={r} open={editing} onClose={() => setEditing(false)} />
            </>
          ) : (
            <Note>When you have read this, tell an owner or admin. They record that you accepted it.</Note>
          )}
        </div>
      )}
    </Sheet>
  );
}

export function RulesTab({ bid, people }: { bid: string; people: Named[] }) {
  const list = useList<Rule>(bpath(bid, "/people/policies"));
  const [openId, setOpen] = useParam("rule");
  const [adding, setAdding] = useState(false);
  const here = people.filter((p) => p.status !== "left");
  const columns: Column<Rule>[] = [
    { header: "Rule", cell: (r) => <span className="font-medium">{r.title}</span> },
    { header: "Version", align: "right", cell: (r) => r.version },
    { header: "Last changed", wide: true, cell: (r) => (r.updated_at ? formatDate(r.updated_at) : "—") },
    { header: "Accepted", cell: (r) => acceptedLine(r, here) },
  ];
  return (
    <>
      <Section
        title="Team rules"
        subtitle="What everyone is asked to read and accept. Changing a rule's text asks everyone again."
        action={
          <Button variant="primary" onClick={() => setAdding(true)}>
            Write a rule
          </Button>
        }
        flush
      >
        <LoadedList list={list} rows={3}>
          {(rows) => (
            <DataTable
              label="Team rules"
              rows={rows}
              columns={columns}
              rowKey={(r) => r.id}
              onRowClick={(r) => setOpen(r.id)}
              hasMore={list.hasMore}
              onMore={list.more}
              loadingMore={list.loadingMore}
              empty={
                <EmptyState
                  icon={<ScrollText className="size-5" aria-hidden />}
                  title="No team rules yet"
                  body="Write the first one, for example how time off is asked for or what expenses are paid back. Each person then accepts it."
                  action={
                    <Button variant="primary" onClick={() => setAdding(true)}>
                      Write a rule
                    </Button>
                  }
                />
              }
            />
          )}
        </LoadedList>
      </Section>
      <RuleForm bid={bid} open={adding} onClose={() => setAdding(false)} />
      <RuleSheet bid={bid} id={openId} people={here} manage onClose={() => setOpen(null)} />
    </>
  );
}
